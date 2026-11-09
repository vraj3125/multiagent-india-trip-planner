"""Itinerary optimizer (OR-Tools CP-SAT). Maximises interest score subject to hard constraints; supports locked items.

Constraints modelled: day windows, opening hours (ESTIMATED defaults when unknown), closed weekdays, pairwise travel-time
separation, a lunch break per day, per-day attraction cap, effort cap, and an entry-fee budget cap.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Callable

from ortools.sat.python import cp_model

from app.optimizer.rules import DEFAULT_CLOSE, DEFAULT_OPEN, EFFORT_RANK, LUNCH_MIN, LUNCH_WINDOW

SCORE_SCALE = 100
BUFFER_MIN = 10


@dataclass
class Candidate:
    """A schedulable attraction."""

    id: str
    name: str
    city_id: str
    lat: float
    lon: float
    duration: int
    score: float
    effort: str = "moderate"
    fee_inr: float | None = None
    open_min: int | None = None
    close_min: int | None = None
    closed_weekdays: tuple[int, ...] = ()
    locked_day: int | None = None
    locked_start: int | None = None
    forbidden_days: tuple[int, ...] = ()

    @property
    def hours_known(self) -> bool:
        return self.open_min is not None and self.close_min is not None


@dataclass
class DayWindow:
    """Schedulable window for one itinerary day."""

    index: int
    date: date | None
    city_id: str
    start_min: int
    end_min: int
    max_items: int = 4
    transit_only: bool = False
    max_effort: str | None = None


@dataclass
class Placed:
    """A scheduled candidate."""

    candidate: Candidate
    day: int
    start_min: int

    @property
    def end_min(self) -> int:
        return self.start_min + self.candidate.duration


@dataclass
class ScheduleResult:
    """Optimizer output."""

    feasible: bool
    reason: str = ""
    placed: dict[int, list[Placed]] = field(default_factory=dict)
    lunch: dict[int, int] = field(default_factory=dict)
    dropped: list[tuple[str, str]] = field(default_factory=list)
    objective: float = 0.0


TravelFn = Callable[[Candidate, Candidate], int]


def _window_for(c: Candidate) -> tuple[int, int]:
    return (c.open_min if c.open_min is not None else DEFAULT_OPEN, c.close_min if c.close_min is not None else DEFAULT_CLOSE)


def _allowed(c: Candidate, d: DayWindow, max_effort: str) -> str | None:
    """Return a reason string if ``c`` cannot be on day ``d``, else None."""
    if d.transit_only:
        return "transit-only day"
    if c.city_id != d.city_id:
        return "different city"
    if d.index in c.forbidden_days:
        return "not allowed on this day (disruption)"
    if d.date and d.date.weekday() in c.closed_weekdays:
        return "closed that weekday"
    lo, hi = _window_for(c)
    if max(lo, d.start_min) + c.duration > min(hi, d.end_min):
        return "does not fit the opening hours and day window"
    cap = d.max_effort or max_effort
    if EFFORT_RANK[c.effort] > EFFORT_RANK[cap]:
        return f"effort '{c.effort}' exceeds the allowed '{cap}'"
    return None


def diagnose(days: list[DayWindow], cands: list[Candidate], travel: TravelFn, max_effort: str) -> str:
    """Explain why locked items cannot be scheduled."""
    by_day = {d.index: d for d in days}
    locked = [c for c in cands if c.locked_day is not None]
    for c in locked:
        d = by_day.get(c.locked_day)  # type: ignore[arg-type]
        if d is None:
            return f"Locked item '{c.name}' refers to day {c.locked_day} which does not exist."
        why = _allowed(c, d, max_effort)
        if why:
            return f"Locked item '{c.name}' cannot be on day {d.index + 1}: {why}."
        if c.locked_start is not None:
            lo, hi = _window_for(c)
            if c.locked_start < max(lo, d.start_min) or c.locked_start + c.duration > min(hi, d.end_min):
                return f"Locked item '{c.name}' start {c.locked_start // 60:02d}:{c.locked_start % 60:02d} violates opening hours or the day window."
    for i, a in enumerate(locked):
        for b in locked[i + 1:]:
            if a.locked_day == b.locked_day and a.locked_start is not None and b.locked_start is not None:
                first, second = (a, b) if a.locked_start <= b.locked_start else (b, a)
                if second.locked_start < first.locked_start + first.duration + travel(first, second):
                    return f"Locked items '{a.name}' and '{b.name}' overlap or leave no travel time on day {a.locked_day + 1}."
    return "No schedule satisfies the locked items together with the hard planning rules."


def optimize(days: list[DayWindow], cands: list[Candidate], travel: TravelFn, max_effort: str = "high",
             budget_cap_inr: float | None = None, travellers: int = 1, time_limit_s: float = 5.0) -> ScheduleResult:
    """Solve for the best schedule. Returns ``feasible=False`` with an explicit reason when impossible."""
    m = cp_model.CpModel()
    x: dict[tuple[str, int], cp_model.IntVar] = {}
    start: dict[str, cp_model.IntVar] = {}
    dropped: list[tuple[str, str]] = []
    usable: list[Candidate] = []
    by_day = {d.index: d for d in days}
    for c in cands:
        allowed = {d.index: _allowed(c, d, max_effort) for d in days}
        ok_days = [i for i, why in allowed.items() if why is None and (c.locked_day is None or i == c.locked_day)]
        if not ok_days:
            reason = next((w for w in allowed.values() if w and w != "different city"), "no day in its city")
            if c.locked_day is not None:
                return ScheduleResult(False, diagnose(days, cands, travel, max_effort))
            dropped.append((c.id, reason))
            continue
        usable.append(c)
        start[c.id] = m.NewIntVar(0, 24 * 60, f"s_{c.id}")
        for i in ok_days:
            x[c.id, i] = m.NewBoolVar(f"x_{c.id}_{i}")
            lo, hi = _window_for(c)
            d = by_day[i]
            m.Add(start[c.id] >= max(lo, d.start_min)).OnlyEnforceIf(x[c.id, i])
            m.Add(start[c.id] + c.duration <= min(hi, d.end_min)).OnlyEnforceIf(x[c.id, i])
        m.Add(sum(x[c.id, i] for i in ok_days) <= 1)
        if c.locked_day is not None:
            m.Add(x[c.id, c.locked_day] == 1)
            if c.locked_start is not None:
                m.Add(start[c.id] == c.locked_start)

    lunch: dict[int, cp_model.IntVar] = {}
    for d in days:
        items = [c for c in usable if (c.id, d.index) in x]
        m.Add(sum(x[c.id, d.index] for c in items) <= d.max_items)
        for a_i, a in enumerate(items):
            for b in items[a_i + 1:]:
                ab, ba = m.NewBoolVar(""), m.NewBoolVar("")
                m.AddBoolOr([x[a.id, d.index].Not(), x[b.id, d.index].Not(), ab, ba])
                m.Add(start[b.id] >= start[a.id] + a.duration + travel(a, b)).OnlyEnforceIf(ab)
                m.Add(start[a.id] >= start[b.id] + b.duration + travel(b, a)).OnlyEnforceIf(ba)
        if items and d.start_min <= LUNCH_WINDOW[1] and d.end_min >= LUNCH_WINDOW[0] + LUNCH_MIN:
            lv = m.NewIntVar(LUNCH_WINDOW[0], LUNCH_WINDOW[1] - LUNCH_MIN, f"lunch_{d.index}")
            lunch[d.index] = lv
            for c in items:
                before, after = m.NewBoolVar(""), m.NewBoolVar("")
                m.AddBoolOr([x[c.id, d.index].Not(), before, after])
                m.Add(start[c.id] + c.duration + BUFFER_MIN <= lv).OnlyEnforceIf(before)
                m.Add(start[c.id] >= lv + LUNCH_MIN + BUFFER_MIN).OnlyEnforceIf(after)

    if budget_cap_inr is not None:
        m.Add(sum(int((c.fee_inr or 0) * travellers) * x[c.id, i] for c in usable for i in by_day if (c.id, i) in x) <= int(budget_cap_inr))

    m.Maximize(sum(int(c.score * SCORE_SCALE) * x[c.id, i] * 10 - i * x[c.id, i] for c in usable for i in by_day if (c.id, i) in x))
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = time_limit_s
    solver.parameters.num_workers = 1
    solver.parameters.random_seed = 7
    status = solver.Solve(m)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return ScheduleResult(False, diagnose(days, cands, travel, max_effort), dropped=dropped)

    placed: dict[int, list[Placed]] = {d.index: [] for d in days}
    for c in usable:
        day = next((i for i in by_day if (c.id, i) in x and solver.Value(x[c.id, i])), None)
        if day is None:
            dropped.append((c.id, "not selected: lower score or limited time"))
        else:
            placed[day].append(Placed(c, day, solver.Value(start[c.id])))
    for lst in placed.values():
        lst.sort(key=lambda p: p.start_min)
    return ScheduleResult(True, "", placed, {i: solver.Value(v) for i, v in lunch.items()}, dropped, solver.ObjectiveValue())


def naive_schedule(days: list[DayWindow], cands: list[Candidate]) -> ScheduleResult:
    """Ablation baseline: fill days in score order ignoring travel time, lunch, opening hours and effort rules."""
    placed: dict[int, list[Placed]] = {d.index: [] for d in days}
    cursor = {d.index: d.start_min for d in days}
    for c in sorted(cands, key=lambda c: -c.score):
        for d in days:
            if d.transit_only or d.city_id != c.city_id or len(placed[d.index]) >= d.max_items:
                continue
            if cursor[d.index] + c.duration <= d.end_min:
                placed[d.index].append(Placed(c, d.index, cursor[d.index]))
                cursor[d.index] += c.duration
                break
    return ScheduleResult(True, "naive baseline", placed)
