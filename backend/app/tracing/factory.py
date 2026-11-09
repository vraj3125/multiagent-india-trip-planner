"""Select the tracer implementation from settings."""
from __future__ import annotations

from app.config import Settings
from app.tracing.base import Tracer
from app.tracing.local import LocalTracer


def build_tracer(settings: Settings) -> Tracer:
    """Build the configured tracer; only ``local`` is implemented."""
    if settings.tracer == "local":
        return LocalTracer(settings.trace_dir)
    raise ValueError(f"Unsupported TRACER '{settings.tracer}'. Supported: local")
