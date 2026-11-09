# BharatVoyage

India-only, multi-agent travel planner. Give it a trip request in English, Hindi or Hinglish; it returns a feasible, source-cited, day-by-day itinerary in INR. Conversational edits re-run only the affected agents and save a new version, and simulated disruptions (train delay, road closure, weather alert) trigger a targeted replan.

What you see for each day: weather (live forecast, or typical conditions from last year's observations when the dates are too far ahead), sights with an estimated entry fee, three nearby lunch spots (real OpenStreetMap restaurants, priced for your budget level, each with a Maps link), and the hotel for the night. A **Budget / Comfort / Premium** switch re-prices stays and meals, and you can swap any hotel.

**Principle:** the LLM proposes; deterministic code guarantees. Scheduling (OR-Tools CP-SAT), budget math, opening hours, altitude rules, permit flags and every guard are plain code, not prompts. Every price and rule carries a provenance label (`LIVE_API`, `VERIFIED_STATIC`, `ESTIMATED`, `AI_GENERATED`) with a source URL and fetch time. Booking is a simulated stub behind a human-approval step; there are no payments.

## Features

- **Pan-India coverage**: 107 destinations across 25+ states and UTs, from Goa, Kerala and Karnataka to Rajasthan, Ladakh, the Northeast, the Andamans and the Char Dham circuit.
- **Multilingual input**: plan in English, Hindi or Hinglish; India-only scope guard redirects everything else.
- **Day-by-day itineraries in INR** with live or typical weather, sights with entry-fee estimates, three nearby lunch spots per day (OpenStreetMap, with Maps links) and the hotel for the night.
- **Source-cited and honest**: every price and rule carries a provenance label (`LIVE_API`, `VERIFIED_STATIC`, `ESTIMATED`, `AI_GENERATED`) with a source URL and fetch time.
- **Hybrid retrieval (RAG)**: query decomposition, dense + BM25 + knowledge-graph search, RRF fusion, reranking, grading and corrective web search.
- **Deterministic guarantees**: OR-Tools CP-SAT scheduling, budget math, opening hours, altitude rules and permit flags are code, not prompts. A critic loop repairs blocking violations (max 3 passes).
- **Safety guards**: PII masking, distress detection (112 / 1363 helplines), harmful-intent refusal, prompt-injection defence and poisoned-retrieval protection, each a separate graph node.
- **Asks before it plans (human in the loop)**: if the request leaves out where you start, how many days, who travels or where to go, the planner asks one question listing exactly what is missing (set `REQUIRE_TRIP_DETAILS=false` to skip). Your reply is joined to the original request, so nothing has to be repeated; budget, dates, diet and interests stay optional.
- **Request match report**: after planning, deterministic code compares every requirement you stated (places, origin, days, dates, budget, travellers, diet, pace, interests, transport, mobility) with the delivered plan and shows Matches / Adjusted / Not met, with the reason. Things you did not state are listed as assumptions, never enforced.
- **Conversational edits**: "make it cheaper", "remove Amer Fort", "add a day", "avoid flights" re-run only the affected agents and save a new version with a diff and cost change.
- **Disruption replanning**: simulate a train delay, road closure or weather alert and get a targeted replan with reasons; completed and booked items stay locked.
- **Budget / Comfort / Premium** switch that re-prices stays and meals; swap any hotel.
- **Human-approval gate** before a simulated booking (no payments), with a "before you travel" checklist and a **My trips** history.
- **Version history** with diff, restore and delete.
- **Observability**: local span tracing, token and latency tracking.

## Architecture

```mermaid
flowchart LR
  subgraph PRES["Presentation (React + Vite)"]
    UI["Chat · Itinerary · Map · Budget · Versions · My trips"]
  end

  subgraph API["API Layer (FastAPI)"]
    REST["REST + SSE agent stream"]
    RL["CORS · rate limiting"]
  end

  subgraph GUARDS["Input Guards (LangGraph nodes)"]
    G1["PII mask"] --> G2["Distress"] --> G3["Harmful intent"] --> G4["Prompt injection"] --> G5["Scope: India only"]
  end

  subgraph ORCH["Orchestration (LangGraph)"]
    PREF["Preference parsing"]
    RES["Destination Research"]
    SAFE["Safety and Access"]
    LOG["Logistics"]
    STAY["Stay"]
    OPT["OR-Tools optimizer"]
    BUD["Budget calculator"]
    CRIT["Critic: rules + groundedness"]
    OUT["Output guard"]
    APPR{"Human approval gate"}
    BOOK["Booking stub (simulated)"]
    SUP["Supervisor: edits and disruptions"]
    PREF --> RES --> SAFE & LOG & STAY
    SAFE & LOG & STAY --> OPT --> BUD --> CRIT
    CRIT -- "blocking violations (max 3)" --> OPT
    CRIT --> OUT --> APPR
    APPR -- "approved" --> BOOK
    APPR -- "rejected with feedback" --> SUP
    SUP -. "re-runs affected agents" .-> RES
  end

  subgraph INTEL["Intelligence"]
    LLM["LLMClient: Gemini / FakeLLM"]
    PARSE["Structured prompts and output parsing"]
  end

  subgraph RAG["Retrieval"]
    DENSE["Chroma dense"]
    BM25["BM25"]
    GRAPH["Neo4j knowledge graph"]
    RRF["RRF fusion + reranker + grader"]
  end

  subgraph DATA["External Data"]
    WX["Open-Meteo / Visual Crossing"]
    ORS["OpenRouteService"]
    OSM["OpenStreetMap restaurants"]
    MOCK["Mock trains / buses / flights / hotels"]
  end

  subgraph STORE["State and Storage"]
    DB[("PostgreSQL / SQLite: trips and versions")]
    CKPT["LangGraph checkpoints"]
  end

  subgraph OBS["Observability"]
    TRACE["Local span tracing"]
    COST["Token + latency metrics"]
  end

  UI --> REST --> RL --> G1
  G5 --> PREF
  RES --> DENSE & BM25 & GRAPH --> RRF
  SAFE --> WX
  LOG --> ORS
  LOG --> MOCK
  STAY --> OSM
  STAY --> MOCK
  PREF & RES & CRIT --> PARSE --> LLM
  BOOK --> DB
  ORCH --> CKPT
  ORCH --> TRACE --> COST
```

*Tourist helpline 1363 is flagged "verify before release".*

## Tech stack

| Layer | Technology |
|---|---|
| Frontend | React 18, TypeScript, Vite, Tailwind CSS, shadcn/ui (Radix), TanStack Query, Zustand, React-Leaflet, Recharts |
| Backend | Python 3.12, FastAPI (async), Pydantic v2, Uvicorn, httpx |
| Agent orchestration | LangGraph (stateful graph, checkpointing, human-in-the-loop interrupts) |
| LLM | Google Gemini via `google-genai` behind an `LLMClient` interface (`FakeLLM` for tests) |
| Optimization | OR-Tools CP-SAT |
| Retrieval | ChromaDB (dense), rank-bm25, Neo4j (graph), RRF fusion, cross-encoder reranker (optional) |
| Database | PostgreSQL + PostGIS (SQLite fallback), SQLAlchemy 2 (async), Alembic |
| Integrations | Open-Meteo, Visual Crossing, OpenRouteService, OpenStreetMap / Nominatim |
| Testing | pytest, Vitest + React Testing Library, Playwright (e2e) |
| Tooling and deploy | Docker, Docker Compose, Render (backend), Vercel (frontend) |

## Live deployment

- Frontend: Vercel (root directory `frontend`, env `VITE_API_BASE` = backend URL).
- Backend: Render web service from `render.yaml` (Docker). Set `GEMINI_API_KEY`, `GEMINI_MODEL` and `CORS_ORIGINS` (the frontend URL).

## Setup

```bash
cp .env.example .env            # all keys optional; set POSTGRES_PASSWORD / NEO4J_PASSWORD for docker
python -m venv .venv && .venv/Scripts/pip install -r backend/requirements.txt -r backend/requirements-dev.txt

cd backend && pytest -q          # 204 tests, no keys needed (LLM_MODE=fake, mock integrations)
uvicorn app.api.main:app --reload   # http://localhost:8000/docs

cd ../frontend && npm install && npm run dev     # http://localhost:5173 (proxies /api to :8000)
npm test                          # Vitest + React Testing Library (32 tests)
npx playwright install chromium && PYTHON=<path to python> npx playwright test   # one e2e flow

docker compose up --build         # Postgres+PostGIS, Chroma, Neo4j, API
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


## Demo script

1. Chat: *"5 day trip to Jaipur and Udaipur from Delhi starting 10 December 2026, 2 adults, budget 80000, forts and food"*. Watch agent progress stream in; open Map, Budget (ESTIMATED badges), Warnings, Sources (click the book icon on an attraction).
2. *"make it cheaper"* → version 2; Versions → Diff shows hotel/transport swaps and the INR change; only stay/logistics/optimize/budget/critic re-ran.
3. Switch **Stay and food budget** to Budget or Premium, open **Stay & Food** to compare hotels and tap *Choose*; try *"remove Amer Fort"*, *"add a day"*, *"avoid flights"*.
4. **Simulate disruption → Train delay / Road closure / Weather alert** → version 3 with reasons and cost delta; completed items stay locked.
5. Try *"Plan Dubai"* (refused, redirected), *"मुझे 4 दिन जयपुर घूमना है दिल्ली से, 5 दिसंबर 2026"*, *"Gir safari in July"* (blocked with alternatives), *"I'm lost and in danger"* (emergency numbers).
6. **Versions** tab: delete a version (it moves to *History*, where you can view or restore it; the approved version can't be deleted).
7. **Approve plan** → opens the trip's confirmation (simulated booking references, a "before you travel" checklist, the final itinerary). Every approved trip is listed under **My trips**; *Make changes* creates a new version that needs approval again.
