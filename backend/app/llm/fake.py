"""Deterministic offline LLM used by tests and keyless development."""
from __future__ import annotations

import hashlib
from typing import Callable, TypeVar

from pydantic import BaseModel

from app.llm.base import LLMResponse, LLMUsage

T = TypeVar("T", bound=BaseModel)


def _tokens(text: str) -> int:
    return max(1, len(text.split()))


class FakeLLM:
    """Returns canned or hash-derived output. Register per-schema factories for richer tests."""

    model_name = "fake-llm"

    def __init__(self, text_reply: str | None = None) -> None:
        self._text_reply = text_reply
        self._structured: dict[type[BaseModel], Callable[[str], BaseModel]] = {}
        self.calls: list[str] = []

    def register(self, schema: type[T], factory: Callable[[str], T]) -> None:
        """Register how to build ``schema`` instances from a prompt."""
        self._structured[schema] = factory

    async def generate(self, prompt: str, *, system: str | None = None) -> LLMResponse:
        """Return the canned reply, or a stable digest of the prompt."""
        self.calls.append(prompt)
        text = self._text_reply or f"fake-reply-{hashlib.sha256(prompt.encode()).hexdigest()[:8]}"
        usage = LLMUsage(input_tokens=_tokens(prompt), output_tokens=_tokens(text))
        return LLMResponse(text=text, usage=usage, model=self.model_name)

    async def generate_structured(
        self, prompt: str, schema: type[T], *, system: str | None = None
    ) -> tuple[T, LLMUsage]:
        """Build ``schema`` via a registered factory, else from its defaults."""
        self.calls.append(prompt)
        factory = self._structured.get(schema)
        obj = factory(prompt) if factory else schema()
        usage = LLMUsage(input_tokens=_tokens(prompt), output_tokens=_tokens(obj.model_dump_json()))
        return obj, usage  # type: ignore[return-value]
