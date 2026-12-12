from __future__ import annotations

import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel

from gigops_agents.config import (
    ConfigError,
    build_chat_model,
    read_settings,
    require_live_credentials,
    tracing_enabled,
)
from gigops_agents.live import LiveCallBudget, LiveCallLimitError

BASE = {"GIGOPS_LLM_PROVIDER": "anthropic", "GIGOPS_LLM_MODEL": "claude-haiku-5-5"}


def test_defaults_without_any_key() -> None:
    settings = read_settings(BASE)
    assert settings.provider == "anthropic"
    assert settings.api_key is None
    assert settings.confidence_threshold == 0.6
    assert settings.max_live_calls == 50
    assert settings.api_url == "http://localhost:4000"
    assert not tracing_enabled(settings)


def test_missing_model_gives_clear_message() -> None:
    with pytest.raises(ConfigError, match="GIGOPS_LLM_MODEL is not set"):
        read_settings({"GIGOPS_LLM_PROVIDER": "openai"})


def test_unknown_provider_rejected() -> None:
    with pytest.raises(ConfigError, match="must be 'anthropic' or 'openai'"):
        read_settings({**BASE, "GIGOPS_LLM_PROVIDER": "azure"})


@pytest.mark.parametrize(
    ("provider", "variable"), [("anthropic", "ANTHROPIC_API_KEY"), ("openai", "OPENAI_API_KEY")]
)
def test_live_call_without_key_names_the_missing_variable(provider: str, variable: str) -> None:
    settings = read_settings({**BASE, "GIGOPS_LLM_PROVIDER": provider})
    with pytest.raises(ConfigError, match=variable):
        require_live_credentials(settings)
    with pytest.raises(ConfigError, match="NEEDS_YOU.md"):
        build_chat_model(settings)


def test_key_only_counts_for_the_chosen_provider() -> None:
    settings = read_settings({**BASE, "OPENAI_API_KEY": "sk-test"})
    assert settings.api_key is None


def test_bad_threshold_rejected() -> None:
    with pytest.raises(ConfigError, match="between 0.0 and 1.0"):
        read_settings({**BASE, "GIGOPS_CONFIDENCE_THRESHOLD": "1.5"})
    with pytest.raises(ConfigError, match="must be a number"):
        read_settings({**BASE, "GIGOPS_CONFIDENCE_THRESHOLD": "high"})


def test_tracing_needs_flag_and_key() -> None:
    assert not tracing_enabled(read_settings({**BASE, "LANGSMITH_TRACING": "true"}))
    on = read_settings({**BASE, "LANGSMITH_TRACING": "true", "LANGSMITH_API_KEY": "ls-test"})
    assert tracing_enabled(on)


def test_live_call_budget_stops_at_cap() -> None:
    budget = LiveCallBudget(2)
    budget.take()
    budget.take()
    with pytest.raises(LiveCallLimitError, match="cap reached"):
        budget.take()


def test_fake_model_works_offline(fake_chat_model: GenericFakeChatModel) -> None:
    assert fake_chat_model.invoke("hi").text == "GigOps agents are online."


def test_repr_never_shows_keys() -> None:
    settings = read_settings(
        {**BASE, "ANTHROPIC_API_KEY": "sk-secret", "LANGSMITH_API_KEY": "ls-x"}
    )
    assert "sk-secret" not in repr(settings)
    assert "ls-x" not in repr(settings)
