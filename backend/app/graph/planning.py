"""Deterministic planning helpers shared by the LangGraph pipeline, edits and disruption replans.

The LLM never decides schedules, budgets or rule checks: everything here is code.
"""
from __future__ import annotations

import asyncio
import logging
import math
from dataclasses import dataclass, field
from datetime import timedelta

from app.agents.logistics import LogisticsAgent
from app.agents.preference import PreferenceAgent
from app.agents.research import ResearchAgent
from app.agents.safety import SafetyAgent
from app.agents.stay import StayAgent, tier_for
from app.budget.estimates import FOOD_PER_PERSON_INR, estimate_fee, fee_label
from app.config import Settings
from app.guards.scope import ScopeGuard
from app.integrations.factory import Integrations, build_integrations
from app.integrations.mock.providers import MockRestaurants, MockRouting
from app.llm import LLMClient, build_llm
from app.llm.instrumented import InstrumentedLLM
from app.models.schemas import (Activity, Constraints, Day, DayWeatherSummary, Destination, Flag, Hotel, Leg, Prov, Provenance,
                                RankedDestination, Suggestion, utcnow)
from app.optimizer.cpsat import Candidate, DayWindow, ScheduleResult, naive_schedule, optimize
from app.optimizer.rules import (DayLimits, LUNCH_MIN, LUNCH_WINDOW, needs_acclimatization_day, sleeping_altitude_violations)
from app.retrieval.hybrid import HybridRetriever, KnowledgeBase, RetrievalConfig
from app.retrieval.text import haversine_km
from app.tracing import Tracer, build_tracer

log = logging.getLogger(__name__)
INDIA_BBOX = (6.0, 37.5, 68.0, 98.0)  # lat_min, lat_max, lon_min, lon_max
MAX_RAIL_FREE_ROAD_KM = 1200
ARRIVAL_BUFFER_MIN = 60
DEPARTURE_BUFFER_MIN = 150
LATE_ARRIVAL_CUTOFF = 20 * 60


@dataclass
class PlannerConfig:
    """Ablation and behaviour switches."""

    use_guards: bool = True
    use_critic: bool = True
    use_optimizer: bool = True
    single_agent: bool = False
    max_critic_loops: int = 3
    retrieval: RetrievalConfig = field(default_factory=RetrievalConfig)


@dataclass
class Overrides:
    """Repair knobs the critic loop turns; persisted in ``Itinerary.meta['overrides']``."""

    excluded: list[str] = field(default_factory=list)
    tier_down: int = 0
    avoid_modes: list[str] = field(default_factory=list)
    sort_altitude: bool = False
    relax: int = 0
    hotel_pick: dict[str, str] = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {"excluded": self.excluded, "tier_down": self.tier_down, "avoid_modes": self.avoid_modes,
                "sort_altitude": self.sort_altitude, "relax": self.relax, "hotel_pick": self.hotel_pick}

    @classmethod
    def from_dict(cls, d: dict | None) -> "Overrides":
        return cls(**(d or {}))


@dataclass
class Deps:
    """Everything the pipeline needs; built once per process."""

    settings: Settings
    config: PlannerConfig
    kb: KnowledgeBase
    retriever: HybridRetriever
    integrations: Integrations
    llm: LLMClient
    tracer: Tracer
    preference: PreferenceAgent
    research: ResearchAgent
    safety: SafetyAgent
    logistics: LogisticsAgent
    stay: StayAgent
    scope: ScopeGuard


