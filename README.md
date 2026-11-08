# BharatVoyage

India-only, multi-agent travel planner (portfolio project). Status: **Phase 0 – skeleton**.

## Quick start (no keys needed)

```
cp .env.example .env          # set POSTGRES_PASSWORD and NEO4J_PASSWORD for docker
docker compose up --build     # API on :8000, GET /health
cd backend && pip install -r requirements-dev.txt && pytest
```

With `LLM_MODE=real` and no `GEMINI_API_KEY`/`GEMINI_MODEL`, the app logs a warning and uses `FakeLLM`.
Any `real` integration with a missing key falls back to `mock`.

## Integrations (current)

| Integration | Real | Mock |
|---|---|---|
| LLM (Gemini via `LLMClient`) | implemented | `FakeLLM` |
| Tracing | `LocalTracer` (JSONL in `./traces`) | – (`LangfuseTracer` is an unimplemented stub) |
| Weather, routing, rail, flights, hotels | Phase 2 | Phase 2 |
