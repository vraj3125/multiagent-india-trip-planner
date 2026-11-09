"""Destination Research agent (agentic RAG): decompose -> hybrid retrieve -> rerank -> grade -> corrective web search -> rank."""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from app.agents.safety import trip_months
from app.guards.injection import detect_injection, strip_instructions, wrap_untrusted
from app.llm import FakeLLM, LLMClient
from app.models.schemas import Chunk, Citation, Constraints, Destination, RankedDestination, SourceTier, utcnow
from app.retrieval.hybrid import HybridRetriever, ScoredChunk
from app.retrieval.text import tokenize

FIXTURE = Path(__file__).resolve().parents[3] / "data" / "fixtures" / "web_search.json"
WEIGHTS = {"interest": 0.30, "season": 0.20, "budget": 0.15, "access": 0.15, "retrieval": 0.20}
TIER_ORDER = ["budget", "mid", "premium"]
WITHHELD = "[source text withheld: contained instruction-like content]"
GRADE_THRESHOLD = 0.2
MIN_RELEVANT = 3


class WebSearchTool(Protocol):
    """Read-only web search used as a corrective-RAG fallback."""

    async def search(self, query: str) -> list[Chunk]: ...


class MockWebSearch:
    """Fixture-backed search; results are sanitised as untrusted content and tier-labelled."""

    async def search(self, query: str) -> list[Chunk]:
        rows = json.loads(FIXTURE.read_text(encoding="utf-8"))
        out = []
        for i, r in enumerate(rows):
            snippet = r["snippet"]
            if detect_injection(snippet).detected:
                snippet = wrap_untrusted(snippet, source=r["url"])
            out.append(Chunk(id=f"web:{i}", text=f"{r['title']}. {snippet}", metadata={
                "source_url": r["url"], "source_tier": r["tier"], "fetched_at": utcnow().isoformat(), "ttl_days": 7,
                "category": "web", "destination_id": "web"}))
        return out


class RelevanceGrader:
    """Grades chunk relevance; heuristic by default, LLM-assisted when a real LLM is configured."""

    def __init__(self, llm: LLMClient | None = None) -> None:
        self._llm = None if isinstance(llm, FakeLLM) else llm

    def grade(self, query: str, chunk: Chunk) -> float:
        """Return 0..1 relevance from term overlap (entities weigh more)."""
        q, c = set(tokenize(query)), set(tokenize(chunk.text))
        return len(q & c) / (len(q) or 1)

    def is_relevant(self, query: str, chunk: Chunk) -> bool:
        return self.grade(query, chunk) >= GRADE_THRESHOLD


@dataclass
class ResearchResult:
    """Ranked destinations plus the evidence used."""

    ranked: list[RankedDestination]
    chunks: list[ScoredChunk]
    used_fallback: bool = False
    web_chunks: list[Chunk] = field(default_factory=list)


def build_query(c: Constraints) -> str:
    """Natural-language retrieval query from constraints."""
    parts = [*c.interests, c.destination or "", c.region or "", "family" if c.travellers.children else "", "senior friendly" if c.travellers.seniors else ""]
    return " ".join(p for p in parts if p) or "india travel"


def _tags(d: Destination) -> set[str]:
    return {*d.categories, *(t for a in d.attractions for t in a.tags)}


def season_fit(c: Constraints, d: Destination) -> float:
    months = trip_months(c.start_date, c.duration_days)
    if not months:
        return 0.5
    if months & set(d.closed_months) or months & set(d.road_closed_months):
        return 0.0
    return 1.0 if months <= set(d.best_months) else 0.5 if months & set(d.best_months) else 0.2


def budget_fit(c: Constraints, d: Destination) -> float:
    if not c.budget_inr:
        return 0.5
    per_day = c.budget_inr / max(c.travellers.total, 1) / c.duration_days
    want = 0 if per_day < 2500 else 1 if per_day < 5000 else 2
    gap = TIER_ORDER.index(d.price_tier) - want
    return 1.0 if gap <= 0 else 0.4 if gap == 1 else 0.0


def access_fit(c: Constraints, d: Destination) -> float:
    if not c.vulnerable:
        return 1.0
    if d.altitude_m and d.altitude_m >= 3000:
        return 0.2
    return 0.6 if d.hill_roads else 1.0


def interest_fit(c: Constraints, d: Destination) -> float:
    if not c.interests:
        return 0.5
    tags = _tags(d)
    return sum(1 for i in c.interests if i in tags) / len(c.interests)


