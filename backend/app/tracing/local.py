"""Default tracer: appends one JSON object per span to ``<trace_dir>/spans-YYYYMMDD.jsonl``."""
from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path

from app.tracing.base import Span, Tracer


class LocalTracer(Tracer):
    """JSONL file tracer with a simple token-based cost estimate (INR-agnostic, USD per 1k tokens)."""

    def __init__(self, trace_dir: str | Path, usd_per_1k_in: float = 0.0, usd_per_1k_out: float = 0.0) -> None:
        self._dir = Path(trace_dir)
        self._in = usd_per_1k_in
        self._out = usd_per_1k_out
        self._lock = threading.Lock()

    def record(self, span: Span, latency_ms: float) -> None:
        """Append the span as a JSON line."""
        now = datetime.now(timezone.utc)
        row = {
            "ts": now.isoformat(),
            "session_id": span.session_id,
            "kind": span.kind,
            "name": span.name,
            "latency_ms": round(latency_ms, 2),
            "tokens_in": span.tokens_in,
            "tokens_out": span.tokens_out,
            "estimated_cost_usd": round(span.tokens_in / 1000 * self._in + span.tokens_out / 1000 * self._out, 6),
            "error": span.error,
            "attrs": span.attrs,
        }
        self._dir.mkdir(parents=True, exist_ok=True)
        path = self._dir / f"spans-{now:%Y%m%d}.jsonl"
        with self._lock, path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
