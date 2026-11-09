"""Select the LLM implementation from settings."""
from __future__ import annotations

import logging

from app.config import Mode, Settings
from app.llm.base import LLMClient
from app.llm.fake import FakeLLM

logger = logging.getLogger(__name__)


def build_llm(settings: Settings) -> LLMClient:
    """Build the configured client; a missing key or model degrades to ``FakeLLM`` with a warning."""
    mode = settings.effective_mode(settings.llm_mode, settings.gemini_api_key, "llm")
    if mode is Mode.REAL and not settings.gemini_model:
        logger.warning("GEMINI_MODEL is not set; falling back to FakeLLM")
        return FakeLLM()
    if mode is Mode.REAL:
        from app.llm.gemini import GeminiLLM

        return GeminiLLM(settings.gemini_api_key, settings.gemini_model)
    return FakeLLM()
