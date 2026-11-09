"""Budget calculator: pure code, INR only. GST on stays, entry fees, group totals, overrun flags and cheaper-swap suggestions."""
from __future__ import annotations

import math
from datetime import date

from app.models.schemas import (BudgetBreakdown, BudgetLine, Constraints, Day, Hotel, Leg, Prov, Provenance, utcnow)

FOOD_INR_PER_PERSON_DAY = {"budget": 600.0, "mid": 1000.0, "premium": 2000.0}
LOCAL_TRANSPORT_INR_PER_DAY = 800.0
TAXI_CAPACITY = 4
CHILD_FOOD_FACTOR = 0.6


def _est(note: str) -> tuple[Prov, str]:
    return Prov(provenance=Provenance.ESTIMATED, fetched_at=utcnow()), f"{note} (estimated, as of {date.today().isoformat()})"


def leg_cost(leg: Leg, pax: int) -> float:
    """Per-person modes scale with travellers; taxis are per vehicle."""
    o = leg.chosen
    return o.price_inr * (math.ceil(pax / TAXI_CAPACITY) if o.mode == "road" else pax)


def nights_by_city(days: list[Day]) -> dict[str, int]:
    """Nights spent per city (every day except the last counts as a night in that day's city)."""
    out: dict[str, int] = {}
    for d in days[:-1]:
        if not d.city_id.startswith("origin:"):
            out[d.city_id] = out.get(d.city_id, 0) + 1
    return out


def compute_budget(c: Constraints, days: list[Day], legs: list[Leg], hotels: dict[str, Hotel],
                   tier_by_city: dict[str, str] | None = None) -> BudgetBreakdown:
    """Compute the itemised budget. Unknown entry fees count as 0 and are noted as unknown."""
    t = c.travellers
    pax = t.total
    rooms = max(1, math.ceil((t.adults + t.seniors) / 2))
    lines: list[BudgetLine] = []

    transport = sum(leg_cost(l, pax) for l in legs)
    prov = Prov(provenance=Provenance.ESTIMATED, fetched_at=utcnow(), source_url="mock-fixture")
    lines.append(BudgetLine(category="transport", amount_inr=round(transport, 2), prov=prov,
                            note=f"Intercity legs for {pax} traveller(s) (estimated, as of {date.today().isoformat()})"))

    stay_base = stay_gst = 0.0
    for city, n in nights_by_city(days).items():
        h = hotels.get(city)
        if h:
            stay_base += h.price_per_night_inr * n * rooms
            stay_gst += h.price_per_night_inr * h.gst_pct / 100 * n * rooms
    p, note = _est(f"{rooms} room(s), base tariff")
    lines.append(BudgetLine(category="stay", amount_inr=round(stay_base, 2), prov=p, note=note))
    p, note = _est("GST on stay tariff")
    lines.append(BudgetLine(category="gst", amount_inr=round(stay_gst, 2), prov=p, note=note))

    fees = unknown = 0
    for d in days:
        for a in d.activities:
            if a.kind == "attraction":
                if a.cost_inr is None:
                    unknown += 1
                else:
                    fees += a.cost_inr
    p, note = _est("Entry fees at typical rates; verify at the gate" if not unknown else f"Entry fees; {unknown} attraction(s) have no fee data and count as 0")
    lines.append(BudgetLine(category="activities", amount_inr=round(fees, 2), prov=p, note=note))

    tier = "mid"
    if tier_by_city and days:
        tier = tier_by_city.get(days[0].city_id, "mid")
    food = FOOD_INR_PER_PERSON_DAY[tier] * (t.adults + t.seniors + t.children * CHILD_FOOD_FACTOR) * len(days)
    p, note = _est(f"Meals at {tier} tier")
    lines.append(BudgetLine(category="food", amount_inr=round(food, 2), prov=p, note=note))
    p, note = _est("Local transport between sights")
    lines.append(BudgetLine(category="local_transport", amount_inr=round(LOCAL_TRANSPORT_INR_PER_DAY * len(days), 2), prov=p, note=note))

    total = round(sum(l.amount_inr for l in lines), 2)
    bd = BudgetBreakdown(lines=lines, total_inr=total, per_person_inr=round(total / max(pax, 1), 2), cap_inr=c.budget_inr)
    if c.budget_inr and total > c.budget_inr:
        bd.overrun_inr = round(total - c.budget_inr, 2)
    return bd


def suggest_swaps(bd: BudgetBreakdown, legs: list[Leg], hotels: dict[str, Hotel], options: dict[str, list[Hotel]], pax: int) -> list[str]:
    """Cheaper-alternative suggestions with INR savings (only computed when over budget)."""
    out: list[str] = []
    if bd.overrun_inr <= 0:
        return out
    for l in legs:
        cheaper = [a for a in l.alternatives if a.price_inr < l.chosen.price_inr]
        if cheaper:
            best = min(cheaper, key=lambda a: a.price_inr)
            saving = (l.chosen.price_inr - best.price_inr) * (math.ceil(pax / TAXI_CAPACITY) if best.mode == "road" else pax)
            out.append(f"Switch {l.from_id.split(':')[-1]}→{l.to_id} from {l.chosen.mode} to {best.mode}: saves about ₹{saving:,.0f} (estimated).")
    for city, h in hotels.items():
        alts = [o for o in options.get(city, []) if o.total_per_night < h.total_per_night]
        if alts:
            best = min(alts, key=lambda o: o.total_per_night)
            out.append(f"In {city}, {best.name} instead of {h.name} saves about ₹{h.total_per_night - best.total_per_night:,.0f} per night (estimated).")
    return out
