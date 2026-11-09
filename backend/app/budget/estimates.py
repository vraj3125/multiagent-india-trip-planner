"""Typical-cost estimates used when no official fee is known. Always labelled ESTIMATED; never presented as an official price."""
from __future__ import annotations

from app.models.schemas import Attraction

# category -> (INR per person, note). Orders of magnitude for Indian-resident adults; foreigners and special zones pay more.
FEE_BY_CATEGORY: dict[str, tuple[float, str]] = {
    "heritage": (100.0, "typical entry for a protected fort/palace/monument"),
    "museum": (100.0, "typical museum ticket"),
    "spiritual": (0.0, "temples, monasteries and ghats are usually free (donation optional)"),
    "park": (50.0, "typical garden/park ticket"),
    "lake": (0.0, "lakefronts are usually free"),
    "viewpoint": (0.0, "viewpoints are usually free"),
    "nature": (0.0, "nature spots are usually free; local permits may apply"),
    "village": (0.0, "village visits are usually free"),
    "craft": (0.0, "craft villages are usually free"),
    "city": (0.0, "free to walk around"),
    "culture": (0.0, "usually free"),
    "wildlife": (1800.0, "safari permit plus vehicle share"),
    "desert": (800.0, "camel/jeep experience"),
    "adventure": (1500.0, "activity operator charge"),
    "trek": (300.0, "guide / entry charge"),
}
TAG_ADDONS = {"boat": (400.0, "boat ride ticket"), "camel": (800.0, "camel ride"), "safari": (1800.0, "safari permit plus vehicle share")}


def estimate_fee(att: Attraction) -> tuple[float, str]:
    """Return (INR per person, human note) for an attraction with unknown official fee."""
    for tag, (amount, note) in TAG_ADDONS.items():
        if tag in att.tags or tag in att.name.lower():
            return amount, f"{note}, typical"
    amount, note = FEE_BY_CATEGORY.get(att.category, (0.0, "usually free"))
    return amount, note


def fee_label(amount: float, note: str) -> str:
    """Short UI-safe label."""
    return f"~₹{amount:,.0f} per person ({note}); verify at the gate" if amount > 0 else f"Usually free: {note}"


FOOD_PER_PERSON_INR = {"budget": 250.0, "mid": 500.0, "premium": 1200.0}
