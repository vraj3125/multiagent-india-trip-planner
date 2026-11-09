from datetime import date

import pytest

from app.agents.logistics import LogisticsAgent
from app.agents.safety import SafetyAgent
from app.agents.stay import StayAgent, constraint_fit, tier_for
from app.config import Settings
from app.integrations import factory
from app.integrations.base import WeatherAlert
from app.integrations.mock.providers import MockAlerts
from app.integrations.real import clients
from app.models.schemas import Constraints, Travellers
from app.optimizer.rules import limits_for, sleeping_altitude_violations
from app.retrieval.hybrid import load_destinations

DESTS = load_destinations()
BY = {d.id: d for d in DESTS}


@pytest.fixture()
def integ():
    return factory.build_integrations(Settings(_env_file=None, routing_mode="mock", weather_mode="mock", weather_alerts_mode="mock"), DESTS)


def test_missing_keys_fall_back_to_mock(caplog):
    i = factory.build_integrations(Settings(_env_file=None, routing_mode="real", weather_alerts_mode="real"), DESTS)
    assert i.modes["routing"] == "mock" and i.modes["weather_alerts"] == "mock"
    assert "falling back" in caplog.text


async def test_mock_routing_is_deterministic_and_hill_slower(integ):
    pts = [(26.9, 75.8), (26.2, 73.0)]
    a = await integ.routing.matrix(pts)
    b = await integ.routing.matrix(pts)
    h = await integ.routing.matrix(pts, hill=True)
    assert a == b and h.durations_min[0][1] > a.durations_min[0][1] and a.distances_km[0][0] == 0


async def test_mock_transport_deterministic_and_estimated(integ):
    t1 = await integ.trains.search("origin:delhi", "jaipur", None)
    t2 = await integ.trains.search("origin:delhi", "jaipur", None)
    assert t1 == t2 and len(t1) == 3
    assert all(o.prov.provenance.value == "ESTIMATED" for o in t1)
    assert await integ.trains.search("origin:delhi", "leh", None) == []  # no railhead


async def test_open_meteo_parsing(monkeypatch):
    async def fake(method, url, **kw):
        return {"daily": {"time": ["2026-12-01"], "temperature_2m_max": [20.5], "temperature_2m_min": [8.0],
                          "precipitation_sum": [1.2], "wind_speed_10m_max": [12.0]}}
    monkeypatch.setattr(clients, "_request", fake)
    w = await clients.OpenMeteoWeather("https://api.open-meteo.com").forecast(26.9, 75.8, date(2026, 12, 1), date(2026, 12, 1))
    assert w[0].temp_max_c == 20.5 and w[0].prov.provenance.value == "LIVE_API"


async def test_ors_matrix_parsing(monkeypatch):
    async def fake(method, url, **kw):
        assert kw["headers"]["Authorization"] == "k" and kw["json"]["locations"][0] == [75.8, 26.9]
        return {"durations": [[0, 3600], [3600, 0]], "distances": [[0, 80.0], [80.0, 0]]}
    monkeypatch.setattr(clients, "_request", fake)
    m = await clients.OrsRouting("https://api.heigit.org", "k").matrix([(26.9, 75.8), (26.5, 75.0)])
    assert m.durations_min[0][1] == 60.0 and m.distances_km[0][1] == 80.0


# ------------------------------------------------------------------ Safety
async def test_safety_permit_and_unverified_label(integ):
    c = Constraints(start_date=date(2026, 7, 1), duration_days=5)
    flags = await SafetyAgent(integ).run(c, [BY["tawang"]])
    permit = next(f for f in flags if f.kind == "permit")
    assert "Unverified" in permit.message and permit.verify_before_travel


async def test_safety_closed_season_and_road(integ):
    c = Constraints(start_date=date(2026, 1, 10), duration_days=4)
    kinds = {f.kind: f for f in await SafetyAgent(integ).run(c, [BY["kaza"], BY["gir"]])}
    assert kinds["road"].severity == "block"
    c2 = Constraints(start_date=date(2026, 7, 10), duration_days=3)
    assert any(f.kind == "closure" and f.severity == "block" for f in await SafetyAgent(integ).run(c2, [BY["gir"]]))


