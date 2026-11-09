"""FastAPI application: planning, approval, edits, simulated disruptions, versions/diffs and SSE progress."""
from __future__ import annotations

import asyncio
import json
import logging
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from app.agents.simulator import simulate_event
from app.config import Settings, get_settings
from app.llm.instrumented import TokenCapExceeded
from app.models.schemas import DisruptionEvent, Itinerary
from app.db.repository import VersionError
from app.service import PlannerService, PlanResult, TripNotFound
from app.tracing import build_tracer

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
TRIP_ID = r"^[a-z0-9]{6,32}$"


class Health(BaseModel):
    """Liveness payload; reports which implementation each integration resolved to."""

    status: str
    llm: str
    tracer: str
    integrations: dict[str, str] = {}


class SourceChunk(BaseModel):
    """A retrieved source chunk shown in the citations panel."""

    id: str
    text: str
    parent_text: str | None = None
    source_url: str
    tier: str
    fetched_at: str | None = None
    ttl_days: int | None = None
    city: str | None = None


class PlanRequest(BaseModel):
    message: str = Field(min_length=3, max_length=2000)
    trip_id: str | None = Field(default=None, pattern=TRIP_ID)


class ApproveRequest(BaseModel):
    approved: bool = True


class EditRequest(BaseModel):
    message: str = Field(min_length=2, max_length=1000)


class EventRequest(BaseModel):
    type: Literal["train_delay", "road_closure", "weather_alert"]
    severity: Literal["low", "medium", "high"] = "medium"
    affected_ids: list[str] = []
    start_day: int = Field(default=0, ge=0)
    end_day: int | None = Field(default=None, ge=0)
    delay_min: int = Field(default=180, ge=0, le=1440)


class TripResponse(BaseModel):
    """Result of planning or changing a trip."""

    trip_id: str
    status: str
    response: str | None = None
    itinerary: Itinerary | None = None
    version: int | None = None
    emergency: dict[str, Any] | None = None
    diff: dict[str, Any] | None = None
    agents_rerun: list[str] | None = None
    booking: dict[str, Any] | None = None
    approved_version: int | None = None
    approved_at: str | None = None


class TripListItem(BaseModel):
    """One row of the "My trips" list."""

    trip_id: str
    status: str
    origin: str | None = None
    cities: list[str] = []
    start_date: str | None = None
    duration_days: int | None = None
    travellers: int = 0
    total_inr: float | None = None
    version: int
    current_version: int
    approved_version: int | None = None
    approved_at: str | None = None
    created_at: str | None = None
    day_count: int = 0


def _out(r: PlanResult) -> TripResponse:
    return TripResponse(**r.__dict__)


class RateLimiter:
    """Sliding-window per-client limiter for mutating endpoints."""

    def __init__(self, per_minute: int) -> None:
        self.per_minute, self._hits = per_minute, defaultdict(deque)

    def allow(self, key: str) -> bool:
        now, q = time.monotonic(), self._hits[key]
        while q and now - q[0] > 60:
            q.popleft()
        if len(q) >= self.per_minute:
            return False
        q.append(now)
        return True


