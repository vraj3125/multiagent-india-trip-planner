"""System guard: step limits, loop detection and PII-free audit logging of guard decisions through the Tracer."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field

from app.models.schemas import GuardDecision
from app.tracing import Tracer


class StepLimitExceeded(RuntimeError):
    """Raised when a run exceeds its step budget."""


@dataclass
class RunGuard:
    """Counts steps and detects repeated identical states (a sign of a non-converging critic loop)."""

    max_steps: int = 40
    steps: int = 0
    _seen: dict[str, int] = field(default_factory=dict)

    def step(self, name: str) -> None:
        """Register one node execution; raise when the budget is spent."""
        self.steps += 1
        if self.steps > self.max_steps:
            raise StepLimitExceeded(f"step limit {self.max_steps} exceeded at '{name}'")

    def is_loop(self, signature: object, limit: int = 2) -> bool:
        """True when the same ``signature`` has now been seen more than ``limit`` times."""
        key = hashlib.sha256(json.dumps(signature, sort_keys=True, default=str).encode()).hexdigest()
        self._seen[key] = self._seen.get(key, 0) + 1
        return self._seen[key] > limit


def audit(tracer: Tracer, session_id: str, decision: GuardDecision) -> None:
    """Record a guard decision. ``meta`` must not contain raw user text (callers pass counts/categories only)."""
    with tracer.span(f"guard.{decision.guard}", "guard", session_id=session_id,
                     allowed=decision.allowed, action=decision.action, reason=decision.reason, **decision.meta):
        pass
