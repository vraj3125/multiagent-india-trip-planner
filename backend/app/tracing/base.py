"""Observability interface. Agents and guards depend only on ``Tracer``."""
from __future__ import annotations

from abc import ABC, abstractmethod
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Iterator, Literal

SpanKind = Literal["agent", "tool", "guard", "llm"]


@dataclass
class Span:
    """A unit of traced work. Callers set ``tokens_in``/``tokens_out`` and ``attrs`` before it closes."""

    name: str
    kind: SpanKind
    session_id: str
    tokens_in: int = 0
    tokens_out: int = 0
    attrs: dict[str, Any] = field(default_factory=dict)
    error: str | None = None


class Tracer(ABC):
    """Records spans. Implementations must never receive raw PII (guards mask it first)."""

    @abstractmethod
    def record(self, span: Span, latency_ms: float) -> None:
        """Persist one finished span."""

    @contextmanager
    def span(self, name: str, kind: SpanKind, session_id: str = "-", **attrs: Any) -> Iterator[Span]:
        """Time a block and record it, capturing any exception message before re-raising."""
        import time

        s = Span(name=name, kind=kind, session_id=session_id, attrs=dict(attrs))
        start = time.perf_counter()
        try:
            yield s
        except Exception as exc:
            s.error = type(exc).__name__
            raise
        finally:
            self.record(s, (time.perf_counter() - start) * 1000)
