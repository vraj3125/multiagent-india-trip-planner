"""Version delete (archive/restore), approved-trip records, trip list and in-place DB upgrade."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.api.main import create_app
from app.config import Settings
from app.db.repository import TripRepository, VersionError
from app.db.session import create_all, make_engine, make_sessionmaker
from app.graph.planning import build_deps
from app.service import PlannerService

Q = "5 day trip to Jaipur and Udaipur from Delhi starting 10 December 2026, 2 adults, budget 90000, forts and food"


@pytest.fixture()
async def svc():
    s = Settings(_env_file=None, database_url="sqlite+aiosqlite:///:memory:")
    engine = make_engine(s.database_url)
    await create_all(engine)
    return PlannerService(build_deps(s), TripRepository(make_sessionmaker(engine)))


async def three_versions(svc):
    r = await svc.plan(Q)
    await svc.edit(r.trip_id, "make it cheaper")
    await svc.edit(r.trip_id, "add a day")
    return r.trip_id


async def test_delete_moves_version_to_history_and_keeps_it_readable(svc):
    tid = await three_versions(svc)
    vs = await svc.archive_version(tid, 2)
    by = {v["version"]: v for v in vs}
    assert by[2]["archived"] and by[2]["archived_at"] and not by[1]["archived"] and not by[3]["archived"]
    assert (await svc.repo.get_version(tid, 2)).version == 2  # still readable as history
    assert [v["version"] for v in await svc.repo.list_versions(tid, include_archived=False)] == [1, 3]


async def test_deleting_latest_makes_previous_active_current_and_numbers_are_not_reused(svc):
    tid = await three_versions(svc)
    await svc.archive_version(tid, 3)
    assert (await svc.repo.get_version(tid)).version == 2
    assert (await svc.repo.get_trip(tid)).current_version == 2
    e = await svc.edit(tid, "make it relaxed")
    assert e.version == 4  # 3 stays reserved for the archived one
    assert e.diff["cost"]  # diff is against the active predecessor (v2)


async def test_restore_brings_version_back(svc):
    tid = await three_versions(svc)
    await svc.archive_version(tid, 2)
    vs = await svc.restore_version(tid, 2)
    assert not next(v for v in vs if v["version"] == 2)["archived"]


async def test_cannot_delete_last_active_or_approved_version(svc):
    r = await svc.plan(Q)
    with pytest.raises(VersionError, match="at least one"):
        await svc.archive_version(r.trip_id, 1)
    e = await svc.edit(r.trip_id, "make it cheaper")
    await svc.approve(r.trip_id)
    with pytest.raises(VersionError, match="approved"):
        await svc.archive_version(r.trip_id, e.version)
    await svc.archive_version(r.trip_id, 1)  # the older, unapproved one can go


async def test_approval_is_recorded_with_booking_and_listed(svc):
    r = await svc.plan(Q)
    a = await svc.approve(r.trip_id)
    assert a.status == "booked_simulated" and a.booking["simulated"]
    trip = await svc.repo.get_trip(r.trip_id)
    assert trip.approved_version == 1 and trip.approved_at and trip.booking["payment"] == "none"
    again = await svc.approve(r.trip_id)  # idempotent
    assert again.booking == trip.booking
    rows = await svc.repo.list_trips()
    row = next(x for x in rows if x["trip_id"] == r.trip_id)
    assert row["status"] == "booked_simulated" and row["approved_version"] == 1 and row["cities"][:2] == ["Jaipur", "Udaipur"] and row["total_inr"] > 0


async def test_editing_after_approval_keeps_approved_version_and_needs_reapproval(svc):
    r = await svc.plan(Q)
    await svc.approve(r.trip_id)
    e = await svc.edit(r.trip_id, "add a day")
    assert e.status == "awaiting_approval"
    trip = await svc.repo.get_trip(r.trip_id)
    assert trip.approved_version == 1 and trip.status == "awaiting_approval"
    a = await svc.approve(r.trip_id)
    assert a.version == 2 and (await svc.repo.get_trip(r.trip_id)).approved_version == 2


async def test_approve_after_deleting_latest_books_the_current_active_version(svc):
    tid = await three_versions(svc)
    await svc.archive_version(tid, 3)
    a = await svc.approve(tid)
    assert a.version == 2 and (await svc.repo.get_trip(tid)).approved_version == 2


async def test_existing_database_without_new_columns_is_upgraded_in_place(tmp_path):
    url = f"sqlite+aiosqlite:///{tmp_path / 'old.db'}"
    engine = make_engine(url)
    async with engine.begin() as c:
        await c.execute(text("CREATE TABLE trips (id VARCHAR(32) PRIMARY KEY, user_id INTEGER, status VARCHAR(24), constraints JSON, current_version INTEGER, created_at TIMESTAMP)"))
        await c.execute(text("CREATE TABLE itineraries (id INTEGER PRIMARY KEY, trip_id VARCHAR(32), version INTEGER, reason VARCHAR(200), snapshot JSON, diff JSON, created_at TIMESTAMP)"))
        await c.execute(text("INSERT INTO trips (id, status, constraints, current_version) VALUES ('old1', 'awaiting_approval', '{}', 1)"))
    await create_all(engine)
    async with engine.connect() as c:
        cols = {r[1] for r in (await c.execute(text("PRAGMA table_info(itineraries)"))).fetchall()}
        tcols = {r[1] for r in (await c.execute(text("PRAGMA table_info(trips)"))).fetchall()}
    assert {"archived", "archived_at"} <= cols and {"approved_version", "approved_at", "booking"} <= tcols
    await create_all(engine)  # idempotent
    await engine.dispose()


# ------------------------------------------------------------------ API
@pytest.fixture()
def client(tmp_path):
    s = Settings(_env_file=None, database_url="sqlite+aiosqlite:///:memory:", trace_dir=str(tmp_path), rate_limit_per_minute=1000)
    with TestClient(create_app(s)) as c:
        yield c


def test_api_delete_restore_and_trip_list(client):
    tid = client.post("/trips/plan", json={"message": Q}).json()["trip_id"]
    client.post(f"/trips/{tid}/edit", json={"message": "make it cheaper"})
    assert client.delete(f"/trips/{tid}/versions/1").status_code == 200
    vs = client.get(f"/trips/{tid}/versions").json()
    assert vs[0]["archived"] is True and vs[1]["archived"] is False
    assert client.delete(f"/trips/{tid}/versions/2").status_code == 409  # last active version
    assert client.post(f"/trips/{tid}/versions/1/restore").status_code == 200
    assert client.delete(f"/trips/{tid}/versions/9").status_code == 404

    ap = client.post(f"/trips/{tid}/approve", json={"approved": True}).json()
    assert ap["status"] == "booked_simulated"
    assert client.delete(f"/trips/{tid}/versions/2").status_code == 409  # approved
    full = client.get(f"/trips/{tid}").json()
    assert full["approved_version"] == 2 and full["booking"]["simulated"] and full["approved_at"]
    trips = client.get("/trips").json()
    row = next(t for t in trips if t["trip_id"] == tid)
    assert row["status"] == "booked_simulated" and row["approved_version"] == 2 and row["cities"]


# ------------------------------------------------------------------ permanent delete
async def test_purge_removes_a_history_version_for_good(svc):
    tid = await three_versions(svc)
    await svc.archive_version(tid, 2)
    vs = await svc.purge_version(tid, 2)
    assert [v["version"] for v in vs] == [1, 3]  # gone from active list AND from history
    assert await svc.repo.get_version(tid, 2) is None
    assert await svc.repo.get_diff(tid, 2) is None
    e = await svc.edit(tid, "make it relaxed")
    assert e.version == 4  # numbers are still never reused


async def test_purge_requires_history_first_and_never_touches_approved(svc):
    tid = await three_versions(svc)
    with pytest.raises(VersionError, match="history first"):
        await svc.purge_version(tid, 2)  # still active
    await svc.approve(tid)
    with pytest.raises(VersionError):
        await svc.purge_version(tid, 3)  # approved (and not archived)
    with pytest.raises(KeyError):
        await svc.purge_version(tid, 99)


async def test_purge_cleans_dependent_rows(svc):
    from sqlalchemy import func, select
    from app.db import tables as t
    tid = await three_versions(svc)
    await svc.archive_version(tid, 2)
    async with svc.repo._sm() as s:
        before = (await s.execute(select(func.count()).select_from(t.ItineraryDay))).scalar()
    await svc.purge_version(tid, 2)
    async with svc.repo._sm() as s:
        after_days = (await s.execute(select(func.count()).select_from(t.ItineraryDay))).scalar()
        reports = (await s.execute(select(func.count()).select_from(t.ValidationReport).where(t.ValidationReport.trip_id == tid, t.ValidationReport.version == 2))).scalar()
    assert after_days < before and reports == 0


def test_api_purge(client):
    tid = client.post("/trips/plan", json={"message": Q}).json()["trip_id"]
    client.post(f"/trips/{tid}/edit", json={"message": "make it cheaper"})
    assert client.delete(f"/trips/{tid}/versions/1/permanent").status_code == 409  # not in history yet
    client.delete(f"/trips/{tid}/versions/1")
    r = client.delete(f"/trips/{tid}/versions/1/permanent")
    assert r.status_code == 200 and [v["version"] for v in r.json()] == [2]
    assert client.get(f"/trips/{tid}/versions/1").status_code == 404
    assert client.delete(f"/trips/{tid}/versions/1/permanent").status_code == 404
