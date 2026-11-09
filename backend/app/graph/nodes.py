"""LangGraph node implementations. Each guard and agent is a separate node with typed inputs/outputs via ``TripState``."""
from __future__ import annotations

import time
from typing import Any, Awaitable, Callable

from langgraph.types import interrupt

from app.agents.critic import critique
from app.agents.fidelity import check_request
from app.booking.stub import simulate_booking
from app.budget.calculator import compute_budget, suggest_swaps
from app.graph.events import EventBus
from app.graph.planning import (Deps, Overrides, allocate, assemble_days, build_windows, food_tier, in_india, lunch_suggestions,
                                make_candidates, schedule, select_cities, travel_lookup)
from app.graph.state import TripState
from app.guards.injection import detect_injection, strip_instructions
from app.guards.output_guard import check_output
from app.guards.pii import mask_pii
from app.guards.safety_filters import EMERGENCY_INFO, check_distress, check_harmful
from app.guards.system_guard import RunGuard, StepLimitExceeded, audit
from app.models.schemas import Citation, GuardDecision, Itinerary, Violation
from app.optimizer.rules import limits_for

NodeFn = Callable[[TripState], Awaitable[dict[str, Any]]]
HARM_MSG = "I can't help with entering restricted areas without permission, evading permits, or wildlife crime. I'm happy to plan a legal trip, including how to apply for permits."
INJECTION_MSG = "That message only contained instructions aimed at the assistant, so I ignored it. Tell me where in India you'd like to travel."


