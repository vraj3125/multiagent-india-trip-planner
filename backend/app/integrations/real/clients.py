"""Real integrations: Open-Meteo, Visual Crossing (alerts) and OpenRouteService. All calls have timeouts and one retry."""
from __future__ import annotations

import asyncio
import math
import time
from datetime import date

import httpx

from app.integrations.base import DayWeather, RouteMatrix, WeatherAlert
from app.models.schemas import Suggestion
from app.models.schemas import Prov, Provenance, SourceTier, utcnow

TIMEOUT = 15.0


async def _request(method: str, url: str, **kw) -> dict:
    """HTTP call with timeout and a single retry on transient failure."""
    last: Exception | None = None
    for attempt in range(2):
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT) as c:
                r = await c.request(method, url, **kw)
                r.raise_for_status()
                return r.json()
        except (httpx.TimeoutException, httpx.TransportError, httpx.HTTPStatusError) as exc:
            last = exc
            await asyncio.sleep(0.4 * (attempt + 1))
    raise RuntimeError(f"request to {url.split('?')[0]} failed: {type(last).__name__}")


def _prov(url: str, tier: SourceTier) -> Prov:
    return Prov(provenance=Provenance.LIVE_API, source_url=url, fetched_at=utcnow(), tier=tier)


class OpenMeteoWeather:
    """Primary forecast source (no key)."""

    def __init__(self, base_url: str) -> None:
        self._base = base_url.rstrip("/")

    async def forecast(self, lat: float, lon: float, start: date, end: date) -> list[DayWeather]:
        """Daily max/min temperature, precipitation and wind for [start, end]."""
        url = f"{self._base}/v1/forecast"
        data = await _request("GET", url, params={
            "latitude": lat, "longitude": lon, "timezone": "Asia/Kolkata",
            "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum,wind_speed_10m_max",
            "start_date": start.isoformat(), "end_date": end.isoformat()})
        d, prov = data["daily"], _prov(url, SourceTier.COMMUNITY)
        return [DayWeather(date=date.fromisoformat(d["time"][i]), temp_max_c=d["temperature_2m_max"][i] or 0.0,
                           temp_min_c=d["temperature_2m_min"][i] or 0.0, precip_mm=d["precipitation_sum"][i] or 0.0,
                           wind_kph=d["wind_speed_10m_max"][i] or 0.0, prov=prov) for i in range(len(d["time"]))]


    async def typical(self, lat: float, lon: float, start: date, end: date) -> list[DayWeather]:
        """Observed weather for the same calendar dates one year earlier (Open-Meteo archive API, no key)."""
        def back(d: date) -> date:
            try:
                return d.replace(year=d.year - 1)
            except ValueError:  # 29 Feb
                return d.replace(year=d.year - 1, day=28)

        url = "https://archive-api.open-meteo.com/v1/archive"
        past_start, past_end = back(start), back(end)
        data = await _request("GET", url, params={
            "latitude": lat, "longitude": lon, "timezone": "Asia/Kolkata",
            "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum,wind_speed_10m_max",
            "start_date": past_start.isoformat(), "end_date": past_end.isoformat()})
        d = data["daily"]
        prov = Prov(provenance=Provenance.ESTIMATED, source_url=url, fetched_at=utcnow(), tier=SourceTier.COMMUNITY)
        offset = start - past_start
        return [DayWeather(date=date.fromisoformat(d["time"][i]) + offset, temp_max_c=d["temperature_2m_max"][i] or 0.0,
                           temp_min_c=d["temperature_2m_min"][i] or 0.0, precip_mm=d["precipitation_sum"][i] or 0.0,
                           wind_kph=d["wind_speed_10m_max"][i] or 0.0, prov=prov) for i in range(len(d["time"]))]


class NominatimRestaurants:
    """Real restaurants from OpenStreetMap via Nominatim search (no key). Respects the 1 request/second policy and caches."""

    URL = "https://nominatim.openstreetmap.org/search"
    _MIN_GAP_S = 1.1

    def __init__(self) -> None:
        self._cache: dict[tuple[float, float], list[Suggestion]] = {}
        self._last = 0.0
        self._lock = asyncio.Lock()

    async def nearby(self, lat: float, lon: float, radius_km: float = 3.0, limit: int = 30) -> list[Suggestion]:
        """Restaurants inside a box around the point."""
        key = (round(lat, 2), round(lon, 2))
        if key in self._cache:
            return self._cache[key]
        dlat = radius_km / 111.0
        dlon = radius_km / (111.0 * max(0.2, math.cos(math.radians(lat))))
        params = {"q": "restaurant", "viewbox": f"{lon - dlon},{lat + dlat},{lon + dlon},{lat - dlat}", "bounded": 1,
                  "format": "jsonv2", "limit": limit, "extratags": 1}
        async with self._lock:
            wait = self._MIN_GAP_S - (time.monotonic() - self._last)
            if wait > 0:
                await asyncio.sleep(wait)
            try:
                rows = await _request("GET", self.URL, params=params, headers={"User-Agent": "BharatVoyage-portfolio/0.1"})
            finally:
                self._last = time.monotonic()
        prov = Prov(provenance=Provenance.LIVE_API, source_url="https://www.openstreetmap.org/copyright", fetched_at=utcnow(), tier=SourceTier.COMMUNITY)
        out: list[Suggestion] = []
        for r in rows:
            name = r.get("name") or ""
            if not name:
                continue
            tags = r.get("extratags") or {}
            veg = tags.get("diet:vegetarian")
            out.append(Suggestion(name=name, cuisine=(tags.get("cuisine") or "").replace(";", ", ") or None, lat=float(r["lat"]), lon=float(r["lon"]),
                                  veg_friendly=True if veg in ("yes", "only") else None, prov=prov))
        self._cache[key] = out
        return out


class VisualCrossingAlerts:
    """Secondary source used for weather alerts."""

    def __init__(self, api_key: str) -> None:
        self._key = api_key

    async def alerts(self, lat: float, lon: float, start: date, end: date) -> list[WeatherAlert]:
        """Alerts overlapping [start, end]."""
        base = "https://weather.visualcrossing.com/VisualCrossingWebServices/rest/services/timeline"
        data = await _request("GET", f"{base}/{lat},{lon}/{start}/{end}", params={
            "key": self._key, "include": "alerts", "contentType": "json", "elements": "datetime"})
        prov = _prov(base, SourceTier.COMMUNITY)
        out = []
        for a in data.get("alerts") or []:
            out.append(WeatherAlert(event=a.get("event", "alert"), severity=str(a.get("severity", "unknown")),
                                    start=start, end=end, description=(a.get("description") or "")[:300], prov=prov))
        return out


class OrsRouting:
    """OpenRouteService driving matrix."""

    def __init__(self, base_url: str, api_key: str) -> None:
        self._base, self._key = base_url.rstrip("/"), api_key

    async def matrix(self, points: list[tuple[float, float]], hill: bool = False) -> RouteMatrix:
        """Durations (min) and distances (km). Points are (lat, lon)."""
        url = f"{self._base}/openrouteservice/v2/matrix/driving-car"
        data = await _request("POST", url, headers={"Authorization": self._key}, json={
            "locations": [[lon, lat] for lat, lon in points], "metrics": ["duration", "distance"], "units": "km"})
        return RouteMatrix(durations_min=[[round(v / 60, 1) for v in row] for row in data["durations"]],
                           distances_km=[[round(v, 1) for v in row] for row in data["distances"]],
                           prov=_prov(url, SourceTier.COMMUNITY))
