"""Deterministic "did the plan honour the request" report: what the user asked for vs what the itinerary delivers.

Pure code, no LLM. Only fields the user actually stated are held to account; defaults are reported as assumptions.
"""
from __future__ import annotations

from app.models.schemas import Itinerary, RequestCheck
from app.retrieval.hybrid import KnowledgeBase

ATTRACTION_CAP = {"relaxed": 3, "moderate": 4, "packed": 6}  # mirrors app/optimizer/rules.py


def _inr(x: float) -> str:
    return f"₹{x:,.0f}"


def _names(kb: KnowledgeBase, ids: list[str]) -> list[str]:
    return [kb.by_id[i].name for i in ids if i in kb.by_id]


def check_request(it: Itinerary, kb: KnowledgeBase) -> list[RequestCheck]:
    """Compare ``it.constraints`` (what was entered) with the delivered plan."""
    c, ex = it.constraints, set(it.constraints.explicit)
    out: list[RequestCheck] = []
    cities = _names(kb, it.city_ids)

    def add(field: str, label: str, requested: str, delivered: str, ok: bool | None, note: str = "", bad: str = "unmet") -> None:
        status = "assumed" if field not in ex and ok is not False else ("met" if ok else bad)
        out.append(RequestCheck(field=field, label=label, requested=requested if field in ex else "not specified", delivered=delivered, status=status, note=note))  # type: ignore[arg-type]

    # destination(s)
    wanted = [n for n in ([c.destination] if c.destination else []) + c.also_visit]
    if wanted:
        got = {n.lower() for n in cities}
        missing = [n for n in wanted if n.lower() not in got]
        why = "; ".join(w for w in it.warnings if any(m.lower() in w.lower() for m in missing))[:200]
        add("destination", "Destinations", ", ".join(wanted), ", ".join(cities) or "none", not missing,
            (f"Not included: {', '.join(missing)}. {why}".strip() if missing else ""))
    elif c.region:
        add("destination", "Region", c.region.title(), ", ".join(cities) or "none", bool(cities), "You gave a region, so the best-fit places in it were chosen.")

    # origin
    if c.origin:
        first = it.legs[0] if it.legs else None
        add("origin", "Starting city", c.origin, c.origin if first and it.origin_id and first.from_id == it.origin_id else "not applied",
            bool(first and it.origin_id and first.from_id == it.origin_id))

    # duration and dates
    add("duration", "Length of trip", f"{c.duration_days} days", f"{len(it.days)} days", len(it.days) == c.duration_days)
    if c.start_date:
        first_day = it.days[0].date if it.days else None
        add("start_date", "Start date", c.start_date.strftime("%d %b %Y"), first_day.strftime("%d %b %Y") if first_day else "none", first_day == c.start_date)
    else:
        out.append(RequestCheck(field="start_date", label="Start date", requested="not specified", delivered="undated plan",
                                status="assumed", note="No date given, so weather and seasonal checks use typical conditions. Add a date to tighten them."))

    # budget
    if c.budget_inr:
        total = it.budget.total_inr
        add("budget", "Budget", _inr(c.budget_inr), _inr(total), total <= c.budget_inr + 1,
            "" if total <= c.budget_inr + 1 else f"Over by {_inr(total - c.budget_inr)}. See the cheaper alternatives in the Budget tab.")
    else:
        out.append(RequestCheck(field="budget", label="Budget", requested="not specified", delivered=_inr(it.budget.total_inr),
                                status="assumed", note="No cap given. Add a budget and the plan will be fitted to it."))

    # travellers
    t = c.travellers
    parts = [f"{n} {w}" for n, w in ((t.adults, "adult(s)"), (t.children, "child(ren)"), (t.seniors, "senior(s)")) if n]
    add("travellers", "Travellers", ", ".join(parts), "Prices, rooms and pace are computed for " + ", ".join(parts), True)

    # diet
    if c.diet != "any":
        meals = [s for d in it.days for a in d.activities if a.kind == "meal" for s in a.suggestions]
        bad = [s for s in meals if s.veg_friendly is False] if c.diet in ("veg", "vegan", "jain") else []
        add("diet", "Diet", c.diet.title(), f"{len(meals) - len(bad)} of {len(meals)} lunch picks marked suitable" if meals else "no lunch picks", not bad,
            "Some picks are not marked veg-friendly; confirm with the restaurant." if bad else "", bad="adjusted")

    # pace
    if "pace" in ex:
        cap = ATTRACTION_CAP[c.pace]
        busiest = max((sum(1 for a in d.activities if a.kind == "attraction") for d in it.days), default=0)
        add("pace", "Pace", c.pace.title(), f"at most {busiest} sights a day (limit {cap})", busiest <= cap)

    # interests
    if c.interests:
        tags = {t for d in it.days for a in d.activities if a.place_id and a.place_id in _attr(kb) for t in _attr(kb)[a.place_id].tags}
        cats = {_attr(kb)[a.place_id].category for d in it.days for a in d.activities if a.place_id and a.place_id in _attr(kb)}
        has_meals = any(a.suggestions for d in it.days for a in d.activities if a.kind == "meal")
        hit = [i for i in c.interests if i in tags or i in cats or (i == "food" and has_meals)]
        add("interests", "Interests", ", ".join(c.interests), ", ".join(hit) or "none matched", len(hit) == len(c.interests),
            "" if len(hit) == len(c.interests) else f"No matching sights found for: {', '.join(i for i in c.interests if i not in hit)}.", bad="adjusted")

    # transport
    if c.transport_pref != "any":
        modes = [leg.chosen.mode for leg in it.legs]
        off = [leg for leg in it.legs if leg.chosen.mode != c.transport_pref]
        add("transport", "Transport", c.transport_pref.title(), ", ".join(sorted(set(modes))) or "none", not off,
            f"{len(off)} leg(s) use another mode because {c.transport_pref} was not workable (time, availability or safety)." if off else "", bad="adjusted")

    # mobility
    if c.mobility != "normal":
        mob = [v for v in it.violations if v.type == "mobility"]
        add("mobility", "Mobility needs", c.mobility.title(), "no unsuitable sights" if not mob else f"{len(mob)} sight(s) flagged", not mob, "; ".join(v.detail for v in mob)[:200])
    return out


_ATTR_CACHE: dict[int, dict] = {}


def _attr(kb: KnowledgeBase) -> dict:
    """Attraction id -> Attraction for the knowledge base (cached per instance)."""
    k = id(kb)
    if k not in _ATTR_CACHE:
        _ATTR_CACHE[k] = {a.id: a for d in kb.destinations for a in d.attractions}
    return _ATTR_CACHE[k]
