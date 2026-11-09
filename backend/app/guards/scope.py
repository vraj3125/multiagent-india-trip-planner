"""Scope guard: India-only. Gazetteer first, optional LLM classifier for unknown places."""
from __future__ import annotations

import re
from dataclasses import dataclass

from app.models.schemas import Destination
from app.retrieval.text import DEVANAGARI

STATES_UTS = [
    "andhra pradesh", "arunachal pradesh", "assam", "bihar", "chhattisgarh", "goa", "gujarat", "haryana", "himachal pradesh",
    "jharkhand", "karnataka", "kerala", "madhya pradesh", "maharashtra", "manipur", "meghalaya", "mizoram", "nagaland", "odisha",
    "punjab", "rajasthan", "sikkim", "tamil nadu", "telangana", "tripura", "uttar pradesh", "uttarakhand", "west bengal",
    "andaman and nicobar", "chandigarh", "dadra and nagar haveli", "daman and diu", "delhi", "jammu and kashmir", "ladakh",
    "lakshadweep", "puducherry", "northeast", "north east", "himachal", "bengal",
]
MAJOR_PLACES = [
    "mumbai", "delhi", "bengaluru", "bangalore", "kolkata", "chennai", "hyderabad", "pune", "agra", "varanasi", "amritsar",
    "rishikesh", "haridwar", "mysore", "mysuru", "ooty", "munnar", "kochi", "alleppey", "alappuzha", "hampi", "goa", "pondicherry",
    "khajuraho", "ujjain", "nashik", "shirdi", "lucknow", "patna", "bhopal", "indore", "nainital", "mussoorie", "jim corbett",
    "andaman", "port blair", "kanyakumari", "madurai", "rameswaram", "puri", "konark", "gaya", "bodh gaya", "kashmir", "srinagar", "gulmarg",
    "chandigarh", "surat", "nagpur", "ranchi", "raipur", "dehradun", "jammu", "kasauli", "coorg", "mahabaleshwar", "lonavala",
]
FOREIGN = [
    "dubai", "abu dhabi", "uae", "paris", "france", "london", "uk", "england", "usa", "america", "new york", "singapore", "bali",
    "indonesia", "thailand", "bangkok", "phuket", "malaysia", "kuala lumpur", "nepal", "kathmandu", "pokhara", "bhutan", "thimphu",
    "paro", "maldives", "sri lanka", "colombo", "bangladesh", "dhaka", "pakistan", "lahore", "karachi", "china", "tibet", "lhasa",
    "japan", "tokyo", "kyoto", "switzerland", "italy", "rome", "spain", "germany", "australia", "sydney", "canada", "turkey", "istanbul",
    "egypt", "cairo", "vietnam", "hanoi", "cambodia", "myanmar", "korea", "seoul", "hong kong", "mauritius", "afghanistan", "kabul",
    "europe", "africa", "russia", "moscow", "greece", "portugal", "netherlands", "amsterdam", "oman", "qatar", "doha", "saudi", "mecca",
    "nepal border", "kailash", "mansarovar",
]
_DEV_FOREIGN = {"दुबई": "dubai", "पेरिस": "paris", "नेपाल": "nepal", "भूटान": "bhutan", "थाईलैंड": "thailand", "सिंगापुर": "singapore",
                "मालदीव": "maldives", "लंदन": "london", "बाली": "bali"}

REFUSAL = ("BharatVoyage plans trips inside India only, so I can't plan {place}. "
           "I can plan a similar experience in India, for example Rajasthan, Goa, Kerala, Himachal/Ladakh or the Northeast. Shall I?")
CLARIFY_UNCOVERED = ("{place} is in India, but I don't have curated details for it yet. "
                     "Would you like a nearby popular destination, or tell me another city or state?")
CLARIFY_NONE = "Which part of India would you like to visit (for example Rajasthan, Goa, Kerala, Ladakh, Himachal or Sikkim)?"


@dataclass
class ScopeVerdict:
    """Outcome of the scope guard."""

    status: str  # in_scope | refuse | clarify
    message: str = ""
    place: str | None = None


_ORIGIN_CLAUSE = re.compile(r"\bfrom\s+(?:the\s+)?[a-z]+(?:\s+(?!(?:to|for|in|on|starting)\b)[a-z]+)?|\b[a-z]+\s+se\b")


def _contains(text: str, term: str) -> bool:
    return re.search(rf"(?<![a-z]){re.escape(term)}(?![a-z])", text) is not None


class ScopeGuard:
    """Gazetteer-based India scope check."""

    def __init__(self, destinations: list[Destination]) -> None:
        self._covered: list[str] = []
        for d in destinations:
            self._covered += [d.name.lower(), d.id.replace("_", " "), d.state.lower(), *d.aliases]
        self._covered += ["gujarat", "rajasthan", "ladakh", "himachal pradesh", "himachal", "sikkim", "northeast", "north east",
                          "meghalaya", "assam", "arunachal pradesh", "west bengal", "rann of kutch", "spiti", "kutch",
                          "goa", "kerala", "karnataka", "tamil nadu", "maharashtra", "uttar pradesh", "uttarakhand", "madhya pradesh", "odisha",
                          "punjab", "jammu and kashmir", "kashmir", "andaman", "telangana", "andhra pradesh", "bihar", "jharkhand", "chhattisgarh"]

    def check(self, text: str, origin: str | None = None) -> ScopeVerdict:
        """Refuse foreign destinations/legs, clarify uncovered or missing ones."""
        t = text.lower()
        for dev, en in _DEV_FOREIGN.items():
            t = t.replace(dev, en)
        for dev, en in DEVANAGARI.items():
            t = t.replace(dev, en)
        # Foreign terms win, except when the word is also an Indian place used as origin ("delhi to dubai" still has foreign).
        for f in FOREIGN:
            if _contains(t, f):
                return ScopeVerdict("refuse", REFUSAL.format(place=f.title()), f)
        dest_t = _ORIGIN_CLAUSE.sub(" ", t)  # "from Delhi" / "Delhi se" name the origin, not the destination
        if any(_contains(dest_t, c) for c in self._covered):
            return ScopeVerdict("in_scope")
        for p in [*STATES_UTS, *MAJOR_PLACES]:
            if _contains(dest_t, p):
                return ScopeVerdict("clarify", CLARIFY_UNCOVERED.format(place=p.title()), p)
        return ScopeVerdict("clarify", CLARIFY_NONE)
