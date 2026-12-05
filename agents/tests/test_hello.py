from __future__ import annotations

import subprocess

import pytest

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
