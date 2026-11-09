"""Preference & Constraint agent: EN/Hindi/Hinglish text -> validated ``Constraints`` (rules first, LLM fills gaps)."""
from __future__ import annotations

import logging
import re
from datetime import date

from app.integrations.places import PlaceRegistry
from app.llm import LLMClient
from app.models.schemas import Constraints, Travellers
from app.retrieval.hybrid import KnowledgeBase, understand
from app.retrieval.text import DEVANAGARI

MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
MONTH_ALT = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*"
INTEREST_WORDS = {
    "temple": "spiritual", "temples": "spiritual", "spiritual": "spiritual", "mandir": "spiritual", "monastery": "spiritual",
    "fort": "heritage", "forts": "heritage", "palace": "heritage", "palaces": "heritage", "heritage": "heritage", "history": "history",
    "kila": "heritage", "wildlife": "wildlife", "safari": "safari", "tiger": "wildlife", "jungle": "wildlife", "trek": "trekking",
    "trekking": "trekking", "adventure": "adventure", "lake": "lakes", "lakes": "lakes", "jheel": "lakes", "desert": "desert",
    "food": "food", "street food": "food", "shopping": "shopping", "photography": "photography", "culture": "culture", "nature": "nature",
    "beach": "beach", "beaches": "beach", "snow": "snow", "hills": "hills", "hill": "hills", "romantic": "romantic", "craft": "craft", "tea": "tea", "bazaar": "shopping",
}
REGION_WORDS = {"himachal": "himachal pradesh", "northeast": "northeast sikkim", "north east": "northeast sikkim", "kutch": "gujarat",
                "ladakh": "ladakh"}
ORIGIN_PAT = [re.compile(r"\bfrom\s+([a-z]+(?: [a-z]+)?)"), re.compile(r"\b([a-z]+) se\b"), re.compile(r"\bstarting (?:in|from|at)\s+([a-z]+)")]


def _num(s: str) -> float:
    return float(s.replace(",", ""))


def _norm(text: str) -> str:
    t = text.lower()
    for dev, en in DEVANAGARI.items():
        t = t.replace(dev, en)
    return t.replace("दिन", " days").replace("रुपये", " rs").replace("₹", " rs ")


