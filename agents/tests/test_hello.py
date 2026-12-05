from __future__ import annotations

import subprocess

import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from langchain_core.messages.ai import UsageMetadata

from gigops_agents.config import AGENTS_DIR
from gigops_agents.scripts import hello


def test_dry_run_makes_no_call(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(hello, "load_env_file", lambda: None)
    monkeypatch.setenv("GIGOPS_LLM_MODEL", "claude-haiku-5-5")
    assert hello.main([]) == 0
    assert "Dry run" in capsys.readouterr().out


def test_live_without_key_exits_with_clear_message(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(hello, "load_env_file", lambda: None)
    monkeypatch.setenv("GIGOPS_LLM_MODEL", "claude-haiku-5-5")
    assert hello.main(["--live"]) == 2
    assert "ANTHROPIC_API_KEY is not set" in capsys.readouterr().err


def test_env_file_is_git_ignored() -> None:
    assert (AGENTS_DIR / ".env.example").exists()
    result = subprocess.run(
        ["git", "check-ignore", "-q", str(AGENTS_DIR / ".env")],
        cwd=AGENTS_DIR,
        check=False,
    )
    assert result.returncode == 0, "agents/.env must be git-ignored"


def test_max_calls_must_fit_the_cap(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(hello, "load_env_file", lambda: None)
    monkeypatch.setenv("GIGOPS_LLM_MODEL", "claude-haiku-5-5")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-not-real")
    monkeypatch.setenv("GIGOPS_MAX_LIVE_CALLS", "5")
    built: list[object] = []
    monkeypatch.setattr(hello, "build_chat_model", lambda s: built.append(s))
    assert hello.main(["--live", "--max-calls", "0"]) == 2
    assert hello.main(["--live", "--max-calls", "6"]) == 2
    assert "between 1 and 5" in capsys.readouterr().err
    assert built == [], "no model may be built when the cap is invalid"


def test_live_success_path_with_fake_model(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(hello, "load_env_file", lambda: None)
    monkeypatch.setenv("GIGOPS_LLM_MODEL", "claude-haiku-5-5")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-not-real")
    usage = UsageMetadata(input_tokens=12, output_tokens=6, total_tokens=18)
    fake = GenericFakeChatModel(
        messages=iter([AIMessage(content="GigOps agents are online.", usage_metadata=usage)])
    )
    monkeypatch.setattr(hello, "build_chat_model", lambda settings: fake)
    assert hello.main(["--live"]) == 0
    out = capsys.readouterr().out
    assert "Model: anthropic:claude-haiku-5-5" in out
    assert "Reply: GigOps agents are online." in out
    assert "'total_tokens': 18" in out
    assert "Live calls used: 1" in out
