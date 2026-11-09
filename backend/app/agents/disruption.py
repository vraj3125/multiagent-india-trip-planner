"""Disruption Monitor: event -> impact window -> locks on completed/booked items -> targeted re-plan -> diff with reasons."""
from __future__ import annotations

from dataclasses import dataclass, field

from app.graph.diff import diff_itineraries
from app.graph.planning import Deps, Overrides, reachable
from app.graph.supervisor import AFFECTS, ReplanSpec, Supervisor
from app.models.schemas import DisruptionEvent, Flag, Itinerary, SourceTier

OUTDOOR_CATEGORIES = {"nature", "wildlife", "trek", "adventure", "viewpoint", "desert", "lake", "park", "village"}
OUTDOOR_TAGS = {"trekking", "safari", "snow", "adventure", "camel", "boat"}


@dataclass
class DisruptionResult:
    """Outcome of handling one event."""

    itinerary: Itinerary
    diff: dict
    window: tuple[int, int]
    reasons: list[str]
    agents_rerun: list[str]
    locked_ids: list[str] = field(default_factory=list)


def hm(m: int) -> str:
    return f"{m // 60:02d}:{m % 60:02d}"


class DisruptionMonitor:
    """Computes the impact window and delegates the replan to the Supervisor."""

    name = "disruption_monitor"

    def __init__(self, deps: Deps, supervisor: Supervisor) -> None:
        self.d, self.sup = deps, supervisor

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _locks(it: Itinerary, now_day: int) -> dict[str, dict[str, int]]:
        """Completed (before ``now_day``) or booked attractions are locked in place."""
        return {a.id: {"day": d.index, "start": a.start_min} for d in it.days for a in d.activities
                if a.kind == "attraction" and (d.index < now_day or a.status in ("completed", "booked") or a.locked)}

    @staticmethod
    def _city_days(it: Itinerary, city: str) -> list[int]:
        return [d.index for d in it.days if d.city_id == city]

    def _is_outdoor(self, city: str, att_id: str) -> bool:
        a = next((x for x in self.d.kb.by_id[city].attractions if x.id == att_id), None)
        return bool(a and (a.category in OUTDOOR_CATEGORIES or a.effort == "high" or set(a.tags) & OUTDOOR_TAGS))

    def _frozen(self, it: Itinerary, window: tuple[int, int], now_day: int) -> list[int]:
        return [d.index for d in it.days if d.index < max(window[0], now_day) or d.index > window[1]]

    # ------------------------------------------------------------------ event handlers
    async def handle(self, it: Itinerary, ev: DisruptionEvent) -> DisruptionResult:
        """Replan around ``ev`` and return the new version with diff, reasons and cost change."""
        handler = {"train_delay": self._train_delay, "road_closure": self._road_closure, "weather_alert": self._weather}[ev.type]
        base = it.model_copy(deep=True)
        spec, window, reasons = handler(base, ev)
        spec.locks = {**self._locks(it, ev.start_day), **spec.locks}
        new, ran = await self.sup.replan(base, spec)
        for d in new.days:
            if d.index < ev.start_day:
                for a in d.activities:
                    a.status, a.locked = "completed", True
        new.meta["last_event"] = ev.model_dump()
        diff = diff_itineraries(it, new, reasons)
        return DisruptionResult(new, diff, window, reasons, ran, sorted(spec.locks))

    def _train_delay(self, it: Itinerary, ev: DisruptionEvent):
        idx = next((i for i, l in enumerate(it.legs) if l.chosen.label in ev.affected_ids or f"{l.from_id}>{l.to_id}" in ev.affected_ids), None)
        if idx is None:
            idx = next((i for i, l in enumerate(it.legs) if l.day_index >= ev.start_day), len(it.legs) - 1)
        leg = it.legs[idx]
        last = idx == len(it.legs) - 1
        if last:  # delayed departure of the return train gives the last day more time
            upd = {"depart_min": leg.chosen.depart_min + ev.delay_min}
            win = (leg.day_index, leg.day_index)
            why = f"{leg.chosen.label} (return) departs {ev.delay_min} min late at {hm((leg.chosen.depart_min + ev.delay_min) % 1440)}."
        else:
            upd = {"duration_min": leg.chosen.duration_min + ev.delay_min}
            arrive = leg.chosen.model_copy(update=upd)
            block = self._city_days(it, leg.to_id)
            win = (leg.day_index + arrive.arrive_day_offset, max(block) if block else leg.day_index)
            why = (f"{leg.chosen.label} delayed by {ev.delay_min} min; arrival moves from {hm(leg.chosen.arrive_clock)} to {hm(arrive.arrive_clock)}, "
                   f"so days {win[0] + 1}-{win[1] + 1} were re-optimised.")
        flag = Flag(kind="train", severity="warn", subject_id=leg.chosen.label, message=f"Simulated delay: {leg.chosen.label} +{ev.delay_min} min. Verify live status before travel.",
                    source_tier=SourceTier.COMMUNITY)
        spec = ReplanSpec(reason=why, constraints=it.constraints, agents=set(AFFECTS["disruption"]), overrides=it.meta.get("overrides"),
                          leg_updates={idx: upd}, frozen_days=self._frozen(it, win, ev.start_day), reasons=[why], extra_flags=[flag])
        return spec, win, [why]

    def _road_closure(self, it: Itinerary, ev: DisruptionEvent):
        win = (ev.start_day, ev.end_day or ev.start_day)
        reasons: list[str] = []
        flags: list[Flag] = []
        ov = Overrides.from_dict(it.meta.get("overrides"))
        cities = list(it.city_ids)
        replaced = False
        for city in ev.affected_ids:
            if city not in cities:
                continue
            days = self._city_days(it, city)
            arrival_leg_day = next((l.day_index for l in it.legs if l.to_id == city), days[0] if days else 0)
            hit = [d for d in days if win[0] <= d <= win[1]]
            if not hit:
                continue
            name = self.d.kb.by_id[city].name
            if arrival_leg_day in range(win[0], win[1] + 1) or len(hit) * 2 >= len(days):
                alt = self._alternate(it, city, cities)
                if alt:
                    cities[cities.index(city)] = alt
                    ov.excluded = sorted({*ov.excluded, city})
                    replaced = True
                    reasons.append(f"Road to {name} closed (days {win[0] + 1}-{win[1] + 1}); replaced with {self.d.kb.by_id[alt].name}.")
                else:
                    reasons.append(f"Road to {name} closed but no safe alternative exists in the dataset; kept the plan with a warning. Verify before travel.")
            else:
                reasons.append(f"Road to {name} closed on days {win[0] + 1}-{win[1] + 1}; in-city plan kept, verify onward travel.")
            flags.append(Flag(kind="road", severity="warn", subject_id=city, source_tier=SourceTier.COMMUNITY,
                                 message=f"Simulated road closure near {name} (days {win[0] + 1}-{win[1] + 1}). Unverified, verify before travel."))
        agents = {"safety", "logistics", "stay", "optimize", "budget", "critic"} if replaced else set(AFFECTS["disruption"])
        frozen = [d.index for d in it.days if d.index < ev.start_day] if replaced else self._frozen(it, win, ev.start_day)
        spec = ReplanSpec(reason="; ".join(reasons), constraints=it.constraints, agents=agents, overrides=ov.as_dict(),
                          city_ids=cities if replaced else None, frozen_days=frozen, reasons=reasons, extra_flags=flags)
        return spec, (win[0], len(it.days) - 1), reasons

    def _alternate(self, it: Itinerary, closed: str, cities: list[str]) -> str | None:
        c = it.constraints
        region = self.d.kb.by_id[closed].region
        for r in it.ranked:
            d = self.d.kb.by_id[r.destination_id]
            if d.id in cities or d.id in it.excluded or d.region != region:
                continue
            if any(f.severity == "block" for f in self.d.safety.static_flags(c, d)) or not reachable(self.d, it.origin_id or "", d.id):
                continue
            return d.id
        return None

    def _weather(self, it: Itinerary, ev: DisruptionEvent):
        win = (ev.start_day, ev.end_day or ev.start_day)
        forbidden: dict[str, list[int]] = {}
        reasons: list[str] = []
        flags: list[Flag] = []
        for city in ev.affected_ids:
            name = self.d.kb.by_id[city].name if city in self.d.kb.by_id else city
            moved = []
            for d in it.days:
                if d.city_id != city or not (win[0] <= d.index <= win[1]):
                    continue
                for a in d.activities:
                    if a.kind != "attraction" or a.status in ("completed", "booked") or a.locked:
                        continue
                    if ev.severity == "high" or (ev.severity == "medium" and self._is_outdoor(city, a.id)):
                        forbidden.setdefault(a.id, []).extend(range(win[0], win[1] + 1))
                        moved.append(a.name)
            if moved:
                reasons.append(f"Weather alert at {name} (days {win[0] + 1}-{win[1] + 1}, {ev.severity}): moved {', '.join(moved)} to safer slots.")
            else:
                reasons.append(f"Weather alert at {name}: nothing in the window needed to move.")
            flags.append(Flag(kind="weather", severity="warn" if ev.severity != "high" else "block", subject_id=city, source_tier=SourceTier.COMMUNITY,
                                 message=f"Simulated weather alert near {name} (days {win[0] + 1}-{win[1] + 1}). Verify before travel."))
        spec = ReplanSpec(reason="; ".join(reasons), constraints=it.constraints, agents=set(AFFECTS["disruption"]), overrides=it.meta.get("overrides"),
                          forbidden=forbidden, frozen_days=self._frozen(it, win, ev.start_day), reasons=reasons, extra_flags=flags)
        return spec, win, reasons