def parse_dates(t: str, today: date) -> date | None:
    """Extract a start date; month-only means the 1st of its next occurrence."""
    if m := re.search(r"\b(20\d{2})-(\d{2})-(\d{2})\b", t):
        return date(int(m[1]), int(m[2]), int(m[3]))
    if m := re.search(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+{MONTH_ALT}(?:\s+(20\d{{2}}))?", t):
        mo, day = MONTHS[m[2]], int(m[1])
        yr = int(m[3]) if m[3] else today.year
        d = date(yr, mo, min(day, 28 if mo == 2 else 30 if mo in (4, 6, 9, 11) else 31))
        return d if (m[3] or d >= today) else date(yr + 1, mo, d.day)
    if m := re.search(rf"\b{MONTH_ALT}\s+(\d{{1,2}})(?:st|nd|rd|th)?(?:,?\s+(20\d{{2}}))?\b", t):
        mo, day = MONTHS[m[1]], int(m[2])
        yr = int(m[3]) if m[3] else today.year
        d = date(yr, mo, min(day, 28 if mo == 2 else 30 if mo in (4, 6, 9, 11) else 31))
        return d if (m[3] or d >= today) else date(yr + 1, mo, d.day)
    if m := re.search(rf"\b(?:in|during|for|mein)\s+{MONTH_ALT}(?:\s+(20\d{{2}}))?\b|\b{MONTH_ALT}\s+(?:mein|me)\b", t):
        key = next(g for g in m.groups()[:1] + m.groups()[2:3] if g)
        mo = MONTHS[key]
        yr = int(m[2]) if m[2] else (today.year if date(today.year, mo, 1) >= today.replace(day=1) else today.year + 1)
        return date(yr, mo, 1)
    return None


def parse_duration(t: str) -> int | None:
    if m := re.search(r"\b(\d+)\s*n(?:ights?)?\s*/?\s*(\d+)\s*d(?:ays?)?\b", t):
        return int(m[2])
    if m := re.search(r"\b(\d{1,2})[-\s]*(?:days?|din)\b", t):
        return int(m[1])
    if re.search(r"\bweekend\b", t):
        return 3
    if re.search(r"\b(?:a|one|1) week\b|\bek hafte?\b", t):
        return 7
    return None


def parse_budget(t: str) -> float | None:
    mult = {"k": 1e3, "lakh": 1e5, "lac": 1e5, "l": 1e5, "lakhs": 1e5}
    if m := re.search(r"(?:rs\.?|inr)\s*([\d,]+(?:\.\d+)?)\s*(k|lakhs?|lac)?\b", t):
        return _num(m[1]) * mult.get(m[2] or "", 1)
    if m := re.search(r"\b([\d,]+(?:\.\d+)?)\s*(k|lakhs?|lac)\b", t):
        return _num(m[1]) * mult[m[2]]
    if m := re.search(r"(?:budget|under|within|upto|up to|around|about|kharcha|tak)\D{0,12}([\d,]{4,})", t):
        return _num(m[1])
    if m := re.search(r"\b([\d,]{4,})\s*(?:rs|rupees|inr|rupaye)\b", t):
        return _num(m[1])
    return None


def travellers_stated(t: str) -> bool:
    """True when the text says anything about who is travelling (count, solo, couple, family, kids, parents...)."""
    return bool(re.search(
        r"\b(?:\d+\s*(?:adults?|people|persons|pax|friends|travell?ers|log|kids?|children|child|bacche|bachche|seniors?)|solo|alone|akela|by myself|couple|honeymoon|"
        r"family|kids?|children|child|bacche|bachche|parents?|mom|dad|mother|father|grandparents?|grandmother|grandfather|senior|seniors|elderly|buzurg|maa|papa|"
        r"friends|wife|husband|partner|girlfriend|boyfriend|we|us|two of us|three of us|four of us)\b", t))


def parse_travellers(t: str) -> Travellers:
    adults, children, seniors = 2, 0, 0
    if re.search(r"\bsolo\b|\bby myself\b|\balone\b|\bakela\b", t):
        adults = 1
    if m := re.search(r"\b(\d+)\s*(?:adults?|people|persons|pax|friends|travell?ers|log)\b", t):
        adults = int(m[1])
    elif m := re.search(r"\bfamily of (\d+)\b", t):
        adults = int(m[1])
    elif re.search(r"\bcouple\b|\bhoneymoon\b|\bwith (?:my )?(?:wife|husband|girlfriend|boyfriend|partner)\b", t):
        adults = 2
    if m := re.search(r"\b(\d+)\s*(?:kids?|children|child|bacche|bachche)\b", t):
        children = int(m[1])
    elif re.search(r"\b(?:kids?|children|child|bacche|bachche)\b", t):
        children = 1
    if re.search(r"\b(?:parents?|mom|dad|mother|father|grandparents?|grandmother|grandfather|senior|elderly|buzurg|maa|papa)\b", t):
        seniors = 2 if re.search(r"parents|grandparents", t) else 1
        if m := re.search(r"\b(\d+)\s*(?:seniors?|elderly)\b", t):
            seniors = int(m[1])
        adults = max(1, adults - seniors) if adults > 1 and not re.search(r"\b\d+\s*adults?\b", t) else adults
    return Travellers(adults=adults, children=children, seniors=seniors)


def parse_interests(t: str) -> list[str]:
    found: list[str] = []
    for w, tag in INTEREST_WORDS.items():
        if re.search(rf"\b{re.escape(w)}\b", t) and tag not in found:
            found.append(tag)
    return found


def detect_language(raw: str) -> str:
    if re.search(r"[ऀ-ॿ]", raw):
        return "hi"
    hing = r"\b(?:mujhe|hum|chahiye|ghumna|ghoomna|jana|jaana|mein|din|kharcha|sasta|hai|karo|batao|parivar|se|ko|ka|ki|ke|bacche|ek)\b"
    return "hinglish" if len(re.findall(hing, raw.lower())) >= 2 else "en"


class PreferenceAgent:
    """Builds ``Constraints``. At most one clarifying question is ever asked."""

    name = "preference"

    def __init__(self, kb: KnowledgeBase, places: PlaceRegistry, llm: LLMClient, today: date | None = None, require_details: bool = False) -> None:
        self._kb, self._places, self._llm, self._require = kb, places, llm, require_details
        self._today = today or date.today()

    def _origin(self, t: str) -> str | None:
        for pat in ORIGIN_PAT:
            for m in pat.finditer(t):
                for cand in (m[1], m[1].split()[0]):
                    if oid := self._places.resolve_origin(cand):
                        return self._places.get(oid).name
        return None

    def parse(self, raw: str) -> Constraints:
        """Rule-based extraction from (already PII-masked) text."""
        t = _norm(raw)
        c = Constraints(language=detect_language(raw))  # type: ignore[arg-type]
        c.origin = self._origin(t)
        u = understand(self._kb, t)
        ents = [e for e in u.entities if not c.origin or self._kb.by_id[e].name.lower() != c.origin.lower()]
        if ents:
            c.destination = self._kb.by_id[ents[0]].name
            c.also_visit = [self._kb.by_id[e].name for e in ents[1:4]]
        elif u.states:
            c.region = u.states[0]
        else:
            c.region = next((v for k, v in REGION_WORDS.items() if k in t), None)
        c.start_date = parse_dates(t, self._today)
        duration = parse_duration(t)
        c.duration_days = duration or 5
        c.budget_inr = parse_budget(t)
        c.travellers = parse_travellers(t)
        c.interests = parse_interests(t)
        if re.search(r"\b(?:jain)\b", t):
            c.diet = "jain"
        elif re.search(r"\bvegan\b", t):
            c.diet = "vegan"
        elif re.search(r"\b(?:veg|vegetarian|shakahari|shaakahari|pure veg)\b", t):
            c.diet = "veg"
        elif re.search(r"\bhalal\b", t):
            c.diet = "halal"
        c.pace = "relaxed" if re.search(r"\b(?:relaxed|slow|easy|leisurely|aaram|unhurried)\b", t) else \
            "packed" if re.search(r"\b(?:packed|hectic|tight schedule|max(?:imum)? sightseeing|jam-packed)\b", t) else "moderate"
        if re.search(r"\bwheel ?chair\b", t):
            c.mobility = "wheelchair"
        elif re.search(r"\b(?:knee|limited mobility|cannot climb|can't climb|difficulty walking|walking problem|no stairs|bad back|slip disc)\b", t):
            c.mobility = "limited"
        c.age_group = "senior" if c.travellers.seniors else "family" if c.travellers.children else \
            "young" if re.search(r"\b(?:college|friends|backpack|students)\b", t) else "adult"
        c.transport_pref = "train" if re.search(r"\b(?:by train|train|rail|railway)\b", t) else \
            "flight" if re.search(r"\b(?:flight|fly|by air|plane)\b", t) else \
            "bus" if re.search(r"\b(?:by bus|bus)\b", t) else \
            "road" if re.search(r"\b(?:road trip|self[- ]drive|by road|by car|cab|taxi)\b", t) else "any"
        c.explicit = [f for f, given in (
            ("destination", bool(ents or u.states or c.region)), ("origin", bool(c.origin)), ("duration", duration is not None),
            ("start_date", c.start_date is not None), ("budget", c.budget_inr is not None), ("travellers", travellers_stated(t)),
            ("interests", bool(c.interests)), ("diet", c.diet != "any"),
            ("pace", bool(re.search(r"\b(?:relaxed|slow|easy|leisurely|aaram|unhurried|packed|hectic|tight schedule|jam-packed|max(?:imum)? sightseeing)\b", t))),
            ("transport", c.transport_pref != "any"), ("mobility", c.mobility != "normal")) if given]
        return c

    async def run(self, masked_text: str) -> Constraints:
        """Parse, let the LLM fill empty fields, validate, and set at most one clarifying question."""
        c = self.parse(masked_text)
        if not (c.destination or c.region):
            prompt = f"Extract trip constraints as JSON from the user request.\nUSER_REQUEST: {masked_text}\nKnown: {c.model_dump_json()}"
            try:
                llm_c, _ = await self._llm.generate_structured(prompt, Constraints)
            except Exception:  # quota/network errors must not kill the plan; the rule-based parse still stands
                logging.getLogger(__name__).warning("LLM constraint extraction failed; using rule-based parse only", exc_info=True)
            else:
                for field in ("destination", "region", "origin"):
                    if not getattr(c, field) and getattr(llm_c, field):
                        setattr(c, field, getattr(llm_c, field))
        t = _norm(masked_text)
        asks = {  # field -> (what we need, question fragment)
            "destination": "which part of India or which place you'd like to visit",
            "origin": "which city you're starting from",
            "duration": "how many days you have",
            "travellers": "who is travelling (adults, kids, seniors)",
        }
        need = []
        if not (c.destination or c.region):
            need.append("destination")
        if not c.origin:
            need.append("origin")
        if self._require and parse_duration(t) is None:
            need.append("duration")
        if self._require and not travellers_stated(t):
            need.append("travellers")
        if need:
            bits = [asks[n] for n in need]
            c.missing = need
            c.clarifying_question = (
                "Before I plan this, I need a couple of details: " + ", ".join(bits[:-1]) + (" and " if len(bits) > 1 else "") + bits[-1]
                + ". Just reply with the missing details, for example: \"from Delhi, 4 days, 2 adults\". "
                  "Budget, dates, diet and interests are optional; mention them if you want them respected exactly.")
        return Constraints.model_validate(c.model_dump())
