"""Environment-driven application settings. No secret is hardcoded; every key is optional."""
from __future__ import annotations

import logging
from enum import Enum
from functools import lru_cache

from pydantic import Field
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)


class Mode(str, Enum):
    """Implementation selector for an external integration."""

    REAL = "real"
    MOCK = "mock"
    FAKE = "fake"


class Settings(BaseSettings):
    """All configuration, read from environment variables or a local .env file."""

    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore", case_sensitive=False)

    gemini_api_key: str = ""
    gemini_model: str = ""
    llm_mode: Mode = Mode.REAL

    @field_validator("gemini_model", "gemini_api_key", mode="before")
    @classmethod
    def _clean(cls, v: object) -> object:
        """Strip stray whitespace/quotes (and a trailing dot on model ids) from pasted environment values."""
        return v.strip().strip("\"'").strip().rstrip(".") if isinstance(v, str) else v

    ors_api_key: str = ""
    ors_base_url: str = "https://api.heigit.org"
    visual_crossing_api_key: str = ""
    data_gov_in_api_key: str = ""
    open_meteo_base_url: str = "https://api.open-meteo.com"

    postgres_password: str = ""
    neo4j_password: str = ""
    database_url: str = ""
    chroma_url: str = ""
    neo4j_uri: str = ""

    flights_mode: Mode = Mode.MOCK
    trains_mode: Mode = Mode.MOCK
    hotels_mode: Mode = Mode.MOCK
    routing_mode: Mode = Mode.REAL
    weather_mode: Mode = Mode.REAL
    weather_alerts_mode: Mode = Mode.REAL
    restaurants_mode: Mode = Mode.REAL

    tracer: str = "local"
    trace_dir: str = "./traces"

    max_critic_loops: int = Field(default=3, ge=0)
    max_session_tokens: int = Field(default=200_000, ge=1000)
    rate_limit_per_minute: int = Field(default=60, ge=1)
    require_trip_details: bool = True  # ask for origin, duration and travellers when the request leaves them out
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    def effective_mode(self, mode: Mode, key: str, name: str) -> Mode:
        """Return ``mode``, degrading to FAKE (llm) or MOCK with a warning when a required key is missing."""
        if mode is Mode.REAL and not key:
            fallback = Mode.FAKE if name == "llm" else Mode.MOCK
            logger.warning("%s mode is 'real' but its API key is missing; falling back to %s", name, fallback.value)
            return fallback
        return mode


@lru_cache
def get_settings() -> Settings:
    """Return the cached process-wide settings."""
    return Settings()
