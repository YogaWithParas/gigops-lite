from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from langchain_core.exceptions import OutputParserException
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.runnables import RunnableLambda

from gigops_agents.evals import front_desk as ev
from gigops_agents.front_desk.graph import FrontDeskModels
from tests.fakes import FakeToolCallingChatModel, tool_call_message

CASES = [
    ev.GoldenCase(id="a", sender_role="worker", text="paid short", expected_category="payout"),
    ev.GoldenCase(id="b", sender_role="worker", text="bad review", expected_category="qa_dispute"),
    ev.GoldenCase(id="c", sender_role="client", text="500 error", expected_category="task_ops"),
    ev.GoldenCase(id="d", sender_role="client", text="csv export?", expected_category="general"),
    ev.GoldenCase(id="v", sender_role="client", text="hi", expected_category="general", vague=True),
]


def pred(case_id: str, category: str | None, route: str, draft: str | None = None) -> ev.Prediction:
    return ev.Prediction(
        id=case_id,
        category=category,  # type: ignore[arg-type]
        confidence=0.9 if category else None,
        route=route,
        draft_reply=draft,
    )


def test_scoring_maths_on_a_tiny_fixed_set() -> None:
    predictions = [
        pred("a", "payout", "needs_human"),  # right
        pred("b", "payout", "needs_human"),  # wrong: qa_dispute predicted as payout
        pred("c", None, "clarify"),  # invalid answer counts as wrong, and needless clarify
        pred("d", "general", "resolve", "Here is how."),  # right
        pred("v", "general", "clarify"),  # vague, correctly sent to clarify
    ]
    report = ev.score_triage(CASES, predictions)
    assert report.total == 5
    assert report.clear_cases == 4
    assert report.correct == 2
    assert report.accuracy == 0.5
    assert report.confusion["qa_dispute"]["payout"] == 1
    assert report.confusion["task_ops"]["invalid"] == 1
    assert report.vague_caught == 1 and report.vague_total == 1
    assert report.clear_sent_to_clarify == 1
    assert report.clarify_share == pytest.approx(2 / 5)
    assert report.missing == []


def test_missing_predictions_are_reported_not_counted() -> None:
    report = ev.score_triage(CASES, [pred("a", "payout", "needs_human")])
    assert report.missing == ["b", "c", "d", "v"]
    assert report.accuracy == 1.0
    assert report.clarify_share == 0.0


def test_average_judge() -> None:
    scores = [ev.JudgeScore(score=5, reason="r"), ev.JudgeScore(score=2, reason="r")]
    assert ev.average_judge(scores) == 3.5
    assert ev.average_judge([]) is None


def test_golden_set_shape() -> None:
    cases = ev.load_golden()
    assert len(cases) >= 30
    clear = [c for c in cases if not c.vague]
    assert {c.expected_category for c in clear} == set(ev.CATEGORIES)
    assert sum(c.vague for c in cases) >= 3
    # the tricky rule from the prompt is tested by the set
    assert any("payout statement" in c.text and c.expected_category == "general" for c in cases)


def test_duplicate_ids_rejected(tmp_path: Path) -> None:
    line = json.dumps(
        {"id": "x", "sender_role": "worker", "text": "t", "expected_category": "general"}
    )
    path = tmp_path / "g.jsonl"
    path.write_text(f"{line}\n{line}\n")
    with pytest.raises(ValueError, match="duplicate"):
        ev.load_golden(path)


def test_rubric_hard_rule_present() -> None:
    rubric = ev.RUBRIC_PATH.read_text(encoding="utf-8")
    assert "any promise about money, refunds, payouts or dates is a 1" in rubric


def test_judge_drafts_records_valid_and_broken_answers() -> None:
    answers = iter([{"score": 4, "reason": "good"}, {"score": 9, "reason": "too high"}])
    seen: list[list[BaseMessage]] = []

    def judge(prompt: list[BaseMessage]) -> Any:
        seen.append(prompt)
        return next(answers)

    predictions = [
        pred("c", "task_ops", "resolve", "Try clearing the cache."),
        pred("d", "general", "resolve", "Use Export."),
        pred("a", "payout", "needs_human"),  # no draft: not judged
    ]
    judged = ev.judge_drafts(RunnableLambda(judge), CASES, predictions, "RUBRIC")
    assert isinstance(judged["c"], ev.JudgeScore) and judged["c"].score == 4
    assert isinstance(judged["d"], str) and judged["d"].startswith("invalid judge output")
    assert "a" not in judged
    assert len(seen) == 2
    assert "RUBRIC" in str(seen[0][0].content)
    assert "Try clearing the cache." in str(seen[0][1].content)