def build_deps(settings: Settings, config: PlannerConfig | None = None, llm: LLMClient | None = None,
               integrations: Integrations | None = None, kb: KnowledgeBase | None = None, tracer: Tracer | None = None) -> Deps:
    """Wire the agents. Any argument may be injected for tests."""
    cfg = config or PlannerConfig(max_critic_loops=settings.max_critic_loops)
    kb = kb or KnowledgeBase()
    tracer = tracer or build_tracer(settings)
    llm = InstrumentedLLM(llm or build_llm(settings), tracer, settings.max_session_tokens)
    integ = integrations or build_integrations(settings, kb.destinations)
    retriever = HybridRetriever(kb, cfg.retrieval)
    return Deps(settings, cfg, kb, retriever, integ, llm, tracer, PreferenceAgent(kb, integ.places, llm, require_details=settings.require_trip_details),
                ResearchAgent(retriever, llm, sanitize=cfg.use_guards), SafetyAgent(integ), LogisticsAgent(integ), StayAgent(integ), ScopeGuard(kb.destinations))


def in_india(lat: float, lon: float) -> bool:
    """Coarse bounding-box check used by the foreign-leg hard rule."""
    return INDIA_BBOX[0] <= lat <= INDIA_BBOX[1] and INDIA_BBOX[2] <= lon <= INDIA_BBOX[3]


def attr_chunk_id(attraction_id: str) -> str:
    """Map ``jaipur-a2`` -> ``jaipur#attraction2`` (the chunk describing it)."""
    dest, _, n = attraction_id.rpartition("-a")
    return f"{dest}#attraction{n}"


# ----------------------------------------------------------------------------- city selection
def k_for(c: Constraints) -> int:
    """Number of cities for the trip length."""
    if c.destination and c.also_visit:  # the user listed the places explicitly
        return min(5, 1 + len(c.also_visit))
    return max(1, min(5, round(c.duration_days / 2.5)))


def reachable(deps: Deps, origin_id: str, dest_id: str) -> bool:
    """True if any mode (rail, air, or road within 1200 km) can connect the places."""
    a, b = deps.integrations.places.get(origin_id), deps.integrations.places.get(dest_id)
    km = haversine_km(a.lat, a.lon, b.lat, b.lon) * 1.35
    return (a.rail and b.rail) or (a.air and b.air) or km <= MAX_RAIL_FREE_ROAD_KM


def select_cities(deps: Deps, c: Constraints, ranked: list[RankedDestination], origin_id: str, ov: Overrides) -> tuple[list[str], list[str]]:
    """Pick and order cities. Blocked or unreachable destinations are skipped with a warning."""
    by = deps.kb.by_id
    order = list(ranked)
    named = [n.lower() for n in ([c.destination] if c.destination else []) + c.also_visit]
    first_state = next((by[r.destination_id].state for r in order if r.name.lower() == named[0]), None) if named else None
    order.sort(key=lambda r: (named.index(r.name.lower()) if r.name.lower() in named else len(named),
                              by[r.destination_id].state != first_state))  # named first, then same-state peers, stable otherwise
    chosen: list[Destination] = []
    warnings: list[str] = []
    k = k_for(c)
    for r in order:
        d = by[r.destination_id]
        if d.id in ov.excluded:
            continue
        blocks = [f for f in deps.safety.static_flags(c, d) if f.severity == "block"]
        if blocks:
            warnings.append(f"{d.name} was excluded: {blocks[0].message}")
            continue
        if not reachable(deps, origin_id, d.id):
            warnings.append(f"{d.name} was excluded: no practical transport from the origin.")
            continue
        if chosen and haversine_km(chosen[0].lat, chosen[0].lon, d.lat, d.lon) > 600:
            continue
        chosen.append(d)
        if len(chosen) == k:
            break
    places = deps.integrations.places
    o = places.get(origin_id)
    route, cur = [], (o.lat, o.lon)
    pool = list(chosen)
    while pool:  # nearest-neighbour order from the origin
        nxt = min(pool, key=lambda d: haversine_km(cur[0], cur[1], d.lat, d.lon))
        route.append(nxt)
        pool.remove(nxt)
        cur = (nxt.lat, nxt.lon)
    nights = [(d.name, d.altitude_m) for d, n in zip(route, allocate(c.duration_days, len(route))) for _ in range(n)]
    if ov.sort_altitude or sleeping_altitude_violations(nights):
        route.sort(key=lambda d: d.altitude_m or 0)
    return [d.id for d in route], warnings


