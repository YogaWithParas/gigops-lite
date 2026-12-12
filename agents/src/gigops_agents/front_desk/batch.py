"""Stage 4: triage a whole inbox in parallel with LangGraph's Send API (map-reduce).

dispatch --Send--> process_one (one copy per message, run in parallel)
         <--reducer-- results (merged into one list)
collect: put results back in inbox order and count them
"""

from __future__ import annotations

import operator
from typing import Annotated, Any, Literal, TypedDict

from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Send
from pydantic import BaseModel, ConfigDict

from gigops_agents.front_desk.graph import (
    DEFAULT_THRESHOLD,
    FrontDeskModels,
    build_front_desk_graph,
)
from gigops_agents.front_desk.resolve_tools import (
    AuditSink,
)
from gigops_agents.front_desk.schemas import Category, InboxMessage
from gigops_agents.live import LiveCallLimitError

DEFAULT_CONCURRENCY = 4


class ItemResult(BaseModel):
    """The outcome for one message. `status="error"` means it failed on its own."""

    model_config = ConfigDict(extra="forbid")

    position: int  # place in the inbox, used to restore order
    message_id: str
    status: Literal["ok", "error"]
    route: str | None = None
    category: Category | None = None
    confidence: float | None = None
    clarifying_question: str | None = None
    draft_reply: str | None = None
    draft_warnings: list[str] = []
    draft_error: str | None = None
    audit_errors: list[str] = []
    error: str | None = None


class BatchState(TypedDict, total=False):
    messages: list[InboxMessage]
    # The reducer (operator.add) merges the lists returned by every parallel branch.
    results: Annotated[list[ItemResult], operator.add]
    summary: dict[str, int]


class OneMessage(TypedDict):
    """What each parallel branch receives through Send."""

    position: int
    message: InboxMessage


def order_results(results: list[ItemResult]) -> list[ItemResult]:
    """Put results back in inbox order.

    LangGraph already merges parallel branches in the order they were sent, not the order
    they finish, so this is a safety net that makes the order part of our own contract.
    """
    return sorted(results, key=lambda r: r.position)


def build_batch_graph(
    models: FrontDeskModels,
    threshold: float = DEFAULT_THRESHOLD,
    audit: AuditSink | None = None,
) -> CompiledStateGraph[Any, Any, Any, Any]:
    front_desk = build_front_desk_graph(models, threshold, audit=audit)

    def dispatch(state: BatchState) -> list[Send]:
        return [
            Send("process_one", OneMessage(position=i, message=m))
            for i, m in enumerate(state["messages"])
        ]

    def process_one(state: OneMessage) -> dict[str, Any]:
        message = state["message"]
        try:
            out = front_desk.invoke({"message": message})
        except LiveCallLimitError:
            raise  # the spending cap must stop the whole batch, never be skipped
        except Exception as exc:  # one bad message must not stop the others
            failed = ItemResult(
                position=state["position"],
                message_id=message.id,
                status="error",
                error=f"{type(exc).__name__}: {exc}"[:300],
            )
            return {"results": [failed]}
        triage = out.get("triage")
        done = ItemResult(
            position=state["position"],
            message_id=message.id,
            status="ok",
            route=out.get("route"),
            category=triage.category if triage else None,
            confidence=triage.confidence if triage else None,
            clarifying_question=out.get("clarifying_question"),
            draft_reply=out.get("draft_reply"),
            draft_warnings=out.get("draft_warnings") or [],
            draft_error=out.get("draft_error"),
            audit_errors=out.get("audit_errors") or [],
        )
        return {"results": [done]}

    def collect(state: BatchState) -> dict[str, Any]:
        ordered = order_results(state.get("results", []))
        summary: dict[str, int] = {"total": len(ordered)}
        for result in ordered:
            key = result.route if result.status == "ok" and result.route else "error"
            summary[key] = summary.get(key, 0) + 1
        return {"summary": summary}

    graph = StateGraph(BatchState)
    graph.add_node("process_one", process_one, input_schema=OneMessage)
    graph.add_node("collect", collect)
    graph.add_conditional_edges(START, dispatch, ["process_one"])
    graph.add_edge("process_one", "collect")
    graph.add_edge("collect", END)
    return graph.compile()


def run_batch(
    models: FrontDeskModels,
    messages: list[InboxMessage],
    threshold: float = DEFAULT_THRESHOLD,
    concurrency: int = DEFAULT_CONCURRENCY,
    audit: AuditSink | None = None,
) -> tuple[list[ItemResult], dict[str, int]]:
    """Triage every message in parallel (at most `concurrency` at once).

    Returns results in inbox order plus counts per route.
    """
    if concurrency < 1:
        raise ValueError("concurrency must be at least 1")
    if not messages:
        return [], {"total": 0}
    config: RunnableConfig = {"max_concurrency": concurrency}
    out = build_batch_graph(models, threshold, audit).invoke({"messages": messages}, config=config)
    return order_results(out["results"]), out["summary"]
