"""Placeholder for a future Langfuse backend.

Not implemented on purpose (project rule: no Langfuse for now). To add it later:
subclass ``Tracer``, map each ``Span`` to a Langfuse generation (kind == "llm") or span,
send ``tokens_in``/``tokens_out`` as usage, read keys from LANGFUSE_* environment variables,
and register it under ``TRACER=langfuse`` in ``app.tracing.factory.build_tracer``.
"""
from __future__ import annotations

from app.tracing.base import Span, Tracer


class LangfuseTracer(Tracer):
    """Unimplemented; selecting it fails loudly rather than silently dropping traces."""

    def __init__(self) -> None:
        raise NotImplementedError("LangfuseTracer is a documented stub; use TRACER=local")

    def record(self, span: Span, latency_ms: float) -> None:  # pragma: no cover
        raise NotImplementedError
