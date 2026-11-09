"""Typed shared state for the LangGraph trip planner."""
from __future__ import annotations

import operator
from typing import Annotated, Any, TypedDict

from app.models.schemas import (Constraints, DayWeatherSummary, Flag, GuardDecision, Hotel, Itinerary, Leg, RankedDestination, Violation)


class TripState(TypedDict, total=False):
    """Shared state. Parallel agents write disjoint keys (flags / legs / hotels)."""

    trip_id: str
    session_id: str
    raw_text: str
    text: str
    status: str
    response: str | None
    emergency: dict[str, Any] | None
    guard_log: Annotated[list[GuardDecision], operator.add]
    constraints: Constraints
    origin_id: str | None
    ranked: list[RankedDestination]
    city_ids: list[str]
    warnings: list[str]
    flags: list[Flag]
    weather: dict[str, dict[str, DayWeatherSummary]]
    event_flags: list[Flag]
    legs: list[Leg]
    hotels: dict[str, Hotel]
    hotel_options: dict[str, list[Hotel]]
    itinerary: Itinerary
    violations: list[Violation]
    overrides: dict[str, Any]
    loop_count: int
    locks: dict[str, dict[str, int]]
    banned_ids: list[str]
    forbidden: dict[str, list[int]]
    frozen_days: list[int]
    window_overrides: dict[int, tuple[int, int]]
    approval: dict[str, Any] | None
    booking: dict[str, Any] | None
