"""Application service: orchestrates the graph, versioned persistence, edits and disruptions for the API."""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from typing import Any

from langgraph.types import Command
from sqlalchemy.ext.asyncio import AsyncEngine

from app.agents.disruption import DisruptionMonitor
from app.agents.edits import EditInterpreter
from app.agents.fidelity import check_request
from app.config import Settings
from app.db.repository import TripRepository, VersionError  # noqa: F401
from app.db.session import create_all, make_engine, make_sessionmaker
from app.graph.build import build_graph
from app.graph.diff import diff_itineraries
from app.graph.events import EventBus
from app.graph.nodes import HARM_MSG, PlannerNodes
from app.graph.planning import Deps, PlannerConfig, build_deps
from app.graph.supervisor import ReplanError, Supervisor
from app.guards.injection import detect_injection, strip_instructions
from app.guards.pii import mask_pii
from app.guards.safety_filters import EMERGENCY_INFO, check_distress, check_harmful
from app.models.schemas import Constraints, DisruptionEvent, Itinerary


class TripNotFound(KeyError):
    """Unknown trip id."""


@dataclass
class PlanResult:
    """What the API returns after planning or changing a trip."""

    trip_id: str
    status: str
    response: str | None = None
    itinerary: Itinerary | None = None
    version: int | None = None
    emergency: dict[str, Any] | None = None
    diff: dict[str, Any] | None = None
    agents_rerun: list[str] | None = None
    booking: dict[str, Any] | None = None


