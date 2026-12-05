"""Build the front desk graph."""

from __future__ import annotations

from typing import Any

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from gigops_agents.config import Settings, build_chat_model
from gigops_agents.front_desk.schemas import TriageResult
from gigops_agents.front_desk.state import FrontDeskState
from gigops_agents.front_desk.triage import TriageModel, make_triage_node


def build_triage_graph(model: TriageModel) -> CompiledStateGraph[Any, Any, Any, Any]:
    graph = StateGraph(FrontDeskState)
    graph.add_node("triage", make_triage_node(model))
    graph.add_edge(START, "triage")
    graph.add_edge("triage", END)
    return graph.compile()


def build_live_triage_model(settings: Settings) -> TriageModel:
    """The real model, asked to answer only in the TriageResult form. Live runs only."""
    return build_chat_model(settings).with_structured_output(TriageResult)
