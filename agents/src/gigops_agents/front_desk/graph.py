"""Build the front desk graph."""

from __future__ import annotations

from collections.abc import Hashable, Sequence
from dataclasses import dataclass
from typing import Any

from langchain_core.runnables import Runnable
from langchain_core.tools import BaseTool
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from gigops_agents.config import Settings, build_chat_model
from gigops_agents.front_desk.resolve_tools import (
    AuditSink,
    after_resolve_step,
    make_record_decision_node,
    make_request_review_node,
    make_tool_resolve_node,
    make_tools_node,
    with_triage_audit,
)
from gigops_agents.front_desk.review import make_needs_human_node
from gigops_agents.front_desk.routing import (
    WriterModel,
    after_writer,
    choose_route,
    make_clarify_node,
    make_resolve_node,
)
from gigops_agents.front_desk.schemas import TriageResult
from gigops_agents.front_desk.state import FrontDeskState, Route
from gigops_agents.front_desk.tools import make_tools
from gigops_agents.front_desk.triage import TriageModel, make_triage_node
from gigops_agents.gigops_api import GigOpsApi

DEFAULT_THRESHOLD = 0.6


@dataclass(frozen=True)
class FrontDeskModels:
    triage: TriageModel  # fills in the TriageResult form
    writer: WriterModel  # writes clarifying questions and reply drafts
    # Stage 6 (optional): tools for resolve, and the writer bound to them (model.bind_tools).
    tools: Sequence[BaseTool] = ()
    tool_writer: Runnable[Any, Any] | None = None

    def __post_init__(self) -> None:
        if bool(self.tools) != (self.tool_writer is not None):
            raise ValueError("give both tools and tool_writer, or neither")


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
    audit: AuditSink | None = None,
) -> CompiledStateGraph[Any, Any, Any, Any]:
    """Triage, then route to clarify, needs_human or resolve.

    With a checkpointer, `needs_human` pauses for a reviewer (Stage 5). Without one it
    just marks the case escalated (Stage 2 behaviour, used by the batch run).
    With `audit`, ai.* events are written (Stage 6); a failed write never stops a case.
    """
    if not 0.0 <= threshold <= 1.0:
        raise ValueError("threshold must be between 0 and 1")

    def route(state: FrontDeskState) -> Route:
        return choose_route(state, threshold)

    graph = StateGraph(FrontDeskState)
    graph.add_node("triage", with_triage_audit(make_triage_node(models.triage), audit))
    graph.add_node("clarify", make_clarify_node(models.writer))
    graph.add_node("request_review", make_request_review_node(audit))
    graph.add_node("needs_human", make_needs_human_node(pause=checkpointer is not None))
    graph.add_node("record_decision", make_record_decision_node(audit))
    graph.add_edge(START, "triage")
    graph.add_conditional_edges(
        "triage",
        route,
        {"clarify": "clarify", "needs_human": "request_review", "resolve": "resolve"},
    )
    after: dict[Hashable, str] = {"needs_human": "request_review", "done": END}
    graph.add_conditional_edges("clarify", after_writer, after)
    if models.tool_writer is not None:
        graph.add_node("resolve", make_tool_resolve_node(models.writer, models.tool_writer))
        graph.add_node("tools", make_tools_node(models.tools))
        graph.add_conditional_edges("resolve", after_resolve_step, {**after, "tools": "tools"})
        graph.add_edge("tools", "resolve")
    else:
        graph.add_node("resolve", make_resolve_node(models.writer))
        graph.add_conditional_edges("resolve", after_writer, after)
    graph.add_edge("request_review", "needs_human")
    graph.add_edge("needs_human", "record_decision")
    graph.add_edge("record_decision", END)
    return graph.compile(checkpointer=checkpointer)


def build_live_triage_model(settings: Settings) -> TriageModel:
    """The real model, asked to answer only in the TriageResult form. Live runs only."""
    return build_chat_model(settings).with_structured_output(TriageResult)


def build_live_models(settings: Settings, api: GigOpsApi | None = None) -> FrontDeskModels:
    """The real models. With `api`, resolve can look up facts with the Stage 6 tools."""
    chat = build_chat_model(settings)
    triage = chat.with_structured_output(TriageResult)
    if api is None:
        return FrontDeskModels(triage=triage, writer=chat)
    tools = make_tools(api)
    return FrontDeskModels(
        triage=triage, writer=chat, tools=tools, tool_writer=chat.bind_tools(tools)
    )
