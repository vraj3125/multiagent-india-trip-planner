"""Booking stub. SIMULATED ONLY: no payments, no real reservations. Runs only after human approval."""
from __future__ import annotations

import hashlib

from app.models.schemas import Itinerary


def simulate_booking(it: Itinerary) -> dict:
    """Return fake confirmations for legs and stays, clearly labelled as simulated."""
    def ref(*parts: object) -> str:
        return "SIM-" + hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:8].upper()

    items = [{"type": "transport", "mode": l.chosen.mode, "label": l.chosen.label, "reference": ref(it.trip_id, "t", i), "status": "SIMULATED"}
             for i, l in enumerate(it.legs)]
    items += [{"type": "stay", "name": h.name, "reference": ref(it.trip_id, "h", h.id), "status": "SIMULATED"} for h in it.hotels.values()]
    return {"simulated": True, "payment": "none", "notice": "Simulation only. No payment taken and nothing was booked.", "items": items}