def create_app(settings: Settings | None = None, service: PlannerService | None = None) -> FastAPI:
    """Build the app. A ``service`` can be injected (tests); otherwise one is created on startup."""
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.service = service or await PlannerService.create(settings)
        yield
        await app.state.service.close()

    app = FastAPI(title="BharatVoyage API", version="0.2.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.service = service
    app.state.tracer = service.d.tracer if service else build_tracer(settings)
    app.state.limiter = RateLimiter(settings.rate_limit_per_minute)
    app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
                       allow_methods=["*"], allow_headers=["*"])

    @app.middleware("http")
    async def rate_limit(request: Request, call_next):
        if request.method == "POST" and not app.state.limiter.allow(request.client.host if request.client else "-"):
            return JSONResponse({"detail": "rate limit exceeded"}, status_code=429)
        return await call_next(request)

    def svc() -> PlannerService:
        if app.state.service is None:
            raise HTTPException(503, "service not ready")
        return app.state.service

    @app.exception_handler(TripNotFound)
    async def _nf(_: Request, exc: TripNotFound):
        return JSONResponse({"detail": f"trip '{exc.args[0]}' not found"}, status_code=404)

    @app.exception_handler(VersionError)
    async def _ver(_: Request, exc: VersionError):
        return JSONResponse({"detail": str(exc)}, status_code=409)

    @app.exception_handler(TokenCapExceeded)
    async def _cap(_: Request, exc: TokenCapExceeded):
        return JSONResponse({"detail": str(exc)}, status_code=429)

    @app.get("/health", response_model=Health)
    async def health() -> Health:
        """Report liveness and resolved LLM/tracer/integration implementations."""
        s = app.state.service
        return Health(status="ok", llm=type(s.d.llm._inner).__name__ if s else "uninitialised", tracer=type(app.state.tracer).__name__,
                      integrations=s.d.integrations.modes if s else {})

    @app.post("/trips/plan", response_model=TripResponse)
    async def plan(req: PlanRequest) -> TripResponse:
        """Plan a trip from natural language (EN/Hindi/Hinglish). Stops at the human-approval interrupt."""
        return _out(await svc().plan(req.message, req.trip_id))

    @app.post("/trips/{trip_id}/approve", response_model=TripResponse)
    async def approve(trip_id: str, req: ApproveRequest) -> TripResponse:
        """Human approval; on approval a simulated booking is produced (no payment)."""
        return _out(await svc().approve(trip_id, req.approved))

    @app.post("/trips/{trip_id}/edit", response_model=TripResponse)
    async def edit(trip_id: str, req: EditRequest) -> TripResponse:
        """Conversational edit: re-runs only affected agents and saves a new version."""
        return _out(await svc().edit(trip_id, req.message))

    @app.post("/trips/{trip_id}/events", response_model=TripResponse)
    async def event(trip_id: str, req: EventRequest) -> TripResponse:
        """Simulate a disruption and replan around it."""
        s = svc()
        cur = await s.repo.get_version(trip_id)
        if cur is None:
            raise TripNotFound(trip_id)
        ev = simulate_event(cur, req.type, req.severity, req.start_day, req.delay_min)
        if req.affected_ids:
            ev.affected_ids = req.affected_ids
        if req.end_day is not None:
            ev.end_day = req.end_day
        return _out(await s.event(trip_id, DisruptionEvent.model_validate(ev.model_dump())))

    @app.get("/trips/{trip_id}", response_model=TripResponse)
    async def get_trip(trip_id: str) -> TripResponse:
        """Latest version of a trip."""
        s = svc()
        trip, it = await s.repo.get_trip(trip_id), await s.repo.get_version(trip_id)
        if trip is None or it is None:
            raise TripNotFound(trip_id)
        return TripResponse(trip_id=trip_id, status=trip.status, itinerary=it, version=it.version, booking=trip.booking,
                            approved_version=trip.approved_version, approved_at=trip.approved_at.isoformat() if trip.approved_at else None)

    @app.get("/trips", response_model=list[TripListItem])
    async def list_trips() -> list[TripListItem]:
        """All trips, newest first (approved trips summarise their approved version)."""
        return [TripListItem(**r) for r in await svc().repo.list_trips()]

    @app.get("/trips/{trip_id}/versions")
    async def versions(trip_id: str) -> list[dict[str, Any]]:
        """Version history."""
        s = svc()
        if await s.repo.get_trip(trip_id) is None:
            raise TripNotFound(trip_id)
        return await s.repo.list_versions(trip_id)

    @app.delete("/trips/{trip_id}/versions/{v}")
    async def archive_version(trip_id: str, v: int) -> list[dict[str, Any]]:
        """Delete a version: it moves to history (soft delete) and can be restored."""
        try:
            return await svc().archive_version(trip_id, v)
        except KeyError:
            raise HTTPException(404, "version not found")

    @app.delete("/trips/{trip_id}/versions/{v}/permanent")
    async def purge_version(trip_id: str, v: int) -> list[dict[str, Any]]:
        """Permanently delete a version from history. Irreversible; only versions already in history can be purged."""
        try:
            return await svc().purge_version(trip_id, v)
        except KeyError:
            raise HTTPException(404, "version not found")

    @app.post("/trips/{trip_id}/versions/{v}/restore")
    async def restore_version(trip_id: str, v: int) -> list[dict[str, Any]]:
        """Restore a version from history."""
        try:
            return await svc().restore_version(trip_id, v)
        except KeyError:
            raise HTTPException(404, "version not found")

    @app.get("/trips/{trip_id}/versions/{v}")
    async def version(trip_id: str, v: int) -> Itinerary:
        """A specific stored version."""
        it = await svc().repo.get_version(trip_id, v)
        if it is None:
            raise HTTPException(404, "version not found")
        return it

    @app.get("/trips/{trip_id}/versions/{v}/diff")
    async def diff(trip_id: str, v: int) -> dict[str, Any]:
        """Diff of version ``v`` against its predecessor."""
        d = await svc().repo.get_diff(trip_id, v)
        if d is None:
            raise HTTPException(404, "no diff for this version (version 1 has no predecessor)")
        return d

    @app.get("/sources/{chunk_id:path}", response_model=SourceChunk)
    async def source(chunk_id: str) -> SourceChunk:
        """The source chunk behind a citation: text, tier, URL, fetched_at and its parent profile text."""
        kb = svc().d.kb
        ch = kb.chunk(chunk_id)
        if ch is None:
            raise HTTPException(404, "source chunk not found")
        parent = kb.parent_of(ch)
        m = ch.metadata
        return SourceChunk(id=ch.id, text=ch.text, parent_text=parent.text if parent else None, source_url=ch.source_url, tier=ch.tier.value,
                           fetched_at=m.get("fetched_at"), ttl_days=m.get("ttl_days"), city=m.get("city"))

    @app.get("/trips/{trip_id}/stream")
    async def stream(trip_id: str):
        """Server-sent events with agent progress. Replays history, then streams live until the supervisor finishes."""
        s = svc()

        async def gen():
            q = s.bus.subscribe(trip_id)
            try:
                seen = s.bus.history(trip_id)
                for ev in seen:
                    yield f"data: {json.dumps(ev)}\n\n"
                if any(e["agent"] == "supervisor" and e["status"] == "finished" for e in seen):
                    return
                while True:
                    try:
                        ev = await asyncio.wait_for(q.get(), timeout=15)
                    except asyncio.TimeoutError:
                        yield ": keepalive\n\n"
                        continue
                    yield f"data: {json.dumps(ev)}\n\n"
                    if ev["agent"] == "supervisor" and ev["status"] == "finished":
                        return
            finally:
                s.bus.unsubscribe(trip_id, q)

        return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    return app


app = create_app()
