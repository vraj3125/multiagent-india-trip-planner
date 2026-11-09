"""Shared Pydantic domain models. Every priced or rule-bearing datum carries a ``Prov`` label."""
from __future__ import annotations

from datetime import date, datetime, timezone
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field

DateT = date


def utcnow() -> datetime:
    """Timezone-aware current UTC time."""
    return datetime.now(timezone.utc)


class Provenance(str, Enum):
    """Where a datum came from."""

    LIVE_API = "LIVE_API"
    VERIFIED_STATIC = "VERIFIED_STATIC"
    ESTIMATED = "ESTIMATED"
    AI_GENERATED = "AI_GENERATED"


class SourceTier(str, Enum):
    """Trust tier of a source: official > community > blog."""

    OFFICIAL = "official"
    COMMUNITY = "community"
    BLOG = "blog"


TIER_RANK = {SourceTier.OFFICIAL: 3, SourceTier.COMMUNITY: 2, SourceTier.BLOG: 1}


class Prov(BaseModel):
    """Provenance label attached to a datum."""

    provenance: Provenance = Provenance.ESTIMATED
    source_url: str | None = None
    fetched_at: datetime | None = None
    tier: SourceTier | None = None


# ----------------------------------------------------------------------------- constraints
class Travellers(BaseModel):
    """Party composition."""

    adults: int = Field(default=2, ge=1)
    children: int = Field(default=0, ge=0)
    seniors: int = Field(default=0, ge=0)

    @property
    def total(self) -> int:
        return self.adults + self.children + self.seniors


class Constraints(BaseModel):
    """Validated trip request."""

    origin: str | None = None
    destination: str | None = None
    also_visit: list[str] = []
    region: str | None = None
    start_date: date | None = None
    duration_days: int = Field(default=5, ge=1, le=30)
    travellers: Travellers = Travellers()
    budget_inr: float | None = Field(default=None, gt=0)
    interests: list[str] = []
    diet: Literal["any", "veg", "vegan", "jain", "halal"] = "any"
    pace: Literal["relaxed", "moderate", "packed"] = "moderate"
    mobility: Literal["normal", "limited", "wheelchair"] = "normal"
    age_group: Literal["young", "adult", "senior", "family"] = "adult"
    transport_pref: Literal["any", "train", "bus", "flight", "road"] = "any"
    comfort: Literal["auto", "budget", "mid", "premium"] = "auto"
    language: Literal["en", "hi", "hinglish"] = "en"
    clarifying_question: str | None = None
    explicit: list[str] = []  # fields the user actually stated (the rest are defaults)
    missing: list[str] = []  # fields we still need before planning: destination | origin | duration | travellers

    @property
    def end_date(self) -> date | None:
        from datetime import timedelta

        return self.start_date + timedelta(days=self.duration_days - 1) if self.start_date else None

    @property
    def vulnerable(self) -> bool:
        """True when elderly, children or mobility rules apply."""
        t = self.travellers
        return t.seniors > 0 or t.children > 0 or self.mobility != "normal" or self.age_group in ("senior", "family")


# ----------------------------------------------------------------------------- seed / knowledge
class PermitInfo(BaseModel):
    """Permit requirement for a destination."""

    required: bool = True
    name: str = "Entry permit"
    lead_time_days: int | None = None
    needs_verification: bool = True
    source_url: str = "OFFICIAL_SOURCE_PLACEHOLDER"


class Attraction(BaseModel):
    """A visitable place within a destination."""

    id: str
    destination_id: str
    name: str
    lat: float
    lon: float
    category: str
    duration_min: int = 90
    effort: Literal["low", "moderate", "high"] = "moderate"
    tags: list[str] = []
    entry_fee_inr: float | None = None
    open_time: str | None = None
    close_time: str | None = None
    closed_weekdays: list[int] = []
    needs_verification: bool = True


class Destination(BaseModel):
    """A seeded destination."""

    id: str
    name: str
    state: str
    region: str
    lat: float
    lon: float
    altitude_m: int | None = None
    hill_roads: bool = False
    categories: list[str] = []
    best_months: list[int] = []
    closed_months: list[int] = []
    road_closed_months: list[int] = []
    price_tier: Literal["budget", "mid", "premium"] = "mid"
    tagline: str = ""
    aliases: list[str] = []
    permit: PermitInfo | None = None
    attractions: list[Attraction] = []
    needs_verification: bool = True
    source_url: str = "https://en.wikivoyage.org"
    source_tier: SourceTier = SourceTier.COMMUNITY


class Chunk(BaseModel):
    """A retrievable text chunk (child) pointing at its parent chunk."""

    id: str
    parent_id: str | None = None
    text: str
    metadata: dict[str, Any] = {}

    @property
    def source_url(self) -> str:
        return str(self.metadata.get("source_url", ""))

    @property
    def tier(self) -> SourceTier:
        return SourceTier(self.metadata.get("source_tier", "blog"))


class Citation(BaseModel):
    """A claim mapped to a source chunk."""

    claim: str
    chunk_id: str
    source_url: str
    tier: SourceTier
    fetched_at: datetime | None = None


# ----------------------------------------------------------------------------- agent outputs
class Flag(BaseModel):
    """Safety/access/logistics flag."""

    kind: Literal["permit", "closure", "road", "altitude", "weather", "driving", "train", "mobility", "season", "general"]
    severity: Literal["info", "warn", "block"] = "warn"
    message: str
    subject_id: str | None = None
    source_tier: SourceTier = SourceTier.COMMUNITY
    source_url: str | None = None
    verify_before_travel: bool = True
    chunk_id: str | None = None
    prov: Prov = Prov()