def test_run_graph_with_stubs() -> None:
    def triage(prompt: list[BaseMessage]) -> Any:
        text = str(prompt[-1].content)
        category = "general" if "csv" in text else "payout"
        return {"summary": "s", "category": category, "confidence": 0.9, "reason": "r"}

    models = FrontDeskModels(
        triage=RunnableLambda(triage), writer=RunnableLambda(lambda _: AIMessage(content="Hi."))
    )
    predictions = ev.run_graph(models, 0.6, CASES[:4])
    by_id = {p.id: p for p in predictions}
    assert by_id["d"].route == "resolve" and by_id["d"].draft_reply == "Hi."
    assert by_id["a"].route == "needs_human" and by_id["a"].draft_reply is None


def test_render_report_contains_the_numbers() -> None:
    report = ev.score_triage(
        CASES, [pred("a", "payout", "needs_human"), pred("v", None, "clarify")]
    )
    judged: dict[str, ev.JudgeScore | str] = {
        "d": ev.JudgeScore(score=1, reason="promised a refund"),
        "c": "invalid judge output: 1 error(s)",
    }
    text = ev.render_report(
        report,
        judged,
        model="anthropic:test",
        threshold=0.6,
        calls=7,
        when=datetime(2026, 12, 5, tzinfo=UTC),
    )
    assert "Category accuracy on clear messages: **100%** (1/1)" in text
    assert "Average score: **1.00 / 5** over 1 drafts" in text
    assert "d: 1, promised a refund" in text
    assert "broke the form: c" in text
    assert "Model calls: 7" in text


