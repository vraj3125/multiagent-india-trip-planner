"""Persistence for trips and versioned itineraries. Every save creates a new version with a diff.

Deleting a version archives it (soft delete): it leaves the active version list but stays readable as history and can be restored.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db import tables as t
from app.models.schemas import Constraints, Itinerary


class VersionError(ValueError):
    """A version cannot be archived or restored (message is user-facing)."""


class TripRepository:
    """CRUD for trips and itinerary versions."""

    def __init__(self, sm: async_sessionmaker[AsyncSession]) -> None:
        self._sm = sm

    # ------------------------------------------------------------------ trips
    async def create_trip(self, trip_id: str, constraints: Constraints) -> None:
        """Insert a trip row."""
        async with self._sm() as s:
            s.add(t.Trip(id=trip_id, constraints=constraints.model_dump(mode="json")))
            await s.commit()

    async def set_status(self, trip_id: str, status: str) -> None:
        """Update lifecycle status."""
        async with self._sm() as s:
            trip = await s.get(t.Trip, trip_id)
            if trip:
                trip.status = status
                await s.commit()

    async def get_trip(self, trip_id: str) -> t.Trip | None:
        """Fetch a trip."""
        async with self._sm() as s:
            return await s.get(t.Trip, trip_id)

    async def record_approval(self, trip_id: str, version: int, booking: dict | None) -> None:
        """Remember which version was approved and its (simulated) booking."""
        async with self._sm() as s:
            trip = await s.get(t.Trip, trip_id)
            if trip is None:
                raise KeyError(trip_id)
            trip.approved_version, trip.approved_at, trip.booking = version, datetime.now(timezone.utc), booking
            trip.status = "booked_simulated"
            await s.commit()

    async def list_trips(self) -> list[dict[str, Any]]:
        """One summary per trip, newest first. Approved trips summarise their approved version, others the latest active one."""
        async with self._sm() as s:
            trips = (await s.execute(select(t.Trip).order_by(t.Trip.created_at.desc()))).scalars().all()
            out = []
            for trip in trips:
                want = trip.approved_version if trip.status == "booked_simulated" and trip.approved_version else trip.current_version
                row = (await s.execute(select(t.Itinerary).where(t.Itinerary.trip_id == trip.id, t.Itinerary.version == want))).scalars().first()
                if row is None:
                    continue
                snap = row.snapshot
                c = snap.get("constraints", {})
                names = {r["destination_id"]: r["name"].split(" (")[0].split(" and ")[0] for r in snap.get("ranked", [])}
                days = snap.get("days", [])
                out.append({
                    "trip_id": trip.id, "status": trip.status, "origin": c.get("origin"),
                    "cities": [names.get(cid, cid.replace("_", " ").title()) for cid in snap.get("city_ids", [])],
                    "start_date": c.get("start_date"), "duration_days": c.get("duration_days"),
                    "travellers": sum((c.get("travellers") or {}).get(k, 0) for k in ("adults", "children", "seniors")),
                    "total_inr": snap.get("budget", {}).get("total_inr"), "version": row.version, "current_version": trip.current_version,
                    "approved_version": trip.approved_version, "approved_at": trip.approved_at.isoformat() if trip.approved_at else None,
                    "created_at": trip.created_at.isoformat() if trip.created_at else None, "day_count": len(days),
                })
            return out

    # ------------------------------------------------------------------ versions
    async def save_version(self, itin: Itinerary, reason: str, diff: dict | None) -> int:
        """Persist ``itin`` as the next version (numbers never reused, even after archiving) and fill normalised tables."""
        async with self._sm() as s:
            trip = await s.get(t.Trip, itin.trip_id)
            if trip is None:
                raise KeyError(itin.trip_id)
            top = (await s.execute(select(func.max(t.Itinerary.version)).where(t.Itinerary.trip_id == itin.trip_id))).scalar() or 0
            itin.version = top + 1
            trip.current_version = itin.version
            row = t.Itinerary(trip_id=itin.trip_id, version=itin.version, reason=reason, snapshot=itin.model_dump(mode="json"), diff=diff)
            for d in itin.days:
                day = t.ItineraryDay(day_index=d.index, date=d.date, city_id=d.city_id)
                for a in d.activities:
                    day.activities.append(t.ItineraryActivity(
                        activity_id=a.id, name=a.name, kind=a.kind, start_min=a.start_min, end_min=a.end_min,
                        cost_inr=a.cost_inr, provenance=a.cost_prov.provenance.value, locked=a.locked, status=a.status))
                row.days.append(day)
            s.add(row)
            await s.flush()
            for leg in itin.legs:
                for opt in [leg.chosen, *leg.alternatives]:
                    s.add(t.TransportationOption(itinerary_id=row.id, mode=opt.mode, from_id=opt.from_id, to_id=opt.to_id,
                                                 price_inr=opt.price_inr, duration_min=opt.duration_min,
                                                 chosen=opt is leg.chosen, provenance=opt.prov.provenance.value))
            for h in itin.hotels.values():
                s.add(t.Accommodation(itinerary_id=row.id, destination_id=h.destination_id, name=h.name,
                                      price_per_night_inr=h.price_per_night_inr, gst_pct=h.gst_pct,
                                      provenance=h.prov.provenance.value))
            for line in itin.budget.lines:
                s.add(t.BudgetBreakdownRow(itinerary_id=row.id, category=line.category, amount_inr=line.amount_inr,
                                           provenance=line.prov.provenance.value))
            s.add(t.ValidationReport(trip_id=itin.trip_id, version=itin.version,
                                     violations=[v.model_dump() for v in itin.violations],
                                     passed=not any(v.severity == "block" for v in itin.violations)))
            await s.commit()
            return itin.version

    async def get_version(self, trip_id: str, version: int | None = None) -> Itinerary | None:
        """Load a specific version (archived ones included), or the latest *active* version when ``version`` is None."""
        async with self._sm() as s:
            q = select(t.Itinerary).where(t.Itinerary.trip_id == trip_id)
            if version:
                q = q.where(t.Itinerary.version == version)
            else:
                q = q.where(t.Itinerary.archived.is_(False)).order_by(t.Itinerary.version.desc()).limit(1)
            row = (await s.execute(q)).scalars().first()
            return Itinerary.model_validate(row.snapshot) if row else None

    async def list_versions(self, trip_id: str, include_archived: bool = True) -> list[dict]:
        """Summaries of versions (active and archived), oldest first."""
        async with self._sm() as s:
            trip = await s.get(t.Trip, trip_id)
            q = select(t.Itinerary).where(t.Itinerary.trip_id == trip_id).order_by(t.Itinerary.version)
            if not include_archived:
                q = q.where(t.Itinerary.archived.is_(False))
            return [{"version": r.version, "reason": r.reason, "created_at": r.created_at.isoformat() if r.created_at else None,
                     "has_diff": r.diff is not None, "archived": bool(r.archived),
                     "archived_at": r.archived_at.isoformat() if r.archived_at else None,
                     "approved": bool(trip and trip.approved_version == r.version)}
                    for r in (await s.execute(q)).scalars()]

    async def get_diff(self, trip_id: str, version: int) -> dict | None:
        """Stored diff of ``version`` against its predecessor."""
        async with self._sm() as s:
            row = (await s.execute(select(t.Itinerary).where(t.Itinerary.trip_id == trip_id, t.Itinerary.version == version))).scalars().first()
            return row.diff if row else None

    async def archive_version(self, trip_id: str, version: int) -> None:
        """Move a version to history. The approved version and the last active version cannot be removed."""
        async with self._sm() as s:
            trip = await s.get(t.Trip, trip_id)
            rows = (await s.execute(select(t.Itinerary).where(t.Itinerary.trip_id == trip_id))).scalars().all()
            row = next((r for r in rows if r.version == version), None)
            if trip is None or row is None:
                raise KeyError(f"{trip_id} v{version}")
            if row.archived:
                return
            if trip.approved_version == version:
                raise VersionError("The approved version can't be deleted; it is your confirmed trip.")
            active = [r for r in rows if not r.archived]
            if len(active) <= 1:
                raise VersionError("Keep at least one active version.")
            row.archived, row.archived_at = True, datetime.now(timezone.utc)
            if trip.current_version == version:
                trip.current_version = max(r.version for r in active if r.version != version)
            await s.commit()

    async def purge_version(self, trip_id: str, version: int) -> None:
        """Permanently delete a version that is already in history. This cannot be undone."""
        async with self._sm() as s:
            trip = await s.get(t.Trip, trip_id)
            row = (await s.execute(select(t.Itinerary).where(t.Itinerary.trip_id == trip_id, t.Itinerary.version == version))).scalars().first()
            if trip is None or row is None:
                raise KeyError(f"{trip_id} v{version}")
            if not row.archived:
                raise VersionError("Move the version to history first, then delete it permanently.")
            if trip.approved_version == version:
                raise VersionError("The approved version can't be deleted.")
            for model in (t.TransportationOption, t.Accommodation, t.BudgetBreakdownRow):
                await s.execute(delete(model).where(model.itinerary_id == row.id))
            await s.execute(delete(t.ValidationReport).where(t.ValidationReport.trip_id == trip_id, t.ValidationReport.version == version))
            await s.delete(row)  # cascades to its days and activities
            await s.commit()

    async def restore_version(self, trip_id: str, version: int) -> None:
        """Bring an archived version back into the active list."""
        async with self._sm() as s:
            trip = await s.get(t.Trip, trip_id)
            row = (await s.execute(select(t.Itinerary).where(t.Itinerary.trip_id == trip_id, t.Itinerary.version == version))).scalars().first()
            if trip is None or row is None:
                raise KeyError(f"{trip_id} v{version}")
            row.archived, row.archived_at = False, None
            trip.current_version = max(trip.current_version, version) if trip.current_version else version
            await s.commit()

    async def log_execution(self, trip_id: str, agent: str, latency_ms: float, tokens_in: int = 0, tokens_out: int = 0, status: str = "ok") -> None:
        """Append an agent execution record."""
        async with self._sm() as s:
            s.add(t.AgentExecution(trip_id=trip_id, agent=agent, latency_ms=latency_ms, tokens_in=tokens_in, tokens_out=tokens_out, status=status))
            await s.commit()
