"""Weather fallback, fee estimates, lunch suggestions, comfort tier and hotel pick."""
from datetime import date, timedelta

import pytest

from app.agents.safety import SafetyAgent
from app.budget.estimates import estimate_fee, fee_label
from app.config import Settings
from app.db.repository import TripRepository
from app.db.session import create_all, make_engine, make_sessionmaker
from app.graph.planning import build_deps
from app.integrations import factory
from app.integrations.base import DayWeather
from app.integrations.real import clients
from app.models.schemas import Constraints, Prov
from app.retrieval.hybrid import load_destinations
from app.service import PlannerService

DESTS = load_destinations()
BY = {d.id: d for d in DESTS}
Q = "5 day trip to Jaipur and Udaipur from Delhi starting 10 December 2026, 2 adults, budget 90000, forts and food"


@pytest.fixture()
async def svc():
    s = Settings(_env_file=None, database_url="sqlite+aiosqlite:///:memory:")
    engine = make_engine(s.database_url)
    await create_all(engine)
    return PlannerService(build_deps(s), TripRepository(make_sessionmaker(engine)))


# ------------------------------------------------------------------ fees
def test_fee_estimates_are_labelled_and_category_based():
    fort = BY["jaipur"].attractions[0]
    amount, note = estimate_fee(fort)
    assert amount == 100 and "verify at the gate" in fee_label(amount, note)
    assert estimate_fee(BY["somnath"].attractions[0])[0] == 0 and "free" in fee_label(*estimate_fee(BY["somnath"].attractions[0])).lower()
    boat = next(a for d in DESTS for a in d.attractions if "boat" in a.name.lower())
    assert estimate_fee(boat)[0] > 0
    assert estimate_fee(BY["gir"].attractions[0])[0] >= 1000


async def test_no_attraction_is_left_with_unknown_fee(svc):
    r = await svc.plan(Q)
    sights = [a for d in r.itinerary.days for a in d.activities if a.kind == "attraction"]
    assert sights and all(a.cost_inr is not None and a.cost_note for a in sights)
    assert all(a.cost_prov.provenance.value == "ESTIMATED" for a in sights)  # no official fee data exists in the seed
    assert not any("unknown fees" in l.note for l in r.itinerary.budget.lines)


# ------------------------------------------------------------------ weather
async def test_far_future_uses_typical_weather_and_labels_it(monkeypatch):
    s = Settings(_env_file=None, routing_mode="mock", weather_mode="real", weather_alerts_mode="mock", restaurants_mode="mock")
    integ = factory.build_integrations(s, DESTS)
    calls = {"forecast": 0, "typical": 0}

    async def fake_request(method, url, **kw):
        key = "typical" if "archive" in url else "forecast"
        calls[key] += 1
        a, b = date.fromisoformat(kw["params"]["start_date"]), date.fromisoformat(kw["params"]["end_date"])
        n = (b - a).days + 1
        return {"daily": {"time": [(a + timedelta(i)).isoformat() for i in range(n)], "temperature_2m_max": [26.0] * n, "temperature_2m_min": [12.0] * n,
                          "precipitation_sum": [0.0] * n, "wind_speed_10m_max": [5.0] * n}}

    monkeypatch.setattr(clients, "_request", fake_request)
    c = Constraints(start_date=date.today() + timedelta(days=90), duration_days=3)
    flags, wx = await SafetyAgent(integ).run_with_weather(c, [BY["udaipur"]])
    days = wx["udaipur"]
    assert len(days) == 3 and all(w.basis == "typical" and "typically" in w.summary for w in days.values())
    assert calls == {"forecast": 0, "typical": 1}
    info = next(f for f in flags if f.kind == "weather")
    assert info.severity == "info" and "last year" in info.message and "not a forecast" in info.message


async def test_near_term_uses_live_forecast_and_flags_heavy_rain(monkeypatch):
    s = Settings(_env_file=None, routing_mode="mock", weather_mode="real", weather_alerts_mode="mock", restaurants_mode="mock")
    integ = factory.build_integrations(s, DESTS)
    start = date.today() + timedelta(days=2)

    async def fake_request(method, url, **kw):
        assert "archive" not in url
        return {"daily": {"time": [start.isoformat()], "temperature_2m_max": [20.0], "temperature_2m_min": [10.0], "precipitation_sum": [80.0], "wind_speed_10m_max": [9.0]}}

    monkeypatch.setattr(clients, "_request", fake_request)
    flags, wx = await SafetyAgent(integ).run_with_weather(Constraints(start_date=start, duration_days=1), [BY["shimla"]])
    assert wx["shimla"][start.isoformat()].basis == "forecast"
    assert any(f.severity == "warn" and "heavy rain" in f.message for f in flags)


