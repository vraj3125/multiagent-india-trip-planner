"""Stay agent: hotel suggestions scored on price (with GST), proximity to the itinerary cluster and traveller constraints."""
from __future__ import annotations

from dataclasses import dataclass

from app.integrations.factory import Integrations
from app.models.schemas import Constraints, Destination, Hotel
from app.retrieval.text import haversine_km

TIER_FOR_BUDGET_PER_NIGHT = [(2500, "budget"), (6000, "mid")]
W_PRICE, W_PROX, W_FIT = 0.5, 0.2, 0.3
TIERS = ["budget", "mid", "premium"]


@dataclass
class StayResult:
    """Chosen hotel and ranked alternatives per destination."""

    chosen: dict[str, Hotel]
    options: dict[str, list[Hotel]]


def tier_for(c: Constraints, nights_total: int, default: str) -> str:
    """Pick a hotel tier from the budget (30% of budget for stays) else the destination tier."""
    if c.comfort != "auto":
        return c.comfort
    if not c.budget_inr or nights_total <= 0:
        return default
    per_night = c.budget_inr * 0.30 / nights_total / max(1, (c.travellers.total + 1) // 2)
    for limit, tier in TIER_FOR_BUDGET_PER_NIGHT:
        if per_night <= limit:
            return tier
    return "premium"


def constraint_fit(c: Constraints, h: Hotel) -> float:
    """0..1 fit against diet, mobility and age needs."""
    need: list[str] = []
    if c.diet in ("veg", "vegan", "jain"):
        need.append("veg_food")
    if c.mobility != "normal" or c.travellers.seniors > 0 or c.age_group == "senior":
        need += ["lift", "step_free_access"]
    if c.mobility == "wheelchair":
        need.append("ground_floor_rooms")
    return 1.0 if not need else sum(n in h.amenities for n in need) / len(need)


class StayAgent:
    """Scores mock inventory; prices stay ESTIMATED."""

    name = "stay"

    def __init__(self, integrations: Integrations) -> None:
        self._int = integrations

    def score(self, c: Constraints, h: Hotel, anchors: list[tuple[float, float]], max_price: float) -> float:
        """Weighted 0..1 score (higher is better)."""
        price = 1.0 - min(h.total_per_night / (max_price or 1), 1.0)
        dist = sum(haversine_km(h.lat, h.lon, la, lo) for la, lo in anchors) / len(anchors) if anchors else 0.0
        prox = 1.0 - min(dist / 5.0, 1.0)
        return round(W_PRICE * price + W_PROX * prox + W_FIT * constraint_fit(c, h), 4)

    async def run(self, c: Constraints, stays: list[tuple[Destination, int]], tier_down: int = 0,
                  picks: dict[str, str] | None = None) -> StayResult:
        """``stays`` is (destination, nights). Returns the best hotel per destination plus ranked options."""
        total_nights = sum(n for _, n in stays)
        chosen: dict[str, Hotel] = {}
        options: dict[str, list[Hotel]] = {}
        for dest, _nights in stays:
            tier = TIERS[max(0, TIERS.index(tier_for(c, total_nights, dest.price_tier)) - tier_down)]
            hotels = await self._int.hotels.search(dest.id, _nights, tier)
            anchors = [(a.lat, a.lon) for a in dest.attractions]
            mx = max((h.total_per_night for h in hotels), default=1.0)
            for h in hotels:
                h.score = self.score(c, h, anchors, mx)
            ranked = sorted(hotels, key=lambda h: -h.score)
            pick = (picks or {}).get(dest.id)
            if pick and any(h.id == pick for h in ranked):  # an explicit user choice wins over the score
                ranked.sort(key=lambda h: h.id != pick)
            options[dest.id] = ranked
            if ranked:
                chosen[dest.id] = ranked[0]
        return StayResult(chosen, options)
