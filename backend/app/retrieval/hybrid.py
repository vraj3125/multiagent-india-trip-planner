"""Knowledge base, query understanding and the hybrid retrieval pipeline (dense + BM25 + graph -> RRF -> rerank)."""
from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Protocol

from rank_bm25 import BM25Okapi

from app.models.schemas import Chunk, Destination, utcnow
from app.retrieval.chunking import chunk_destination
from app.retrieval.embeddings import HashingEmbedder
from app.retrieval.graph import InMemoryGraph
from app.retrieval.stores import DenseStore, InMemoryDense
from app.retrieval.text import tokenize

REPO_ROOT = Path(__file__).resolve().parents[3]
SEED_PATH = REPO_ROOT / "data" / "seed" / "destinations.json"


def load_destinations(path: Path = SEED_PATH) -> list[Destination]:
    """Load the curated seed file."""
    return [Destination.model_validate(d) for d in json.loads(path.read_text(encoding="utf-8"))]


class KnowledgeBase:
    """Holds destinations, parent and child chunks."""

    def __init__(self, destinations: list[Destination] | None = None) -> None:
        self.destinations = destinations if destinations is not None else load_destinations()
        self.by_id = {d.id: d for d in self.destinations}
        self.parents: dict[str, Chunk] = {}
        self.children: dict[str, Chunk] = {}
        for d in self.destinations:
            parent, kids = chunk_destination(d)
            self.parents[parent.id] = parent
            for k in kids:
                self.children[k.id] = k
        self.tag_vocab = {t for d in self.destinations for t in d.categories + [t for a in d.attractions for t in a.tags]}

    def chunk(self, chunk_id: str) -> Chunk | None:
        """Return a child or parent chunk."""
        return self.children.get(chunk_id) or self.parents.get(chunk_id)

    def parent_of(self, chunk: Chunk) -> Chunk | None:
        """Parent chunk used for generation context."""
        return self.parents.get(chunk.parent_id or "")


@dataclass
class Understanding:
    """Parsed retrieval query."""

    entities: list[str]
    states: list[str]
    tags: list[str]
    subqueries: list[str]


def understand(kb: KnowledgeBase, query: str) -> Understanding:
    """Decompose a query into entities, interest tags and sub-queries."""
    toks = tokenize(query)
    joined = " " + " ".join(toks) + " "
    found: list[tuple[int, str]] = []
    states: list[str] = []
    for d in kb.destinations:
        names = [d.name.lower(), d.id.replace("_", " ")] + [a.lower() for a in d.aliases]
        pos = [joined.find(f" {' '.join(tokenize(n))} ") for n in names if tokenize(n)]
        pos = [p for p in pos if p >= 0]
        if pos:
            found.append((min(pos), d.id))
        for s in (d.state.lower(), d.region.replace("_", " ")):
            if f" {s} " in joined and s not in states:
                states.append(s)
    ents = [did for _, did in sorted(found)]  # in order of first mention
    tags = [t for t in toks if t in kb.tag_vocab]
    parts = [p.strip() for p in query.replace(" and ", ",").split(",") if p.strip()]
    subs = [query] + ([p for p in parts if p != query] if len(parts) > 1 else [])
    if ents and tags:
        subs.append(" ".join(tags) + " " + " ".join(kb.by_id[e].name for e in ents))
    return Understanding(ents, states, tags, subs)


def rrf(rankings: list[list[str]], k: int = 60) -> dict[str, float]:
    """Reciprocal Rank Fusion over ranked id lists."""
    scores: dict[str, float] = defaultdict(float)
    for ranking in rankings:
        for rank, cid in enumerate(ranking, 1):
            scores[cid] += 1.0 / (k + rank)
    return dict(scores)


class Reranker(Protocol):
    def rerank(self, query: str, chunks: list[Chunk], top_k: int) -> list[tuple[Chunk, float]]: ...


class LexicalReranker:
    """Offline reranker: query-term overlap with source-tier prior. Stand-in when no cross-encoder is installed."""

    def rerank(self, query: str, chunks: list[Chunk], top_k: int) -> list[tuple[Chunk, float]]:
        qt = set(tokenize(query))
        scored = []
        for c in chunks:
            ct = set(tokenize(c.text))
            overlap = len(qt & ct) / (len(qt) or 1)
            tier = {"official": 0.1, "community": 0.05, "blog": 0.0}[c.tier.value]
            scored.append((c, overlap + tier))
        return sorted(scored, key=lambda x: -x[1])[:top_k]