async def test_typical_archive_parsing_shifts_year(monkeypatch):
    async def fake_request(method, url, **kw):
        assert kw["params"]["start_date"] == "2025-12-10"
        return {"daily": {"time": ["2025-12-10", "2025-12-11"], "temperature_2m_max": [26.3, 26.0], "temperature_2m_min": [12.6, 11.9],
                          "precipitation_sum": [0.0, 0.0], "wind_speed_10m_max": [6.0, 6.0]}}

    monkeypatch.setattr(clients, "_request", fake_request)
    w = await clients.OpenMeteoWeather("https://api.open-meteo.com").typical(24.58, 73.68, date(2026, 12, 10), date(2026, 12, 11))
    assert [x.date for x in w] == [date(2026, 12, 10), date(2026, 12, 11)] and w[0].prov.provenance.value == "ESTIMATED"


async def test_plan_carries_per_day_weather(svc):
    r = await svc.plan(Q)
    assert all(d.weather is not None for d in r.itinerary.days)


# ------------------------------------------------------------------ restaurants
async def test_nominatim_restaurant_parsing_and_cache(monkeypatch):
    n = {"calls": 0}

    async def fake_request(method, url, **kw):
        n["calls"] += 1
        assert kw["headers"]["User-Agent"] and "viewbox" in kw["params"]
        return [{"name": "Neelam", "lat": "24.57", "lon": "73.68", "extratags": {"cuisine": "indian;vegetarian", "diet:vegetarian": "yes"}},
                {"name": "", "lat": "24.5", "lon": "73.6"}]

    monkeypatch.setattr(clients, "_request", fake_request)
    rest = clients.NominatimRestaurants()
    rest._MIN_GAP_S = 0
    a = await rest.nearby(24.576, 73.683)
    b = await rest.nearby(24.5761, 73.6831)
    assert len(a) == 1 and a[0].name == "Neelam" and a[0].veg_friendly and a[0].cuisine == "indian, vegetarian" and a[0].prov.provenance.value == "LIVE_API"
    assert n["calls"] == 1 and a == b  # second call served from cache


async def test_lunch_suggestions_priced_by_comfort_and_unique(svc):
    r = await svc.plan(Q)
    lunches = [a for d in r.itinerary.days for a in d.activities if a.kind == "meal"]
    assert lunches and all(1 <= len(m.suggestions) <= 3 and m.lat is not None for m in lunches)
    names = [s.name for m in lunches for s in m.suggestions]
    assert len(names) == len(set(names))
    assert all(s.price_per_person_inr and "estimated" in s.price_note and s.distance_m is not None for m in lunches for s in m.suggestions)


async def test_veg_diet_prefers_veg_friendly_places(svc):
    r = await svc.plan(Q + ", vegetarian")
    first = next(a for d in r.itinerary.days for a in d.activities if a.kind == "meal")
    assert "vegetarian" in first.name.lower() and first.suggestions[0].veg_friendly


# ------------------------------------------------------------------ comfort tier + hotel pick
async def test_comfort_switch_changes_hotels_and_meal_prices(svc):
    r = await svc.plan(Q)
    cheap = await svc.edit(r.trip_id, "set comfort to budget")
    rich = await svc.edit(r.trip_id, "set comfort to premium")
    assert cheap.itinerary.constraints.comfort == "budget" and rich.itinerary.constraints.comfort == "premium"
    assert set(cheap.agents_rerun) == {"stay", "optimize", "budget", "critic"}
    h_cheap, h_rich = (min(h.price_per_night_inr for h in i.itinerary.hotels.values()) for i in (cheap, rich))
    assert h_cheap < h_rich
    m = lambda i: next(s for d in i.itinerary.days for a in d.activities if a.kind == "meal" for s in a.suggestions).price_per_person_inr
    assert m(cheap) < m(rich)


async def test_pick_specific_hotel(svc):
    r = await svc.plan(Q)
    city, opts = next(iter(r.itinerary.hotel_options.items()))
    other = next(h for h in opts if h.id != r.itinerary.hotels[city].id)
    e = await svc.edit(r.trip_id, f"choose hotel {other.name}")
    assert e.itinerary.hotels[city].id == other.id and set(e.agents_rerun) == {"stay", "optimize", "budget", "critic"}
    again = await svc.edit(e.trip_id, "make it relaxed")
    assert again.itinerary.hotels[city].id == other.id  # choice persists across versions