class PlannerService:
    """Facade used by FastAPI routes and the evaluation harness."""

    def __init__(self, deps: Deps, repo: TripRepository, bus: EventBus | None = None, engine: AsyncEngine | None = None) -> None:
        self.d, self.repo, self.bus, self._engine = deps, repo, bus or EventBus(), engine
        self.nodes = PlannerNodes(deps, self.bus)
        self.graph = build_graph(self.nodes)
        self.supervisor = Supervisor(self.nodes)
        self.monitor = DisruptionMonitor(deps, self.supervisor)
        self.edits = EditInterpreter(deps.preference, deps.kb)
        self._pending: dict[str, tuple[str, list[str]]] = {}  # trip_id -> PII-masked request waiting for the user's answer to a clarifying question

    @classmethod
    async def create(cls, settings: Settings, config: PlannerConfig | None = None, **kw) -> "PlannerService":
        """Build deps, DB engine and tables."""
        deps = build_deps(settings, config, **kw)
        engine = make_engine(settings.database_url)
        await create_all(engine)
        return cls(deps, TripRepository(make_sessionmaker(engine)), engine=engine)

    async def close(self) -> None:
        """Release database connections."""
        if self._engine is not None:
            await self._engine.dispose()

    @staticmethod
    def _cfg(trip_id: str) -> dict:
        return {"configurable": {"thread_id": trip_id}}

    async def _latest(self, trip_id: str) -> Itinerary:
        it = await self.repo.get_version(trip_id)
        if it is None:
            raise TripNotFound(trip_id)
        return it

    # ------------------------------------------------------------------ plan
    async def plan(self, text: str, trip_id: str | None = None) -> PlanResult:
        """Run the full graph up to the human-approval interrupt and persist version 1."""
        trip_id = trip_id or uuid.uuid4().hex[:12]
        text = self._merge_answer(self._pending.get(trip_id), text)
        out = await self.graph.ainvoke({"trip_id": trip_id, "raw_text": text}, self._cfg(trip_id))
        status = out.get("status", "failed")
        missing = out["constraints"].missing if status == "clarify" and out.get("constraints") else []
        if missing:  # keep the request so the user's answer completes it instead of starting over
            if len(self._pending) > 500:
                self._pending.pop(next(iter(self._pending)))
            self._pending[trip_id] = (mask_pii(text).text, missing)
        else:
            self._pending.pop(trip_id, None)
        self.bus.publish(trip_id, "supervisor", "finished", final_status=status)
        it: Itinerary | None = out.get("itinerary") if status == "awaiting_approval" else None
        if it is None:
            return PlanResult(trip_id, status, out.get("response"), emergency=out.get("emergency"))
        await self.repo.create_trip(trip_id, out["constraints"])
        it.trip_id = trip_id
        version = await self.repo.save_version(it, "initial plan", None)
        await self.repo.set_status(trip_id, "awaiting_approval")
        return PlanResult(trip_id, status, itinerary=it, version=version)

    @staticmethod
    def _merge_answer(pending: tuple[str, list[str]] | None, reply: str) -> str:
        """Join the answer to a clarifying question onto the original request; a bare answer ("Delhi", "4") gets its keyword."""
        if not pending:
            return reply
        text, missing = pending
        r = reply.strip()
        if missing == ["origin"] and len(r.split()) <= 3 and not re.search(r"from|se", r.lower()):
            r = f"from {r}"
        elif missing == ["duration"] and re.fullmatch(r"\d{1,2}", r):
            r = f"{r} days"
        elif missing == ["travellers"] and re.fullmatch(r"\d{1,2}", r):
            r = f"{r} adults"
        return f"{text}. {r}"

    # ------------------------------------------------------------------ approval
    async def approve(self, trip_id: str, approved: bool = True) -> PlanResult:
        """Resume the graph past the human-approval interrupt; booking is simulated. The approved version is recorded."""
        it = await self._latest(trip_id)
        trip = await self.repo.get_trip(trip_id)
        if approved and trip and trip.status == "booked_simulated" and trip.approved_version == it.version and trip.booking:
            return PlanResult(trip_id, "booked_simulated", itinerary=it, version=it.version, booking=trip.booking)  # already approved
        await self._rearm_approval(trip_id, it)  # make sure the interrupt is on the *current* version (versions may have been deleted)
        done = await self.graph.ainvoke(Command(resume={"approved": approved}), self._cfg(trip_id))
        status = done.get("status", "failed")
        if approved and status == "booked_simulated":
            await self.repo.record_approval(trip_id, it.version, done.get("booking"))
        else:
            await self.repo.set_status(trip_id, status)
        return PlanResult(trip_id, status, itinerary=it, version=it.version, booking=done.get("booking"))

    async def archive_version(self, trip_id: str, version: int) -> list[dict]:
        """Move a version to history (soft delete). Raises ``VersionError`` if not allowed."""
        await self._latest(trip_id)
        await self.repo.archive_version(trip_id, version)
        return await self.repo.list_versions(trip_id)

    async def purge_version(self, trip_id: str, version: int) -> list[dict]:
        """Permanently delete a version that is in history (irreversible)."""
        await self._latest(trip_id)
        await self.repo.purge_version(trip_id, version)
        return await self.repo.list_versions(trip_id)

    async def restore_version(self, trip_id: str, version: int) -> list[dict]:
        """Bring a version back from history."""
        await self._latest(trip_id)
        await self.repo.restore_version(trip_id, version)
        return await self.repo.list_versions(trip_id)

    async def _rearm_approval(self, trip_id: str, it: Itinerary) -> None:
        """Point the graph at the new version so approval applies to it (not a stale plan)."""
        cfg = self._cfg(trip_id)
        await self.graph.aupdate_state(cfg, {"itinerary": it, "status": "awaiting_approval"}, as_node="output_guard")
        await self.graph.ainvoke(None, cfg)

    # ------------------------------------------------------------------ edit
    def _input_guard(self, text: str) -> tuple[str, PlanResult | None]:
        """Run the lightweight input guards on an edit message. Returns (clean_text, early_result)."""
        masked = mask_pii(text).text
        if check_distress(masked).flagged:
            return masked, PlanResult("", "emergency", EMERGENCY_INFO["message"], emergency=EMERGENCY_INFO)
        if check_harmful(masked).flagged:
            return masked, PlanResult("", "refused", HARM_MSG)
        if detect_injection(masked).detected:
            masked = strip_instructions(masked)
        v = self.d.scope.check(masked)
        if v.status == "refuse":
            return masked, PlanResult("", "refused", v.message)
        return masked, None

    async def edit(self, trip_id: str, message: str) -> PlanResult:
        """Conversational edit: interpret, re-run only affected agents, save a new version with a diff."""
        cur = await self._latest(trip_id)
        text, early = self._input_guard(message)
        if early:
            early.trip_id, early.version, early.itinerary = trip_id, cur.version, cur
            return early
        outcome = self.edits.interpret(text, cur)
        if not outcome.understood or outcome.spec is None:
            return PlanResult(trip_id, "needs_clarification", outcome.message, cur, cur.version)
        try:
            new, ran = await self.supervisor.replan(cur, outcome.spec)
        except ReplanError as exc:
            return PlanResult(trip_id, "edit_failed", str(exc), cur, cur.version)
        return await self._save(trip_id, cur, new, outcome.spec.reason, outcome.spec.reasons, ran)

    # ------------------------------------------------------------------ disruption
    async def event(self, trip_id: str, ev: DisruptionEvent) -> PlanResult:
        """Handle a simulated disruption: targeted replan, new version, diff with reasons and cost change."""
        cur = await self._latest(trip_id)
        try:
            res = await self.monitor.handle(cur, ev)
        except ReplanError as exc:
            return PlanResult(trip_id, "replan_failed", str(exc), cur, cur.version)
        out = await self._save(trip_id, cur, res.itinerary, f"disruption: {ev.type}", res.reasons, res.agents_rerun, diff=res.diff)
        if out.diff is not None:
            out.diff["window"] = {"start_day": res.window[0], "end_day": res.window[1]}
            out.diff["locked_items"] = res.locked_ids
        return out

    async def _save(self, trip_id: str, old: Itinerary, new: Itinerary, reason: str, reasons: list[str], ran: list[str],
                    diff: dict | None = None) -> PlanResult:
        diff = diff or diff_itineraries(old, new, reasons)
        new.trip_id = trip_id
        new.request_check = check_request(new, self.d.kb)
        version = await self.repo.save_version(new, reason[:200], diff)
        await self.repo.set_status(trip_id, "awaiting_approval")
        await self._rearm_approval(trip_id, new)
        self.bus.publish(trip_id, "supervisor", "finished", final_status="awaiting_approval", version=version)
        return PlanResult(trip_id, "awaiting_approval", itinerary=new, version=version, diff=diff, agents_rerun=ran)
