"""Logistics agent (rail-first): picks a transport option per leg and builds the travel-time matrix via the routing integration."""
from __future__ import annotations

from datetime import date

from app.integrations.base import RouteMatrix
from app.integrations.factory import Integrations
from app.models.schemas import Constraints, Flag, Leg, Prov, Provenance, SourceTier, TransportOption
from app.retrieval.text import haversine_km
from app.optimizer.rules import NIGHT_DRIVE_CUTOFF_MIN, limits_for

ACCESS_RADIUS_KM = 450
TAXI_INR_PER_KM = 14.0
MAX_ROAD_LEG_KM = 700
WAITLIST_RISK_POSITION = 20
VALUE_OF_TIME_INR_PER_MIN = 4.0


class LogisticsAgent:
    """Chooses legs. Prefers trains unless the user asked otherwise; flags waitlists, short connections and night hill driving."""

    name = "logistics"

    def __init__(self, integrations: Integrations) -> None:
        self._int = integrations

    async def options(self, a: str, b: str, on: date | None) -> list[TransportOption]:
        """All modes between two places, including a taxi/road option derived from the routing matrix."""
        pa, pb = self._int.places.get(a), self._int.places.get(b)
        opts = [*await self._int.trains.search(a, b, on), *await self._int.buses.search(a, b, on),
                *await self._int.flights.search(a, b, on)]
        m = await self._int.routing.matrix([(pa.lat, pa.lon), (pb.lat, pb.lon)], hill=pa.hill or pb.hill)
        km, mins = m.distances_km[0][1], m.durations_min[0][1]
        opts += await self._via_hub(a, b, on, self._int.flights, "air")
        opts += await self._via_hub(a, b, on, self._int.trains, "rail")
        if km <= MAX_ROAD_LEG_KM:
            prov = Prov(provenance=Provenance.ESTIMATED, source_url=m.prov.source_url, fetched_at=m.prov.fetched_at, tier=SourceTier.COMMUNITY)
            opts.append(TransportOption(mode="road", from_id=a, to_id=b, label="Taxi / self-drive", depart_min=7 * 60,
                                        duration_min=int(mins), price_inr=round(km * TAXI_INR_PER_KM, -1), availability="available", prov=prov))
        return opts

    def _nearest_hub(self, place_id: str, kind: str, exclude: str) -> str | None:
        """Closest seeded place with the given hub type (``air``/``rail``) within ACCESS_RADIUS_KM by road estimate."""
        p = self._int.places.get(place_id)
        best, best_km = None, ACCESS_RADIUS_KM
        for q in self._int.places.all():
            if q.id == exclude or q.id == place_id or not getattr(q, kind):
                continue
            km = haversine_km(p.lat, p.lon, q.lat, q.lon) * 1.35
            if km < best_km:
                best, best_km = q.id, km
        return best

    async def _via_hub(self, a: str, b: str, on: date | None, provider, kind: str) -> list[TransportOption]:
        """Composite option when an endpoint lacks the hub: taxi to the nearest hub, then the main leg (and back out)."""
        pa, pb = self._int.places.get(a), self._int.places.get(b)
        if getattr(pa, kind) and getattr(pb, kind):
            return []
        ha = a if getattr(pa, kind) else self._nearest_hub(a, kind, b)
        hb = b if getattr(pb, kind) else self._nearest_hub(b, kind, a)
        if not ha or not hb or ha == hb:
            return []
        mains = await provider.search(ha, hb, on)
        if not mains:
            return []
        main = mains[0]
        acc_a = acc_b = 0.0
        price = main.price_inr
        for x, y, side in ((a, ha, "a"), (hb, b, "b")):
            if x == y:
                continue
            px, py = self._int.places.get(x), self._int.places.get(y)
            m = await self._int.routing.matrix([(px.lat, px.lon), (py.lat, py.lon)], hill=px.hill or py.hill)
            if m.durations_min[0][1] > limits_for(Constraints()).max_drive_minutes:
                return []
            price += round(m.distances_km[0][1] * TAXI_INR_PER_KM, -1)
            if side == "a":
                acc_a = m.durations_min[0][1]
            else:
                acc_b = m.durations_min[0][1]
        depart = max(4 * 60, main.depart_min - int(acc_a))
        names = f"{self._int.places.get(ha).name}→{self._int.places.get(hb).name}"
        prov = Prov(provenance=Provenance.ESTIMATED, fetched_at=main.prov.fetched_at, source_url=main.prov.source_url, tier=SourceTier.COMMUNITY)
        return [TransportOption(mode=main.mode, from_id=a, to_id=b, label=f"{main.label} via {names} + taxi", depart_min=depart,
                                duration_min=int(main.arrive_min + acc_b - depart), price_inr=price, availability=main.availability,
                                waitlist_position=main.waitlist_position, prov=prov)]

    @staticmethod
    def _pick(opts: list[TransportOption], pref: str, window: tuple[int, int] | None = None,
              avoid: frozenset[str] = frozenset(), max_drive: int = 8 * 60) -> TransportOption | None:
        opts = [o for o in opts if o.mode not in avoid] or opts
        opts = [o for o in opts if o.mode not in ("road", "bus") or o.duration_min <= max_drive] or opts
        usable = [o for o in opts if o.availability != "waitlist" or o.mode != "train"] or opts
        if window:
            usable = [o for o in usable if window[0] <= o.depart_min <= window[1]] or usable
        if pref != "any":
            filtered = [o for o in usable if o.mode == pref] or [o for o in opts if o.mode == pref]
            usable = filtered or usable
        weights = {"train": 0.85, "bus": 1.0, "road": 1.0, "flight": 1.0} if pref == "any" else {m: 1.0 for m in ("train", "bus", "road", "flight")}
        return min(usable, key=lambda o: (o.price_inr + o.duration_min * VALUE_OF_TIME_INR_PER_MIN) * weights[o.mode], default=None)

    def leg_flags(self, c: Constraints, chosen: TransportOption, hill: bool) -> list[Flag]:
        """Waitlist, night-driving and max-driving flags for one leg."""
        lim, flags = limits_for(c), []
        if chosen.availability == "waitlist":
            sev = "warn" if (chosen.waitlist_position or 0) >= WAITLIST_RISK_POSITION else "info"
            flags.append(Flag(kind="train", severity=sev, subject_id=chosen.label, prov=chosen.prov,
                              message=f"{chosen.label} is waitlisted (position ~{chosen.waitlist_position}); confirmation risk. Availability is simulated."))
        if chosen.mode in ("road", "bus"):
            if chosen.duration_min > lim.max_drive_minutes:
                flags.append(Flag(kind="driving", severity="warn", subject_id=chosen.label, prov=chosen.prov,
                                  message=f"{chosen.label}: {chosen.duration_min / 60:.1f} h on road exceeds the {lim.max_drive_minutes // 60} h/day limit; split the journey."))
            if hill and chosen.arrive_min > NIGHT_DRIVE_CUTOFF_MIN:
                flags.append(Flag(kind="driving", severity="block", subject_id=chosen.label, prov=chosen.prov,
                                  message=f"{chosen.label} would arrive after 18:00 on hill roads (night driving not allowed)."))
        return flags

    def _depart_early_for_hills(self, opt: TransportOption) -> TransportOption:
        """Shift road departures earlier so hill-road arrival is before the cutoff, when feasible."""
        latest = NIGHT_DRIVE_CUTOFF_MIN - opt.duration_min
        if opt.arrive_min > NIGHT_DRIVE_CUTOFF_MIN and latest >= 6 * 60:
            return opt.model_copy(update={"depart_min": latest})
        return opt

    async def plan(self, c: Constraints, origin_id: str, city_ids: list[str], day_indices: list[int] | None = None,
                   avoid_modes: frozenset[str] = frozenset()) -> list[Leg]:
        """Legs origin -> city1 -> ... -> cityN -> origin. ``day_indices`` gives each leg's departure day (default: sequential)."""
        legs: list[Leg] = []
        stops = [origin_id, *city_ids, origin_id]
        days = day_indices or [0, *range(1, len(city_ids)), c.duration_days - 1][: len(stops) - 1]
        for i, (a, b) in enumerate(zip(stops, stops[1:])):
            last = i == len(stops) - 2
            window = (14 * 60, 23 * 60) if last else (6 * 60, 12 * 60)
            legs.append(await self._leg(c, a, b, days[i], window, avoid_modes))
        return self._connection_flags(c, legs)

    async def _leg(self, c: Constraints, a: str, b: str, day_index: int, window: tuple[int, int] | None = None,
                   avoid: frozenset[str] = frozenset()) -> Leg:
        opts = await self.options(a, b, c.start_date)
        chosen = self._pick(opts, c.transport_pref, window, avoid, limits_for(c).max_drive_minutes)
        if chosen is None:
            raise ValueError(f"No transport option between {a} and {b}")
        hill = self._int.places.get(a).hill or self._int.places.get(b).hill
        if hill and chosen.mode in ("road", "bus"):
            chosen = self._depart_early_for_hills(chosen)
        alts = [o for o in opts if o is not chosen and not (o.label == chosen.label)][:4]
        return Leg(from_id=a, to_id=b, day_index=day_index, chosen=chosen, alternatives=alts, flags=self.leg_flags(c, chosen, hill))

    def _connection_flags(self, c: Constraints, legs: list[Leg]) -> list[Leg]:
        """Warn when consecutive same-day legs leave less than the minimum buffer."""
        buf = limits_for(c).train_buffer_min
        for prev, nxt in zip(legs, legs[1:]):
            if prev.day_index + prev.chosen.arrive_min // 1440 == nxt.day_index:
                gap = nxt.chosen.depart_min - prev.chosen.arrive_min % 1440
                if gap < buf and "train" in (prev.chosen.mode, nxt.chosen.mode):
                    nxt.flags.append(Flag(kind="train", severity="warn", subject_id=nxt.chosen.label, prov=nxt.chosen.prov,
                                          message=f"Connection of {gap} min is below the {buf} min minimum buffer."))
        return legs

    async def matrix(self, points: list[tuple[float, float]], hill: bool) -> RouteMatrix:
        """Travel-time matrix between stops (ORS real, haversine mock)."""
        return await self._int.routing.matrix(points, hill=hill)
