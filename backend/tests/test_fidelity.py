"""Ask-before-planning (human in the loop) and the request-vs-plan fidelity report."""
import pytest

from app.agents.preference import travellers_stated
from app.config import Settings
from app.db.repository import TripRepository
from app.db.session import create_all, make_engine, make_sessionmaker
from app.graph.planning import build_deps
from app.service import PlannerService

FULL = "5 day trip to Jaipur and Udaipur from Delhi starting 10 December 2026, 2 adults, budget 90000, vegetarian, relaxed, forts and food"


@pytest.fixture()
async def svc():
    s = Settings(_env_file=None, database_url="sqlite+aiosqlite:///:memory:", require_trip_details=True)
    engine = make_engine(s.database_url)
    await create_all(engine)
    return PlannerService(build_deps(s), TripRepository(make_sessionmaker(engine)))


def test_travellers_stated_uses_word_boundaries():
    assert not travellers_stated("trip in august to the museum bus")  # 'us' / 'we' inside other words
    assert travellers_stated("we want to go") and travellers_stated("2 adults") and travellers_stated("with my parents")


async def test_answer_completes_the_original_request(svc):
    r1 = await svc.plan("trip to jaipur and udaipur, forts, vegetarian", "t1")
    assert r1.status == "clarify" and r1.itinerary is None
    for need in ("starting from", "how many days", "who is travelling"):
        assert need in r1.response
    r2 = await svc.plan("from Delhi, 4 days, 2 adults", "t1")
    assert r2.status == "awaiting_approval"
    c = r2.itinerary.constraints
    assert (c.origin, c.duration_days, c.travellers.adults, c.diet) == ("Delhi", 4, 2, "veg")  # the first message was not forgotten
    assert "Jaipur" in [x for x in (c.destination, *c.also_visit)]


async def test_bare_answers_are_understood(svc):
    await svc.plan("4 days Jaipur, 2 adults", "t2")
    r = await svc.plan("Mumbai", "t2")
    assert r.status == "awaiting_approval" and r.itinerary.constraints.origin == "Mumbai"


async def test_still_missing_keeps_asking_only_for_what_is_left(svc):
    await svc.plan("trip to jaipur", "t3")
    r = await svc.plan("from Delhi", "t3")
    assert r.status == "clarify" and "how many days" in r.response and "starting from" not in r.response


async def test_plan_matches_every_stated_requirement(svc):
    it = (await svc.plan(FULL)).itinerary
    by = {c.field: c for c in it.request_check}
    assert it.constraints.explicit  # only stated fields are held to account
    for f in ("destination", "origin", "duration", "start_date", "budget", "travellers", "diet", "pace", "interests"):
        assert by[f].status == "met", (f, by[f])
    assert by["budget"].requested == "₹90,000" and len(it.days) == 5


async def test_unstated_fields_are_reported_as_assumed_not_enforced(svc):
    it = (await svc.plan("4 days Jaipur from Delhi, 2 adults")).itinerary
    by = {c.field: c for c in it.request_check}
    assert by["budget"].status == "assumed" and by["start_date"].status == "assumed"
    assert "diet" not in by and "pace" not in by


async def test_unmet_budget_is_reported_honestly(svc):
    it = (await svc.plan("4 days Jaipur Jodhpur from Delhi starting 15 December 2026, 2 adults, budget 6000")).itinerary
    b = next(c for c in it.request_check if c.field == "budget")
    assert b.status == "unmet" and "Over by" in b.note


async def test_edit_refreshes_the_report(svc):
    r = await svc.plan(FULL)
    e = await svc.edit(r.trip_id, "add a day")
    d = next(c for c in e.itinerary.request_check if c.field == "duration")
    assert d.delivered == f"{len(e.itinerary.days)} days"
