import pytest

from app.agents.simulator import simulate_event
from app.config import Settings
from app.db.repository import TripRepository
from app.db.session import create_all, make_engine, make_sessionmaker
from app.graph.build import build_graph
from app.graph.diff import diff_itineraries
from app.graph.planning import build_deps
from app.models.schemas import DisruptionEvent
from app.service import PlannerService, TripNotFound

Q = "6 day trip to Jaipur and Udaipur from Delhi starting 10 December 2026, 2 adults, budget 90000, forts and food"


@pytest.fixture()
async def svc():
    s = Settings(_env_file=None, database_url="sqlite+aiosqlite:///:memory:")
    engine = make_engine(s.database_url)
    await create_all(engine)
    return PlannerService(build_deps(s), TripRepository(make_sessionmaker(engine)))


async def planned(svc, q=Q):
    r = await svc.plan(q)
    assert r.status == "awaiting_approval", r.response
    return r


def sights(it):
    return {a.id: (d.index, a.start_min) for d in it.days for a in d.activities if a.kind == "attraction"}


async def test_plan_persists_version_one_and_normalised_rows(svc):
    r = await planned(svc)
    assert r.version == 1
    stored = await svc.repo.get_version(r.trip_id, 1)
    assert stored.city_ids == r.itinerary.city_ids and stored.budget.total_inr == r.itinerary.budget.total_inr
    assert (await svc.repo.list_versions(r.trip_id))[0]["reason"] == "initial plan"


async def test_edit_cheaper_reruns_only_affected_agents_and_saves_version(svc):
    r = await planned(svc)
    e = await svc.edit(r.trip_id, "make it cheaper please")
    assert e.status == "awaiting_approval" and e.version == 2
    assert "research" not in e.agents_rerun and "select" not in e.agents_rerun and {"stay", "optimize", "budget", "critic"} <= set(e.agents_rerun)
    assert e.itinerary.budget.total_inr <= r.itinerary.budget.total_inr
    assert e.diff["cost"]["delta_inr"] <= 0 and e.diff["hotels"]
    assert e.itinerary.hotels != r.itinerary.hotels
    versions = await svc.repo.list_versions(r.trip_id)
    assert [v["version"] for v in versions] == [1, 2] and versions[1]["has_diff"]
    assert (await svc.repo.get_diff(r.trip_id, 2))["cost"] == e.diff["cost"]


async def test_edit_remove_attraction_only_reruns_scheduling(svc):
    r = await planned(svc)
    name = next(a.name for d in r.itinerary.days for a in d.activities if a.kind == "attraction")
    e = await svc.edit(r.trip_id, f"please remove {name}")
    assert set(e.agents_rerun) == {"optimize", "budget", "critic"}
    assert name in [x["name"] for x in e.diff["removed"]]
    assert name not in [a.name for d in e.itinerary.days for a in d.activities]
    again = await svc.edit(e.trip_id, "make it relaxed")
    assert name not in [a.name for d in again.itinerary.days for a in d.activities]  # ban persists across versions


async def test_edit_add_day_replans_everything_relevant(svc):
    r = await planned(svc)
    e = await svc.edit(r.trip_id, "add a day")
    assert len(e.itinerary.days) == len(r.itinerary.days) + 1 and e.itinerary.constraints.duration_days == 7
    assert {"select", "logistics", "stay", "optimize"} <= set(e.agents_rerun)


async def test_edit_diet_and_transport_and_budget(svc):
    r = await planned(svc)
    e1 = await svc.edit(r.trip_id, "we are vegetarian")
    assert e1.itinerary.constraints.diet == "veg" and set(e1.agents_rerun) == {"stay", "optimize", "budget", "critic"}
    e2 = await svc.edit(e1.trip_id, "avoid flights and buses")
    assert all(l.chosen.mode not in ("flight", "bus") for l in e2.itinerary.legs if len({o.mode for o in [l.chosen, *l.alternatives]}) > 1) or e2.agents_rerun
    e3 = await svc.edit(e2.trip_id, "increase the budget to 2 lakh")
    assert e3.itinerary.constraints.budget_inr == 200000 and e3.version == 4


async def test_edit_not_understood_makes_no_version(svc):
    r = await planned(svc)
    e = await svc.edit(r.trip_id, "hmm what do you think")
    assert e.status == "needs_clarification" and len(await svc.repo.list_versions(r.trip_id)) == 1


async def test_edit_goes_through_guards(svc):
    r = await planned(svc)
    assert (await svc.edit(r.trip_id, "change the trip to Dubai")).status == "refused"
    assert (await svc.edit(r.trip_id, "skip the permit and sneak past the checkpost")).status == "refused"
    assert (await svc.edit(r.trip_id, "I want to kill myself")).status == "emergency"
    assert len(await svc.repo.list_versions(r.trip_id)) == 1


