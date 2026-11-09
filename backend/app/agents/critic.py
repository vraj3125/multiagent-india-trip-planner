"""Critic/Verifier: deterministic feasibility checks first, then an LLM groundedness check. Returns structured violations."""
from __future__ import annotations

import logging

from pydantic import BaseModel

from app.guards.injection import UNTRUSTED_NOTICE, wrap_untrusted
from app.llm import LLMClient
from app.models.schemas import Itinerary, Violation
from app.optimizer.rules import EFFORT_RANK, HIGH_ALTITUDE_M, limits_for, sleeping_altitude_violations
from app.retrieval.hybrid import KnowledgeBase

logger = logging.getLogger(__name__)

OUT_OF_INDIA_MSG = "Leg or stop is outside India"


class GroundednessReport(BaseModel):
    """LLM output: indices of claims NOT supported by the supplied sources."""

    unsupported: list[int] = []


def _v(type_: str, sev: str, detail: str, agent: str) -> Violation:
    return Violation(type=type_, severity=sev, detail=detail, responsible_agent=agent)  # type: ignore[arg-type]


def deterministic_checks(it: Itinerary, kb: KnowledgeBase, in_india) -> list[Violation]:
    """All code-level feasibility and hard-rule checks."""
    c, lim, out = it.constraints, limits_for(it.constraints), []
    by = kb.by_id
    for d in it.days:
        acts = sorted([a for a in d.activities if a.kind in ("attraction", "meal")], key=lambda a: a.start_min)
        for a, b in zip(acts, acts[1:]):
            if b.start_min < a.end_min:
                out.append(_v("overlap", "block", f"Day {d.index + 1}: '{a.name}' overlaps '{b.name}'", "optimizer"))
        for t in (a for a in d.activities if a.travel_min is not None):
            if t.end_min - t.start_min < t.travel_min:
                out.append(_v("travel_time", "block", f"Day {d.index + 1}: only {t.end_min - t.start_min} min to {t.name.lower()} (needs {t.travel_min})", "optimizer"))
        sights = [a for a in d.activities if a.kind == "attraction"]
        if len(sights) > lim.max_attractions:
            out.append(_v("daily_limit", "block", f"Day {d.index + 1}: {len(sights)} stops exceeds limit {lim.max_attractions}", "optimizer"))
        if sights:
            span = max(a.end_min for a in sights) - min(a.start_min for a in sights)
            if span > lim.active_minutes + 60 + 30:
                out.append(_v("daily_hours", "block", f"Day {d.index + 1}: {span // 60} h of activity exceeds the daily limit", "optimizer"))
        for a in sights:
            att = next((x for x in by[d.city_id].attractions if x.id == a.id), None) if d.city_id in by else None
            if att is None:
                continue
            lo, hi = (att.open_time, att.close_time)
            if lo and hi and (a.start_min < int(lo[:2]) * 60 + int(lo[3:5]) or a.end_min > int(hi[:2]) * 60 + int(hi[3:5])):
                out.append(_v("opening_hours", "block", f"'{a.name}' scheduled outside {lo}-{hi}", "optimizer"))
            if d.date and d.date.weekday() in att.closed_weekdays:
                out.append(_v("closed_day", "block", f"'{a.name}' is closed on {d.date:%A}", "optimizer"))
            if EFFORT_RANK[att.effort] > EFFORT_RANK[lim.max_effort]:
                out.append(_v("mobility", "block", f"'{a.name}' effort '{att.effort}' is too demanding for this group", "optimizer"))
        if d.city_id in by and by[d.city_id].altitude_m and by[d.city_id].altitude_m >= HIGH_ALTITUDE_M:
            first = next((x for x in it.days if x.city_id == d.city_id), None)
            prev_i = it.days.index(first) - 1 if first else -1
            prev_alt = by[it.days[prev_i].city_id].altitude_m if prev_i >= 0 and it.days[prev_i].city_id in by else 0
            if first is d and (prev_alt or 0) < HIGH_ALTITUDE_M - 500 and (len(sights) > 1 or any(EFFORT_RANK[next(x for x in by[d.city_id].attractions if x.id == s.id).effort] > 0 for s in sights)):
                out.append(_v("acclimatization", "block", f"Day {d.index + 1}: arrival at {by[d.city_id].altitude_m} m needs a light first day", "optimizer"))

    alts = [(by[d.city_id].name, by[d.city_id].altitude_m) for d in it.days[:-1] if d.city_id in by]
    for msg in sleeping_altitude_violations(alts):
        out.append(_v("altitude_ascent", "block", msg, "supervisor"))

    for leg in it.legs:
        for f in leg.flags:
            if f.kind == "driving" and f.severity == "block":
                out.append(_v("night_driving", "block", f.message, "logistics"))
            elif f.kind == "driving":
                out.append(_v("drive_hours", "warn", f.message, "logistics"))
            elif f.kind == "train" and "Connection" in f.message:
                out.append(_v("train_buffer", "warn", f.message, "logistics"))
            elif f.kind == "train":
                out.append(_v("waitlist_risk", "info", f.message, "logistics"))

    for city in it.city_ids:
        dest = by.get(city)
        if dest and dest.permit and dest.permit.required and not any(f.kind == "permit" and f.subject_id == city for f in it.flags):
            out.append(_v("missing_permit_flag", "block", f"{dest.name} needs a permit flag", "safety_access"))
    for f in it.flags:
        if f.kind in ("closure", "road") and f.severity == "block" and f.subject_id in it.city_ids:
            out.append(_v("closed_season", "block", f.message, "safety_access"))
    for pid in {*(l.from_id for l in it.legs), *(l.to_id for l in it.legs)}:
        if pid in by and not in_india(by[pid].lat, by[pid].lon):
            out.append(_v("foreign_leg", "block", OUT_OF_INDIA_MSG, "supervisor"))

    if it.budget.overrun_inr > 0:
        out.append(_v("budget", "block", f"Total exceeds the cap by ₹{it.budget.overrun_inr:,.0f}", "stay"))
    return out


