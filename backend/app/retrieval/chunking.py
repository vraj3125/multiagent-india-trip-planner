"""Parent-child chunking: small child chunks for retrieval, one parent profile per destination for generation."""
from __future__ import annotations

from datetime import datetime

from app.models.schemas import Chunk, Destination, utcnow

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
TTL_DAYS = {"overview": 30, "season": 30, "permit": 7, "attraction": 30, "access": 7}


def _month_span(ms: list[int]) -> str:
    return ", ".join(MONTHS[m - 1] for m in sorted(ms))


def _season_label(d: Destination) -> str:
    return "year-round" if len(d.best_months) >= 10 else ("winter" if set(d.best_months) <= {10, 11, 12, 1, 2, 3} else "summer")


def chunk_destination(d: Destination, fetched_at: datetime | None = None) -> tuple[Chunk, list[Chunk]]:
    """Return (parent, children) for a destination."""
    now = fetched_at or utcnow()
    base_meta = {
        "city": d.name, "state": d.state, "region": d.region, "destination_id": d.id,
        "price_tier": d.price_tier, "lat": d.lat, "lon": d.lon, "source_url": d.source_url,
        "source_tier": d.source_tier.value, "fetched_at": now.isoformat(), "season": _season_label(d),
    }
    parent_id = f"{d.id}#parent"
    facts = [f"{d.name}, {d.state}. {d.tagline}", f"Categories: {', '.join(d.categories)}."]
    if d.altitude_m is not None:
        facts.append(f"Altitude about {d.altitude_m} m.")
    if d.best_months:
        facts.append(f"Best months: {_month_span(d.best_months)}.")
    parent = Chunk(id=parent_id, text=" ".join(facts) + " " + " ".join(a.name for a in d.attractions),
                   metadata={**base_meta, "category": "profile", "ttl_days": 30, "is_parent": True})

    kids: list[Chunk] = []

    def add(kind: str, text: str, category: str, suffix: str = "", **extra) -> None:
        kids.append(Chunk(id=f"{d.id}#{kind}{suffix}", parent_id=parent_id, text=text,
                          metadata={**base_meta, "category": category, "ttl_days": TTL_DAYS[kind], **extra}))

    add("overview", f"{d.name} ({d.state}): {d.tagline} Known for {', '.join(d.categories)}. Also called {', '.join(d.aliases)}." if d.aliases
        else f"{d.name} ({d.state}): {d.tagline} Known for {', '.join(d.categories)}.", "overview")
    season = f"{d.name} best time to visit: {_month_span(d.best_months)}." if d.best_months else f"{d.name} season data needs verification."
    if d.closed_months:
        season += f" Closed or restricted in {_month_span(d.closed_months)}."
    if d.road_closed_months:
        season += f" Access roads commonly closed in {_month_span(d.road_closed_months)} (verify current status)."
    add("season", season, "season")
    if d.altitude_m and d.altitude_m >= 2500:
        add("access", f"{d.name} lies at about {d.altitude_m} m. Plan acclimatization before ascending further; high altitude.", "altitude")
    if d.permit:
        add("permit", f"{d.name}: {d.permit.name} may be required. Rules and lead time need verification with the official source.", "permit")
    for i, a in enumerate(d.attractions, 1):
        add("attraction", f"{a.name} in {d.name}: {a.category} stop, about {a.duration_min} minutes, effort {a.effort}. Tags: {', '.join(a.tags)}.",
            "attraction", suffix=str(i), attraction_id=a.id)
    return parent, kids
