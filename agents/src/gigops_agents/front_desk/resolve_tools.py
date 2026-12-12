"""Stage 6: the resolve step with tools (a ToolNode loop with a cap) and audit events.

resolve --(model asked for tools)--> tools --> resolve --(text)--> done or needs_human

The loop stops after MAX_TOOL_CALLS tool calls in total. Calls past the cap are not run;
the model is told the limit was reached and must answer with what it has.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from typing import Any, Literal, Protocol

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.runnables import Runnable
from langchain_core.tools import BaseTool
from langgraph.prebuilt import ToolNode

from gigops_agents.front_desk.prompts import (
    RESOLVE_SYSTEM_PROMPT,
    RESOLVE_TOOLS_RULES,
    resolve_user_prompt,
)
from gigops_agents.front_desk.routing import WriterModel, _text, after_writer, check_draft
from gigops_agents.front_desk.state import FrontDeskNode, FrontDeskState
from gigops_agents.gigops_api import GigOpsApi, GigOpsApiError

MAX_TOOL_CALLS = 4
LIMIT_NOTE = "Tool call limit reached. Write the reply now using only what you already have."
ID_PATTERN = re.compile(r"\b(?:TASK|JOB|AG|AUD)-\d+\b")


def successful_results(tool_results: Sequence[str]) -> list[Any]:
    """Only real records count as facts. Failures, skips and ToolNode "Error: ..." text can
    echo an id the model made up, so they are ignored."""
    records: list[Any] = []
    for result in tool_results:
        try:
            records.append(json.loads(result))
        except ValueError:
            continue
    return records


# Only structured fields count as facts. Free text (such as an ai.* audit summary that
# says "mentions TASK-9999, which no tool result confirmed") must never confirm an id.
ID_FIELDS = frozenset({"id", "taskId", "jobId", "entityId", "assignedAgentId", "agentId"})
# Record text a reply may quote word for word without it counting as the model's own words.
QUOTABLE_FIELDS = frozenset({"title", "name"})


def _field_values(value: Any, fields: frozenset[str]) -> list[str]:
    if isinstance(value, list):
        return [v for item in value for v in _field_values(item, fields)]
    if not isinstance(value, dict):
        return []
    if str(value.get("eventType", "")).startswith("ai."):
        return []  # our own audit events are not facts about GigOps records
    found = [str(v) for k, v in value.items() if k in fields and isinstance(v, str)]
    nested = [v for item in value.values() for v in _field_values(item, fields)]
    return found + nested


def unsupported_ids(draft: str, message_text: str, tool_results: Sequence[str]) -> list[str]:
    """GigOps ids in the draft that neither the sender nor a successful lookup mentioned."""
    known = set(ID_PATTERN.findall(message_text))
    for record in successful_results(tool_results):
        for text in _field_values(record, ID_FIELDS):
            known.update(ID_PATTERN.findall(text))
    return sorted(set(ID_PATTERN.findall(draft)) - known)


def check_tool_draft(draft: str, tool_results: Sequence[str]) -> list[str]:
    """check_draft, but a record's title or name quoted word for word (such as a task
    titled "...refund request") is not treated as the model promising money."""
    own_words = draft
    quoted = {
        s
        for r in successful_results(tool_results)
        for s in _field_values(r, QUOTABLE_FIELDS)
        if len(s) >= 8
    }
    for text in sorted(quoted, key=len, reverse=True):
        own_words = own_words.replace(text, "")
    warnings = [w for w in check_draft(own_words) if not w.startswith("too long")]
    return [w for w in check_draft(draft) if w.startswith("too long")] + warnings


def _text_only_prompt(
    history: Sequence[BaseMessage], new: Sequence[BaseMessage]
) -> list[BaseMessage]:
    """At the cap, the plain writer has no tools bound. Providers reject tool calls and
    tool results in a request without tools, so pass the results as plain text instead."""
    messages = [*history, *new]
    base = [m for m in messages if isinstance(m, (SystemMessage, HumanMessage))][:2]
    results = [str(m.content) for m in messages if isinstance(m, ToolMessage)]
    lookup = "\n".join(f"- {r}" for r in results) or "- (none)"
    return [*base, HumanMessage(content=f"Lookup results so far:\n{lookup}\n\n{LIMIT_NOTE}")]


def _tool_results(state: FrontDeskState) -> list[str]:
    return [
        str(m.content) for m in state.get("resolve_messages") or [] if isinstance(m, ToolMessage)
    ]


def make_tool_resolve_node(writer: WriterModel, tool_writer: Runnable[Any, Any]) -> FrontDeskNode:
    def resolve(state: FrontDeskState) -> dict[str, Any]:
        message = state["message"]
        triage = state.get("triage")
        if triage is None:
            raise ValueError("resolve needs a valid triage result")
        history: list[BaseMessage] = list(state.get("resolve_messages") or [])
        new: list[BaseMessage] = []
        if not history:
            new = [
                SystemMessage(content=RESOLVE_SYSTEM_PROMPT + RESOLVE_TOOLS_RULES),
                HumanMessage(
                    content=resolve_user_prompt(triage.category, message.sender_role, message.text)
                ),
            ]
        used = state.get("tool_calls_used", 0)
        if used >= MAX_TOOL_CALLS:
            reply = writer.invoke(_text_only_prompt(history, new))
        else:
            reply = tool_writer.invoke([*history, *new])
            if isinstance(reply, AIMessage) and reply.tool_calls:
                return {"resolve_messages": [*new, reply]}
        draft = _text(reply)
        if not draft:
            return {
                "resolve_messages": new,
                "route": "needs_human",
                "status": "escalated",
                "draft_error": "writer returned an empty reply",
            }
        results = _tool_results(state)
        warnings = check_tool_draft(draft, results)
        for unknown in unsupported_ids(draft, message.text, results):
            warnings.append(f"mentions {unknown}, which no tool result confirmed")
        return {
            "resolve_messages": new,
            "route": "resolve",
            "status": "drafted",
            "draft_reply": draft,
            "draft_warnings": warnings,
        }

    return resolve


def make_tools_node(tools: Sequence[BaseTool]) -> FrontDeskNode:
    tool_node = ToolNode(list(tools), messages_key="resolve_messages")

    def tools_step(state: FrontDeskState) -> dict[str, Any]:
        last = state["resolve_messages"][-1]
        assert isinstance(last, AIMessage)
        used = state.get("tool_calls_used", 0)
        allowed = last.tool_calls[: max(0, MAX_TOOL_CALLS - used)]
        skipped = last.tool_calls[len(allowed) :]
        results: list[BaseMessage] = []
        if allowed:
            only_allowed = AIMessage(content="", tool_calls=allowed)
            out = tool_node.invoke({"resolve_messages": [only_allowed]})
            results.extend(out["resolve_messages"])
        # Every tool call needs an answer, or providers reject the next request.
        results.extend(
            ToolMessage(
                content=f"Skipped: {LIMIT_NOTE}", tool_call_id=call["id"] or "", name=call["name"]
            )
            for call in skipped
        )
        return {"resolve_messages": results, "tool_calls_used": used + len(allowed) + len(skipped)}

    return tools_step


def after_resolve_step(state: FrontDeskState) -> Literal["tools", "needs_human", "done"]:
    messages = state.get("resolve_messages") or []
    if (
        messages
        and isinstance(messages[-1], AIMessage)
        and messages[-1].tool_calls
        and state.get("status") is None
    ):
        return "tools"
    return after_writer(state)


class AuditSink(Protocol):
    """Where ai.* audit events go. Raises GigOpsApiError if the write fails."""

    def record(self, event_type: str, entity_type: str, entity_id: str, summary: str) -> None: ...


class ApiAuditSink:
    def __init__(self, api: GigOpsApi) -> None:
        self.api = api

    def record(self, event_type: str, entity_type: str, entity_id: str, summary: str) -> None:
        self.api.post_audit(event_type, entity_type, entity_id, summary)


def emit(audit: AuditSink | None, event_type: str, entity_id: str, summary: str) -> dict[str, Any]:
    """Write one audit event. A failed write is recorded in state and never stops the case."""
    if audit is None:
        return {}
    try:
        audit.record(event_type, "message", entity_id, summary)
    except GigOpsApiError as exc:
        return {"audit_errors": [f"{event_type}: {exc}"]}
    return {}


def with_triage_audit(node: FrontDeskNode, audit: AuditSink | None) -> FrontDeskNode:
    def triage_then_audit(state: FrontDeskState) -> dict[str, Any]:
        update = node(state)
        result = update.get("triage")
        summary = (
            f"Triaged as {result.category} (confidence {result.confidence:.2f})"
            if result is not None
            else "Triage answer was invalid; sent to clarify"
        )
        return {**update, **emit(audit, "ai.triage.completed", state["message"].id, summary)}

    return triage_then_audit


def make_request_review_node(audit: AuditSink | None) -> FrontDeskNode:
    """Runs once before the pause (so the event is not repeated when the case resumes)."""

    def request_review(state: FrontDeskState) -> dict[str, Any]:
        triage = state.get("triage")
        reason = (
            state.get("draft_error")
            or "; ".join(state.get("draft_warnings") or [])
            or (f"category {triage.category}" if triage else "needs a person")
        )
        return emit(audit, "ai.review.requested", state["message"].id, f"Review needed: {reason}")

    return request_review


def make_record_decision_node(audit: AuditSink | None) -> FrontDeskNode:
    def record_decision(state: FrontDeskState) -> dict[str, Any]:
        decision = state.get("review_decision")
        if decision is None:  # no-pause graphs: escalated, nobody decided yet
            return {}
        summary = f"{decision} by {state.get('reviewer')}"
        return emit(audit, "ai.review.decided", state["message"].id, summary)

    return record_decision
