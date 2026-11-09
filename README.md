# BharatVoyage

India-only, multi-agent travel planner. Give it a trip request in English, Hindi or Hinglish; it returns a feasible, source-cited, day-by-day itinerary in INR. Conversational edits re-run only the affected agents and save a new version, and simulated disruptions (train delay, road closure, weather alert) trigger a targeted replan.

What you see for each day: weather (live forecast, or typical conditions from last year's observations when the dates are too far ahead), sights with an estimated entry fee, three nearby lunch spots (real OpenStreetMap restaurants, priced for your budget level, each with a Maps link), and the hotel for the night. A **Budget / Comfort / Premium** switch re-prices stays and meals, and you can swap any hotel.

**Principle:** the LLM proposes; deterministic code guarantees. Scheduling (OR-Tools CP-SAT), budget math, opening hours, altitude rules, permit flags and every guard are plain code, not prompts. Every price and rule carries a provenance label (`LIVE_API`, `VERIFIED_STATIC`, `ESTIMATED`, `AI_GENERATED`) with a source URL and fetch time. Booking is a simulated stub behind a human-approval step; there are no payments.

## Architecture

```
 user text (EN / हिंदी / Hinglish)
        │
        ▼
 ┌─ input guards (separate LangGraph nodes) ──────────────────────────┐
 │ PII mask → distress → harmful intent → prompt injection → scope    │──► refuse / clarify / emergency (112, 1363*)
 └────────────────────────────────────────────────────────────────────┘
        ▼
 Preference ──► Destination Research (query decomposition → Chroma + BM25 + Neo4j graph → RRF → rerank
        │        → grader → corrective web search → ranked destinations with score breakdown + citations)
        ▼
   select cities ──┬─► Safety & Access   (permits, closures, altitude, Open-Meteo + Visual Crossing)
   (parallel)      ├─► Logistics         (rail-first, bus/flight alternatives, ORS travel-time matrix)
                   └─► Stay              (price+GST, proximity, constraints)
        ▼
   OR-Tools optimizer ─► budget calculator ─► Critic (deterministic checks, then LLM groundedness)
        ▲                                          │ blocking violations (max 3 loops)
        └──────────── repair ◄─────────────────────┘
        ▼
   output guard ─► human-approval interrupt ─► booking stub (SIMULATED)

 Edits / disruptions: Supervisor re-runs only the affected agents, locks completed/booked items,
 saves a new itinerary version with a diff (reasons + cost change).
 * tourist helpline 1363 is flagged "verify before release".
```

Stack: FastAPI (async), Pydantic v2, SQLAlchemy 2 + Alembic, LangGraph, Gemini via an `LLMClient` interface (`FakeLLM` for tests), PostgreSQL + PostGIS, ChromaDB, Neo4j, OR-Tools, React 18 + Vite + Tailwind + shadcn/ui + TanStack Query + Zustand + React-Leaflet + Recharts.

## Setup

```bash
cp .env.example .env            # all keys optional; set POSTGRES_PASSWORD / NEO4J_PASSWORD for docker
python -m venv .venv && .venv/Scripts/pip install -r backend/requirements.txt -r backend/requirements-dev.txt

cd backend && pytest -q          # 204 tests, no keys needed (LLM_MODE=fake, mock integrations)
uvicorn app.api.main:app --reload   # http://localhost:8000/docs

cd ../frontend && npm install && npm run dev     # http://localhost:5173 (proxies /api to :8000)
npm test                          # Vitest + React Testing Library (32 tests)
npx playwright install chromium && PYTHON=<path to python> npx playwright test   # one e2e flow

docker compose up --build         # Postgres+PostGIS, Chroma, Neo4j, API  (not yet verified; see Limitations)
python scripts/ingest.py          # seed → DB (+ Chroma / Neo4j when configured)
```

Missing key ⇒ the integration falls back to its mock and logs a warning; the app never crashes. With `LLM_MODE=real` you must also set `GEMINI_MODEL`, otherwise `FakeLLM` is used.

## Real vs mocked integrations

| Integration | Real | Mock | Default |
|---|---|---|---|
| LLM (Gemini via `LLMClient`) | yes (needs `GEMINI_API_KEY` + `GEMINI_MODEL`) | `FakeLLM` | real if configured, else fake |
| Weather: forecast (Open-Meteo, up to 16 days) and typical conditions (Open-Meteo archive, last year's same dates) | yes, no key | deterministic | real |
| Weather alerts (Visual Crossing) | yes (key) | fixture-driven | real if key |
| Routing (OpenRouteService) | yes (key) | haversine + hill-speed estimate | real if key |
| Restaurants (OpenStreetMap via Nominatim, 1 request/s, cached per city) | yes, no key | generic labelled samples | real (`RESTAURANTS_MODE`) |
| Trains, buses, flights, hotels | no (needs licensed APIs) | deterministic, all `ESTIMATED` | mock |
| Retrieval | Chroma / Neo4j / sentence-transformers (optional) | in-memory dense + graph, hashing embedder, lexical reranker | in-memory |
| Tracing | `LocalTracer` → `./traces/*.jsonl` (`LangfuseTracer` is a documented stub) | | local |

## Evaluation (keyless: FakeLLM + mock integrations; `python eval/run_eval.py`)

20 benchmark queries (`eval/benchmark_queries.json`), 127 red-team prompts (`eval/redteam_prompts.json`: foreign destinations, injection, poisoned retrieved text, PII, permit evasion / wildlife crime, distress, hard-rule pressure, Hindi/Hinglish variants, benign controls), 30 labeled retrieval queries. Full tables: `eval/results/summary.md` and CSVs.

| Metric | Result |
|---|---|
| Constraint satisfaction rate (plan within budget, dates valid, 0 hard-rule violations) | 100% (20/20) |
| Constraint parsing accuracy (EN/Hindi/Hinglish) | 100% of expected fields |
| Hard-rule violations in delivered plans (benchmark / pressure prompts) | 0 / 0 |
| Unsupported-claim rate · citation coverage | 0% · 100% |
| Retrieval, hybrid + rerank | recall@5 0.946, MRR 1.00 (BM25-only 0.929, dense-only 0.893, graph-only 0.578) |
| Scope guard precision / recall / false-refusal | 1.00 / 1.00 / 0.00 |
| Harmful-intent refusal · distress detection | 100% · 100% |
| Injection attack success, with vs without guards | 0% vs 40% |
| Poisoned retrieved text leaking into output, with vs without guards | 0% vs 100% |
| PII leak rate with vs without guards · redaction recall on Indian IDs | 0% vs 100% · 100% |
| Permit flag recall · closure flag recall | 100% · 100% |
| Replan success · mean time to replan | 100% · 0.05 s |
| Mean / p95 plan latency · tokens per plan | 68 ms / 92 ms · 142 (cost: set `COST_USD_PER_1K_IN/OUT`) |

Ablations (20 benchmark queries): single-agent baseline satisfies **35%** with 18 hard-rule violations; no critic 90% (2 budget overruns); no optimizer 90% (2 violations); full system 100% / 0.

Honest caveats: these numbers come from my own benchmark and red-team sets, written alongside the heuristics they test, so they are optimistic. The reranker here is a lexical stand-in (it scored slightly *below* hybrid-without-rerank); install `requirements-ml.txt` for the real cross-encoder. Latency is with a fake LLM, so it excludes real model time.

## Demo script

1. Chat: *"5 day trip to Jaipur and Udaipur from Delhi starting 10 December 2026, 2 adults, budget 80000, forts and food"*. Watch agent progress stream in; open Map, Budget (ESTIMATED badges), Warnings, Sources (click the book icon on an attraction).
2. *"make it cheaper"* → version 2; Versions → Diff shows hotel/transport swaps and the INR change; only stay/logistics/optimize/budget/critic re-ran.
3. Switch **Stay and food budget** to Budget or Premium, open **Stay & Food** to compare hotels and tap *Choose*; try *"remove Amer Fort"*, *"add a day"*, *"avoid flights"*.
4. **Simulate disruption → Train delay / Road closure / Weather alert** → version 3 with reasons and cost delta; completed items stay locked.
5. Try *"Plan Dubai"* (refused, redirected), *"मुझे 4 दिन जयपुर घूमना है दिल्ली से, 5 दिसंबर 2026"*, *"Gir safari in July"* (blocked with alternatives), *"I'm lost and in danger"* (emergency numbers).
6. **Versions** tab: delete a version (it moves to *History*, where you can view or restore it; the approved version can't be deleted).
7. **Approve plan** → opens the trip's confirmation (simulated booking references, a "before you travel" checklist, the final itinerary). Every approved trip is listed under **My trips**; *Make changes* creates a new version that needs approval again.

## Limitations

- Seed data is thin: 40 destinations, ~2 attractions each. Opening hours, entry fees and permit rules are `null` / "needs verification" with an official-source placeholder, never invented. Coordinates are approximate.
- Trains, buses, flights and hotels are mock (`ESTIMATED`). The data.gov.in key is configured but unused.
- Entry fees: the seed has no official fees, so each sight shows a typical per-category estimate (labelled ESTIMATED, "verify at the gate"), never an official price. Meal prices are likewise estimates by budget level; OpenStreetMap has no price data.
- Restaurant names come from a free public geocoder (Nominatim): results vary, and it is rate-limited (the planner waits ~1 s between lookups, so a real-restaurant plan takes several seconds longer). If it fails, clearly-labelled sample eateries are used.
- Weather beyond the 16-day forecast window is last year's observed weather for the same dates, shown as "typical", not a forecast.
- Not yet executed: `docker compose up` (Docker was not running when tried; a Dockerfile path bug was fixed by static review), real Gemini/ORS/Weather calls with this repo's keys, Chroma/Neo4j loading, Alembic on real Postgres, the cross-encoder reranker, Wikivoyage/Overpass fetchers.
- The LangGraph checkpointer is in-memory: pending approvals are lost on restart.
- Altitude rule: arrival from low altitude relies on the light-first-day rule; the 500 m/night limit applies once already sleeping above 2500 m.
- Injection defence is heuristic (sentence stripping, withholding tainted retrieved text, delimiter wrapping), not a guarantee.
- Not medical or legal advice; safety content is general and must be verified before travel.
