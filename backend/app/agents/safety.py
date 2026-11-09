"""Safety & Access agent: permits, season/road closures, altitude and weather -> severity-tagged flags."""
from __future__ import annotations

import logging
from datetime import date, timedelta

from app.integrations.factory import Integrations
from app.models.schemas import Constraints, DayWeatherSummary, Destination, Flag, Prov, Provenance, SourceTier, utcnow
from app.optimizer.rules import HIGH_ALTITUDE_M, PERMIT_LEAD_DAYS_DEFAULT

log = logging.getLogger(__name__)
PLACEHOLDER = "OFFICIAL_SOURCE_PLACEHOLDER"
FORECAST_HORIZON_DAYS = 14
HEAVY_RAIN_MM = 50.0


def trip_months(start: date | None, days: int) -> set[int]:
    """Calendar months touched by the trip (empty if no dates)."""
    if not start:
        return set()
    return {(start + timedelta(days=i)).month for i in range(days)}


def _static_prov(url: str | None) -> Prov:
    official = bool(url) and url != PLACEHOLDER and not url.startswith("https://en.wikivoyage")
    return Prov(provenance=Provenance.VERIFIED_STATIC if official else Provenance.ESTIMATED, source_url=url,
                fetched_at=utcnow(), tier=SourceTier.OFFICIAL if official else SourceTier.COMMUNITY)


