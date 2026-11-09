"""CLI: load seed into Postgres/SQLite, and optionally Chroma + Neo4j (when URLs/passwords are configured).

Usage (from backend/): python ../scripts/ingest.py [--wikivoyage]
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

import httpx  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.db.session import create_all, make_engine, make_sessionmaker  # noqa: E402
from app.ingestion.pipeline import build_chunks, fetch_wikivoyage_extract, load_seed_into_db  # noqa: E402
from app.retrieval.embeddings import HashingEmbedder  # noqa: E402
from app.retrieval.graph import Neo4jGraph  # noqa: E402
from app.retrieval.hybrid import load_destinations  # noqa: E402
from app.retrieval.stores import ChromaDense  # noqa: E402


async def main(wikivoyage: bool) -> None:
    s = get_settings()
    dests = load_destinations()
    engine = make_engine(s.database_url)
    await create_all(engine)
    n = await load_seed_into_db(make_sessionmaker(engine), dests)
    print(f"database: {n} destinations")
    chunks = build_chunks(dests)
    if wikivoyage:
        async with httpx.AsyncClient() as client:
            for d in dests:
                c = await fetch_wikivoyage_extract(client, d.name.split(" (")[0].split(" and ")[0])
                if c:
                    chunks.append(c)
    if s.chroma_url:
        ChromaDense(HashingEmbedder(), s.chroma_url).index(chunks)
        print(f"chroma: {len(chunks)} chunks")
    if s.neo4j_uri and s.neo4j_password:
        Neo4jGraph(s.neo4j_uri, s.neo4j_password).load(dests)
        print("neo4j: graph loaded")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--wikivoyage", action="store_true", help="also fetch live Wikivoyage intros")
    asyncio.run(main(ap.parse_args().wikivoyage))
