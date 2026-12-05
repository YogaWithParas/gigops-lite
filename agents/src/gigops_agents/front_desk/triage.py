"""The triage node: ask the model to fill in TriageResult, and never trust it blindly."""

from __future__ import annotations

from typing import Any

from langchain_core.exceptions import OutputParserException
from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from langchain_core.runnables import Runnable
from pydantic import ValidationError

from gigops_agents.front_desk.prompts import TRIAGE_SYSTEM_PROMPT, triage_user_prompt
from gigops_agents.front_desk.schemas import TriageResult
from gigops_agents.front_desk.state import FrontDeskNode, FrontDeskState

# Anything that takes chat messages and returns a TriageResult (or a dict shaped like one).
# In production: chat_model.with_structured_output(TriageResult). In tests: a stub.
TriageModel = Runnable[list[BaseMessage], Any]


def coerce_triage(output: Any) -> TriageResult:
    """Validate whatever the model returned. Raises ValueError if it breaks the form."""
    if isinstance(output, TriageResult):
        # Re-validate: model_construct or a buggy wrapper could bypass checks.
        return TriageResult.model_validate(output.model_dump())
    if isinstance(output, dict):
        return TriageResult.model_validate(output)
    raise ValueError(f"model returned {type(output).__name__}, expected a TriageResult")


def make_triage_node(model: TriageModel) -> FrontDeskNode:
    def triage(state: FrontDeskState) -> dict[str, Any]:
        message = state["message"]
        prompt: list[BaseMessage] = [
            SystemMessage(content=TRIAGE_SYSTEM_PROMPT),
            HumanMessage(content=triage_user_prompt(message.sender_role, message.text)),
        ]
        try:
            result = coerce_triage(model.invoke(prompt))
        except (ValidationError, OutputParserException, ValueError) as exc:
            # The answer broke the form: do not guess, ask for clarification later.
            return {"triage": None, "triage_error": f"invalid triage output: {exc}"[:500]}
        return {"triage": result, "triage_error": None}

    return triage
