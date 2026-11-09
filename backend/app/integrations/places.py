"""Registry of places usable in transport legs: seeded destinations plus major origin cities."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from app.models.schemas import Destination

FIXTURES = Path(__file__).resolve().parents[3] / "data" / "fixtures"


@dataclass(frozen=True)
class Place:
    """A node in the transport network."""

    id: str
    name: str
    lat: float
    lon: float
    hill: bool = False
    rail: bool = False
    air: bool = False


class PlaceRegistry:
    """Lookup of destinations and origins; hubs come from ``transport_hubs.json``."""

    def __init__(self, destinations: list[Destination]) -> None:
        hubs = json.loads((FIXTURES / "transport_hubs.json").read_text(encoding="utf-8"))
        self._p: dict[str, Place] = {}
        self._aliases: dict[str, str] = {}
        for d in destinations:
            h = hubs.get(d.id, {})
            self._p[d.id] = Place(d.id, d.name, d.lat, d.lon, d.hill_roads, bool(h.get("rail")), bool(h.get("air")))
            for a in d.aliases:
                self._aliases.setdefault(a.lower(), d.id)
        self._origins: list[dict] = json.loads((FIXTURES / "origins.json").read_text(encoding="utf-8"))
        for o in self._origins:
            self._p[o["id"]] = Place(o["id"], o["name"], o["lat"], o["lon"], False, True, True)

    def get(self, place_id: str) -> Place:
        """Return the place or raise KeyError."""
        return self._p[place_id]

    def all(self) -> list[Place]:
        """Every known place."""
        return list(self._p.values())

    def resolve_origin(self, text: str | None) -> str | None:
        """Map free text to an origin id (None if unknown)."""
        if not text:
            return None
        t = text.strip().lower()
        for o in self._origins:
            if t == o["name"].lower() or t in o["aliases"]:
                return o["id"]
        for d in self._p.values():  # an origin may itself be a seeded city, e.g. Ahmedabad
            if t == d.name.lower():
                return d.id
        return self._aliases.get(t)  # e.g. "goa" -> North Goa, "agra", "rishikesh"
