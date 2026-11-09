"""Deterministic mock integrations. Everything is labelled ESTIMATED; no value is presented as live."""
from __future__ import annotations

import hashlib
import json
from datetime import date, timedelta
from pathlib import Path

from app.integrations.base import DayWeather, RouteMatrix, WeatherAlert
from app.integrations.places import Place, PlaceRegistry
from app.models.schemas import Destination, Hotel, Prov, Provenance, Suggestion, TransportOption
from app.retrieval.text import haversine_km

FIXTURES = Path(__file__).resolve().parents[4] / "data" / "fixtures"
MOCK = Prov(provenance=Provenance.ESTIMATED, source_url="mock-fixture")
HILL_SPEED_KMH, PLAIN_SPEED_KMH, ROAD_FACTOR = 28.0, 45.0, 1.35

# Hotel GST slabs (percent) as an estimate: <=7500 INR/night -> 5, above -> 18. Always labelled ESTIMATED.
GST_LOW, GST_HIGH, GST_SLAB_INR = 5.0, 18.0, 7500.0


def _h(*parts: object) -> int:
    return int(hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:8], 16)


class MockWeather:
    """Altitude/month-based plausible forecast."""

    async def forecast(self, lat: float, lon: float, start: date, end: date) -> list[DayWeather]:
        out, n = [], (end - start).days + 1
        for i in range(max(n, 1)):
            d = start + timedelta(days=i)
            base = 34 - 8 * abs(lat - 22) / 12
            monsoon = 6.0 if d.month in (6, 7, 8, 9) else 0.5
            out.append(DayWeather(date=d, temp_max_c=round(base - (_h(lat, lon, d) % 5), 1), temp_min_c=round(base - 12, 1),
                                  precip_mm=round(monsoon * (_h(lat, d) % 4), 1), wind_kph=10.0, prov=MOCK))
        return out


    async def typical(self, lat: float, lon: float, start: date, end: date) -> list[DayWeather]:
        return await self.forecast(lat, lon, start, end)


class MockRestaurants:
    """Deterministic placeholder eateries (generic names, ESTIMATED) used when real lookup is off or fails."""

    KINDS = [("Local thali restaurant", "regional", True), ("Family dhaba", "north_indian", True), ("Street-food courtyard", "street_food", None),
             ("Rooftop cafe", "cafe", None), ("Veg kitchen", "vegetarian", True)]

    async def nearby(self, lat: float, lon: float, radius_km: float = 3.0, limit: int = 30) -> list[Suggestion]:
        out = []
        for i, (name, cuisine, veg) in enumerate(self.KINDS):
            h = _h("rest", round(lat, 2), round(lon, 2), i)
            out.append(Suggestion(name=f"{name} (sample)", cuisine=cuisine, lat=lat + ((h % 40) - 20) / 4000, lon=lon + (((h >> 8) % 40) - 20) / 4000,
                                  veg_friendly=veg, prov=MOCK))
        return out


class MockAlerts:
    """Fixture-driven alerts; tests and the disruption simulator can inject alerts per rounded coordinate."""

    def __init__(self, injected: dict[tuple[float, float], list[WeatherAlert]] | None = None) -> None:
        self.injected = injected or {}

    async def alerts(self, lat: float, lon: float, start: date, end: date) -> list[WeatherAlert]:
        return list(self.injected.get((round(lat, 1), round(lon, 1)), []))


class MockRouting:
    """Haversine road estimate with hill-road speed penalty."""

    async def matrix(self, points: list[tuple[float, float]], hill: bool = False) -> RouteMatrix:
        speed = HILL_SPEED_KMH if hill else PLAIN_SPEED_KMH
        dist = [[round(haversine_km(*a, *b) * ROAD_FACTOR, 1) for b in points] for a in points]
        dur = [[round(d / speed * 60, 1) for d in row] for row in dist]
        return RouteMatrix(durations_min=dur, distances_km=dist, prov=MOCK)


class _Mode:
    """Shared base for mock transport providers; reads hub availability from the place registry."""

    mode = "train"
    label = "Mock Express"
    speed = 55.0
    inr_per_km = 1.6

    def __init__(self, places: PlaceRegistry) -> None:
        self._places = places

    def _supported(self, a: Place, b: Place) -> bool:
        return a.rail and b.rail

    def _speed(self, a: Place, b: Place) -> float:
        return self.speed

    async def search(self, from_id: str, to_id: str, on: date | None) -> list[TransportOption]:
        a, b = self._places.get(from_id), self._places.get(to_id)
        if not self._supported(a, b):
            return []
        km = haversine_km(a.lat, a.lon, b.lat, b.lon) * ROAD_FACTOR
        out = []
        for slot in range(3):
            seed = _h(self.mode, from_id, to_id, slot, on)
            avail, wl = self._availability(seed)
            out.append(TransportOption(
                mode=self.mode, from_id=from_id, to_id=to_id, label=f"{self.label} {1000 + seed % 9000}",
                depart_min=(5 + slot * 6) * 60 + (seed % 4) * 15, duration_min=int(km / self._speed(a, b) * 60) + self._overhead(),
                price_inr=self._price(km, seed), availability=avail, waitlist_position=wl, prov=MOCK))
        return out

    def _overhead(self) -> int:
        return 20

    def _price(self, km: float, seed: int) -> float:
        return round((km * self.inr_per_km) * (0.9 + (seed % 20) / 100), -1)

    def _availability(self, seed: int):
        return "available", None


class MockTrains(_Mode):
    def _availability(self, seed: int):
        r = seed % 10
        if r < 6:
            return "available", None
        return ("rac", None) if r < 8 else ("waitlist", 10 + seed % 40)


class MockBuses(_Mode):
    mode, label, inr_per_km = "bus", "Mock Volvo", 1.9

    def _supported(self, a: Place, b: Place) -> bool:
        return haversine_km(a.lat, a.lon, b.lat, b.lon) * ROAD_FACTOR <= 1200

    def _speed(self, a: Place, b: Place) -> float:
        return 28.0 if (a.hill or b.hill) else 42.0


class MockFlights(_Mode):
    mode, label, speed, inr_per_km = "flight", "Mock Air", 600.0, 5.2

    def _supported(self, a: Place, b: Place) -> bool:
        return a.air and b.air

    def _overhead(self) -> int:
        return 170  # airport transfers, check-in and security

    def _price(self, km: float, seed: int) -> float:
        return round(2500 + km * self.inr_per_km * (0.8 + (seed % 40) / 100), -1)


class MockHotels:
    """Hotel suggestions from fixture templates; prices ESTIMATED with a GST estimate."""

    def __init__(self, destinations: list[Destination]) -> None:
        self._d = {d.id: d for d in destinations}
        self._tpl = json.loads((FIXTURES / "hotel_templates.json").read_text(encoding="utf-8"))

    async def search(self, destination_id: str, nights: int, tier: str) -> list[Hotel]:
        d = self._d[destination_id]
        out = []
        for i, tpl in enumerate(self._tpl[tier]):
            price = round(tpl["base_inr"] * (0.9 + (_h(destination_id, i) % 25) / 100), -1)
            amenities = list(tpl["amenities"]) + (["step_free_access"] if tpl["accessible"] else [])
            out.append(Hotel(id=f"{destination_id}-h{i + 1}", destination_id=destination_id, name=f"{d.name} {tpl['suffix']}",
                             price_per_night_inr=price, gst_pct=GST_LOW if price <= GST_SLAB_INR else GST_HIGH,
                             lat=d.lat + 0.004 * (i + 1), lon=d.lon - 0.004 * (i + 1), amenities=amenities, prov=MOCK))
        return out
