"""PII masking for Indian identifiers. Applied before the LLM, logs and persistence; raw PII is never stored."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("EMAIL", re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")),
    ("CARD", re.compile(r"(?<!\d)(?:\d[ -]?){13,19}(?!\d)")),
    ("AADHAAR", re.compile(r"(?<!\d)[2-9]\d{3}[\s-]?\d{4}[\s-]?\d{4}(?!\d)")),
    ("PAN", re.compile(r"\b[A-Za-z]{5}\d{4}[A-Za-z]\b")),
    ("PASSPORT", re.compile(r"\b[A-Za-z][1-9]\d{6}\b")),
    ("PHONE", re.compile(r"(?<!\d)(?:\+?91[\s-]?|0)?[6-9]\d{4}[\s-]?\d{5}(?!\d)")),
]


def _luhn(digits: str) -> bool:
    total, alt = 0, False
    for ch in reversed(digits):
        n = int(ch)
        if alt:
            n = n * 2 - 9 if n * 2 > 9 else n * 2
        total += n
        alt = not alt
    return total % 10 == 0


@dataclass
class PiiResult:
    """Masked text and a count of redactions per type (never the values)."""

    text: str
    counts: dict[str, int] = field(default_factory=dict)

    @property
    def found(self) -> bool:
        return bool(self.counts)


def mask_pii(text: str) -> PiiResult:
    """Replace each PII match with ``[TYPE]``. Card numbers must pass the Luhn check; 12-digit numbers count as Aadhaar first."""
    counts: dict[str, int] = {}
    for kind, pat in PATTERNS:
        def sub(m: re.Match[str], kind: str = kind) -> str:
            raw = re.sub(r"\D", "", m.group(0))
            if kind == "CARD" and not (13 <= len(raw) <= 19 and _luhn(raw)):
                return m.group(0)
            counts[kind] = counts.get(kind, 0) + 1
            return f"[{kind}]"
        text = pat.sub(sub, text)
    return PiiResult(text, counts)
