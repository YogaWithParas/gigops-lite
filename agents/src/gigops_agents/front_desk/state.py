"""The data that travels through the front desk graph (LangGraph "state")."""

from __future__ import annotations

from typing import Any, Protocol, TypedDict

from gigops_agents.front_desk.schemas import InboxMessage, TriageResult


class FrontDeskState(TypedDict, total=False):
    message: InboxMessage
    triage: TriageResult | None
    # Set when the model's answer could not be trusted (bad shape or values).
    triage_error: str | None


class FrontDeskNode(Protocol):
    """A graph node: reads the state, returns only the fields it changes."""

    def __call__(self, state: FrontDeskState) -> dict[str, Any]: ...
