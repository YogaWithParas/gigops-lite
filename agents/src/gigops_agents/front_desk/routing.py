"""Stage 2: decide where each triaged message goes, and the three destination nodes."""

from __future__ import annotations

import re
from typing import Any, Literal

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


MAX_SENTENCES = 4
MONEY_PROMISE = re.compile(
    r"\b(refund(ed)?|reimburs\w*|we will pay|will be paid|you will receive|compensat\w*|"
    r"credit(ed)? (to )?your)\b",
    re.IGNORECASE,
)


def _text(reply: Any) -> str:
    text = reply.text if hasattr(reply, "text") else str(reply)
    return str(text).strip()


def check_draft(draft: str) -> list[str]:
    """The prompt asks for these rules; this double-checks them, since models can ignore it."""
    warnings: list[str] = []
    sentences = [part for part in re.split(r"(?<=[.!?])\s+", draft) if part.strip()]
    if len(sentences) > MAX_SENTENCES:
        warnings.append(f"too long: {len(sentences)} sentences (limit {MAX_SENTENCES})")
    match = MONEY_PROMISE.search(draft)
    if match:
        warnings.append(f"possible money promise: {match.group(0)!r}")
    return warnings


def make_clarify_node(writer: WriterModel) -> FrontDeskNode:
    def clarify(state: FrontDeskState) -> dict[str, Any]:
        message = state["message"]
        prompt: list[BaseMessage] = [
            SystemMessage(content=CLARIFY_SYSTEM_PROMPT),
            HumanMessage(content=triage_user_prompt(message.sender_role, message.text)),
        ]
        question = _text(writer.invoke(prompt))
        if not question:
            return {
                "route": "needs_human",
                "status": "escalated",
                "draft_error": "writer returned an empty question",
            }
        return {"route": "clarify", "status": "awaiting_info", "clarifying_question": question}

    return clarify


def needs_human(state: FrontDeskState) -> dict[str, Any]:
    """Money and disputes are never answered automatically (no-pause version)."""
    return {"route": "needs_human", "status": "escalated"}


def after_resolve(state: FrontDeskState) -> Literal["needs_human", "done"]:
    """A draft with rule breaks, or no draft at all, goes to a person."""
    if state.get("draft_error") or state.get("draft_warnings"):
        return "needs_human"
    return "done"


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
        draft = _text(writer.invoke(prompt))
        if not draft:
            return {
                "route": "needs_human",
                "status": "escalated",
                "draft_error": "writer returned an empty reply",
            }
        return {
            "route": "resolve",
            "status": "drafted",
            "draft_reply": draft,
            "draft_warnings": check_draft(draft),
        }

    return resolve
