"""Ingestion: seed JSON -> Postgres rows, Chroma vectors and Neo4j graph; Wikivoyage/Overpass enrichment helpers."""
from __future__ import annotations

import logging
from datetime import datetime

import httpx
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db import tables as t
from app.models.schemas import Chunk, Destination, utcnow
from app.retrieval.chunking import chunk_destination

log = logging.getLogger(__name__)
WIKIVOYAGE_API = "https://en.wikivoyage.org/w/api.php"
OVERPASS_URL = "https://overpass-api.de/api/interpreter"
USER_AGENT = "BharatVoyage/0.1 (portfolio project)"


async def load_seed_into_db(sm: async_sessionmaker[AsyncSession], destinations: list[Destination]) -> int:
    """Upsert destinations and attractions. Returns number of destinations written."""
    async with sm() as s:
        for d in destinations:
            data = d.model_dump(mode="json", exclude={"attractions"})
            s.add(await s.merge(t.Destination(id=d.id, name=d.name, state=d.state, region=d.region, lat=d.lat, lon=d.lon,
                                              altitude_m=d.altitude_m, data=data, needs_verification=d.needs_verification)))
            for a in d.attractions:
                s.add(await s.merge(t.Attraction(id=a.id, destination_id=d.id, name=a.name, lat=a.lat, lon=a.lon,
                                                 category=a.category, data=a.model_dump(mode="json"))))
        await s.commit()
    return len(destinations)


def build_chunks(destinations: list[Destination], fetched_at: datetime | None = None) -> list[Chunk]:
    """All child chunks for the corpus."""
    return [k for d in destinations for k in chunk_destination(d, fetched_at)[1]]


async def fetch_wikivoyage_extract(client: httpx.AsyncClient, title: str) -> Chunk | None:
    """Fetch the plain-text intro of a Wikivoyage page as a community-tier chunk (None if missing)."""
    r = await client.get(WIKIVOYAGE_API, params={"action": "query", "prop": "extracts", "exintro": 1, "explaintext": 1,
                                                  "titles": title, "format": "json", "redirects": 1},
                         headers={"User-Agent": USER_AGENT}, timeout=20)
    r.raise_for_status()
    pages = r.json().get("query", {}).get("pages", {})
    page = next(iter(pages.values()), {})
    text = (page.get("extract") or "").strip()
    if not text or "missing" in page:
        return None
    slug = title.replace(" ", "_")
    return Chunk(id=f"wv:{slug}", text=text[:1200], metadata={
        "city": title, "category": "overview", "source_url": f"https://en.wikivoyage.org/wiki/{slug}",
        "source_tier": "community", "fetched_at": utcnow().isoformat(), "ttl_days": 30, "destination_id": slug.lower()})


async def fetch_overpass_pois(client: httpx.AsyncClient, lat: float, lon: float, radius_m: int = 3000) -> list[dict]:
    """Tourist POIs (name, lat, lon, kind) near a point via the Overpass API. Returns [] on empty result."""
    q = f'[out:json][timeout:25];nwr(around:{radius_m},{lat},{lon})["tourism"~"attraction|museum|viewpoint"]["name"];out center 30;'
    r = await client.post(OVERPASS_URL, data={"data": q}, headers={"User-Agent": USER_AGENT}, timeout=40)
    r.raise_for_status()
    out = []
    for el in r.json().get("elements", []):
        c = el.get("center") or el
        if "lat" in c:
            out.append({"name": el["tags"]["name"], "lat": c["lat"], "lon": c["lon"], "kind": el["tags"].get("tourism")})
    return out
