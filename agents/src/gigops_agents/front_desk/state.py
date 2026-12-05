"""The data that travels through the front desk graph (LangGraph "state")."""

from __future__ import annotations

from typing import Any, Literal, Protocol, TypedDict

from gigops_agents.front_desk.schemas import InboxMessage, TriageResult

Route = Literal["clarify", "needs_human", "resolve"]
Status = Literal["awaiting_info", "escalated", "drafted", "approved", "rejected"]


class FrontDeskState(TypedDict, total=False):
    message: InboxMessage
    triage: TriageResult | None
    # Set when the model's answer could not be trusted (bad shape or values).
    triage_error: str | None
    # Which path the router chose, and the outcome of that path.
    route: Route
    status: Status
    clarifying_question: str | None
    draft_reply: str | None
    # Rule breaks found in the draft (too long, money promises). A person must check these.
    draft_warnings: list[str]
    # Set when the writer failed to produce any text; the message goes to a person.
    draft_error: str | None
    # Stage 5: filled in when a person decides a paused case.
    review_decision: str | None
    reviewer: str | None
    final_reply: str | None  # what may be sent: the approved draft or the reviewer's edit
    review_error: str | None  # set if a reviewer kept sending invalid answers


class FrontDeskNode(Protocol):
    """A graph node: reads the state, returns only the fields it changes."""

    def __call__(self, state: FrontDeskState) -> dict[str, Any]: ...