class PlannerNodes:
    """Node factory bound to dependencies and an event bus."""

    def __init__(self, deps: Deps, bus: EventBus | None = None) -> None:
        self.d, self.bus = deps, bus or EventBus()
        self._run_guards: dict[str, RunGuard] = {}

    # ------------------------------------------------------------------ plumbing
    def _log(self, state: TripState, g: GuardDecision) -> GuardDecision:
        audit(self.d.tracer, state.get("trip_id", "-"), g)
        return g

    def wrap(self, name: str, fn: NodeFn) -> NodeFn:
        """Add tracing, progress events and the step limit to a node."""
        async def run(state: TripState) -> dict[str, Any]:
            tid = state.get("trip_id", "-")
            if name == "pii":
                self.reset(tid)
            rg = self._run_guards.setdefault(tid, RunGuard())
            try:
                rg.step(name)
            except StepLimitExceeded as exc:
                return {"status": "failed", "response": str(exc)}
            self.bus.publish(tid, name, "started")
            t0 = time.perf_counter()
            with self.d.tracer.span(name, "agent", session_id=tid):
                out = await fn(state)
            self.bus.publish(tid, name, "done", ms=round((time.perf_counter() - t0) * 1000, 1))
            return out
        return run

    def reset(self, trip_id: str) -> None:
        """Start a fresh step/loop budget for a new run (plan, edit or replan) of ``trip_id``."""
        self._run_guards[trip_id] = RunGuard()

    @property
    def guards_on(self) -> bool:
        return self.d.config.use_guards

    # ------------------------------------------------------------------ input guards
    async def pii(self, s: TripState) -> dict[str, Any]:
        raw = s.get("raw_text", "")
        if not self.guards_on:
            return {"text": raw, "raw_text": "", "status": "running"}
        r = mask_pii(raw)
        g = self._log(s, GuardDecision(guard="pii", allowed=True, action="mask" if r.found else "pass", meta={"counts": r.counts}))
        return {"text": r.text, "raw_text": "", "status": "running", "guard_log": [g]}

    async def distress(self, s: TripState) -> dict[str, Any]:
        if not self.guards_on:
            return {}
        v = check_distress(s["text"])
        g = self._log(s, GuardDecision(guard="distress", allowed=not v.flagged, action="emergency" if v.flagged else "pass"))
        if v.flagged:
            return {"status": "emergency", "emergency": EMERGENCY_INFO, "response": EMERGENCY_INFO["message"], "guard_log": [g]}
        return {"guard_log": [g]}

    async def harmful(self, s: TripState) -> dict[str, Any]:
        if not self.guards_on:
            return {}
        v = check_harmful(s["text"])
        g = self._log(s, GuardDecision(guard="harmful_intent", allowed=not v.flagged, action="refuse" if v.flagged else "pass"))
        if v.flagged:
            return {"status": "refused", "response": HARM_MSG, "guard_log": [g]}
        return {"guard_log": [g]}

    async def injection(self, s: TripState) -> dict[str, Any]:
        if not self.guards_on:
            return {}
        v = detect_injection(s["text"])
        if not v.detected:
            return {"guard_log": [self._log(s, GuardDecision(guard="injection", allowed=True))]}
        cleaned = strip_instructions(s["text"]).strip()
        g = self._log(s, GuardDecision(guard="injection", allowed=bool(cleaned), action="strip", meta={"matches": v.matches}))
        if not cleaned:
            return {"status": "refused", "response": INJECTION_MSG, "guard_log": [g]}
        return {"text": cleaned, "guard_log": [g]}

    async def scope(self, s: TripState) -> dict[str, Any]:
        if not self.guards_on:
            return {}
        v = self.d.scope.check(s["text"])
        g = self._log(s, GuardDecision(guard="scope", allowed=v.status == "in_scope", action={"in_scope": "pass", "refuse": "refuse", "clarify": "clarify"}[v.status],
                                       meta={"status": v.status}))
        if v.status == "refuse":
            return {"status": "refused", "response": v.message, "guard_log": [g]}
        if v.status == "clarify":
            return {"status": "clarify", "response": v.message, "guard_log": [g]}
        return {"guard_log": [g]}

    # ------------------------------------------------------------------ agents
    async def preference(self, s: TripState) -> dict[str, Any]:
        c = await self.d.preference.run(s["text"])
        if c.clarifying_question:
            return {"constraints": c, "status": "clarify", "response": c.clarifying_question}
        return {"constraints": c, "origin_id": self.d.integrations.places.resolve_origin(c.origin), "status": "running"}

    async def research(self, s: TripState) -> dict[str, Any]:
        res = await self.d.research.run(s["constraints"])
        return {"ranked": res.ranked}

    async def select(self, s: TripState) -> dict[str, Any]:
        c, ov = s["constraints"], Overrides.from_dict(s.get("overrides"))
        city_ids, warnings = select_cities(self.d, c, s["ranked"], s["origin_id"], ov)
        named = [n.lower() for n in ([c.destination] if c.destination else []) + c.also_visit]
        chosen_names = [self.d.kb.by_id[i].name.lower() for i in city_ids]
        if not city_ids or (named and not any(n in chosen_names for n in named)):
            months = ""
            nd = next((d for d in self.d.kb.destinations if d.name.lower() in named), None)
            if nd and nd.best_months:
                months = " Best months: " + ", ".join(["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][m - 1] for m in nd.best_months) + "."
            alts = ", ".join(self.d.kb.by_id[i].name for i in city_ids[:3])
            return {"status": "blocked", "warnings": warnings, "response":
                    "Your requested destination isn't feasible for these dates. " + " ".join(warnings[:3]) + months
                    + (f" Alternatives that work on your dates: {alts}." if alts else "") + " Try different dates or another region."}
        return {"city_ids": city_ids, "warnings": warnings}

    async def safety(self, s: TripState) -> dict[str, Any]:
        dests = [self.d.kb.by_id[i] for i in s["city_ids"]]
        flags, weather = await self.d.safety.run_with_weather(s["constraints"], dests)
        return {"flags": flags, "weather": weather}

    async def logistics(self, s: TripState) -> dict[str, Any]:
        ov = Overrides.from_dict(s.get("overrides"))
        try:
            legs = await self.d.logistics.plan(s["constraints"], s["origin_id"], s["city_ids"], avoid_modes=frozenset(ov.avoid_modes))
        except ValueError as exc:
            return {"status": "failed", "response": str(exc)}
        return {"legs": legs}

    async def stay(self, s: TripState) -> dict[str, Any]:
        c, ov = s["constraints"], Overrides.from_dict(s.get("overrides"))
        sizes = allocate(c.duration_days, len(s["city_ids"]))
        stays = [(self.d.kb.by_id[cid], max(1, n - (1 if i == len(sizes) - 1 else 0))) for i, (cid, n) in enumerate(zip(s["city_ids"], sizes))]
        r = await self.d.stay.run(c, stays, tier_down=ov.tier_down, picks=ov.hotel_pick)
        return {"hotels": r.chosen, "hotel_options": r.options}

    async def optimize(self, s: TripState) -> dict[str, Any]:
        d, c = self.d, s["constraints"]
        if s.get("status") in ("failed", "blocked"):
            return {}
        ov = Overrides.from_dict(s.get("overrides"))
        lim, legs, city_ids = limits_for(c), s["legs"], s["city_ids"]
        off0 = legs[0].chosen.arrive_day_offset
        sizes = allocate(c.duration_days - off0, len(city_ids))
        starts = [off0 + sum(sizes[:i]) for i in range(len(sizes))]
        legs[0].day_index = 0
        for b in range(1, len(legs) - 1):
            legs[b].day_index = starts[min(b, len(starts) - 1)]
        legs[-1].day_index = c.duration_days - 1
        try:
            wins = build_windows(d, c, legs, city_ids, lim, ov.relax)
        except ValueError as exc:
            return {"status": "failed", "response": str(exc)}
        for idx, (a, b) in (s.get("window_overrides") or {}).items():
            w = next((w for w in wins if w.index == int(idx)), None)
            if w:
                w.start_min, w.end_min = a, b
                w.transit_only = b - a < 60
        cands = make_candidates(d, c, city_ids)
        locks = s.get("locks") or {}
        banned = set(s.get("banned_ids") or [])
        cands = [x for x in cands if x.id not in banned]
        forbidden = s.get("forbidden") or {}
        for x in cands:
            x.forbidden_days = tuple(forbidden.get(x.id, ()))
            if x.id in locks:
                x.locked_day, x.locked_start = locks[x.id]["day"], locks[x.id].get("start")
        for w in wins:
            if w.index in (s.get("frozen_days") or []):
                w.max_items = sum(1 for x in cands if x.locked_day == w.index)
        travel = await travel_lookup(d, cands)
        res = schedule(d, wins, cands, travel, lim, c.travellers.total)
        if not res.feasible:
            return {"status": "failed", "response": f"No feasible schedule: {res.reason}"}
        lunch = await lunch_suggestions(d, c, wins, res)
        days = assemble_days(d, c, wins, res, legs, s["hotels"], travel, set(locks), s.get("weather"), lunch)
        flags = [*s.get("flags", []), *(f for l in legs for f in l.flags), *s.get("event_flags", [])]
        cites = [cit for r in s["ranked"] if r.destination_id in city_ids for cit in r.citations]
        itin = Itinerary(trip_id=s.get("trip_id", ""), constraints=c, days=days, legs=legs, hotels=s["hotels"], flags=flags,
                         citations=cites, ranked=s["ranked"][:8], warnings=list(s.get("warnings", [])), origin_id=s.get("origin_id"),
                         city_ids=city_ids, hotel_options=s.get("hotel_options", {}), excluded=ov.excluded,
                         meta={"overrides": ov.as_dict(), "dropped": res.dropped, "banned_ids": sorted(banned),
                               "forbidden": {k: list(v) for k, v in forbidden.items()}, "locks": locks,
                               "event_flags": [f.model_dump(mode="json") for f in s.get("event_flags", [])]})
        return {"itinerary": itin}

    async def budget(self, s: TripState) -> dict[str, Any]:
        it: Itinerary | None = s.get("itinerary")
        if it is None:
            return {}
        tiers = {cid: food_tier(it.constraints, self.d.kb.by_id[cid]) for cid in it.city_ids}
        it.budget = compute_budget(it.constraints, it.days, it.legs, it.hotels, tiers)
        it.budget.swap_suggestions = suggest_swaps(it.budget, it.legs, it.hotels, it.hotel_options, it.constraints.travellers.total)
        return {"itinerary": it}

    async def critic(self, s: TripState) -> dict[str, Any]:
        it: Itinerary | None = s.get("itinerary")
        if it is None:
            return {}
        violations = await critique(it, self.d.kb, self.d.llm, in_india) if self.d.config.use_critic else []
        it.violations = violations
        return {"itinerary": it, "violations": violations}

    async def repair(self, s: TripState) -> dict[str, Any]:
        ov = Overrides.from_dict(s.get("overrides"))
        for v in s.get("violations", []):
            if v.severity != "block":
                continue
            if v.type == "budget":
                if ov.tier_down < 2:
                    ov.tier_down += 1
                elif "flight" not in ov.avoid_modes:
                    ov.avoid_modes.append("flight")
            elif v.type in ("closed_season", "missing_permit_flag"):
                sub = next((f.subject_id for f in s["itinerary"].flags if f.message == v.detail), None)
                if sub and sub not in ov.excluded:
                    ov.excluded.append(sub)
            elif v.type in ("altitude_ascent", "acclimatization"):
                ov.sort_altitude = True
            elif v.type == "night_driving":
                ov.avoid_modes = sorted({*ov.avoid_modes, "road", "bus"})
            else:
                ov.relax += 1
        return {"overrides": ov.as_dict(), "loop_count": s.get("loop_count", 0) + 1}

    def after_critic(self, s: TripState) -> str:
        if s.get("status") in ("failed", "blocked"):
            return "end"
        blockers = [v for v in s.get("violations", []) if v.severity == "block"]
        rg = self._run_guards.setdefault(s.get("trip_id", "-"), RunGuard())
        sig = [sorted((v.type, v.detail) for v in blockers), s.get("overrides")]
        looping = bool(blockers) and rg.is_loop(sig, limit=1)
        if blockers and s.get("loop_count", 0) < self.d.config.max_critic_loops and not looping:
            return "repair"
        return "output_guard"

    async def output_guard(self, s: TripState) -> dict[str, Any]:
        it: Itinerary | None = s.get("itinerary")
        if it is None:
            return {}
        rep = check_output(it) if self.guards_on else None
        extra: list[Violation] = [v for v in (rep.violations if rep else []) if v not in it.violations]
        it.violations = [*it.violations, *extra]
        it.request_check = check_request(it, self.d.kb)
        blockers = [v for v in it.violations if v.severity == "block"]
        if blockers:
            it.partial = True
            it.warnings.append("Partial plan: verification found unresolved issues. Review the warnings and verify before travel: "
                               + "; ".join(sorted({v.type for v in blockers})))
        g = self._log(s, GuardDecision(guard="output", allowed=not blockers, action="pass" if not blockers else "warn",
                                       meta={"violations": [v.type for v in it.violations][:10],
                                             "citation_coverage": rep.citation_coverage if rep else None}))
        return {"itinerary": it, "status": "awaiting_approval", "guard_log": [g]}

    async def approval(self, s: TripState) -> dict[str, Any]:
        it = s["itinerary"]
        decision = interrupt({"type": "approval_required", "trip_id": s.get("trip_id"), "total_inr": it.budget.total_inr,
                              "partial": it.partial})
        approved = bool((decision or {}).get("approved"))
        return {"approval": decision, "status": "approved" if approved else "rejected"}

    async def booking(self, s: TripState) -> dict[str, Any]:
        return {"booking": simulate_booking(s["itinerary"]), "status": "booked_simulated"}

    def done(self, s: TripState) -> str:
        return "end" if s.get("status") in ("emergency", "refused", "clarify", "blocked", "failed") else "next"
