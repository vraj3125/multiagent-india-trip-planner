"""Single-agent baseline (ablation): one retrieval pass and one LLM call, no safety/logistics/stay/budget/critic agents,
no optimizer and no guards. It exists to show what the multi-agent system adds."""
from __future__ import annotations

from datetime import timedelta

from app.graph.planning import Deps, allocate, make_candidates
from app.models.schemas import (Activity, BudgetBreakdown, BudgetLine, Citation, Constraints, Day, Itinerary, Prov, Provenance, utcnow)
from app.optimizer.cpsat import DayWindow, naive_schedule
from app.graph.planning import attr_chunk_id
from app.optimizer.rules import DEFAULT_CLOSE, DEFAULT_OPEN

PER_DAY_GUESS_INR = 3000.0


async def single_agent_plan(deps: Deps, text: str, trip_id: str = "baseline") -> Itinerary:
    """Plan from retrieval hits alone; schedule naively; budget is a flat per-day guess."""
    c: Constraints = deps.preference.parse(text)
    await deps.llm.generate(f"Plan a trip: {text}")  # the single LLM call (token accounting)
    hits = deps.retriever.retrieve(" ".join(filter(None, [c.destination, c.region, *c.interests])) or text, k=12)
    k = max(1, min(4, round(c.duration_days / 2.5)))
    cities: list[str] = []
    for h in hits:
        did = h.chunk.metadata["destination_id"]
        if did in deps.kb.by_id and did not in cities:
            cities.append(did)
    cities = cities[:k]
    if not cities:
        cities = [deps.kb.destinations[0].id]
    sizes = allocate(c.duration_days, len(cities))
    wins, idx = [], 0
    for city, n in zip(cities, sizes):
        for _ in range(n):
            wins.append(DayWindow(idx, c.start_date + timedelta(days=idx) if c.start_date else None, city, DEFAULT_OPEN, DEFAULT_CLOSE, 6))
            idx += 1
    res = naive_schedule(wins, make_candidates(deps, c, cities))
    days = []
    for w in wins:
        acts = [Activity(id=p.candidate.id, name=p.candidate.name, kind="attraction", start_min=p.start_min, end_min=p.end_min,
                         source_ids=[attr_chunk_id(p.candidate.id)]) for p in res.placed.get(w.index, [])]
        days.append(Day(index=w.index, date=w.date, city_id=w.city_id, activities=acts))
    total = PER_DAY_GUESS_INR * c.duration_days * c.travellers.total
    est = Prov(provenance=Provenance.AI_GENERATED, fetched_at=utcnow())
    return Itinerary(trip_id=trip_id, constraints=c, days=days, city_ids=cities, origin_id=None,
                     budget=BudgetBreakdown(lines=[BudgetLine(category="food", amount_inr=total, prov=est, note="flat guess")], total_inr=total,
                                            cap_inr=c.budget_inr, overrun_inr=max(0.0, total - (c.budget_inr or total))),
                     citations=[Citation(claim=h.chunk.text[:100], chunk_id=h.chunk.id, source_url=h.chunk.source_url, tier=h.chunk.tier) for h in hits[:3]])
