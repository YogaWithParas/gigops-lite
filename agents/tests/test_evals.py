from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.runnables import RunnableLambda

from gigops_agents.evals import front_desk as ev
from gigops_agents.front_desk.graph import FrontDeskModels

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
    capsys.readouterr()


def test_live_without_key_stops(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    monkeypatch.setattr(ev, "load_env_file", lambda: None)
    monkeypatch.setenv("GIGOPS_LLM_MODEL", "claude-haiku-5-5")
    monkeypatch.setenv("GIGOPS_MAX_LIVE_CALLS", "80")
    assert ev.main(["--live", "--out", str(tmp_path / "x.md")]) == 2
    assert "ANTHROPIC_API_KEY is not set" in capsys.readouterr().err
    assert not (tmp_path / "x.md").exists()


def test_live_cap_must_fit_setting(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    monkeypatch.setattr(ev, "load_env_file", lambda: None)
    monkeypatch.setenv("GIGOPS_LLM_MODEL", "claude-haiku-5-5")
    assert ev.main(["--live", "--max-calls", "80", "--out", str(tmp_path / "x.md")]) == 2
    assert "between 1 and 50" in capsys.readouterr().err
