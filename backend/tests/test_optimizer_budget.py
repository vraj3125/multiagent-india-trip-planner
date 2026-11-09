from datetime import date

import pytest

from app.budget.calculator import compute_budget, leg_cost, suggest_swaps
from app.models.schemas import Activity, Constraints, Day, Hotel, Leg, Prov, Travellers, TransportOption
from app.optimizer.cpsat import Candidate, DayWindow, naive_schedule, optimize


def cand(i, dur=60, score=1.0, **kw):
    return Candidate(i, i, "c", 0, 0, dur, score, **kw)


def day(i=0, start=540, end=1080, **kw):
    return DayWindow(i, date(2026, 12, 7) if i == 0 else date(2026, 12, 7 + i), "c", start, end, **kw)


def trav(a, b):
    return 30


def flat(res):
    return [p for lst in res.placed.values() for p in lst]


def test_respects_opening_hours():
    r = optimize([day()], [cand("x", 60, open_min=600, close_min=720)], trav)
    p = flat(r)[0]
    assert p.start_min >= 600 and p.end_min <= 720


def test_item_that_cannot_fit_is_dropped_with_reason():
    r = optimize([day()], [cand("x", 120, open_min=600, close_min=660)], trav)
    assert r.feasible and not flat(r) and r.dropped[0][0] == "x"


def test_travel_time_separates_stops():
    r = optimize([day(end=900)], [cand("a", 60, 5), cand("b", 60, 5)], lambda a, b: 90)
    ps = sorted(flat(r), key=lambda p: p.start_min)
    assert len(ps) == 2 and ps[1].start_min >= ps[0].end_min + 90


def test_lunch_break_is_free_of_activities():
    cs = [cand(f"i{k}", 90, 3) for k in range(5)]
    r = optimize([day(end=1080, max_items=5)], cs, trav)
    lunch = r.lunch[0]
    for p in flat(r):
        assert p.end_min <= lunch or p.start_min >= lunch + 60


def test_max_items_cap_and_score_maximisation():
    cs = [cand("lo", 60, 1), cand("hi", 60, 9), cand("mid", 60, 5)]
    r = optimize([day(max_items=2)], cs, trav)
    assert {p.candidate.id for p in flat(r)} == {"hi", "mid"}


def test_effort_cap_filters():
    r = optimize([day()], [cand("hard", 60, 9, effort="high")], trav, max_effort="low")
    assert not flat(r) and "effort" in r.dropped[0][1]


def test_acclimatization_day_effort_override():
    r = optimize([day(max_items=1, max_effort="low")], [cand("hard", 60, 9, effort="high"), cand("easy", 60, 1, effort="low")], trav)
    assert [p.candidate.id for p in flat(r)] == ["easy"]


def test_closed_weekday_respected():
    d = day()  # 2026-12-07 is a Monday (weekday 0)
    r = optimize([d], [cand("x", 60, closed_weekdays=(0,))], trav)
    assert not flat(r)


def test_budget_cap_on_entry_fees():
    cs = [cand("a", 60, 9, fee_inr=500), cand("b", 60, 8, fee_inr=500)]
    r = optimize([day()], cs, trav, budget_cap_inr=600, travellers=1)
    assert len(flat(r)) == 1


def test_locked_item_kept_in_place():
    cs = [cand("lock", 60, 0.1, locked_day=0, locked_start=600), cand("a", 60, 9), cand("b", 60, 9)]
    r = optimize([day(max_items=3)], cs, trav)
    lock = next(p for p in flat(r) if p.candidate.id == "lock")
    assert lock.start_min == 600
    for p in flat(r):
        if p is not lock:
            assert p.end_min + 30 <= 600 or p.start_min >= 600 + 60 + 30


def test_infeasible_reason_for_conflicting_locks():
    cs = [cand("a", 60, locked_day=0, locked_start=600), cand("b", 60, locked_day=0, locked_start=620)]
    r = optimize([day(max_items=3)], cs, trav)
    assert not r.feasible and "overlap" in r.reason


def test_infeasible_reason_for_lock_outside_hours():
    r = optimize([day()], [cand("a", 60, open_min=600, close_min=700, locked_day=0, locked_start=900)], trav)
    assert not r.feasible and "'a'" in r.reason


def test_transit_only_day_gets_nothing():
    r = optimize([day(transit_only=True)], [cand("a")], trav)
    assert not flat(r)


def test_naive_baseline_ignores_hours():
    r = naive_schedule([day()], [cand("x", 60, open_min=1000, close_min=1100)])
    assert flat(r)[0].start_min == 540  # violates the opening hour: that is the ablation point


# --------------------------------------------------------------------- budget
def hotel(price, gst, city="c"):
    return Hotel(id="h", destination_id=city, name="H", price_per_night_inr=price, gst_pct=gst, lat=0, lon=0)


def leg(mode="train", price=1000):
    o = TransportOption(mode=mode, from_id="a", to_id="b", label="L", depart_min=0, duration_min=60, price_inr=price)
    return Leg(from_id="a", to_id="b", day_index=0, chosen=o)


def days(n, city="c"):
    return [Day(index=i, city_id=city, activities=[Activity(id=f"a{i}", name="x", kind="attraction", start_min=0, end_min=1, cost_inr=100)]) for i in range(n)]


def test_budget_gst_and_totals():
    c = Constraints(travellers=Travellers(adults=2), budget_inr=100000)
    bd = compute_budget(c, days(3), [leg("train", 1000)], {"c": hotel(4000, 5)})
    lines = {l.category: l.amount_inr for l in bd.lines}
    assert lines["stay"] == 4000 * 2 * 1 and lines["gst"] == pytest.approx(4000 * 0.05 * 2)  # 2 nights, 1 room
    assert lines["transport"] == 2000 and lines["activities"] == 300
    assert bd.total_inr == pytest.approx(sum(lines.values())) and bd.per_person_inr == pytest.approx(bd.total_inr / 2)
    assert bd.overrun_inr == 0 and all("as of" in l.note for l in bd.lines)


def test_budget_taxi_is_per_vehicle():
    c = Constraints(travellers=Travellers(adults=4))
    assert leg_cost(leg("road", 3000), 4) == 3000 and leg_cost(leg("train", 1000), 4) == 4000


def test_budget_overrun_and_swaps():
    c = Constraints(budget_inr=1000)
    cheap = TransportOption(mode="bus", from_id="a", to_id="b", label="B", depart_min=0, duration_min=60, price_inr=100)
    lg = leg("flight", 5000)
    lg.alternatives = [cheap]
    h_cheap, h = hotel(1000, 5), hotel(8000, 18)
    bd = compute_budget(c, days(2), [lg], {"c": h})
    assert bd.overrun_inr > 0
    s = suggest_swaps(bd, [lg], {"c": h}, {"c": [h_cheap, h]}, 2)
    assert any("flight to bus" in x for x in s) and any("per night" in x for x in s)
