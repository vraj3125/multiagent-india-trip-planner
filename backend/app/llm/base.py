"""LLM abstraction: all agents depend on ``LLMClient``, never on a provider SDK."""
from __future__ import annotations

from typing import Protocol, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class LLMUsage(BaseModel):
    """Token accounting for one call."""

    input_tokens: int = 0
    output_tokens: int = 0


class LLMResponse(BaseModel):
    """Text result of a completion plus usage."""

    text: str
    usage: LLMUsage = LLMUsage()
    model: str = ""


class LLMClient(Protocol):
    """Provider-agnostic LLM interface."""

    async def generate(self, prompt: str, *, system: str | None = None) -> LLMResponse:
        """Return a free-text completion."""
        ...

    async def generate_structured(
        self, prompt: str, schema: type[T], *, system: str | None = None
    ) -> tuple[T, LLMUsage]:
        """Return a completion validated against a Pydantic ``schema``."""
        ...
