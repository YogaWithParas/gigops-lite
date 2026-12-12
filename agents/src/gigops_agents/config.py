"""Settings for the agents service, read from environment variables (and agents/.env).

Nothing here talks to a model. `build_chat_model` is only called by code paths that
are allowed to make real (paid) calls, and it refuses to start without a key.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel

Provider = Literal["anthropic", "openai"]

AGENTS_DIR = Path(__file__).resolve().parents[2]
KEY_VARIABLE: dict[Provider, str] = {
    "anthropic": "ANTHROPIC_API_KEY",
    "openai": "OPENAI_API_KEY",
}


class ConfigError(ValueError):
    """A setting is missing or invalid. The message says exactly what to fix."""


@dataclass(frozen=True)
class Settings:
    provider: Provider
    model: str
    api_key: str | None = field(repr=False)
    langsmith_api_key: str | None = field(repr=False)
    langsmith_tracing: bool
    api_url: str
    confidence_threshold: float
    max_live_calls: int
    judge_model: str | None = None  # optional different model for LLM-as-judge
    batch_concurrency: int = 4  # how many inbox messages are processed at once

    @property
    def key_variable(self) -> str:
        return KEY_VARIABLE[self.provider]


def load_env_file(path: Path | None = None) -> None:
    """Load agents/.env if it exists. Real environment variables win over the file."""
    env_path = path or AGENTS_DIR / ".env"
    if env_path.exists():
        load_dotenv(env_path, override=False)


def _blank_to_none(value: str | None) -> str | None:
    if value is None or not value.strip():
        return None
    return value.strip()


def _float(env: Mapping[str, str], name: str, default: float, low: float, high: float) -> float:
    raw = _blank_to_none(env.get(name))
    if raw is None:
        return default
    try:
        value = float(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be a number, got {raw!r}.") from exc
    if not low <= value <= high:
        raise ConfigError(f"{name} must be between {low} and {high}, got {value}.")
    return value


def _int(env: Mapping[str, str], name: str, default: int) -> int:
    raw = _blank_to_none(env.get(name))
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be a whole number, got {raw!r}.") from exc
    if value < 1:
        raise ConfigError(f"{name} must be at least 1, got {value}.")
    return value


def read_settings(env: Mapping[str, str] | None = None) -> Settings:
    """Build Settings from a mapping (defaults to os.environ). Never needs a key."""
    source = os.environ if env is None else env
    provider = (_blank_to_none(source.get("GIGOPS_LLM_PROVIDER")) or "anthropic").lower()
    if provider not in KEY_VARIABLE:
        raise ConfigError(f"GIGOPS_LLM_PROVIDER must be 'anthropic' or 'openai', got {provider!r}.")
    typed_provider: Provider = "anthropic" if provider == "anthropic" else "openai"
    model = _blank_to_none(source.get("GIGOPS_LLM_MODEL"))
    if model is None:
        raise ConfigError(
            "GIGOPS_LLM_MODEL is not set. Copy agents/.env.example to agents/.env and "
            "choose a model (see docs/agents/NEEDS_YOU.md, 'Credits and keys')."
        )
    return Settings(
        provider=typed_provider,
        model=model,
        api_key=_blank_to_none(source.get(KEY_VARIABLE[typed_provider])),
        langsmith_api_key=_blank_to_none(source.get("LANGSMITH_API_KEY")),
        langsmith_tracing=(source.get("LANGSMITH_TRACING", "").strip().lower() == "true"),
        api_url=(_blank_to_none(source.get("GIGOPS_API_URL")) or "http://localhost:4000").rstrip(
            "/"
        ),
        confidence_threshold=_float(source, "GIGOPS_CONFIDENCE_THRESHOLD", 0.6, 0.0, 1.0),
        max_live_calls=_int(source, "GIGOPS_MAX_LIVE_CALLS", 50),
        judge_model=_blank_to_none(source.get("GIGOPS_JUDGE_MODEL")),
        batch_concurrency=_int(source, "GIGOPS_BATCH_CONCURRENCY", 4),
    )


def require_live_credentials(settings: Settings) -> None:
    """Fail with a clear message before any paid call if the provider key is missing."""
    if settings.api_key is None:
        raise ConfigError(
            f"{settings.key_variable} is not set, so live model calls are disabled. "
            "Add it to agents/.env (never commit it). Steps: docs/agents/NEEDS_YOU.md, "
            "'Credits and keys'."
        )


def tracing_enabled(settings: Settings) -> bool:
    """LangSmith tracing is on only when it is asked for AND a key is present."""
    return settings.langsmith_tracing and settings.langsmith_api_key is not None


def build_chat_model(settings: Settings) -> BaseChatModel:
    """Create the real chat model. Only for live runs; tests use fakes instead.

    Side effect: when tracing is not fully set up (flag AND key), this turns LangSmith
    tracing off in this process's environment (both the current and the legacy
    variable), so a half-configured setup never tries to send traces without a key.
    """
    require_live_credentials(settings)
    if not tracing_enabled(settings):
        os.environ["LANGSMITH_TRACING"] = "false"
        os.environ["LANGCHAIN_TRACING_V2"] = "false"
    model: BaseChatModel = init_chat_model(
        settings.model, model_provider=settings.provider, api_key=settings.api_key
    )
    return model
