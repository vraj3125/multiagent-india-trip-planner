"""Dense vector stores: in-memory (default, offline) and ChromaDB (docker-compose)."""
from __future__ import annotations

from typing import Protocol

import numpy as np

from app.models.schemas import Chunk
from app.retrieval.embeddings import Embedder


class DenseStore(Protocol):
    """Dense retrieval backend."""

    def index(self, chunks: list[Chunk]) -> None: ...

    def search(self, query: str, k: int) -> list[tuple[str, float]]: ...


class InMemoryDense:
    """Cosine search over a NumPy matrix."""

    def __init__(self, embedder: Embedder) -> None:
        self._emb = embedder
        self._ids: list[str] = []
        self._mat = np.zeros((0, 0), dtype=np.float32)

    def index(self, chunks: list[Chunk]) -> None:
        """(Re)build the index from ``chunks``."""
        self._ids = [c.id for c in chunks]
        self._mat = self._emb.embed([c.text for c in chunks])

    def search(self, query: str, k: int) -> list[tuple[str, float]]:
        """Return top-k (chunk_id, cosine) pairs."""
        if not self._ids:
            return []
        sims = self._mat @ self._emb.embed([query])[0]
        top = np.argsort(-sims)[:k]
        return [(self._ids[i], float(sims[i])) for i in top]


class ChromaDense:
    """ChromaDB collection (HTTP client) with embeddings supplied by our ``Embedder``."""

    def __init__(self, embedder: Embedder, url: str, collection: str = "bharatvoyage") -> None:
        import chromadb
        from urllib.parse import urlparse

        u = urlparse(url)
        self._client = chromadb.HttpClient(host=u.hostname or "localhost", port=u.port or 8000)
        self._col = self._client.get_or_create_collection(collection, metadata={"hnsw:space": "cosine"})
        self._emb = embedder

    def index(self, chunks: list[Chunk]) -> None:
        """Upsert chunks with scalar metadata only (Chroma restriction)."""
        meta = [{k: v for k, v in c.metadata.items() if isinstance(v, (str, int, float, bool))} for c in chunks]
        self._col.upsert(ids=[c.id for c in chunks], documents=[c.text for c in chunks],
                         embeddings=self._emb.embed([c.text for c in chunks]).tolist(), metadatas=meta)

    def search(self, query: str, k: int) -> list[tuple[str, float]]:
        """Return top-k (chunk_id, similarity) pairs."""
        res = self._col.query(query_embeddings=self._emb.embed([query]).tolist(), n_results=k)
        return [(i, 1.0 - d) for i, d in zip(res["ids"][0], res["distances"][0])]