class CrossEncoderReranker:
    """sentence-transformers CrossEncoder (model downloaded from Hugging Face, no key)."""

    def __init__(self, model_name: str) -> None:
        from sentence_transformers import CrossEncoder

        self._model = CrossEncoder(model_name)

    def rerank(self, query: str, chunks: list[Chunk], top_k: int) -> list[tuple[Chunk, float]]:
        """Score (query, chunk) pairs and return the best ``top_k``."""
        if not chunks:
            return []
        scores = self._model.predict([(query, c.text) for c in chunks])
        return sorted(zip(chunks, map(float, scores)), key=lambda x: -x[1])[:top_k]


@dataclass
class RetrievalConfig:
    """Ablation switches."""

    use_dense: bool = True
    use_bm25: bool = True
    use_graph: bool = True
    use_rerank: bool = True
    candidates: int = 30


@dataclass
class ScoredChunk:
    """A retrieval result with freshness label."""

    chunk: Chunk
    score: float
    stale: bool = False
    sources: list[str] = field(default_factory=list)


def is_stale(chunk: Chunk, now: datetime | None = None) -> bool:
    """True when the chunk is older than its TTL."""
    raw = chunk.metadata.get("fetched_at")
    if not raw:
        return True
    age = (now or utcnow()) - datetime.fromisoformat(raw)
    return age.days > int(chunk.metadata.get("ttl_days", 30))


class HybridRetriever:
    """Route to enabled retrievers, fuse with RRF, then rerank."""

    def __init__(self, kb: KnowledgeBase, config: RetrievalConfig | None = None, dense: DenseStore | None = None,
                 graph: InMemoryGraph | None = None, reranker: Reranker | None = None) -> None:
        self.kb, self.config = kb, config or RetrievalConfig()
        self.dense = dense or InMemoryDense(HashingEmbedder())
        self.graph = graph or InMemoryGraph(kb.destinations)
        self.reranker = reranker or LexicalReranker()
        self._ids = list(kb.children)
        self.dense.index([kb.children[i] for i in self._ids])
        self._bm25 = BM25Okapi([tokenize(kb.children[i].text) for i in self._ids])

    def retrieve(self, query: str, k: int = 8) -> list[ScoredChunk]:
        """Return top-``k`` chunks for ``query``."""
        cfg, u = self.config, understand(self.kb, query)
        rankings: list[list[str]] = []
        provenance: dict[str, list[str]] = defaultdict(list)
        for sq in u.subqueries:
            if cfg.use_dense:
                r = [i for i, _ in self.dense.search(sq, cfg.candidates)]
                rankings.append(r)
                for i in r[:5]:
                    provenance[i].append("dense")
            if cfg.use_bm25:
                scores = self._bm25.get_scores(tokenize(sq))
                order = sorted(range(len(self._ids)), key=lambda j: -scores[j])[: cfg.candidates]
                r = [self._ids[j] for j in order if scores[j] > 0]
                rankings.append(r)
                for i in r[:5]:
                    provenance[i].append("bm25")
        if cfg.use_graph and (u.entities or u.tags):
            ents = u.entities or [d.id for d in self.kb.destinations if d.state.lower() in u.states or d.region.replace("_", " ") in u.states]
            ranked = self.graph.search(ents, u.tags)
            r = []
            for did, _ in ranked:
                for cid in (f"{did}#overview",):
                    if cid in self.kb.children:
                        r.append(cid)
                r += [c for c in self.kb.children if c.startswith(f"{did}#attraction")
                      and set(self.kb.children[c].text.lower().split()) & set(u.tags)]
            rankings.append(r[: cfg.candidates])
            for i in r[:5]:
                provenance[i].append("graph")
        fused = rrf(rankings)
        top = sorted(fused, key=lambda i: -fused[i])[: cfg.candidates]
        chunks = [self.kb.children[i] for i in top]
        if cfg.use_rerank:
            ranked_chunks = self.reranker.rerank(query, chunks, k)
        else:
            ranked_chunks = [(c, fused[c.id]) for c in chunks[:k]]
        return [ScoredChunk(c, s, is_stale(c), provenance.get(c.id, [])) for c, s in ranked_chunks]
