"""Gemini implementation of ``LLMClient`` using the google-genai SDK."""
from __future__ import annotations

from typing import TypeVar

from google import genai
from google.genai import types
from pydantic import BaseModel

from app.llm.base import LLMResponse, LLMUsage

T = TypeVar("T", bound=BaseModel)


class GeminiLLM:
    """Async Gemini client. The model name is injected from configuration."""

    def __init__(self, api_key: str, model: str) -> None:
        if not model:
            raise ValueError("GEMINI_MODEL must be set when LLM_MODE=real")
        self._client = genai.Client(api_key=api_key, http_options=types.HttpOptions(api_version="v1beta"))  # JSON schema mode needs v1beta
        self._model = model

    @staticmethod
    def _usage(resp: types.GenerateContentResponse) -> LLMUsage:
        meta = resp.usage_metadata
        return LLMUsage(
            input_tokens=(meta.prompt_token_count or 0) if meta else 0,
            output_tokens=(getattr(meta, "candidates_token_count", None) or getattr(meta, "response_token_count", None) or 0) if meta else 0,
        )

    async def generate(self, prompt: str, *, system: str | None = None) -> LLMResponse:
        """Return a free-text completion."""
        resp = await self._client.aio.models.generate_content(
            model=self._model,
            contents=prompt,
            config=types.GenerateContentConfig(system_instruction=system),
        )
        return LLMResponse(text=resp.text or "", usage=self._usage(resp), model=self._model)

    async def generate_structured(
        self, prompt: str, schema: type[T], *, system: str | None = None
    ) -> tuple[T, LLMUsage]:
        """Return a completion constrained to and validated against ``schema``."""
        resp = await self._client.aio.models.generate_content(
            model=self._model,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=system,
                response_mime_type="application/json",
                response_json_schema=schema.model_json_schema(),
            ),
        )
        return schema.model_validate_json(resp.text or "{}"), self._usage(resp)
