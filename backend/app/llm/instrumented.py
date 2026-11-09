"""LLM wrapper adding per-session token caps and tracer spans (agent/tool/latency/tokens/estimated cost)."""
from __future__ import annotations

from typing import TypeVar

from pydantic import BaseModel

from app.llm.base import LLMClient, LLMResponse, LLMUsage
from app.tracing import Tracer

T = TypeVar("T", bound=BaseModel)


class TokenCapExceeded(RuntimeError):
    """Raised when the session token budget is spent."""


class InstrumentedLLM:
    """Delegates to ``inner`` while counting tokens against ``max_tokens`` and recording spans."""

    def __init__(self, inner: LLMClient, tracer: Tracer, max_tokens: int = 200_000) -> None:
        self._inner, self._tracer, self.max_tokens = inner, tracer, max_tokens
        self.used = 0

    def _check(self) -> None:
        if self.used >= self.max_tokens:
            raise TokenCapExceeded(f"session token cap {self.max_tokens} reached")

    def _count(self, span, usage: LLMUsage) -> None:
        span.tokens_in, span.tokens_out = usage.input_tokens, usage.output_tokens
        self.used += usage.input_tokens + usage.output_tokens

    async def generate(self, prompt: str, *, system: str | None = None) -> LLMResponse:
        """Free-text completion with accounting."""
        self._check()
        with self._tracer.span("llm.generate", "llm") as sp:
            resp = await self._inner.generate(prompt, system=system)
            self._count(sp, resp.usage)
        return resp

    async def generate_structured(self, prompt: str, schema: type[T], *, system: str | None = None) -> tuple[T, LLMUsage]:
        """Structured completion with accounting."""
        self._check()
        with self._tracer.span("llm.structured", "llm", schema=schema.__name__) as sp:
            obj, usage = await self._inner.generate_structured(prompt, schema, system=system)
            self._count(sp, usage)
        return obj, usage
