"""Build the front desk graph."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from gigops_agents.config import Settings, build_chat_model
from gigops_agents.front_desk.review import make_needs_human_node
from gigops_agents.front_desk.routing import (
    WriterModel,
    after_resolve,
    choose_route,
    make_clarify_node,
    make_resolve_node,
)
from gigops_agents.front_desk.schemas import TriageResult
from gigops_agents.front_desk.state import FrontDeskState, Route
from gigops_agents.front_desk.triage import TriageModel, make_triage_node

DEFAULT_THRESHOLD = 0.6


@dataclass(frozen=True)
class FrontDeskModels:
    triage: TriageModel  # fills in the TriageResult form
    writer: WriterModel  # writes clarifying questions and reply drafts


def build_triage_graph(model: TriageModel) -> CompiledStateGraph[Any, Any, Any, Any]:
    """Stage 1 graph: triage only."""
    graph = StateGraph(FrontDeskState)
    graph.add_node("triage", make_triage_node(model))
    graph.add_edge(START, "triage")
    graph.add_edge("triage", END)
    return graph.compile()


def build_front_desk_graph(
    models: FrontDeskModels,
    threshold: float = DEFAULT_THRESHOLD,
    checkpointer: BaseCheckpointSaver[Any] | None = None,
) -> CompiledStateGraph[Any, Any, Any, Any]:
    """Triage, then route to clarify, needs_human or resolve.

    With a checkpointer, `needs_human` pauses for a reviewer (Stage 5). Without one it
    just marks the case escalated (Stage 2 behaviour, used by the batch run).
    """
    if not 0.0 <= threshold <= 1.0:
        raise ValueError("threshold must be between 0 and 1")

    def route(state: FrontDeskState) -> Route:
        return choose_route(state, threshold)

    graph = StateGraph(FrontDeskState)
    graph.add_node("triage", make_triage_node(models.triage))
    graph.add_node("clarify", make_clarify_node(models.writer))
    graph.add_node("needs_human", make_needs_human_node(pause=checkpointer is not None))
    graph.add_node("resolve", make_resolve_node(models.writer))
    graph.add_edge(START, "triage")
    graph.add_conditional_edges(
        "triage",
        route,
        {"clarify": "clarify", "needs_human": "needs_human", "resolve": "resolve"},
    )
    graph.add_conditional_edges(
        "resolve", after_resolve, {"needs_human": "needs_human", "done": END}
    )
    graph.add_edge("clarify", END)
    graph.add_edge("needs_human", END)
    return graph.compile(checkpointer=checkpointer)


def build_live_triage_model(settings: Settings) -> TriageModel:
    """The real model, asked to answer only in the TriageResult form. Live runs only."""
    return build_chat_model(settings).with_structured_output(TriageResult)


def build_live_models(settings: Settings) -> FrontDeskModels:
    chat = build_chat_model(settings)
    return FrontDeskModels(triage=chat.with_structured_output(TriageResult), writer=chat)
