"""Force keyless fake/mock mode before any app import, regardless of a developer's local .env."""
import os

for k in ("GEMINI_API_KEY", "ORS_API_KEY", "VISUAL_CROSSING_API_KEY", "DATA_GOV_IN_API_KEY", "GEMINI_MODEL"):
    os.environ[k] = ""
os.environ.update({"LLM_MODE": "fake", "ROUTING_MODE": "mock", "WEATHER_MODE": "mock", "WEATHER_ALERTS_MODE": "mock", "RESTAURANTS_MODE": "mock",
                   "FLIGHTS_MODE": "mock", "TRAINS_MODE": "mock", "HOTELS_MODE": "mock", "TRACE_DIR": "./traces-test",
                   "DATABASE_URL": "sqlite+aiosqlite:///:memory:", "REQUIRE_TRIP_DETAILS": "false"})
