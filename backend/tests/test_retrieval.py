from pathlib import Path

import pytest

from app.retrieval.chunking import chunk_destination
from app.retrieval.hybrid import HybridRetriever, KnowledgeBase, RetrievalConfig, is_stale, rrf, understand
from app.retrieval.metrics import evaluate, load_labeled
from app.retrieval.text import tokenize

LABELED = Path(__file__).resolve().parents[2] / "eval" / "retrieval_labeled.json"


@pytest.fixture(scope="module")
def kb() -> KnowledgeBase:
    return KnowledgeBase()


def test_seed_covers_all_india_regions(kb):
    assert len(kb.destinations) >= 100
    assert {"gujarat", "rajasthan", "himachal_ladakh", "northeast_sikkim", "goa", "kerala", "karnataka", "tamil_nadu", "maharashtra",
            "uttar_pradesh", "uttarakhand", "madhya_pradesh", "odisha", "jammu_kashmir", "andaman"} <= {d.region for d in kb.destinations}


def test_seed_never_invents_hours_or_fees(kb):
    atts = [a for d in kb.destinations for a in d.attractions]
    assert all(a.entry_fee_inr is None and a.open_time is None and a.needs_verification for a in atts)
    assert all(d.permit.source_url == "OFFICIAL_SOURCE_PLACEHOLDER" for d in kb.destinations if d.permit)


def test_parent_child_chunks(kb):
    d = kb.by_id["leh"]
    parent, kids = chunk_destination(d)
    assert all(k.parent_id == parent.id for k in kids)
    for key in ("city", "state", "category", "season", "price_tier", "lat", "lon", "source_url", "source_tier", "fetched_at", "ttl_days"):
        assert key in kids[0].metadata
    assert any(k.id == "leh#permit" for k in kids) and any(k.id == "leh#access" for k in kids)


def test_hinglish_normalisation():
    assert "fort" in tokenize("jaipur ka kila")
    assert "temple" in tokenize("मंदिर")


def test_understand_extracts_entities_and_tags(kb):
    u = understand(kb, "forts in Jaipur and lakes in Udaipur")
    assert {"jaipur", "udaipur"} <= set(u.entities)
    assert len(u.subqueries) >= 2


def test_rrf_prefers_consensus():
    s = rrf([["a", "b", "c"], ["b", "a", "d"]])
    assert s["a"] == s["b"] and s["a"] > s["c"]


def test_staleness(kb):
    ch = kb.children["leh#permit"]
    assert not is_stale(ch)
    ch2 = ch.model_copy(update={"metadata": {**ch.metadata, "fetched_at": "2000-01-01T00:00:00+00:00"}})
    assert is_stale(ch2)


def test_retrieval_finds_known_answer(kb):
    r = HybridRetriever(kb)
    top = [x.chunk.metadata["destination_id"] for x in r.retrieve("Asiatic lion safari", 5)]
    assert top[0] == "gir"


def test_ablation_toggles_change_pipeline(kb):
    full = HybridRetriever(kb).retrieve("tiger reserve Rajasthan", 5)
    dense_only = HybridRetriever(kb, RetrievalConfig(use_bm25=False, use_graph=False, use_rerank=False)).retrieve("tiger reserve Rajasthan", 5)
    assert full and dense_only
    assert all(set(x.sources) <= {"dense"} for x in dense_only)


def test_retrieval_metrics_floor(kb):
    labeled = load_labeled(LABELED)
    m = evaluate(HybridRetriever(kb), labeled, k=5)
    assert m["mrr"] >= 0.6 and m["recall@5"] >= 0.5, m
