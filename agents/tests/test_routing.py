from __future__ import annotations

from typing import Any

import pytest
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.runnables import RunnableLambda

from gigops_agents.front_desk.graph import FrontDeskModels, build_front_desk_graph
from gigops_agents.front_desk.prompts import RESOLVE_SYSTEM_PROMPT
from gigops_agents.front_desk.routing import choose_route
from gigops_agents.front_desk.schemas import InboxMessage, TriageResult
from gigops_agents.live import LiveCallLimitError
from gigops_agents.scripts import export_graphs, triage_samples

MESSAGE = InboxMessage(id="r1", sender_role="client", text="Can we get a weekly report?")


def triage_stub(category: str | None, confidence: float = 0.9) -> RunnableLambda[Any, Any]:
    def answer(_: list[BaseMessage]) -> Any:
        if category is None:
            return "not a form"
        return {"summary": "s", "category": category, "confidence": confidence, "reason": "r"}

    return RunnableLambda(answer)


class RecordingWriter:
    def __init__(self, reply: str = "Thanks, here is what to do.") -> None:
        self.prompts: list[list[BaseMessage]] = []
        self.reply = reply

    def __call__(self, prompt: list[BaseMessage]) -> AIMessage:
        self.prompts.append(prompt)
        return AIMessage(content=self.reply)


def run(
    category: str | None, confidence: float = 0.9, threshold: float = 0.6
) -> tuple[dict[str, Any], RecordingWriter]:
    writer = RecordingWriter()
    models = FrontDeskModels(
        triage=triage_stub(category, confidence), writer=RunnableLambda(writer)
    )
    state = build_front_desk_graph(models, threshold).invoke({"message": MESSAGE})
    return state, writer


@pytest.mark.parametrize("category", ["payout", "qa_dispute"])
def test_money_and_disputes_go_to_a_human_without_any_draft(category: str) -> None:
    state, writer = run(category)
    assert state["route"] == "needs_human"
    assert state["status"] == "escalated"
    assert state.get("draft_reply") is None
    assert writer.prompts == [], "no reply may be drafted for money or disputes"


@pytest.mark.parametrize("category", ["task_ops", "general"])
def test_ops_and_general_get_a_draft_reply(category: str) -> None:
    state, writer = run(category)
    assert state["route"] == "resolve"
    assert state["status"] == "drafted"
    assert state["draft_reply"] == "Thanks, here is what to do."
    assert str(writer.prompts[0][0].content) == RESOLVE_SYSTEM_PROMPT
    assert f"Category: {category}" in str(writer.prompts[0][1].content)


def test_low_confidence_goes_to_clarify() -> None:
    state, _ = run("payout", confidence=0.3)
    assert state["route"] == "clarify"
    assert state["status"] == "awaiting_info"
    assert state["clarifying_question"]


def test_invalid_triage_goes_to_clarify() -> None:
    state, _ = run(None)
    assert state["triage"] is None
    assert state["route"] == "clarify"


def test_exactly_at_threshold_is_trusted() -> None:
    state, _ = run("general", confidence=0.6, threshold=0.6)
    assert state["route"] == "resolve"
    just_below, _ = run("general", confidence=0.5999, threshold=0.6)
    assert just_below["route"] == "clarify"


def test_threshold_is_configurable_and_validated() -> None:
    state, _ = run("general", confidence=0.7, threshold=0.8)
    assert state["route"] == "clarify"
    with pytest.raises(ValueError):
        run("general", threshold=1.2)


def test_choose_route_is_pure() -> None:
    triage = TriageResult(summary="s", category="task_ops", confidence=0.95, reason="r")
    assert choose_route({"message": MESSAGE, "triage": triage}, 0.6) == "resolve"
    assert choose_route({"message": MESSAGE, "triage": None}, 0.0) == "clarify"


@pytest.mark.parametrize(("category", "confidence"), [("general", 0.9), ("general", 0.2)])
def test_empty_writer_text_goes_to_a_person(category: str, confidence: float) -> None:
    models = FrontDeskModels(
        triage=triage_stub(category, confidence),
        writer=RunnableLambda(lambda _: AIMessage(content="  ")),
    )
    state = build_front_desk_graph(models).invoke({"message": MESSAGE})
    assert state["route"] == "needs_human"
    assert state["status"] == "escalated"
    assert "empty" in state["draft_error"]


def test_rule_breaking_draft_is_flagged() -> None:
    long_reply = "One. Two. Three. Four. Five. We will issue a refund today."
    models = FrontDeskModels(
        triage=triage_stub("general"),
        writer=RunnableLambda(lambda _: AIMessage(content=long_reply)),
    )
    state = build_front_desk_graph(models).invoke({"message": MESSAGE})
    # Stage 5: a draft that breaks the rules is not sent; it goes to a person with the draft.
    assert state["route"] == "needs_human" and state["status"] == "escalated"
    assert state["draft_reply"] == long_reply
    assert any("too long" in w for w in state["draft_warnings"])
    assert any("refund" in w for w in state["draft_warnings"])


def test_good_draft_has_no_warnings() -> None:
    state, _ = run("general")
    assert state["draft_warnings"] == []


def test_resolve_prompt_forbids_money_promises() -> None:
    assert "Never promise money, refunds, payouts or dates." in RESOLVE_SYSTEM_PROMPT
    assert "Fewer than 5 sentences" in RESOLVE_SYSTEM_PROMPT


def test_mermaid_picture_is_up_to_date() -> None:
    for name, render in export_graphs.PICTURES.items():
        path = export_graphs.GRAPHS_DIR / name
        assert path.read_text(encoding="utf-8") == render(), (
            "Graph changed: run `uv run python -m gigops_agents.scripts.export_graphs`"
        )
    path = export_graphs.GRAPHS_DIR / "front-desk.md"
    text = path.read_text(encoding="utf-8")
    for node in ("triage", "clarify", "needs_human", "resolve"):
        assert node in text


def test_script_offline_shows_every_route(capsys: pytest.CaptureFixture[str]) -> None:
    assert triage_samples.main([]) == 0
    out = capsys.readouterr().out
    assert "offline fixture" in out
    for message_id in [f"m{i:02d}" for i in range(1, 11)]:
        assert message_id in out
    for route in ("clarify", "needs_human", "resolve"):
        assert route in out


def test_script_stops_cleanly_when_cap_is_hit(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def boom(_: object) -> object:
        raise LiveCallLimitError("Live-call cap reached (1).")

    monkeypatch.setattr(triage_samples, "fixture_triage_model", lambda: RunnableLambda(boom))
    assert triage_samples.main([]) == 3
    assert "Stopped: Live-call cap reached" in capsys.readouterr().err


def test_script_reports_network_errors_per_message(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def down(_: object) -> object:
        raise ConnectionError("provider unreachable")

    monkeypatch.setattr(triage_samples, "fixture_triage_model", lambda: RunnableLambda(down))
    assert triage_samples.main([]) == 4  # every message is tried, but failures are not success
    captured = capsys.readouterr()
    out = captured.out
    assert "10 message(s) failed" in captured.err
    assert out.count("ConnectionError: provider unreachable") == 10
    assert "error 10" in out


def test_offline_script_honours_threshold_setting(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(triage_samples, "load_env_file", lambda: None)
    monkeypatch.setenv("GIGOPS_CONFIDENCE_THRESHOLD", "0.95")
    assert triage_samples.main([]) == 0
    out = capsys.readouterr().out
    assert "Confidence threshold: 0.95" in out
    assert "resolve" not in out.split("output", 1)[1]
