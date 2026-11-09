"""Itinerary version diff: what was added, removed or moved, plus cost, hotel, leg and flag changes."""
from __future__ import annotations

from typing import Any

from app.models.schemas import Itinerary


def _sights(it: Itinerary) -> dict[str, tuple[int, int, str]]:
    return {a.id: (d.index, a.start_min, a.name) for d in it.days for a in d.activities if a.kind == "attraction"}


def _hm(m: int) -> str:
    return f"{m // 60:02d}:{m % 60:02d}"


def _hkey(it: Itinerary, city: str):
    h = it.hotels.get(city)
    return (h.name, h.price_per_night_inr) if h else None


def diff_itineraries(old: Itinerary, new: Itinerary, reasons: list[str] | None = None) -> dict[str, Any]:
    """Structured diff between two versions with human-readable ``summary`` lines."""
    a, b = _sights(old), _sights(new)
    added = [{"id": k, "name": v[2], "day": v[0] + 1, "start": _hm(v[1])} for k, v in b.items() if k not in a]
    removed = [{"id": k, "name": v[2], "day": v[0] + 1} for k, v in a.items() if k not in b]
    moved = [{"id": k, "name": b[k][2], "from_day": a[k][0] + 1, "to_day": b[k][0] + 1, "from": _hm(a[k][1]), "to": _hm(b[k][1])}
             for k in a if k in b and a[k][:2] != b[k][:2]]
    hotels = [{"city": c, "from": old.hotels[c].name if c in old.hotels else None, "to": new.hotels[c].name if c in new.hotels else None}
              for c in sorted({*old.hotels, *new.hotels}) if _hkey(old, c) != _hkey(new, c)]
    legs = [{"leg": f"{n.from_id.split(':')[-1]}→{n.to_id.split(':')[-1]}", "from": f"{o.chosen.mode} {o.chosen.label}", "to": f"{n.chosen.mode} {n.chosen.label}",
             "arrive_from": _hm(o.chosen.arrive_min % 1440), "arrive_to": _hm(n.chosen.arrive_min % 1440)}
            for o, n in zip(old.legs, new.legs) if (o.chosen.label, o.chosen.depart_min, o.chosen.duration_min) != (n.chosen.label, n.chosen.depart_min, n.chosen.duration_min)]
    old_flags, new_flags = {f.message for f in old.flags}, {f.message for f in new.flags}
    cost = {"old_inr": old.budget.total_inr, "new_inr": new.budget.total_inr, "delta_inr": round(new.budget.total_inr - old.budget.total_inr, 2)}
    summary = [f"Added {x['name']} (day {x['day']})" for x in added] + [f"Removed {x['name']}" for x in removed] + \
              [f"Moved {x['name']} from day {x['from_day']} {x['from']} to day {x['to_day']} {x['to']}" for x in moved] + \
              [f"Hotel in {h['city']}: {h['from']} → {h['to']}" for h in hotels] + [f"Leg {l['leg']}: {l['from']} → {l['to']}" for l in legs]
    if old.city_ids != new.city_ids:
        summary.append(f"Cities: {', '.join(old.city_ids)} → {', '.join(new.city_ids)}")
    summary.append(f"Cost change: ₹{cost['delta_inr']:+,.0f} (₹{cost['old_inr']:,.0f} → ₹{cost['new_inr']:,.0f})")
    return {"reasons": reasons or [], "added": added, "removed": removed, "moved": moved, "hotels": hotels, "legs": legs,
            "cities": {"old": old.city_ids, "new": new.city_ids}, "flags": {"added": sorted(new_flags - old_flags), "removed": sorted(old_flags - new_flags)},
            "cost": cost, "summary": summary}
