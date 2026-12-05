"""Shared test fixtures. No test in this suite may call a real model."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

LIVE_VARIABLES = [
    "ANTHROPIC_API_KEY",
    "OPENAI_API_KEY",
    "LANGSMITH_API_KEY",
    "LANGSMITH_TRACING",
    "GIGOPS_LLM_PROVIDER",
    "GIGOPS_LLM_MODEL",
    "GIGOPS_MAX_LIVE_CALLS",
    "GIGOPS_CONFIDENCE_THRESHOLD",
    "LANGCHAIN_TRACING_V2",
    "GIGOPS_JUDGE_MODEL",
]


@pytest.fixture(autouse=True)
def no_live_credentials(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Remove every key from the environment so a test can never reach a real provider."""
    for name in LIVE_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    yield


@pytest.fixture
def fake_chat_model() -> GenericFakeChatModel:
    """A chat model that replies with canned text, offline and free."""
    return GenericFakeChatModel(messages=iter([AIMessage(content="GigOps agents are online.")]))