def allocate(n: int, k: int) -> list[int]:
    """Split ``n`` days over ``k`` blocks (earlier blocks get the remainder)."""
    k = max(1, min(k, n))
    return [n // k + (1 if i < n % k else 0) for i in range(k)]


# ----------------------------------------------------------------------------- windows
def build_windows(deps: Deps, c: Constraints, legs: list[Leg], city_ids: list[str], lim: DayLimits, relax: int = 0) -> list[DayWindow]:
    """One ``DayWindow`` per trip day, honouring arrival/departure times and acclimatization rules."""
    first = legs[0].chosen
    offset0 = first.arrive_day_offset
    active = c.duration_days - offset0
    if active < 1:
        raise ValueError("The journey takes longer than the trip; increase the duration.")
    sizes = allocate(active, len(city_ids))
    wins: list[DayWindow] = []
    for i in range(offset0):
        wins.append(DayWindow(i, _date(c, i), city_ids[0], 0, 0, 0, transit_only=True))
    idx, prev_alt = offset0, None
    for b, (city, n) in enumerate(zip(city_ids[: len(sizes)], sizes)):
        dest = deps.kb.by_id[city]
        for j in range(n):
            start = lim.day_start_min
            end = start + lim.active_minutes + LUNCH_MIN
            transit = False
            if j == 0:
                start = max(start, legs[b].chosen.arrive_clock + ARRIVAL_BUFFER_MIN)
                end = min(start + lim.active_minutes + LUNCH_MIN, 21 * 60)
                transit = start > LATE_ARRIVAL_CUTOFF or (b > 0 and legs[b].chosen.arrive_day_offset > 0)
            if idx == c.duration_days - 1:
                end = min(end, legs[-1].chosen.depart_min - DEPARTURE_BUFFER_MIN)
            transit = transit or end - start < 60
            w = DayWindow(idx, _date(c, idx), city, start, end, max(1, lim.max_attractions - relax), transit)
            if j == 0 and needs_acclimatization_day(dest, prev_alt):
                w.max_items, w.max_effort = 1, "low"
            wins.append(w)
            idx += 1
        prev_alt = dest.altitude_m
    return wins


def _date(c: Constraints, i: int):
    return c.start_date + timedelta(days=i) if c.start_date else None


# ----------------------------------------------------------------------------- candidates & travel
def _hm(s: str | None) -> int | None:
    return None if not s else int(s[:2]) * 60 + int(s[3:5])


def make_candidates(deps: Deps, c: Constraints, city_ids: list[str]) -> list[Candidate]:
    """Candidates for every attraction in the chosen cities, scored by interest overlap."""
    out: list[Candidate] = []
    want = set(c.interests)
    for city in city_ids:
        for a in deps.kb.by_id[city].attractions:
            overlap = len(want & set(a.tags + [a.category]))
            score = 1.0 + 0.15 * min(a.duration_min / 60, 3) + 2.0 * overlap
            fee = a.entry_fee_inr if a.entry_fee_inr is not None else estimate_fee(a)[0]
            out.append(Candidate(a.id, a.name, city, a.lat, a.lon, a.duration_min, score, a.effort, fee,
                                 _hm(a.open_time), _hm(a.close_time), tuple(a.closed_weekdays)))
    return out


async def travel_lookup(deps: Deps, cands: list[Candidate]) -> dict[tuple[str, str], int]:
    """Pairwise travel minutes (+10 min parking/walk) from the routing integration; mock fallback on failure."""
    out: dict[tuple[str, str], int] = {}
    for city in {c.city_id for c in cands}:
        group = [c for c in cands if c.city_id == city]
        pts = [(g.lat, g.lon) for g in group]
        hill = deps.kb.by_id[city].hill_roads
        try:
            m = await deps.integrations.routing.matrix(pts, hill=hill)
        except Exception as exc:
            log.warning("routing failed (%s); using haversine estimate", type(exc).__name__)
            m = await MockRouting().matrix(pts, hill=hill)
        for i, a in enumerate(group):
            for j, b in enumerate(group):
                out[a.id, b.id] = int(math.ceil(m.durations_min[i][j])) + 10
    return out


def schedule(deps: Deps, wins: list[DayWindow], cands: list[Candidate], travel: dict[tuple[str, str], int], lim: DayLimits,
             pax: int) -> ScheduleResult:
    """Run the optimizer (or the naive baseline when ablated) city by city."""
    result = ScheduleResult(True)
    for city in dict.fromkeys(w.city_id for w in wins):
        cw = [w for w in wins if w.city_id == city]
        cc = [x for x in cands if x.city_id == city]
        if not deps.config.use_optimizer:
            part = naive_schedule(cw, cc)
        else:
            part = optimize(cw, cc, lambda a, b: travel.get((a.id, b.id), 20), lim.max_effort, travellers=pax)
        if not part.feasible:
            return part
        result.placed.update(part.placed)
        result.lunch.update(part.lunch)
        result.dropped += part.dropped
        result.objective += part.objective
    return result


# ----------------------------------------------------------------------------- lunch suggestions
def food_tier(c: Constraints, dest: Destination) -> str:
    """Meal price tier: the user's comfort choice, else derived from budget, else the destination's usual tier."""
    return tier_for(c, max(1, c.duration_days - 1), dest.price_tier)


async def lunch_suggestions(deps: Deps, c: Constraints, wins: list[DayWindow], res: ScheduleResult) -> dict[int, list[Suggestion]]:
    """Up to three eateries near each day's last pre-lunch sight, filtered for diet and priced by the comfort tier."""
    out: dict[int, list[Suggestion]] = {}
    used: set[str] = set()
    for w in wins:
        placed = res.placed.get(w.index, [])
        if not placed or w.index not in res.lunch:
            continue
        lunch = res.lunch[w.index]
        before = [p for p in placed if p.end_min <= lunch + 5]
        anchor = (before[-1] if before else placed[0]).candidate
        try:
            pool = await asyncio.wait_for(deps.integrations.restaurants.nearby(anchor.lat, anchor.lon), timeout=15)
        except Exception as exc:  # network failure or slow lookup: fall back to clearly-labelled samples
            log.warning("restaurant lookup failed (%s); using sample eateries", type(exc).__name__)
            pool = await MockRestaurants().nearby(anchor.lat, anchor.lon)
        veg = c.diet in ("veg", "vegan", "jain")
        ranked = []
        for s in pool:
            if s.name in used:
                continue
            d_m = int(haversine_km(anchor.lat, anchor.lon, s.lat, s.lon) * 1000)
            vegness = 0 if s.veg_friendly else 1
            ranked.append((vegness if veg else 0, d_m, s.model_copy(update={"distance_m": d_m, "veg_friendly": s.veg_friendly})))
        ranked.sort(key=lambda t: (t[0], t[1]))
        tier = food_tier(c, deps.kb.by_id[w.city_id])
        price = FOOD_PER_PERSON_INR[tier]
        picks = []
        for _, _, s in ranked[:3]:
            used.add(s.name)
            picks.append(s.model_copy(update={"price_per_person_inr": price, "price_note": f"~₹{price:,.0f} per person ({tier} tier, estimated)"}))
        out[w.index] = picks
    return out


# ----------------------------------------------------------------------------- assembly
def assemble_days(deps: Deps, c: Constraints, wins: list[DayWindow], res: ScheduleResult, legs: list[Leg],
                  hotels: dict[str, Hotel], travel: dict[tuple[str, str], int], locked_ids: set[str] | None = None,
                  weather: dict[str, dict[str, DayWeatherSummary]] | None = None,
                  lunch: dict[int, list[Suggestion]] | None = None) -> list[Day]:
    """Turn a schedule into itinerary days with travel, lunch and transfer activities."""
    locked_ids = locked_ids or set()
    weather, lunch = weather or {}, lunch or {}
    pax = c.travellers.total
    days: list[Day] = []
    est = Prov(provenance=Provenance.ESTIMATED, fetched_at=utcnow())
    for w in wins:
        acts: list[Activity] = []
        notes: list[str] = []
        leg_today = [(n, lg) for n, lg in enumerate(legs) if lg.day_index == w.index]
        n_act = 0
        for _, lg in leg_today:
            o = lg.chosen
            acts.append(Activity(id=f"d{w.index}-leg{n_act}", name=f"{o.label} ({o.mode}) {_nm(deps, lg.from_id)} → {_nm(deps, lg.to_id)}",
                                 kind="travel", start_min=o.depart_min % 1440, end_min=max(o.depart_min % 1440 + 1, min(o.arrive_min, 1439)),
                                 cost_inr=o.price_inr, cost_prov=o.prov))
            n_act += 1
        if w.transit_only:
            notes.append("Transit / arrival day: no sightseeing planned.")
        placed = res.placed.get(w.index, [])
        prev = None
        for p in placed:
            cand = p.candidate
            if prev is not None:
                gap = travel.get((prev.candidate.id, cand.id), 15)
                acts.append(Activity(id=f"d{w.index}-tr{n_act}", name=f"Travel to {cand.name}", kind="travel",
                                     start_min=max(prev.end_min, p.start_min - gap), end_min=p.start_min, cost_inr=0.0, cost_prov=est,
                                     travel_min=gap))
                n_act += 1
            fee = deps.kb.by_id[cand.city_id]
            att = next(a for a in fee.attractions if a.id == cand.id)
            if att.entry_fee_inr is not None:
                amount, note, fee_prov = att.entry_fee_inr, "official fee", Prov(provenance=Provenance.VERIFIED_STATIC)
            else:
                amount, note = estimate_fee(att)
                fee_prov = Prov(provenance=Provenance.ESTIMATED, source_url="typical-fee-estimate", fetched_at=utcnow())
            acts.append(Activity(id=cand.id, name=cand.name, kind="attraction", start_min=p.start_min, end_min=p.end_min, place_id=cand.id,
                                 lat=cand.lat, lon=cand.lon, cost_inr=amount * pax, cost_prov=fee_prov, cost_note=fee_label(amount, note),
                                 source_ids=[attr_chunk_id(cand.id)], locked=cand.id in locked_ids))
            if not cand.hours_known:
                notes.append(f"{cand.name}: opening hours not verified (planned within an assumed 09:00-18:00 window).")
            prev = p
        if w.index in res.lunch and placed:
            label = "Lunch (vegetarian-friendly picks)" if c.diet in ("veg", "vegan", "jain") else "Lunch"
            sug = lunch.get(w.index, [])
            near = next((x for x in reversed(placed) if x.end_min <= res.lunch[w.index] + 5), placed[0]).candidate
            acts.append(Activity(id=f"d{w.index}-lunch", name=f"{label} near {near.name}", kind="meal", start_min=res.lunch[w.index],
                                 end_min=res.lunch[w.index] + LUNCH_MIN, cost_inr=None, cost_prov=est, lat=near.lat, lon=near.lon,
                                 suggestions=sug))
        h = hotels.get(w.city_id)
        if h and w.index != c.duration_days - 1:
            notes.append(f"Stay: {h.name} (₹{h.total_per_night:,.0f}/night incl. GST, estimated)")
        acts.sort(key=lambda a: (a.start_min, a.end_min))
        wx = weather.get(w.city_id, {}).get(w.date.isoformat()) if w.date else None
        days.append(Day(index=w.index, date=w.date, city_id=w.city_id, activities=acts, notes=notes, weather=wx))
    return days


def _nm(deps: Deps, pid: str) -> str:
    return deps.integrations.places.get(pid).name