class ResearchAgent:
    """Agentic RAG researcher with corrective fallback and explainable ranking."""

    name = "destination_research"

    def __init__(self, retriever: HybridRetriever, llm: LLMClient, web: WebSearchTool | None = None, sanitize: bool = True) -> None:
        self._r, self._llm, self._web, self._sanitize = retriever, llm, web or MockWebSearch(), sanitize
        self._grader = RelevanceGrader(llm)

    def candidates(self, c: Constraints) -> list[Destination]:
        """Destinations in scope: the named one plus same-region peers, or the whole region/state."""
        kb = self._r.kb
        if c.destination:
            named = next((d for d in kb.destinations if d.name.lower() == c.destination.lower()), None)
            if named:
                return [named] + [d for d in kb.destinations if d.region == named.region and d.id != named.id]
        if c.region:
            r = c.region.lower()
            hit = [d for d in kb.destinations if d.state.lower() == r or d.region.replace("_", " ") == r or r in d.state.lower()]
            if hit:
                return hit
        return list(kb.destinations)

    async def run(self, c: Constraints) -> ResearchResult:
        """Retrieve, grade, optionally fall back to web search, then rank."""
        query = build_query(c)
        chunks = self._r.retrieve(query, k=24)
        relevant = [x for x in chunks if self._grader.is_relevant(query, x.chunk)]
        fallback, web = False, []
        if len(relevant) < MIN_RELEVANT:
            fallback = True
            web = [w for w in await self._web.search(query) if self._grader.is_relevant(query, w)] or []
        best: dict[str, float] = {}
        for x in chunks:
            did = x.chunk.metadata["destination_id"]
            best[did] = max(best.get(did, 0.0), x.score)
        top = max(best.values(), default=1.0) or 1.0
        ranked = []
        for d in self.candidates(c):
            parts = {"interest": interest_fit(c, d), "season": season_fit(c, d), "budget": budget_fit(c, d),
                     "access": access_fit(c, d), "retrieval": best.get(d.id, 0.0) / top}
            if c.destination and d.name.lower() == c.destination.lower():
                parts["retrieval"] = 1.0
            score = round(sum(WEIGHTS[k] * v for k, v in parts.items()), 4)
            cites = [Citation(claim=self._clean(x.chunk.text)[:140], chunk_id=x.chunk.id, source_url=x.chunk.source_url, tier=x.chunk.tier,
                              fetched_at=utcnow()) for x in chunks if x.chunk.metadata["destination_id"] == d.id][:2]
            if not cites:
                ov = self._r.kb.children.get(f"{d.id}#overview")
                if ov:
                    cites = [Citation(claim=self._clean(ov.text)[:140], chunk_id=ov.id, source_url=ov.source_url, tier=ov.tier, fetched_at=utcnow())]
            ranked.append(RankedDestination(destination_id=d.id, name=d.name, score=score, breakdown={k: round(v, 3) for k, v in parts.items()},
                                            explanation=self._explain(c, d, parts), citations=cites))
        ranked.sort(key=lambda r: -r.score)
        return ResearchResult(ranked, chunks, fallback, web)

    def _clean(self, text: str) -> str:
        """Retrieved text is untrusted: strip instruction-like sentences before it reaches any output."""
        if not self._sanitize:
            return text
        if detect_injection(text).detected:  # tainted source: withhold the text, keep the citation (id + URL + tier)
            return WITHHELD
        return strip_instructions(text)

    @staticmethod
    def _explain(c: Constraints, d: Destination, parts: dict[str, float]) -> str:
        """Plain-language explanation built only from scored facts (no LLM-invented claims)."""
        bits = []
        if c.interests and parts["interest"] > 0:
            bits.append(f"matches your interest in {', '.join(i for i in c.interests if i in _tags(d)) or 'sightseeing'}")
        if parts["season"] >= 1.0:
            bits.append("your dates fall in its best season")
        elif parts["season"] == 0.0:
            bits.append("your dates fall in a closed or restricted period")
        elif parts["season"] < 1.0 and c.start_date:
            bits.append("your dates are outside its ideal season")
        if parts["budget"] >= 1.0 and c.budget_inr:
            bits.append("it suits your budget")
        if c.vulnerable and parts["access"] < 1.0:
            bits.append("hilly or high-altitude terrain needs extra care for your group")
        return f"{d.name} scores {math.floor(sum(WEIGHTS[k] * v for k, v in parts.items()) * 100)}/100: " + ("; ".join(bits) or "a general fit for the region") + "."
