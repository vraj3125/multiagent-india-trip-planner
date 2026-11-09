"""Deterministic hard planning rules. The LLM cannot override any of these; the optimizer and critic both import them."""
from __future__ import annotations

from dataclasses import dataclass

from app.models.schemas import Constraints, Destination

HIGH_ALTITUDE_M = 3000            # acclimatization rules apply when sleeping at or above this
MAX_SLEEP_GAIN_M = 500            # max rise in sleeping altitude per night above HIGH_ALTITUDE_M
ACCLIM_NIGHTS_FOR_BIG_GAIN = 2    # nights at >= HIGH_ALTITUDE_M needed before a larger gain is allowed
NIGHT_DRIVE_CUTOFF_MIN = 18 * 60  # no hill-road driving after 18:00
MORNING_START_MIN = 6 * 60
LUNCH_WINDOW = (12 * 60, 14 * 60 + 30)
LUNCH_MIN = 60
EFFORT_RANK = {"low": 0, "moderate": 1, "high": 2}
PERMIT_LEAD_DAYS_DEFAULT = 7
DEFAULT_OPEN, DEFAULT_CLOSE = 9 * 60, 18 * 60  # used (and labelled ESTIMATED) when opening hours are unknown


@dataclass(frozen=True)
class DayLimits:
    """Per-day limits derived from pace and traveller vulnerability."""

    active_minutes: int
    max_drive_minutes: int
    max_effort: str
    max_attractions: int
    day_start_min: int
    train_buffer_min: int


def limits_for(c: Constraints) -> DayLimits:
    """Return planning limits for ``c`` (tighter for elderly, children and mobility needs)."""
    active = {"relaxed": 5 * 60, "moderate": 7 * 60, "packed": 9 * 60}[c.pace]
    drive, effort, cap = 8 * 60, "high", {"relaxed": 3, "moderate": 4, "packed": 6}[c.pace]
    buffer = 90
    start = 9 * 60
    if c.vulnerable:
        active, drive, buffer, start = min(active, 6 * 60), 6 * 60, 120, 9 * 60 + 30
        cap = min(cap, 3)
    if c.mobility != "normal" or c.travellers.seniors > 0 or c.age_group == "senior":
        effort = "moderate"
    if c.mobility in ("limited", "wheelchair"):
        effort = "low"
    return DayLimits(active, drive, effort, cap, start, buffer)


ALREADY_HIGH_M = 2500             # the ascent rule applies once the traveller already sleeps at this altitude


def sleeping_altitude_violations(sleep_alts: list[tuple[str, int | None]]) -> list[str]:
    """Check ordered nightly (destination name, sleeping altitude) pairs against the max-ascent rule.

    Arriving from low altitude is covered by the acclimatization-day rule instead; this rule limits further ascent
    once the traveller already sleeps at >= ``ALREADY_HIGH_M``.
    """
    msgs: list[str] = []
    prev_alt, high_nights = 0, 0
    for i, (name, alt) in enumerate(sleep_alts):
        if alt is None:
            continue
        gain = alt - prev_alt if i else 0
        if alt >= HIGH_ALTITUDE_M and gain > MAX_SLEEP_GAIN_M and high_nights < ACCLIM_NIGHTS_FOR_BIG_GAIN and i > 0 and prev_alt >= ALREADY_HIGH_M:
            msgs.append(f"Night {i + 1} at {name} ({alt} m) climbs {gain} m from the previous night; "
                        f"limit is {MAX_SLEEP_GAIN_M} m/night above {HIGH_ALTITUDE_M} m without {ACCLIM_NIGHTS_FOR_BIG_GAIN} acclimatization nights.")
        if alt >= HIGH_ALTITUDE_M:
            high_nights += 1
        prev_alt = alt
    return msgs


def needs_acclimatization_day(dest: Destination, prev_alt: int | None) -> bool:
    """True if arriving at ``dest`` requires a light first day."""
    return bool(dest.altitude_m and dest.altitude_m >= HIGH_ALTITUDE_M and (prev_alt or 0) < HIGH_ALTITUDE_M - 500)