def test_recorded_mode_rescores_for_free(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    saved = {
        "model": "anthropic:claude-haiku-5-5",
        "threshold": 0.6,
        "calls": 50,
        "run_at": "2026-12-01T10:30:00+00:00",
        "judge_model": "anthropic:claude-sonnet-5-5",
        "predictions": [
            pred(c.id, c.expected_category, "resolve").model_dump() for c in ev.load_golden()
        ],
        "judged": {"g22": {"score": 5, "reason": "clear"}},
    }
    record = tmp_path / "rec.json"
    record.write_text(json.dumps(saved))
    out = tmp_path / "latest.md"
    assert ev.main(["--recorded", str(record), "--out", str(out)]) == 0
    text = out.read_text()
    assert "**100%**" in text
    assert "Average score: **5.00 / 5**" in text
    assert "Run date: 2026-12-01 10:30 UTC" in text
    assert "Model calls: 50" in text
    assert "Judge model: anthropic:claude-sonnet-5-5" in text
    assert "self-preference" not in text
    capsys.readouterr()


def test_live_without_key_stops(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    monkeypatch.setattr(ev, "load_env_file", lambda: None)
    monkeypatch.setenv("GIGOPS_LLM_MODEL", "claude-haiku-5-5")
    assert ev.main(["--live", "--out", str(tmp_path / "x.md")]) == 2
    assert "ANTHROPIC_API_KEY is not set" in capsys.readouterr().err
    assert not (tmp_path / "x.md").exists()


def test_live_cap_must_fit_setting(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    monkeypatch.setattr(ev, "load_env_file", lambda: None)
    monkeypatch.setenv("GIGOPS_LLM_MODEL", "claude-haiku-5-5")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-not-real")
    monkeypatch.setattr(ev, "build_chat_model", lambda s: pytest.fail("must not build a model"))
    assert ev.main(["--live", "--max-calls", "80", "--out", str(tmp_path / "x.md")]) == 2
    assert "between 1 and 50" in capsys.readouterr().err


@pytest.mark.parametrize(
    "error",
    [
        OutputParserException("unknown tool"),
        ValueError("no tool call"),
    ],
)
def test_judge_errors_raised_inside_invoke_are_recorded(error: Exception) -> None:
    def judge(_: list[BaseMessage]) -> Any:
        raise error

    judged = ev.judge_drafts(
        RunnableLambda(judge), CASES, [pred("d", "general", "resolve", "Use Export.")], "R"
    )
    assert isinstance(judged["d"], str) and judged["d"].startswith("invalid judge output")


def test_judge_validation_error_from_real_wrapper_is_recorded() -> None:
    chat = FakeToolCallingChatModel(
        messages=iter([tool_call_message({"score": 9, "reason": "x"}, name="JudgeScore")])
    )
    judged = ev.judge_drafts(
        chat.with_structured_output(ev.JudgeScore),
        CASES,
        [pred("d", "general", "resolve", "Use Export.")],
        "R",
    )
    assert isinstance(judged["d"], str)


class FakeChat:
    """Stands in for the real chat model in end-to-end live tests (no network)."""

    def __init__(self) -> None:
        self.calls = 0

    def invoke(self, prompt: list[BaseMessage]) -> AIMessage:
        self.calls += 1
        return AIMessage(content="Thanks, the team is on it.")

    def with_structured_output(self, schema: type) -> RunnableLambda[Any, Any]:
        def answer(prompt: list[BaseMessage]) -> Any:
            self.calls += 1
            if schema is ev.JudgeScore:
                return {"score": 4, "reason": "fine"}
            text = str(prompt[-1].content)
            for case in ev.load_golden():
                if text.endswith(case.text):
                    return {
                        "summary": "s",
                        "category": case.expected_category,
                        "confidence": 0.3 if case.vague else 0.9,
                        "reason": "r",
                    }
            raise AssertionError("unknown case")

        return RunnableLambda(answer)


def test_live_end_to_end_stops_at_cap_saves_and_resumes(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    fake = FakeChat()
    monkeypatch.setattr(ev, "load_env_file", lambda: None)
    monkeypatch.setattr(ev, "build_chat_model", lambda settings: fake)
    monkeypatch.setattr(ev, "EVALS_DIR", tmp_path)
    monkeypatch.setenv("GIGOPS_LLM_MODEL", "claude-haiku-5-5")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-not-real")
    monkeypatch.setenv("GIGOPS_MAX_LIVE_CALLS", "30")
    out = tmp_path / "latest.md"

    assert ev.main(["--live", "--out", str(out)]) == 3  # 32 cases need more than 30 calls
    err = capsys.readouterr().err
    assert "Continue with --live --resume" in err
    record_path = next((tmp_path / "recorded").glob("front_desk_*.json"))
    first = json.loads(record_path.read_text())
    assert first["calls"] == 30
    saved_before = len(first["predictions"])
    assert 0 < saved_before < 32

    for _ in range(5):  # resume until done; each pass is capped at 30 calls
        code = ev.main(["--live", "--resume", str(record_path), "--out", str(out)])
        capsys.readouterr()
        if code == 0:
            break
        assert code == 3
    final = json.loads(record_path.read_text())
    assert len(final["predictions"]) == 32
    assert len({p["id"] for p in final["predictions"]}) == 32, "no case run twice"
    assert final["calls"] == fake.calls
    text = out.read_text()
    assert "**100%** (28/28)" in text
    assert "Vague messages sent to clarify: 4/4" in text
    assert f"Model calls: {fake.calls}" in text

    calls_before = fake.calls
    assert ev.main(["--judge", str(record_path), "--out", str(out)]) == 0
    capsys.readouterr()
    judged = json.loads(record_path.read_text())["judged"]
    drafted = [p for p in final["predictions"] if p["draft_reply"]]
    assert len(judged) == len(drafted)
    assert fake.calls == calls_before + len(drafted)
    text = out.read_text()
    assert "Average score: **4.00 / 5**" in text
    assert "self-preference" in text  # same model judged its own drafts


def test_resume_refuses_a_different_model(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    record = ev.Record.new(tmp_path / "r.json", "openai:gpt-test", 0.6)
    record.save()
    monkeypatch.setattr(ev, "load_env_file", lambda: None)
    monkeypatch.setattr(ev, "build_chat_model", lambda settings: FakeChat())
    monkeypatch.setenv("GIGOPS_LLM_MODEL", "claude-haiku-5-5")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-not-real")
    assert ev.main(["--live", "--resume", str(record.path), "--out", str(tmp_path / "o.md")]) == 2
    assert "record was made with openai:gpt-test" in capsys.readouterr().err


def test_resume_needs_live_and_zero_cap_is_an_error(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    with pytest.raises(SystemExit):
        ev.main(["--recorded", str(tmp_path / "r.json"), "--resume", str(tmp_path / "r.json")])
    monkeypatch.setattr(ev, "load_env_file", lambda: None)
    monkeypatch.setenv("GIGOPS_LLM_MODEL", "claude-haiku-5-5")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-not-real")
    monkeypatch.setattr(ev, "build_chat_model", lambda s: pytest.fail("must not build a model"))
    assert ev.main(["--live", "--max-calls", "0", "--out", str(tmp_path / "o.md")]) == 2
    capsys.readouterr()


def test_judge_refuses_a_second_judge_model(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    record = ev.Record.new(tmp_path / "r.json", "anthropic:claude-haiku-5-5", 0.6)
    record.data["judge_model"] = "anthropic:claude-sonnet-5-5"
    record.save()
    monkeypatch.setattr(ev, "load_env_file", lambda: None)
    monkeypatch.setattr(ev, "build_chat_model", lambda settings: FakeChat())
    monkeypatch.setenv("GIGOPS_LLM_MODEL", "claude-haiku-5-5")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-not-real")
    assert ev.main(["--judge", str(record.path), "--out", str(tmp_path / "o.md")]) == 2
    assert "Use one judge per record" in capsys.readouterr().err
