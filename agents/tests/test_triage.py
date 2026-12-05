from __future__ import annotations

from typing import Any

import pytest
from langchain_core.exceptions import OutputParserException
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.runnables import RunnableLambda

from gigops_agents.front_desk.graph import build_triage_graph
from gigops_agents.front_desk.prompts import TRIAGE_SYSTEM_PROMPT
from gigops_agents.front_desk.samples import fixture_triage_model, load_inbox
from gigops_agents.front_desk.schemas import InboxMessage, TriageResult
from gigops_agents.live import LiveCallBudget, LiveCallLimitError, with_budget
from gigops_agents.scripts import triage_samples
from tests.fakes import FakeToolCallingChatModel, tool_call_message  # noqa: E402

MESSAGE = InboxMessage(id="t1", sender_role="worker", text="My payout is short by 8 tasks.")


def stub(output: Any) -> RunnableLambda[list[BaseMessage], Any]:
    def answer(_prompt: list[BaseMessage]) -> Any:
        if isinstance(output, Exception):
            raise output
        return output

    return RunnableLambda(answer)


def result(category: str, confidence: float = 0.9) -> dict[str, Any]:
    return {"summary": "s", "category": category, "confidence": confidence, "reason": "r"}


@pytest.mark.parametrize("category", ["payout", "qa_dispute", "task_ops", "general"])
def test_each_category_passes_through(category: str) -> None:
    state = build_triage_graph(stub(result(category))).invoke({"message": MESSAGE})
    assert isinstance(state["triage"], TriageResult)
    assert state["triage"].category == category
    assert state["triage_error"] is None


def test_pydantic_object_output_is_accepted() -> None:
    out = TriageResult(summary="s", category="payout", confidence=0.7, reason="r")
    state = build_triage_graph(stub(out)).invoke({"message": MESSAGE})
    assert state["triage"] == out


@pytest.mark.parametrize(
    "bad",
    [
        result("refund"),  # unknown category
        result("payout", 1.5),  # confidence above 1
        {"summary": "s", "category": "payout", "reason": "r"},  # missing confidence
        {**result("payout"), "extra": "x"},  # field outside the form
        "payout",  # not structured at all
        TriageResult.model_construct(summary="s", category="nope", confidence=0.5, reason="r"),
        OutputParserException("could not parse JSON"),
    ],
)
def test_broken_output_is_caught_not_crashing(bad: Any) -> None:
    state = build_triage_graph(stub(bad)).invoke({"message": MESSAGE})
    assert state["triage"] is None
    assert state["triage_error"] is not None
    assert state["triage_error"].startswith("invalid triage output")


def test_other_errors_are_not_hidden() -> None:
    with pytest.raises(ConnectionError):
        build_triage_graph(stub(ConnectionError("network down"))).invoke({"message": MESSAGE})


def test_prompt_states_the_edge_rules() -> None:
    seen: list[list[BaseMessage]] = []

    def capture(prompt: list[BaseMessage]) -> Any:
        seen.append(prompt)
        return result("general")

    build_triage_graph(RunnableLambda(capture)).invoke({"message": MESSAGE})
    assert "download a payout statement" in TRIAGE_SYSTEM_PROMPT
    assert "ONLY when money was paid, charged or withheld incorrectly" in TRIAGE_SYSTEM_PROMPT
    assert str(seen[0][0].content) == TRIAGE_SYSTEM_PROMPT
    assert str(seen[0][1].content).endswith(MESSAGE.text)
    assert "worker" in str(seen[0][1].content)


def test_samples_cover_every_category_and_two_vague_messages() -> None:
    inbox = load_inbox()
    assert len(inbox) == 10
    graph = build_triage_graph(fixture_triage_model())
    results = [graph.invoke({"message": m})["triage"] for m in inbox]
    assert all(r is not None for r in results)
    assert {r.category for r in results if r} == {"payout", "qa_dispute", "task_ops", "general"}
    assert sum(1 for r in results if r and r.confidence < 0.6) == 2


def test_budget_wrapper_stops_extra_calls() -> None:
    model = with_budget(stub(result("general")), LiveCallBudget(1))
    graph = build_triage_graph(model)
    graph.invoke({"message": MESSAGE})
    with pytest.raises(LiveCallLimitError):
        graph.invoke({"message": MESSAGE})


def test_script_live_without_key_stops(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(triage_samples, "load_env_file", lambda: None)
    monkeypatch.setenv("GIGOPS_LLM_MODEL", "claude-haiku-5-5")
    assert triage_samples.main(["--live"]) == 2
    assert "ANTHROPIC_API_KEY is not set" in capsys.readouterr().err


def test_real_structured_output_wrapper_on_fake_chat_model() -> None:
    """Runs the same with_structured_output path production uses, on a fake chat model."""
    chat = FakeToolCallingChatModel(
        messages=iter(
            [
                tool_call_message(result("payout", 0.8)),
                tool_call_message(result("refund")),  # breaks the form
                AIMessage(content="I cannot help with that."),  # no tool call at all
            ]
        )
    )
    graph = build_triage_graph(chat.with_structured_output(TriageResult))
    good = graph.invoke({"message": MESSAGE})
    assert good["triage"] is not None and good["triage"].category == "payout"
    for _ in range(2):
        bad = graph.invoke({"message": MESSAGE})
        assert bad["triage"] is None and bad["triage_error"]
