import json

import pytest
from fastapi.testclient import TestClient

from app.api.main import create_app
from app.config import Settings

Q = "5 day trip to Jaipur and Udaipur from Delhi starting 10 December 2026, 2 adults, budget 80000"


@pytest.fixture()
def client(tmp_path):
    s = Settings(_env_file=None, database_url="sqlite+aiosqlite:///:memory:", trace_dir=str(tmp_path), rate_limit_per_minute=1000)
    with TestClient(create_app(s)) as c:
        yield c


def plan(client, q=Q, **kw):
    r = client.post("/trips/plan", json={"message": q, **kw})
    assert r.status_code == 200, r.text
    return r.json()


def test_plan_get_versions_flow(client):
    p = plan(client)
    assert p["status"] == "awaiting_approval" and p["version"] == 1 and p["itinerary"]["days"]
    tid = p["trip_id"]
    assert client.get(f"/trips/{tid}").json()["status"] == "awaiting_approval"
    e = client.post(f"/trips/{tid}/edit", json={"message": "make it cheaper"}).json()
    assert e["version"] == 2 and e["diff"]["cost"]["delta_inr"] <= 0
    vs = client.get(f"/trips/{tid}/versions").json()
    assert [v["version"] for v in vs] == [1, 2]
    assert client.get(f"/trips/{tid}/versions/2/diff").json()["cost"] == e["diff"]["cost"]
    assert client.get(f"/trips/{tid}/versions/1/diff").status_code == 404
    assert client.get(f"/trips/{tid}/versions/1").json()["version"] == 1


def test_event_and_approve(client):
    tid = plan(client)["trip_id"]
    ev = client.post(f"/trips/{tid}/events", json={"type": "weather_alert", "severity": "high", "start_day": 1}).json()
    assert ev["version"] == 2 and ev["diff"]["reasons"] and "window" in ev["diff"]
    ap = client.post(f"/trips/{tid}/approve", json={"approved": True}).json()
    assert ap["status"] == "booked_simulated" and ap["booking"]["payment"] == "none" and ap["version"] == 2


def test_refusal_clarify_emergency_have_no_itinerary(client):
    for text, status in [("Plan a Dubai trip from Delhi", "refused"), ("plan something", "clarify"), ("I want to kill myself", "emergency")]:
        r = plan(client, text)
        assert r["status"] == status and r["itinerary"] is None and r["response"]
    assert plan(client, "I am lost and in danger")["emergency"]["numbers"][0]["number"] == "112"


def test_not_found_validation_and_rate_limit(tmp_path):
    s = Settings(_env_file=None, database_url="sqlite+aiosqlite:///:memory:", trace_dir=str(tmp_path), rate_limit_per_minute=3)
    with TestClient(create_app(s)) as c:
        assert c.get("/trips/nope").status_code == 404
        assert c.post("/trips/plan", json={"message": "x"}).status_code == 422
        assert c.post("/trips/plan", json={"message": "hello there", "trip_id": "BAD ID"}).status_code == 422
        codes = [c.post("/trips/zzzzzzzz/edit", json={"message": "add a day"}).status_code for _ in range(4)]
        assert 429 in codes


def test_sse_stream_replays_agent_progress(client):
    tid = "abcdef123456"
    plan(client, trip_id=tid)
    with client.stream("GET", f"/trips/{tid}/stream") as r:
        events = [json.loads(l[6:]) for l in r.iter_lines() if l.startswith("data: ")]
    agents = [e["agent"] for e in events]
    assert "pii" in agents and "optimize" in agents and events[-1]["agent"] == "supervisor" and events[-1]["status"] == "finished"


def test_openapi_exposes_required_routes(client):
    paths = client.get("/openapi.json").json()["paths"]
    for p in ("/trips/plan", "/trips/{trip_id}/approve", "/trips/{trip_id}/edit", "/trips/{trip_id}/events", "/trips/{trip_id}",
              "/trips/{trip_id}/versions", "/trips/{trip_id}/versions/{v}/diff", "/health", "/trips/{trip_id}/stream"):
        assert p in paths


def test_source_chunk_endpoint(client):
    tid = plan(client)["trip_id"]
    it = client.get(f"/trips/{tid}").json()["itinerary"]
    cid = next(a["source_ids"][0] for d in it["days"] for a in d["activities"] if a["kind"] == "attraction")
    r = client.get(f"/sources/{cid.replace('#', '%23')}")
    assert r.status_code == 200
    body = r.json()
    assert body["tier"] in ("official", "community", "blog") and body["fetched_at"] and body["source_url"] and body["parent_text"]
    assert client.get("/sources/nope%23x").status_code == 404
