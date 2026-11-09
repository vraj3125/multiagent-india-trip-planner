"""Conversational edit interpreter: free text -> structured ``ReplanSpec`` that re-runs only affected agents."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.agents.preference import PreferenceAgent, parse_budget, parse_duration, parse_travellers
from app.graph.planning import Overrides
from app.graph.supervisor import AFFECTS, ReplanSpec
from app.models.schemas import Constraints, Itinerary, Travellers
from app.retrieval.hybrid import KnowledgeBase

CHEAPER = re.compile(r"\b(cheaper|cheap|budget[- ]friendly|reduce (?:the )?cost|save money|lower (?:the )?cost|sasta|kam kharcha|economical)\b", re.I)
ADD_DAY = re.compile(r"\b(?:add|one more|extra|another|plus one)\s+(?:a\s+)?day\b|\bek (?:aur )?din (?:aur|badha)", re.I)
SHORTEN_DAY = re.compile(r"\b(?:remove|drop|one less|minus one)\s+(?:a\s+)?day\b", re.I)
REMOVE = re.compile(r"\b(?:remove|skip|drop|delete|cancel|hata(?:o|do)?|nahi jana)\b", re.I)
AVOID = re.compile(r"\b(?:avoid|no|not|without|nahi)\s+(trains?|flights?|buses|bus|road|taxi)\b", re.I)
COMFORT = re.compile(r"\bcomfort(?: level)?\s*(?:to|:)?\s*(budget|mid|premium|auto)\b|\b(luxury|premium)\s+(?:hotels?|stays?|meals?)\b", re.I)
HOTEL_PICK = re.compile(r"\b(?:choose|pick|select|stay at|switch to)\s+(?:the\s+)?hotel\s+(.+)", re.I)
ADD_PLACE = re.compile(r"\b(?:add|include|also visit|plus|aur)\b", re.I)
MODE_WORD = {"train": "train", "trains": "train", "flight": "flight", "flights": "flight", "bus": "bus", "buses": "bus", "road": "road", "taxi": "road"}


@dataclass
class EditOutcome:
    """Interpretation result."""

    spec: ReplanSpec | None
    understood: bool
    message: str = ""
    kinds: list[str] = field(default_factory=list)


class EditInterpreter:
    """Rule-based interpretation (English/Hinglish) of edit requests against the current itinerary."""

    def __init__(self, pref: PreferenceAgent, kb: KnowledgeBase) -> None:
        self._pref, self._kb = pref, kb

    def interpret(self, text: str, cur: Itinerary) -> EditOutcome:
        """Translate ``text`` into the smallest set of changes and the agents they invalidate."""
        c = cur.constraints.model_copy(deep=True)
        parsed = self._pref.parse(text)
        base = Constraints()
        ov = Overrides.from_dict(cur.meta.get("overrides"))
        kinds: list[str] = []
        reasons: list[str] = []
        banned: list[str] = []
        t = text.lower()

        if REMOVE.search(t):
            for d in cur.days:
                for a in d.activities:
                    if a.kind == "attraction" and a.name.lower() in t:
                        banned.append(a.id)
                        reasons.append(f"Removed {a.name} on request")
            if banned:
                kinds.append("remove")
        if ADD_DAY.search(t):
            c.duration_days += 1
            kinds.append("duration")
            reasons.append("Added one day")
        elif SHORTEN_DAY.search(t) and c.duration_days > 1:
            c.duration_days -= 1
            kinds.append("duration")
            reasons.append("Removed one day")
        elif (n := parse_duration(t)) and n != c.duration_days:
            c.duration_days = n
            kinds.append("duration")
            reasons.append(f"Trip length set to {n} days")
        if parsed.start_date and parsed.start_date != c.start_date:
            c.start_date = parsed.start_date
            kinds.append("start_date")
            reasons.append(f"Start date moved to {parsed.start_date.isoformat()}")
        if (b := parse_budget(t)) and b != c.budget_inr:
            c.budget_inr = b
            kinds.append("budget")
            reasons.append(f"Budget set to ₹{b:,.0f}")
        if CHEAPER.search(t):
            ov.tier_down = min(2, ov.tier_down + 1)
            if "flight" not in ov.avoid_modes:
                ov.avoid_modes.append("flight")
            kinds.append("cheaper")
            reasons.append("Switched to cheaper stays and transport on request")
        if m := COMFORT.search(t):
            level = (m[1] or "premium").lower()
            c.comfort = "premium" if level == "luxury" else level  # type: ignore[assignment]
            ov.tier_down = 0
            kinds.append("comfort")
            reasons.append(f"Comfort level set to {c.comfort}")
        if m := HOTEL_PICK.search(t):
            wanted = m[1].strip().rstrip(".").lower()
            for city, opts in cur.hotel_options.items():
                hit = next((h for h in opts if wanted and (wanted in h.name.lower() or h.name.lower() in wanted)), None)
                if hit:
                    ov.hotel_pick[city] = hit.id
                    kinds.append("hotel")
                    reasons.append(f"Hotel in {city.replace('_', ' ')} set to {hit.name}")
        for m in AVOID.finditer(t):
            mode = MODE_WORD[m[1].lower()]
            if mode not in ov.avoid_modes:
                ov.avoid_modes.append(mode)
            kinds.append("transport")
            reasons.append(f"Avoiding {mode}")
        if parsed.transport_pref != "any" and parsed.transport_pref != c.transport_pref and not AVOID.search(t):
            c.transport_pref = parsed.transport_pref
            kinds.append("transport")
            reasons.append(f"Preferred transport: {parsed.transport_pref}")
        for field_name, kind in (("pace", "pace"), ("diet", "diet"), ("mobility", "mobility")):
            new, default = getattr(parsed, field_name), getattr(base, field_name)
            if new != default and new != getattr(c, field_name):
                setattr(c, field_name, new)
                kinds.append(kind)
                reasons.append(f"{field_name.capitalize()} changed to {new}")
        if parsed.travellers != Travellers() and parsed.travellers != c.travellers and re.search(r"\b(adult|child|kid|people|parents|senior|elderly|family|solo|couple)", t):
            c.travellers = parse_travellers(t)
            kinds.append("travellers")
            reasons.append("Traveller group changed")
        new_interests = [i for i in parsed.interests if i not in c.interests]
        if new_interests:
            c.interests = [*c.interests, *new_interests]
            kinds.append("interests")
            reasons.append(f"More focus on {', '.join(new_interests)}")
        if ADD_PLACE.search(t) and parsed.destination:
            names = [parsed.destination, *parsed.also_visit]
            existing = {cur_c.lower() for cur_c in [c.destination or "", *c.also_visit]}
            planned = {self._kb.by_id[i].name.lower() for i in cur.city_ids}
            fresh = [n for n in names if n.lower() not in existing and n.lower() not in planned]
            if fresh:
                c.also_visit = [*c.also_visit, *fresh]
                kinds.append("destination")
                reasons.append(f"Added {', '.join(fresh)}")
        if not kinds:
            return EditOutcome(None, False, "I couldn't tell what to change. Try e.g. 'make it cheaper', 'add a day', 'remove Amer Fort', 'avoid flights' or 'make it relaxed'.")
        agents: set[str] = set()
        for k in kinds:
            agents |= AFFECTS[k]
        spec = ReplanSpec(reason="; ".join(dict.fromkeys(reasons)), constraints=c, agents=agents, overrides=ov.as_dict(), banned_ids=banned,
                          reasons=list(dict.fromkeys(reasons)))
        return EditOutcome(spec, True, spec.reason, list(dict.fromkeys(kinds)))
