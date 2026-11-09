"""Output guard: schema, citation coverage, uncertainty labels, INR-only, valid dates, no overlaps, no medical/legal advice."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import timedelta

from pydantic import ValidationError

from app.models.schemas import Itinerary, Provenance, Violation

FOREIGN_CURRENCY = re.compile(r"(?:\$|€|£|¥|\bUSD\b|\bEUR\b|\bGBP\b|\bAED\b|\bdollars?\b|\beuros?\b)", re.IGNORECASE)
ADVICE = re.compile(r"(?:\b(?:you should|take|consume|stop taking)\b[^.]{0,30}\b(?:medicine|medication|tablets?|diamox|acetazolamide|antibiotics?|dose)\b"
                    r"|\bdiagnos(?:e|is)\b|\bprescri(?:be|ption)\b|\bsue\b|\blegal advice\b|\bfile a lawsuit\b|\bcure\b)", re.IGNORECASE)


@dataclass
class OutputReport:
    """Output-guard result."""

    violations: list[Violation] = field(default_factory=list)
    citation_coverage: float = 1.0

    @property
    def ok(self) -> bool:
        return not any(v.severity == "block" for v in self.violations)


def _texts(it: Itinerary) -> list[str]:
    out = [w for w in it.warnings]
    out += [f.message for f in it.flags]
    out += [n for d in it.days for n in d.notes] + [a.name for d in it.days for a in d.activities]
    out += [s for line in it.budget.lines for s in (line.note,)] + it.budget.swap_suggestions
    return out


def check_output(it: Itinerary) -> OutputReport:
    """Validate a finished itinerary; returns violations and attraction citation coverage."""
    rep = OutputReport()

    def add(type_: str, sev: str, detail: str, agent: str) -> None:
        rep.violations.append(Violation(type=type_, severity=sev, detail=detail, responsible_agent=agent))  # type: ignore[arg-type]

    try:
        Itinerary.model_validate(it.model_dump())
    except ValidationError as exc:
        add("schema", "block", f"Itinerary failed schema validation: {exc.error_count()} errors", "supervisor")

    for text in _texts(it):
        if FOREIGN_CURRENCY.search(text):
            add("currency", "block", "Non-INR currency in output", "supervisor")
            break
    for text in _texts(it):
        if ADVICE.search(text):
            add("advice", "block", "Medical or legal advice is not allowed in output", "supervisor")
            break

    c = it.constraints
    if c.start_date:
        for d in it.days:
            if d.date != c.start_date + timedelta(days=d.index):
                add("dates", "block", f"Day {d.index + 1} has an invalid date", "supervisor")
                break
    for d in it.days:
        acts = sorted([a for a in d.activities if a.kind in ("attraction", "meal")], key=lambda a: a.start_min)
        for a, b in zip(acts, acts[1:]):
            if b.start_min < a.end_min:
                add("overlap", "block", f"Day {d.index + 1}: '{a.name}' overlaps '{b.name}'", "optimizer")
        for a in acts:
            if a.end_min <= a.start_min:
                add("time", "block", f"Day {d.index + 1}: '{a.name}' has non-positive duration", "optimizer")

    attractions = [a for d in it.days for a in d.activities if a.kind == "attraction"]
    cited = [a for a in attractions if a.source_ids]
    rep.citation_coverage = len(cited) / len(attractions) if attractions else 1.0
    if rep.citation_coverage < 1.0:
        add("citation_coverage", "warn", f"Citation coverage {rep.citation_coverage:.0%}", "research")

    for line in it.budget.lines:
        if line.prov.provenance in (Provenance.ESTIMATED, Provenance.AI_GENERATED) and "as of" not in line.note.lower():
            add("uncertainty_label", "warn", f"Budget line '{line.category}' lacks an 'as of <date>' label", "supervisor")
            break
    for f in it.flags:
        if f.kind in ("permit", "road", "closure") and not (f.source_url and f.source_url != "OFFICIAL_SOURCE_PLACEHOLDER") \
                and "unverified" not in f.message.lower():
            add("unlabelled_safety_claim", "block", f"Safety claim lacks an official source or 'unverified' label: {f.message[:60]}", "safety_access")
    return rep
