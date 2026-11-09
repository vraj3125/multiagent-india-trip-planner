"""Supervisor: owns TripState for re-plans. Re-runs only the agents an edit or disruption affects, reuses everything else,
then applies the same capped critic loop and output guard as the initial plan."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any

from app.graph.nodes import PlannerNodes
from app.graph.state import TripState
from app.models.schemas import Constraints, Flag, Itinerary

PIPELINE = ["research", "select", "safety", "logistics", "stay", "optimize", "budget", "critic"]
TAIL = ["select", "safety", "logistics", "stay", "optimize", "budget", "critic"]
FAIL = ("failed", "blocked")

# Which agents each kind of change invalidates (dependency map).
AFFECTS: dict[str, set[str]] = {
    "duration": {"research", "select", "safety", "logistics", "stay", "optimize", "budget", "critic"},
    "start_date": {"research", "select", "safety", "logistics", "stay", "optimize", "budget", "critic"},
    "destination": {"research", "select", "safety", "logistics", "stay", "optimize", "budget", "critic"},
    "travellers": {"safety", "logistics", "stay", "optimize", "budget", "critic"},
    "budget": {"stay", "logistics", "optimize", "budget", "critic"},
    "cheaper": {"stay", "logistics", "optimize", "budget", "critic"},
    "pace": {"logistics", "optimize", "budget", "critic"},
    "mobility": {"safety", "logistics", "stay", "optimize", "budget", "critic"},
    "diet": {"stay", "optimize", "budget", "critic"},
    "transport": {"logistics", "optimize", "budget", "critic"},
    "interests": {"research", "optimize", "budget", "critic"},
    "remove": {"optimize", "budget", "critic"},
    "comfort": {"stay", "optimize", "budget", "critic"},
    "hotel": {"stay", "optimize", "budget", "critic"},
    "disruption": {"optimize", "budget", "critic"},
}


class ReplanError(RuntimeError):
    """Raised when a re-plan cannot produce a feasible itinerary."""


@dataclass
class ReplanSpec:
    """Everything the supervisor needs to re-plan from a previous version."""

    reason: str
    constraints: Constraints
    agents: set[str]
    overrides: dict[str, Any] | None = None
    locks: dict[str, dict[str, int]] = field(default_factory=dict)
    frozen_days: list[int] = field(default_factory=list)
    banned_ids: list[str] = field(default_factory=list)
    forbidden: dict[str, list[int]] = field(default_factory=dict)
    window_overrides: dict[int, tuple[int, int]] = field(default_factory=dict)
    leg_updates: dict[int, dict[str, Any]] = field(default_factory=dict)
    city_ids: list[str] | None = None
    reasons: list[str] = field(default_factory=list)
    extra_flags: list[Flag] = field(default_factory=list)


class Supervisor:
    """Targeted re-planning."""

    def __init__(self, nodes: PlannerNodes) -> None:
        self.nodes = nodes

    @staticmethod
    def _weather_from(prev: Itinerary) -> dict[str, dict[str, Any]]:
        out: dict[str, dict[str, Any]] = {}
        for d in prev.days:
            if d.weather is not None and d.date is not None:
                out.setdefault(d.city_id, {})[d.date.isoformat()] = d.weather
        return out

    @staticmethod
    def state_from(prev: Itinerary) -> TripState:
        """Rebuild pipeline state from a stored version."""
        leg_msgs = {f.message for l in prev.legs for f in l.flags}
        meta = prev.meta
        return TripState(
            trip_id=prev.trip_id, constraints=prev.constraints.model_copy(deep=True), origin_id=prev.origin_id, ranked=list(prev.ranked),
            city_ids=list(prev.city_ids), warnings=[w for w in prev.warnings if not w.startswith("Partial plan")],
            flags=[f for f in prev.flags if f.message not in leg_msgs], legs=[l.model_copy(deep=True) for l in prev.legs],
            weather=Supervisor._weather_from(prev), hotels=dict(prev.hotels), hotel_options=dict(prev.hotel_options), overrides=deepcopy(meta.get("overrides")),
            banned_ids=list(meta.get("banned_ids", [])), forbidden={k: list(v) for k, v in meta.get("forbidden", {}).items()},
            locks=deepcopy(meta.get("locks", {})), event_flags=[Flag.model_validate(f) for f in meta.get("event_flags", [])], loop_count=0, status="running", frozen_days=[], window_overrides={})

    async def _run(self, st: TripState, names: list[str], only: set[str] | None = None) -> None:
        fns = {"research": self.nodes.research, "select": self.nodes.select, "safety": self.nodes.safety, "logistics": self.nodes.logistics,
               "stay": self.nodes.stay, "optimize": self.nodes.optimize, "budget": self.nodes.budget, "critic": self.nodes.critic}
        for name in names:
            if only is not None and name not in only:
                continue
            st.update(await self.nodes.wrap(name, fns[name])(st))  # type: ignore[typeddict-item]
            if st.get("status") in FAIL:
                raise ReplanError(st.get("response") or "re-plan failed")

    async def replan(self, prev: Itinerary, spec: ReplanSpec) -> tuple[Itinerary, list[str]]:
        """Apply ``spec``; returns the new itinerary and the list of agents that actually re-ran."""
        self.nodes.reset(prev.trip_id)
        st = self.state_from(prev)
        st["constraints"] = spec.constraints
        if spec.overrides is not None:
            st["overrides"] = spec.overrides
        st["locks"] = {**st.get("locks", {}), **spec.locks}
        st["banned_ids"] = sorted({*st.get("banned_ids", []), *spec.banned_ids})
        st["forbidden"] = {**st.get("forbidden", {}), **spec.forbidden}
        st["event_flags"] = [*st.get("event_flags", []), *spec.extra_flags]
        st["frozen_days"], st["window_overrides"] = spec.frozen_days, spec.window_overrides
        if spec.city_ids:
            st["city_ids"] = spec.city_ids
        for idx, upd in spec.leg_updates.items():
            st["legs"][idx].chosen = st["legs"][idx].chosen.model_copy(update=upd)
        ran = [n for n in PIPELINE if n in spec.agents]
        await self._run(st, PIPELINE, spec.agents)
        cap = self.nodes.d.config.max_critic_loops
        while self.nodes.d.config.use_critic and st.get("loop_count", 0) < cap and any(v.severity == "block" for v in st.get("violations", [])):
            st.update(await self.nodes.repair(st))
            await self._run(st, TAIL)
            ran = list(dict.fromkeys(ran + TAIL))
        st.update(await self.nodes.output_guard(st))
        it = st["itinerary"]
        it.trip_id, it.warnings = prev.trip_id, [*dict.fromkeys(it.warnings)]
        return it, ran
