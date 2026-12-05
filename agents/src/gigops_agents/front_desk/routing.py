"""Stage 2: decide where each triaged message goes, and the three destination nodes."""

from __future__ import annotations

from typing import Any

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from langchain_core.runnables import Runnable

from gigops_agents.front_desk.prompts import (
    CLARIFY_SYSTEM_PROMPT,
    RESOLVE_SYSTEM_PROMPT,
    resolve_user_prompt,
    triage_user_prompt,
)
from gigops_agents.front_desk.state import FrontDeskNode, FrontDeskState, Route

# A plain chat model that returns a message with text (used to write questions and replies).
WriterModel = Runnable[list[BaseMessage], Any]

HUMAN_CATEGORIES = frozenset({"payout", "qa_dispute"})


def choose_route(state: FrontDeskState, threshold: float) -> Route:
    """The routing rule. Pure function: easy to test and to explain."""
    triage = state.get("triage")
    if triage is None or triage.confidence < threshold:
        return "clarify"
    if triage.category in HUMAN_CATEGORIES:
        return "needs_human"
    return "resolve"


def _text(reply: Any) -> str:
    text = reply.text if hasattr(reply, "text") else str(reply)
    cleaned = str(text).strip()
    if not cleaned:
        raise ValueError("writer model returned an empty reply")
    return cleaned


def make_clarify_node(writer: WriterModel) -> FrontDeskNode:
    def clarify(state: FrontDeskState) -> dict[str, Any]:
        message = state["message"]
        prompt: list[BaseMessage] = [
            SystemMessage(content=CLARIFY_SYSTEM_PROMPT),
            HumanMessage(content=triage_user_prompt(message.sender_role, message.text)),
        ]
        question = _text(writer.invoke(prompt))
        return {"route": "clarify", "status": "awaiting_info", "clarifying_question": question}

    return clarify


def needs_human(state: FrontDeskState) -> dict[str, Any]:
    """Money and disputes are never answered automatically. Stage 5 adds the real pause."""
    return {"route": "needs_human", "status": "escalated"}


def make_resolve_node(writer: WriterModel) -> FrontDeskNode:
    def resolve(state: FrontDeskState) -> dict[str, Any]:
        message = state["message"]
        triage = state.get("triage")
        if triage is None:  # the router never sends invalid triage here
            raise ValueError("resolve needs a valid triage result")
        prompt: list[BaseMessage] = [
            SystemMessage(content=RESOLVE_SYSTEM_PROMPT),
            HumanMessage(
                content=resolve_user_prompt(triage.category, message.sender_role, message.text)
            ),
        ]
        return {
            "route": "resolve",
            "status": "drafted",
            "draft_reply": _text(writer.invoke(prompt)),
        }

    return resolve