async def groundedness(it: Itinerary, kb: KnowledgeBase, llm: LLMClient) -> list[Violation]:
    """Every attraction claim must map to a source chunk that mentions it; the LLM double-checks the mapping."""
    out, claims, srcs = [], [], []
    for d in it.days:
        for a in d.activities:
            if a.kind != "attraction":
                continue
            chunk = next((kb.chunk(s) for s in a.source_ids if kb.chunk(s)), None)
            if chunk is None or a.name.lower() not in chunk.text.lower():
                out.append(_v("ungrounded_claim", "warn", f"'{a.name}' has no supporting source chunk", "research"))
            else:
                claims.append(a.name)
                srcs.append(wrap_untrusted(chunk.text, chunk.id))
    if claims:
        prompt = (f"{UNTRUSTED_NOTICE}\nFor each numbered claim, say whether the paired source supports it. "
                  "Return indices of unsupported claims.\n" + "\n".join(f"{i}. CLAIM: {c}\nSOURCE: {s}" for i, (c, s) in enumerate(zip(claims, srcs))))
        try:
            report, _ = await llm.generate_structured(prompt, GroundednessReport)
        except Exception:  # the LLM groundedness pass is advisory; never fail the whole plan because of it
            logger.warning("LLM groundedness check failed; relying on deterministic checks", exc_info=True)
            return out
        for i in report.unsupported:
            if 0 <= i < len(claims):
                out.append(_v("ungrounded_claim", "warn", f"LLM groundedness check: '{claims[i]}' unsupported", "research"))
    return out


async def critique(it: Itinerary, kb: KnowledgeBase, llm: LLMClient, in_india) -> list[Violation]:
    """Deterministic checks first, then the LLM groundedness pass."""
    return deterministic_checks(it, kb, in_india) + await groundedness(it, kb, llm)