class SafetyAgent:
    """Produces flags. Safety-critical claims without an official source are labelled 'unverified, verify before travel'."""

    name = "safety_access"

    def __init__(self, integrations: Integrations) -> None:
        self._int = integrations

    def static_flags(self, c: Constraints, d: Destination) -> list[Flag]:
        """Rule-based flags from seed data and the trip dates."""
        flags: list[Flag] = []
        months = trip_months(c.start_date, c.duration_days)
        if d.permit and d.permit.required:
            src = d.permit.source_url
            lead = d.permit.lead_time_days
            when = f"apply at least {lead} days ahead" if lead else f"lead time unknown; apply early (assume {PERMIT_LEAD_DAYS_DEFAULT}+ days)"
            suffix = "" if src != PLACEHOLDER else " Unverified, verify before travel with the official authority."
            flags.append(Flag(kind="permit", severity="warn", subject_id=d.id, chunk_id=f"{d.id}#permit",
                              message=f"{d.name}: {d.permit.name} may be required; {when}.{suffix}",
                              source_url=src, source_tier=SourceTier.OFFICIAL if src != PLACEHOLDER else SourceTier.COMMUNITY,
                              prov=_static_prov(src)))
        if months & set(d.closed_months):
            flags.append(Flag(kind="closure", severity="block", subject_id=d.id, chunk_id=f"{d.id}#season",
                              message=f"{d.name} is typically closed or restricted in this period. Unverified, verify before travel.",
                              source_url=d.source_url, prov=_static_prov(d.source_url)))
        if months & set(d.road_closed_months):
            flags.append(Flag(kind="road", severity="block", subject_id=d.id, chunk_id=f"{d.id}#season",
                              message=f"Roads to {d.name} are commonly closed by snow in this period. Unverified, verify before travel.",
                              source_url=d.source_url, prov=_static_prov(d.source_url)))
        if months and d.best_months and not (months & set(d.best_months)) and not (months & set(d.closed_months)):
            flags.append(Flag(kind="season", severity="info", subject_id=d.id, chunk_id=f"{d.id}#season",
                              message=f"{d.name}: travel dates fall outside the usual best months.", source_url=d.source_url,
                              prov=_static_prov(d.source_url)))
        if d.altitude_m and d.altitude_m >= HIGH_ALTITUDE_M:
            sev = "warn"
            extra = " Add rest time; extra caution for seniors and children." if c.vulnerable else ""
            flags.append(Flag(kind="altitude", severity=sev, subject_id=d.id, chunk_id=f"{d.id}#access",
                              message=f"{d.name} is at about {d.altitude_m} m. Acclimatize before ascending further.{extra}",
                              source_url=d.source_url, prov=_static_prov(d.source_url)))
        return flags

    @staticmethod
    def _describe(precip: float) -> str:
        return "dry" if precip < 1 else "light rain" if precip < 10 else "rain" if precip < HEAVY_RAIN_MM else "heavy rain"

    async def weather(self, c: Constraints, d: Destination) -> tuple[list[Flag], dict[str, DayWeatherSummary]]:
        """Per-day weather plus flags. Uses the live forecast inside its 16-day window and last year's observed weather
        (Open-Meteo archive, labelled 'typical') beyond it. Alerts come from Visual Crossing."""
        if not c.start_date:
            return [], {}
        end = c.end_date or c.start_date
        flags: list[Flag] = []
        days: dict[str, DayWeatherSummary] = {}
        live = self._int.modes.get("weather") != "real"  # mock: everything counts as forecast
        cutoff = date.today() + timedelta(days=FORECAST_HORIZON_DAYS)
        fc_end = end if live else min(end, cutoff)
        ty_start = None if live else max(c.start_date, cutoff + timedelta(days=1))
        try:
            if c.start_date <= fc_end:
                for w in await self._int.weather.forecast(d.lat, d.lon, c.start_date, fc_end):
                    days[w.date.isoformat()] = DayWeatherSummary(temp_max_c=w.temp_max_c, temp_min_c=w.temp_min_c, precip_mm=w.precip_mm, basis="forecast",
                                                                 summary=f"{w.temp_min_c:.0f}-{w.temp_max_c:.0f} C, {self._describe(w.precip_mm)}", prov=w.prov)
                    if w.precip_mm >= HEAVY_RAIN_MM:
                        flags.append(Flag(kind="weather", severity="warn", subject_id=d.id, source_url=w.prov.source_url, prov=w.prov,
                                          message=f"{d.name}: heavy rain forecast ({w.precip_mm:.0f} mm) on {w.date}."))
        except Exception as exc:  # provider failure must not crash planning
            log.warning("forecast unavailable for %s: %s", d.id, exc)
            ty_start = c.start_date
        typical = []
        try:
            if ty_start and ty_start <= end:
                typical = await self._int.weather.typical(d.lat, d.lon, ty_start, end)
                for w in typical:
                    days[w.date.isoformat()] = DayWeatherSummary(temp_max_c=w.temp_max_c, temp_min_c=w.temp_min_c, precip_mm=w.precip_mm, basis="typical",
                                                                 summary=f"typically {w.temp_min_c:.0f}-{w.temp_max_c:.0f} C, {self._describe(w.precip_mm)}", prov=w.prov)
        except Exception as exc:
            log.warning("typical weather unavailable for %s: %s", d.id, exc)
        if typical:
            lo, hi = min(w.temp_min_c for w in typical), max(w.temp_max_c for w in typical)
            rain = sum(w.precip_mm for w in typical)
            flags.append(Flag(kind="weather", severity="info", subject_id=d.id, source_url=typical[0].prov.source_url, prov=typical[0].prov,
                              verify_before_travel=False,
                              message=f"{d.name}: no live forecast this far ahead. For these dates last year it was {lo:.0f}-{hi:.0f} C with about {rain:.0f} mm rain "
                                      f"(typical conditions, not a forecast)."))
        elif not days:
            flags.append(Flag(kind="weather", severity="info", subject_id=d.id, message=f"{d.name}: weather data unavailable right now."))
        try:
            for a in await self._int.alerts.alerts(d.lat, d.lon, c.start_date, end):
                sev = "block" if a.severity.lower() in ("extreme", "severe", "red") else "warn"
                flags.append(Flag(kind="weather", severity=sev, subject_id=d.id, prov=a.prov, source_url=a.prov.source_url,
                                  message=f"{d.name}: weather alert '{a.event}' ({a.severity}). Verify before travel."))
        except Exception as exc:
            log.warning("alerts unavailable for %s: %s", d.id, exc)
        return flags, days

    async def weather_flags(self, c: Constraints, d: Destination) -> list[Flag]:
        """Flags only (see ``weather``)."""
        return (await self.weather(c, d))[0]

    async def run_with_weather(self, c: Constraints, destinations: list[Destination]) -> tuple[list[Flag], dict[str, dict[str, DayWeatherSummary]]]:
        """Flags and per-city, per-date weather for every destination in the plan."""
        flags: list[Flag] = []
        weather: dict[str, dict[str, DayWeatherSummary]] = {}
        for d in destinations:
            flags += self.static_flags(c, d)
            wf, wd = await self.weather(c, d)
            flags += wf
            weather[d.id] = wd
        return flags, weather

    async def run(self, c: Constraints, destinations: list[Destination]) -> list[Flag]:
        """Flags for every destination in the plan."""
        return (await self.run_with_weather(c, destinations))[0]
