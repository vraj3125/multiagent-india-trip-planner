"""Embedders. ``HashingEmbedder`` is deterministic and offline; ``SentenceTransformerEmbedder`` is the real model."""
from __future__ import annotations

import hashlib
from typing import Protocol

import numpy as np

from app.retrieval.text import tokenize


class Embedder(Protocol):
    """Maps texts to L2-normalised vectors."""

    def embed(self, texts: list[str]) -> np.ndarray: ...


class HashingEmbedder:
    """Signed feature hashing over unigrams and bigrams. Deterministic, no downloads."""

    def __init__(self, dim: int = 512) -> None:
        self.dim = dim

    def embed(self, texts: list[str]) -> np.ndarray:
        """Embed ``texts`` into a (n, dim) float32 matrix."""
        out = np.zeros((len(texts), self.dim), dtype=np.float32)
        for i, t in enumerate(texts):
            toks = tokenize(t)
            grams = toks + [f"{a}_{b}" for a, b in zip(toks, toks[1:])]
            for g in grams:
                h = int.from_bytes(hashlib.md5(g.encode()).digest()[:8], "little")
                out[i, h % self.dim] += 1.0 if (h >> 63) & 1 else -1.0
        norms = np.linalg.norm(out, axis=1, keepdims=True)
        return out / np.where(norms == 0, 1, norms)


class SentenceTransformerEmbedder:
    """Wraps a sentence-transformers model (downloaded from Hugging Face on first use)."""

    def __init__(self, model_name: str) -> None:
        from sentence_transformers import SentenceTransformer

        self._model = SentenceTransformer(model_name)

    def embed(self, texts: list[str]) -> np.ndarray:
        """Embed ``texts`` with normalisation."""
        return np.asarray(self._model.encode(texts, normalize_embeddings=True), dtype=np.float32)
