"""Fake chat models for tests. Free, offline and deterministic."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage


class FakeToolCallingChatModel(GenericFakeChatModel):
    """GenericFakeChatModel that accepts bind_tools, so with_structured_output works on it.

    Feed it AIMessages that carry tool_calls, the way a real provider answers.
    """

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> Any:
        return self


def tool_call_message(args: dict[str, Any], name: str = "TriageResult") -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": "call-1"}])