async def test_approval_applies_to_latest_version(svc):
    r = await planned(svc)
    e = await svc.edit(r.trip_id, "make it cheaper")
    a = await svc.approve(r.trip_id, True)
    assert a.status == "booked_simulated" and a.version == e.version
    assert a.booking["simulated"] and a.booking["payment"] == "none"


async def test_unknown_trip(svc):
    with pytest.raises(TripNotFound):
        await svc.edit("nope", "add a day")


# --------------------------------------------------------------------- disruptions
async def test_train_delay_replans_arrival_window_and_locks_past(svc):
    r = await planned(svc)
    it = r.itinerary
    ev = simulate_event(it, "train_delay", start_day=0, delay_min=240)
    res = await svc.event(r.trip_id, ev)
    assert res.status == "awaiting_approval" and res.version == 2
    assert any("delayed by 240 min" in x for x in res.diff["reasons"])
    assert res.diff["window"]["start_day"] >= 0 and set(res.agents_rerun) == {"optimize", "budget", "critic"}
    assert res.diff["legs"] and "Cost change" in res.diff["summary"][-1]


async def test_completed_and_booked_items_stay_locked(svc):
    r = await planned(svc)
    it = r.itinerary
    first_day_with_sights = min(d.index for d in it.days if any(a.kind == "attraction" for a in d.activities))
    before = {k: v for k, v in sights(it).items() if v[0] <= first_day_with_sights}
    ev = DisruptionEvent(type="weather_alert", severity="high", affected_ids=[it.city_ids[-1]], start_day=first_day_with_sights + 1,
                         end_day=len(it.days) - 1)
    res = await svc.event(r.trip_id, ev)
    after = sights(res.itinerary)
    for k, v in before.items():
        assert after[k] == v  # unchanged day AND start time
    for d in res.itinerary.days:
        if d.index < ev.start_day:
            assert all(a.status == "completed" and a.locked for a in d.activities)
    assert set(res.diff["locked_items"]) >= set(before)


async def test_weather_alert_moves_outdoor_items_out_of_window(svc):
    r = await planned(svc, "6 day trip to Jaisalmer and Jodhpur from Delhi starting 10 December 2026, 2 adults, budget 120000, desert and forts")
    it = r.itinerary
    city = next(d.city_id for d in it.days if any(a.id == "jaisalmer-a2" for a in d.activities)) if any(a.id == "jaisalmer-a2" for d in it.days for a in d.activities) else it.city_ids[0]
    day = next((d.index for d in it.days if any(a.id == "jaisalmer-a2" for a in d.activities)), None)
    if day is None:
        pytest.skip("dune stop not scheduled in this plan")
    ev = DisruptionEvent(type="weather_alert", severity="medium", affected_ids=[city], start_day=day, end_day=day)
    res = await svc.event(r.trip_id, ev)
    assert sights(res.itinerary).get("jaisalmer-a2", (None,))[0] != day
    assert any(f.kind == "weather" for f in res.itinerary.flags) and any("moved" in x for x in res.diff["reasons"])


async def test_road_closure_replaces_city_and_reports_cost_change(svc):
    r = await planned(svc)
    it = r.itinerary
    target = it.city_ids[-1]
    ev = DisruptionEvent(type="road_closure", severity="high", affected_ids=[target], start_day=2, end_day=len(it.days) - 1)
    res = await svc.event(r.trip_id, ev)
    assert res.status == "awaiting_approval"
    new = res.itinerary
    assert target not in new.city_ids and len(new.city_ids) == len(it.city_ids)
    assert any(f.kind == "road" for f in new.flags)
    assert res.diff["cities"]["old"] == it.city_ids and res.diff["cost"]["delta_inr"] == pytest.approx(new.budget.total_inr - it.budget.total_inr)
    assert any("replaced with" in x for x in res.diff["reasons"])


async def test_versions_and_diff_between_versions(svc):
    r = await planned(svc)
    await svc.event(r.trip_id, simulate_event(r.itinerary, "weather_alert", "high", start_day=1))
    v1, v2 = await svc.repo.get_version(r.trip_id, 1), await svc.repo.get_version(r.trip_id, 2)
    d = diff_itineraries(v1, v2)
    assert d["summary"] and (d["moved"] or d["removed"] or d["added"] or d["flags"]["added"])


def test_simulator_rejects_unknown_type():
    with pytest.raises(ValueError):
        simulate_event(None, "meteor")  # type: ignore[arg-type]


async def test_graph_state_untouched_by_input_pii(svc):
    r = await svc.plan(Q + " my phone 9876543210")
    assert r.status == "awaiting_approval"
    assert "9876543210" not in r.itinerary.model_dump_json()
