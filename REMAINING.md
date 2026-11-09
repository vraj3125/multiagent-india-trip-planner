# BharatVoyage: status and remaining work

All six phases are implemented, plus the second round of UI/data work (typical-weather fallback, fee estimates, real lunch picks, Budget/Comfort/Premium switch, hotel choice, travel-themed redesign, version delete/restore with History, approved-trip confirmation and My trips). Backend: 204 pytest tests pass keyless. Frontend: typecheck + production build clean, 32 Vitest tests pass, one Playwright e2e passes against the real backend. Evaluation results are regenerated (`eval/results/`) and summarised in README.md.

## Still not verified (needs your environment)

1. **Docker**: `docker compose up --build`. Docker Desktop was not running. The compose file validates (`docker compose config`), the build context was changed to the repo root so `data/` ships in the image, and `backend/requirements.txt` is now pinned from the venv, but the image has never been built.
2. **Gemini**: set `GEMINI_MODEL` in `.env` (empty now, so `FakeLLM` is used). Then run a real plan and check `generate_structured` with Pydantic schemas.
3. **Real ORS / Open-Meteo / Visual Crossing**: keys are in `.env`; routing/weather/alerts are set to `real`, so running the API outside the tests uses them. Untested against the live services.
4. **Chroma + Neo4j + Postgres**: `python scripts/ingest.py` and `alembic upgrade head` against the compose stack.
5. **Real reranker**: `pip install -r backend/requirements-ml.txt`, pin the version after checking docs, wire `CrossEncoderReranker` and re-run `eval/run_eval.py` (the current lexical reranker scores slightly below no-rerank).
6. `scripts/ingest.py --wikivoyage` (live Wikivoyage/Overpass fetchers) was never run.

## Local-environment gotchas found

- On Windows the venv `python.exe` launcher spawns a child interpreter; a uvicorn started through it can survive its parent and keep serving **old code** on :8000. `frontend/playwright.config.ts` now refuses to reuse an existing backend so this fails loudly. If port 8000 is busy, find the owner with `Get-NetTCPConnection -LocalPort 8000` and stop that python process.
- While chasing this I mistakenly stopped two Docker Desktop helper processes (`com.docker.backend.exe`, a VM helper). Restart Docker Desktop before trying `docker compose up --build`.

## Security

`apis.txt` held live keys; they were copied into `.env` (git-ignored). Rotate them (Gemini, OpenRouteService, Visual Crossing, data.gov.in) and delete `apis.txt`. The folder is now a git repo: confirm `.env` and `apis.txt` are ignored (`git status`) before the first commit.

## Nice-to-haves

- Richer seed data (more attractions per destination, official-source URLs for permits, opening hours).
- Persistent LangGraph checkpointer (Postgres/SQLite) so approvals survive restarts.
- Code-split the frontend bundle (860 kB) and move to Recharts 3.
- Real train/hotel integrations behind the existing interfaces.