class RankedDestination(BaseModel):
    """A destination with score breakdown and explanation."""

    destination_id: str
    name: str
    score: float
    breakdown: dict[str, float]
    explanation: str
    citations: list[Citation] = []


class TransportOption(BaseModel):
    """One way of covering an inter-city leg."""

    mode: Literal["train", "bus", "flight", "road"]
    from_id: str
    to_id: str
    label: str
    depart_min: int
    duration_min: int
    price_inr: float
    availability: Literal["available", "rac", "waitlist", "unknown"] = "unknown"
    waitlist_position: int | None = None
    prov: Prov = Prov()

    @property
    def arrive_min(self) -> int:
        return self.depart_min + self.duration_min

    @property
    def arrive_day_offset(self) -> int:
        return self.arrive_min // 1440

    @property
    def arrive_clock(self) -> int:
        return self.arrive_min % 1440


class Leg(BaseModel):
    """A chosen leg plus alternatives."""

    from_id: str
    to_id: str
    day_index: int
    chosen: TransportOption
    alternatives: list[TransportOption] = []
    flags: list[Flag] = []


class Hotel(BaseModel):
    """Accommodation suggestion."""

    id: str
    destination_id: str
    name: str
    price_per_night_inr: float
    gst_pct: float
    lat: float
    lon: float
    amenities: list[str] = []
    score: float = 0.0
    prov: Prov = Prov()

    @property
    def total_per_night(self) -> float:
        return round(self.price_per_night_inr * (1 + self.gst_pct / 100), 2)


class Suggestion(BaseModel):
    """A nearby place to eat (real OSM data when available, else clearly-labelled mock)."""

    name: str
    cuisine: str | None = None
    lat: float
    lon: float
    distance_m: int | None = None
    veg_friendly: bool | None = None
    price_per_person_inr: float | None = None
    price_note: str = ""
    prov: Prov = Prov()


class DayWeatherSummary(BaseModel):
    """Per-day weather shown in the itinerary: a forecast, or typical conditions from last year's observations."""

    temp_max_c: float
    temp_min_c: float
    precip_mm: float
    basis: Literal["forecast", "typical"] = "forecast"
    summary: str = ""
    prov: Prov = Prov()


class Activity(BaseModel):
    """A scheduled item within a day."""

    id: str
    name: str
    kind: Literal["attraction", "meal", "travel", "stay", "rest"]
    start_min: int
    end_min: int
    place_id: str | None = None
    lat: float | None = None
    lon: float | None = None
    cost_inr: float | None = None
    cost_prov: Prov = Prov()
    cost_note: str | None = None
    suggestions: list[Suggestion] = []
    source_ids: list[str] = []
    travel_min: int | None = None
    locked: bool = False
    status: Literal["planned", "completed", "booked", "cancelled"] = "planned"


class Day(BaseModel):
    """One itinerary day."""

    index: int
    date: DateT | None = None
    city_id: str
    activities: list[Activity] = []
    notes: list[str] = []
    weather: DayWeatherSummary | None = None


class BudgetLine(BaseModel):
    """One budget row."""

    category: Literal["transport", "stay", "activities", "food", "local_transport", "gst"]
    amount_inr: float
    prov: Prov = Prov()
    note: str = ""


class BudgetBreakdown(BaseModel):
    """Budget math result."""

    lines: list[BudgetLine] = []
    total_inr: float = 0.0
    per_person_inr: float = 0.0
    cap_inr: float | None = None
    overrun_inr: float = 0.0
    swap_suggestions: list[str] = []


class Violation(BaseModel):
    """Critic finding."""

    type: str
    severity: Literal["info", "warn", "block"]
    detail: str
    responsible_agent: str


class RequestCheck(BaseModel):
    """One line of the "does the plan match what you asked for" report."""

    field: str
    label: str
    requested: str
    delivered: str
    status: Literal["met", "adjusted", "unmet", "assumed"]
    note: str = ""


class Itinerary(BaseModel):
    """A full plan. Versioned by the persistence layer."""

    trip_id: str = ""
    version: int = 1
    constraints: Constraints
    days: list[Day] = []
    legs: list[Leg] = []
    hotels: dict[str, Hotel] = {}
    budget: BudgetBreakdown = BudgetBreakdown()
    flags: list[Flag] = []
    citations: list[Citation] = []
    violations: list[Violation] = []
    ranked: list[RankedDestination] = []
    warnings: list[str] = []
    partial: bool = False
    origin_id: str | None = None
    city_ids: list[str] = []
    hotel_options: dict[str, list[Hotel]] = {}
    excluded: list[str] = []
    meta: dict[str, Any] = {}
    request_check: list[RequestCheck] = []


class DisruptionEvent(BaseModel):
    """Simulated disruption."""

    type: Literal["train_delay", "road_closure", "weather_alert"]
    severity: Literal["low", "medium", "high"] = "medium"
    affected_ids: list[str] = []
    start_day: int = 0
    end_day: int = 0
    delay_min: int = 0
    detail: str = ""


class GuardDecision(BaseModel):
    """Audit record of one guard decision (PII-free)."""

    guard: str
    allowed: bool
    reason: str = ""
    action: Literal["pass", "refuse", "clarify", "mask", "strip", "emergency", "warn"] = "pass"
    meta: dict[str, Any] = {}
