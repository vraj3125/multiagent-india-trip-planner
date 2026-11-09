"""In-process progress event bus feeding the SSE endpoint. Events carry agent names and timings only (no user text)."""
from __future__ import annotations

import asyncio
import time
from collections import defaultdict
from typing import Any


class EventBus:
    """Per-trip event history plus live subscriber queues."""

    def __init__(self) -> None:
        self._history: dict[str, list[dict[str, Any]]] = defaultdict(list)
        self._subs: dict[str, list[asyncio.Queue]] = defaultdict(list)

    def publish(self, trip_id: str, agent: str, status: str, **extra: Any) -> None:
        """Append an event and fan it out to subscribers."""
        ev = {"ts": time.time(), "agent": agent, "status": status, **extra}
        self._history[trip_id].append(ev)
        for q in self._subs[trip_id]:
            q.put_nowait(ev)

    def history(self, trip_id: str) -> list[dict[str, Any]]:
        """All events so far."""
        return list(self._history[trip_id])

    def subscribe(self, trip_id: str) -> asyncio.Queue:
        """Live queue; replay history yourself via ``history``."""
        q: asyncio.Queue = asyncio.Queue()
        self._subs[trip_id].append(q)
        return q

    def unsubscribe(self, trip_id: str, q: asyncio.Queue) -> None:
        if q in self._subs[trip_id]:
            self._subs[trip_id].remove(q)
