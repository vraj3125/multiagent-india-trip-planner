"""Retrieval metrics at destination level."""
from __future__ import annotations

import json
from pathlib import Path

from app.retrieval.hybrid import HybridRetriever


def dest_ranking(results) -> list[str]:
    """Collapse chunk results to an ordered, de-duplicated destination list."""
    seen: list[str] = []
    for r in results:
        d = r.chunk.metadata["destination_id"]
        if d not in seen:
            seen.append(d)
    return seen


def evaluate(retriever: HybridRetriever, labeled: list[dict], k: int = 5, depth: int = 20) -> dict[str, float]:
    """Return recall@k and MRR averaged over ``labeled`` queries."""
    recalls, rrs = [], []
    for item in labeled:
        ranked = dest_ranking(retriever.retrieve(item["q"], depth))
        rel = set(item["relevant"])
        recalls.append(len(rel & set(ranked[:k])) / len(rel))
        rr = next((1 / i for i, d in enumerate(ranked, 1) if d in rel), 0.0)
        rrs.append(rr)
    n = len(labeled) or 1
    return {f"recall@{k}": sum(recalls) / n, "mrr": sum(rrs) / n, "queries": float(len(labeled))}


def load_labeled(path: Path) -> list[dict]:
    """Read the labeled retrieval set."""
    return json.loads(path.read_text(encoding="utf-8"))