async def test_safety_altitude_flag_vulnerable_text(integ):
    c = Constraints(start_date=date(2026, 6, 10), duration_days=4, travellers=Travellers(adults=1, seniors=1))
    f = next(f for f in await SafetyAgent(integ).run(c, [BY["leh"]]) if f.kind == "altitude")
    assert "seniors" in f.message


async def test_safety_alert_from_secondary_source(integ):
    integ.alerts = MockAlerts({(round(BY["shimla"].lat, 1), round(BY["shimla"].lon, 1)): [
        WeatherAlert(event="Heavy snow", severity="severe", start=date(2026, 1, 1), end=date(2026, 1, 3))]})
    c = Constraints(start_date=date(2026, 1, 1), duration_days=3)
    flags = await SafetyAgent(integ).run(c, [BY["shimla"]])
    assert any(f.kind == "weather" and f.severity == "block" for f in flags)


def test_altitude_ascent_rule():
    assert sleeping_altitude_violations([("Leh", 3500), ("Pangong", 4250)])  # +750 m with one high night
    assert not sleeping_altitude_violations([("Leh", 3500), ("Leh", 3500), ("Pangong", 4250)])
    assert not sleeping_altitude_violations([("Manali", 2050), ("Leh", 3500)])  # first arrival: acclimatization-day rule applies


# ------------------------------------------------------------------ Logistics
async def test_logistics_rail_first_and_round_trip(integ):
    c = Constraints(duration_days=4, start_date=date(2026, 12, 1))
    legs = await LogisticsAgent(integ).plan(c, "origin:delhi", ["jaipur", "jodhpur"])
    assert [(l.from_id, l.to_id) for l in legs] == [("origin:delhi", "jaipur"), ("jaipur", "jodhpur"), ("jodhpur", "origin:delhi")]
    assert all(l.chosen.price_inr > 0 for l in legs)


async def test_logistics_honours_preference(integ):
    c = Constraints(duration_days=4, transport_pref="flight")
    legs = await LogisticsAgent(integ).plan(c, "origin:mumbai", ["udaipur"])
    assert legs[0].chosen.mode == "flight"


async def test_logistics_no_night_hill_driving(integ):
    c = Constraints(duration_days=4)
    agent = LogisticsAgent(integ)
    legs = await agent.plan(c, "manali" if False else "origin:chandigarh", ["manali"])
    leg = legs[0]
    if leg.chosen.mode in ("road", "bus"):
        assert leg.chosen.arrive_min <= 18 * 60 or any(f.severity == "block" for f in leg.flags)


async def test_logistics_waitlist_warning(integ):
    from app.models.schemas import TransportOption
    agent = LogisticsAgent(integ)
    opt = TransportOption(mode="train", from_id="a", to_id="b", label="T1", depart_min=0, duration_min=60, price_inr=1,
                          availability="waitlist", waitlist_position=35)
    assert any(f.kind == "train" and f.severity == "warn" for f in agent.leg_flags(Constraints(), opt, False))


def test_vulnerable_limits_are_tighter():
    base, old = limits_for(Constraints()), limits_for(Constraints(travellers=Travellers(adults=1, seniors=1)))
    assert old.max_drive_minutes < base.max_drive_minutes and old.train_buffer_min > base.train_buffer_min
    assert limits_for(Constraints(mobility="wheelchair")).max_effort == "low"


# ------------------------------------------------------------------ Stay
async def test_stay_prices_estimated_with_gst(integ):
    r = await StayAgent(integ).run(Constraints(), [(BY["jaipur"], 2)])
    h = r.chosen["jaipur"]
    assert h.prov.provenance.value == "ESTIMATED" and h.gst_pct in (5.0, 18.0)
    assert h.total_per_night == pytest.approx(h.price_per_night_inr * (1 + h.gst_pct / 100), abs=0.01)


async def test_stay_prefers_accessible_for_seniors(integ):
    c = Constraints(travellers=Travellers(adults=1, seniors=1), diet="veg")
    r = await StayAgent(integ).run(c, [(BY["udaipur"], 2)])
    assert constraint_fit(c, r.chosen["udaipur"]) == 1.0


def test_tier_follows_budget():
    assert tier_for(Constraints(budget_inr=20000), 4, "mid") == "budget"
    assert tier_for(Constraints(), 4, "premium") == "premium"
