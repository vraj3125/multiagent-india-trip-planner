"""SQLAlchemy 2 schema. Normalised tables are authoritative for the current itinerary; ``itineraries.snapshot`` holds JSONB versions.

PostGIS ``geography`` columns are added by the Alembic migration (generated from lat/lon) on PostgreSQL only.
"""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import JSON, Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint, false, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

DateT = date
Json = JSON().with_variant(JSONB(), "postgresql")


class Base(DeclarativeBase):
    """Declarative base."""


def _pk() -> Mapped[int]:
    return mapped_column(Integer, primary_key=True, autoincrement=True)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = _pk()
    external_id: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class TravelPreference(Base):
    """Structured long-term preferences (no raw PII)."""

    __tablename__ = "travel_preferences"
    id: Mapped[int] = _pk()
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    diet: Mapped[str] = mapped_column(String(16), default="any")
    pace: Mapped[str] = mapped_column(String(16), default="moderate")
    mobility: Mapped[str] = mapped_column(String(16), default="normal")
    interests: Mapped[list] = mapped_column(Json, default=list)
    transport_pref: Mapped[str] = mapped_column(String(16), default="any")


class Trip(Base):
    __tablename__ = "trips"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(24), default="planning")
    constraints: Mapped[dict] = mapped_column(Json, default=dict)
    current_version: Mapped[int] = mapped_column(Integer, default=0)
    approved_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    booking: Mapped[dict | None] = mapped_column(Json, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    itineraries: Mapped[list["Itinerary"]] = relationship(back_populates="trip", cascade="all, delete-orphan")


class Destination(Base):
    __tablename__ = "destinations"
    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    name: Mapped[str] = mapped_column(String(128))
    state: Mapped[str] = mapped_column(String(64))
    region: Mapped[str] = mapped_column(String(32))
    lat: Mapped[float] = mapped_column(Float)
    lon: Mapped[float] = mapped_column(Float)
    altitude_m: Mapped[int | None] = mapped_column(Integer, nullable=True)
    data: Mapped[dict] = mapped_column(Json, default=dict)
    needs_verification: Mapped[bool] = mapped_column(Boolean, default=True)


class Attraction(Base):
    __tablename__ = "attractions"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    destination_id: Mapped[str] = mapped_column(ForeignKey("destinations.id"))
    name: Mapped[str] = mapped_column(String(160))
    lat: Mapped[float] = mapped_column(Float)
    lon: Mapped[float] = mapped_column(Float)
    category: Mapped[str] = mapped_column(String(32))
    data: Mapped[dict] = mapped_column(Json, default=dict)


class Itinerary(Base):
    """One immutable version of a trip plan, with the diff against its predecessor."""

    __tablename__ = "itineraries"
    __table_args__ = (UniqueConstraint("trip_id", "version"),)
    id: Mapped[int] = _pk()
    trip_id: Mapped[str] = mapped_column(ForeignKey("trips.id"))
    version: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(String(200), default="initial plan")
    snapshot: Mapped[dict] = mapped_column(Json)
    diff: Mapped[dict | None] = mapped_column(Json, nullable=True)
    archived: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    trip: Mapped[Trip] = relationship(back_populates="itineraries")
    days: Mapped[list["ItineraryDay"]] = relationship(back_populates="itinerary", cascade="all, delete-orphan")


class ItineraryDay(Base):
    __tablename__ = "itinerary_days"
    id: Mapped[int] = _pk()
    itinerary_id: Mapped[int] = mapped_column(ForeignKey("itineraries.id"))
    day_index: Mapped[int] = mapped_column(Integer)
    date: Mapped[DateT | None] = mapped_column(Date, nullable=True)
    city_id: Mapped[str] = mapped_column(String(48))
    itinerary: Mapped[Itinerary] = relationship(back_populates="days")
    activities: Mapped[list["ItineraryActivity"]] = relationship(back_populates="day", cascade="all, delete-orphan")


class ItineraryActivity(Base):
    __tablename__ = "itinerary_activities"
    id: Mapped[int] = _pk()
    day_id: Mapped[int] = mapped_column(ForeignKey("itinerary_days.id"))
    activity_id: Mapped[str] = mapped_column(String(80))
    name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(16))
    start_min: Mapped[int] = mapped_column(Integer)
    end_min: Mapped[int] = mapped_column(Integer)
    cost_inr: Mapped[float | None] = mapped_column(Float, nullable=True)
    provenance: Mapped[str] = mapped_column(String(24), default="ESTIMATED")
    locked: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(16), default="planned")
    day: Mapped[ItineraryDay] = relationship(back_populates="activities")


class TransportationOption(Base):
    __tablename__ = "transportation_options"
    id: Mapped[int] = _pk()
    itinerary_id: Mapped[int] = mapped_column(ForeignKey("itineraries.id"))
    mode: Mapped[str] = mapped_column(String(12))
    from_id: Mapped[str] = mapped_column(String(48))
    to_id: Mapped[str] = mapped_column(String(48))
    price_inr: Mapped[float] = mapped_column(Float)
    duration_min: Mapped[int] = mapped_column(Integer)
    chosen: Mapped[bool] = mapped_column(Boolean, default=False)
    provenance: Mapped[str] = mapped_column(String(24), default="ESTIMATED")


class Accommodation(Base):
    __tablename__ = "accommodations"
    id: Mapped[int] = _pk()
    itinerary_id: Mapped[int] = mapped_column(ForeignKey("itineraries.id"))
    destination_id: Mapped[str] = mapped_column(String(48))
    name: Mapped[str] = mapped_column(String(160))
    price_per_night_inr: Mapped[float] = mapped_column(Float)
    gst_pct: Mapped[float] = mapped_column(Float)
    provenance: Mapped[str] = mapped_column(String(24), default="ESTIMATED")


class BudgetBreakdownRow(Base):
    __tablename__ = "budget_breakdowns"
    id: Mapped[int] = _pk()
    itinerary_id: Mapped[int] = mapped_column(ForeignKey("itineraries.id"))
    category: Mapped[str] = mapped_column(String(24))
    amount_inr: Mapped[float] = mapped_column(Float)
    provenance: Mapped[str] = mapped_column(String(24), default="ESTIMATED")


class AgentExecution(Base):
    __tablename__ = "agent_executions"
    id: Mapped[int] = _pk()
    trip_id: Mapped[str] = mapped_column(String(32), index=True)
    agent: Mapped[str] = mapped_column(String(48))
    latency_ms: Mapped[float] = mapped_column(Float, default=0.0)
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(16), default="ok")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ValidationReport(Base):
    __tablename__ = "validation_reports"
    id: Mapped[int] = _pk()
    trip_id: Mapped[str] = mapped_column(String(32), index=True)
    version: Mapped[int] = mapped_column(Integer)
    violations: Mapped[list] = mapped_column(Json, default=list)
    passed: Mapped[bool] = mapped_column(Boolean, default=False)


class DataSource(Base):
    __tablename__ = "data_sources"
    id: Mapped[int] = _pk()
    url: Mapped[str] = mapped_column(Text, unique=True)
    tier: Mapped[str] = mapped_column(String(12))
    provenance: Mapped[str] = mapped_column(String(24))
    fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ttl_days: Mapped[int] = mapped_column(Integer, default=30)
