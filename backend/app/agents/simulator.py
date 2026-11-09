"""Disruption event simulator: builds plausible events from an existing itinerary."""
from __future__ import annotations

from app.models.schemas import DisruptionEvent, Itinerary


def simulate_event(it: Itinerary, kind: str, severity: str = "medium", start_day: int = 0, delay_min: int = 180) -> DisruptionEvent:
    """Create a ``DisruptionEvent`` of ``kind`` aimed at a sensible target in ``it``."""
    if kind not in ("train_delay", "road_closure", "weather_alert"):
        raise ValueError(f"unknown disruption type '{kind}'")
    if kind == "train_delay":
        legs = [l for l in it.legs if l.chosen.mode == "train"] or it.legs
        target = next((l for l in legs if l.day_index >= start_day), legs[0])
        return DisruptionEvent(type="train_delay", severity=severity, affected_ids=[target.chosen.label], start_day=start_day,
                               end_day=target.day_index, delay_min=delay_min, detail=f"{target.chosen.label} running late")
    cities = [d.city_id for d in it.days if d.index >= start_day and not d.city_id.startswith("origin:")]
    city = cities[min(len(cities) - 1, max(0, len(cities) // 2))] if cities else it.city_ids[0]
    last = max(d.index for d in it.days if d.city_id == city)
    first = min(max(start_day, min(d.index for d in it.days if d.city_id == city)), last)
    if kind == "road_closure":
        return DisruptionEvent(type="road_closure", severity=severity, affected_ids=[city], start_day=first, end_day=min(first + 1, last),
                               detail="Landslide on access road")
    return DisruptionEvent(type="weather_alert", severity=severity, affected_ids=[city], start_day=first, end_day=min(first + 1, last),
                           detail="Heavy rain / snow alert")
