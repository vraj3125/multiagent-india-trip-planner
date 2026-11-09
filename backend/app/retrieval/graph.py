"""Knowledge graph expansion. In-memory implementation mirrors the Neo4j schema; ``Neo4jGraph`` loads/queries the real one.

The graph never supplies distances for routing (ORS does); NEAR is only a retrieval hint.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime

from app.models.schemas import Destination, utcnow
from app.retrieval.text import haversine_km

NEAR_KM = 150.0


class InMemoryGraph:
    """Adjacency maps for LOCATED_IN, NEAR, FAMOUS_FOR/OFFERS_ACTIVITY, REQUIRES_PERMIT, BEST_VISITED_DURING."""

    def __init__(self, destinations: list[Destination]) -> None:
        self._dest = {d.id: d for d in destinations}
        self.by_tag: dict[str, set[str]] = defaultdict(set)
        self.near: dict[str, set[str]] = defaultdict(set)
        self.same_state: dict[str, set[str]] = defaultdict(set)
        for d in destinations:
            for t in d.categories + [t for a in d.attractions for t in a.tags]:
                self.by_tag[t].add(d.id)
            for o in destinations:
                if o.id == d.id:
                    continue
                if o.state == d.state:
                    self.same_state[d.id].add(o.id)
                if haversine_km(d.lat, d.lon, o.lat, o.lon) <= NEAR_KM:
                    self.near[d.id].add(o.id)

    def search(self, entities: list[str], tags: list[str], limit: int = 20) -> list[tuple[str, float]]:
        """Rank destinations by tag overlap, boosted for entity neighbours (NEAR) and entity state."""
        scores: dict[str, float] = defaultdict(float)
        for t in tags:
            for did in self.by_tag.get(t, ()):
                scores[did] += 1.0
        for e in entities:
            scores[e] += 3.0
            for n in self.near.get(e, ()):
                scores[n] += 1.0
            for s in self.same_state.get(e, ()):
                scores[s] += 0.5
        return sorted(scores.items(), key=lambda kv: -kv[1])[:limit]


class Neo4jGraph:
    """Neo4j-backed graph using the documented node/relationship vocabulary."""

    def __init__(self, uri: str, password: str, user: str = "neo4j") -> None:
        from neo4j import GraphDatabase

        self._driver = GraphDatabase.driver(uri, auth=(user, password))

    def load(self, destinations: list[Destination], verified_at: datetime | None = None) -> None:
        """MERGE States, Destinations, Attractions, Permits, Seasons and Activities with source/verified_at."""
        ts = (verified_at or utcnow()).isoformat()
        with self._driver.session() as s:
            for d in destinations:
                s.run(
                    "MERGE (st:State {name:$state}) MERGE (d:Destination {id:$id}) "
                    "SET d.name=$name, d.lat=$lat, d.lon=$lon, d.source=$src, d.verified_at=$ts "
                    "MERGE (d)-[r:LOCATED_IN]->(st) SET r.source=$src, r.verified_at=$ts",
                    state=d.state, id=d.id, name=d.name, lat=d.lat, lon=d.lon, src=d.source_url, ts=ts)
                for a in d.attractions:
                    s.run("MATCH (d:Destination {id:$d}) MERGE (a:Attraction {id:$id}) SET a.name=$n "
                          "MERGE (d)-[r:HAS_ATTRACTION]->(a) SET r.source=$src, r.verified_at=$ts",
                          d=d.id, id=a.id, n=a.name, src=d.source_url, ts=ts)
                for t in d.categories:
                    s.run("MATCH (d:Destination {id:$d}) MERGE (x:Activity {name:$t}) "
                          "MERGE (d)-[r:OFFERS_ACTIVITY]->(x) SET r.source=$src, r.verified_at=$ts",
                          d=d.id, t=t, src=d.source_url, ts=ts)
                for m in d.best_months:
                    s.run("MATCH (d:Destination {id:$d}) MERGE (x:Season {month:$m}) "
                          "MERGE (d)-[r:BEST_VISITED_DURING]->(x) SET r.source=$src, r.verified_at=$ts",
                          d=d.id, m=m, src=d.source_url, ts=ts)
                if d.permit:
                    s.run("MATCH (d:Destination {id:$d}) MERGE (p:Permit {name:$n}) "
                          "MERGE (d)-[r:REQUIRES_PERMIT]->(p) SET r.source=$src, r.verified_at=$ts",
                          d=d.id, n=d.permit.name, src=d.permit.source_url, ts=ts)
            s.run("MATCH (a:Destination),(b:Destination) WHERE a.id<b.id AND "
                  "point.distance(point({latitude:a.lat,longitude:a.lon}),point({latitude:b.lat,longitude:b.lon}))<$m "
                  "MERGE (a)-[r:NEAR]->(b) SET r.source='derived', r.verified_at=$ts", m=NEAR_KM * 1000, ts=ts)

    def search(self, entities: list[str], tags: list[str], limit: int = 20) -> list[tuple[str, float]]:
        """Same contract as ``InMemoryGraph.search`` expressed in Cypher."""
        with self._driver.session() as s:
            rows = s.run(
                "OPTIONAL MATCH (d:Destination)-[:OFFERS_ACTIVITY]->(x:Activity) WHERE x.name IN $tags "
                "WITH d, count(x) AS t WHERE d IS NOT NULL "
                "OPTIONAL MATCH (d)-[:NEAR]-(e:Destination) WHERE e.id IN $ents "
                "RETURN d.id AS id, t + 3*coalesce(count(e),0) + CASE WHEN d.id IN $ents THEN 3 ELSE 0 END AS score "
                "ORDER BY score DESC LIMIT $limit", tags=tags, ents=entities, limit=limit)
            return [(r["id"], float(r["score"])) for r in rows]
