"""Compile the supervisor graph: guards -> preference -> research -> select -> (safety | logistics | stay) -> optimize ->
budget -> critic loop -> output guard -> human approval interrupt -> booking stub."""
from __future__ import annotations

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.graph import END, START, StateGraph

from app.graph.nodes import PlannerNodes
from app.graph.state import TripState

SCHEMA_TYPES = ["GuardDecision", "Constraints", "Travellers", "SourceTier", "RankedDestination", "Provenance", "Leg", "Hotel", "Itinerary", "Flag",
                "Prov", "DayWeatherSummary", "Suggestion", "TransportOption", "Citation", "Violation", "Day", "Activity", "BudgetBreakdown", "BudgetLine"]
GUARD_ORDER = ["pii", "distress", "harmful", "injection", "scope"]


def build_graph(nodes: PlannerNodes):
    """Return a compiled graph with an in-memory checkpointer (needed for the approval interrupt)."""
    g = StateGraph(TripState)
    names = {
        "pii": nodes.pii, "distress": nodes.distress, "harmful": nodes.harmful, "injection": nodes.injection, "scope": nodes.scope,
        "preference": nodes.preference, "research": nodes.research, "select": nodes.select, "safety": nodes.safety,
        "logistics": nodes.logistics, "stay": nodes.stay, "optimize": nodes.optimize, "budget": nodes.budget, "critic": nodes.critic,
        "repair": nodes.repair, "output_guard": nodes.output_guard, "approval": nodes.approval, "booking": nodes.booking,
    }
    for name, fn in names.items():
        g.add_node(name, nodes.wrap(name, fn))

    g.add_edge(START, "pii")
    chain = GUARD_ORDER + ["preference", "research", "select"]
    for a, b in zip(chain, chain[1:]):
        g.add_conditional_edges(a, nodes.done, {"end": END, "next": b})
    g.add_conditional_edges("select", lambda s: "end" if nodes.done(s) == "end" else "fan", {"end": END, "fan": "fan_out"})
    g.add_node("fan_out", lambda s: {})
    for fan in ("safety", "logistics", "stay"):
        g.add_edge("fan_out", fan)
    g.add_edge(["safety", "logistics", "stay"], "optimize")
    g.add_conditional_edges("optimize", nodes.done, {"end": END, "next": "budget"})
    g.add_edge("budget", "critic")
    g.add_conditional_edges("critic", nodes.after_critic, {"repair": "repair", "output_guard": "output_guard", "end": END})
    g.add_edge("repair", "select")
    g.add_conditional_edges("output_guard", nodes.done, {"end": END, "next": "approval"})
    g.add_conditional_edges("approval", lambda s: "book" if s.get("status") == "approved" else "end", {"book": "booking", "end": END})
    g.add_edge("booking", END)
    serde = JsonPlusSerializer(allowed_msgpack_modules=[("app.models.schemas", n) for n in SCHEMA_TYPES])
    return g.compile(checkpointer=InMemorySaver(serde=serde))
