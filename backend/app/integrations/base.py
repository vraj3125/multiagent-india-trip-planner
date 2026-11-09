"""Integration interfaces and their Pydantic I/O types. Each has a ``real`` and a ``mock`` implementation."""
from __future__ import annotations

from datetime import date
from typing import Protocol

from pydantic import BaseModel

DateT = date

from app.models.schemas import Hotel, Prov, Suggestion, TransportOption


class DayWeather(BaseModel):
    """Daily forecast."""

    date: DateT
    temp_max_c: float
    temp_min_c: float
    precip_mm: float
    wind_kph: float = 0.0
    prov: Prov = Prov()


class WeatherAlert(BaseModel):
    """Weather alert with severity."""

    event: str
    severity: str
    start: date
    end: date
    description: str = ""
    prov: Prov = Prov()


class RouteMatrix(BaseModel):
    """Pairwise driving durations (minutes) and distances (km) between points."""

    durations_min: list[list[float]]
    distances_km: list[list[float]]
    prov: Prov = Prov()


class WeatherProvider(Protocol):
    async def forecast(self, lat: float, lon: float, start: date, end: date) -> list[DayWeather]: ...

    async def typical(self, lat: float, lon: float, start: date, end: date) -> list[DayWeather]:
        """Typical conditions for the same calendar dates, from last year's observations (for dates beyond forecast range)."""
        ...


class RestaurantProvider(Protocol):
    async def nearby(self, lat: float, lon: float, radius_km: float = 3.0, limit: int = 30) -> list[Suggestion]: ...


class AlertsProvider(Protocol):
    async def alerts(self, lat: float, lon: float, start: date, end: date) -> list[WeatherAlert]: ...


class RoutingProvider(Protocol):
    async def matrix(self, points: list[tuple[float, float]], hill: bool = False) -> RouteMatrix: ...


class TransportProvider(Protocol):
    """Train, bus or flight search between two seeded destinations."""

    async def search(self, from_id: str, to_id: str, on: date | None) -> list[TransportOption]: ...


class HotelProvider(Protocol):
    async def search(self, destination_id: str, nights: int, tier: str) -> list[Hotel]: ...
