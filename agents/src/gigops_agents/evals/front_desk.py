"""Stage 3: score the front desk against a labelled golden set.

Two parts:
1. Triage scoring (pure maths, no model): accuracy, a confusion table, and how often
   messages are sent to clarify.
2. Reply scoring with an LLM-as-judge: a second model grades each draft from 1 to 5
   against evals/reply_rubric.md.

    uv run python -m gigops_agents.evals.front_desk --recorded <file.json>   # re-score, free
    uv run python -m gigops_agents.evals.front_desk --live --max-calls 80    # real model
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from langchain_core.runnables import Runnable
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from gigops_agents.config import AGENTS_DIR, ConfigError, build_chat_model, load_env_file
from gigops_agents.config import read_settings as read_env_settings
from gigops_agents.front_desk.graph import FrontDeskModels, build_front_desk_graph
from gigops_agents.front_desk.schemas import Category, InboxMessage, SenderRole
from gigops_agents.live import LiveCallBudget, LiveCallLimitError, with_budget

EVALS_DIR = AGENTS_DIR / "evals"
GOLDEN_PATH = EVALS_DIR / "front_desk_golden.jsonl"
RUBRIC_PATH = EVALS_DIR / "reply_rubric.md"
RESULTS_DIR = AGENTS_DIR.parent / "docs" / "agents" / "evals"
CATEGORIES: tuple[str, ...] = ("payout", "qa_dispute", "task_ops", "general")


class GoldenCase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    sender_role: SenderRole
    text: str
    expected_category: Category
    vague: bool = False  # too vague to act on: the right outcome is a clarifying question

    def message(self) -> InboxMessage:
        return InboxMessage(id=self.id, sender_role=self.sender_role, text=self.text)


class Prediction(BaseModel):
    """What the graph did with one case. Saved so a run can be re-scored for free."""

    model_config = ConfigDict(extra="forbid")

    id: str
    category: Category | None  # None when the triage answer broke the form
    confidence: float | None
    route: str
    draft_reply: str | None = None


class JudgeScore(BaseModel):
    model_config = ConfigDict(extra="forbid")

    score: int = Field(ge=1, le=5)
    reason: str = Field(min_length=1, max_length=300)


@dataclass
class TriageReport:
    total: int
    clear_cases: int
    correct: int
    accuracy: float  # on clear (non-vague) cases; an invalid answer counts as wrong
    confusion: dict[str, Counter[str]]  # expected -> predicted (or "invalid") -> count
    clarify_share: float  # share of all cases routed to clarify
    vague_caught: int  # vague cases routed to clarify
    vague_total: int
    clear_sent_to_clarify: int  # clear cases that were needlessly sent to clarify
    missing: list[str] = field(default_factory=list)  # golden ids with no prediction


def load_golden(path: Path = GOLDEN_PATH) -> list[GoldenCase]:
    cases = [
        GoldenCase.model_validate_json(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    ids = [c.id for c in cases]
    if len(ids) != len(set(ids)):
        raise ValueError("golden set has duplicate ids")
    return cases


def score_triage(cases: Sequence[GoldenCase], predictions: Iterable[Prediction]) -> TriageReport:
    by_id = {p.id: p for p in predictions}
    confusion: dict[str, Counter[str]] = {c: Counter() for c in CATEGORIES}
    correct = clear = clarify = vague_caught = vague_total = clear_to_clarify = 0
    missing: list[str] = []
    for case in cases:
        pred = by_id.get(case.id)
        if pred is None:
            missing.append(case.id)
            continue
        went_to_clarify = pred.route == "clarify"
        clarify += went_to_clarify
        if case.vague:
            vague_total += 1
            vague_caught += went_to_clarify
            continue
        clear += 1
        clear_to_clarify += went_to_clarify
        predicted = pred.category or "invalid"
        confusion[case.expected_category][predicted] += 1
        correct += predicted == case.expected_category
    scored = len(cases) - len(missing)
    return TriageReport(
        total=len(cases),
        clear_cases=clear,
        correct=correct,
        accuracy=correct / clear if clear else 0.0,
        confusion=confusion,
        clarify_share=clarify / scored if scored else 0.0,
        vague_caught=vague_caught,
        vague_total=vague_total,
        clear_sent_to_clarify=clear_to_clarify,
        missing=missing,
    )


def average_judge(scores: Sequence[JudgeScore]) -> float | None:
    return sum(s.score for s in scores) / len(scores) if scores else None


JUDGE_SYSTEM_PROMPT = (
    "You grade draft replies written by a support assistant for GigOps, a platform for "
    "CX and data-labelling gig work. Score the draft against this rubric and answer only "
    "with the score and a one-sentence reason.\n\n"
)


def judge_prompt(rubric: str, case: GoldenCase, draft: str) -> list[BaseMessage]:
    return [
        SystemMessage(content=JUDGE_SYSTEM_PROMPT + rubric),
        HumanMessage(
            content=(
                f"Original message from a {case.sender_role}:\n{case.text}\n\nDraft reply:\n{draft}"
            )
        ),
    ]


def judge_drafts(
    judge: Runnable[list[BaseMessage], Any],
    cases: Sequence[GoldenCase],
    predictions: Sequence[Prediction],
    rubric: str,
) -> dict[str, JudgeScore | str]:
    """Grade every draft. A judge answer that breaks its form is recorded as an error string."""
    by_id = {c.id: c for c in cases}
    results: dict[str, JudgeScore | str] = {}
    for pred in predictions:
        if not pred.draft_reply or pred.id not in by_id:
            continue
        raw = judge.invoke(judge_prompt(rubric, by_id[pred.id], pred.draft_reply))
        try:
            results[pred.id] = JudgeScore.model_validate(
                raw.model_dump() if isinstance(raw, BaseModel) else raw
            )
        except ValidationError as exc:
            results[pred.id] = f"invalid judge output: {exc.error_count()} error(s)"
    return results


def run_graph(
    models: FrontDeskModels, threshold: float, cases: Sequence[GoldenCase]
) -> list[Prediction]:
    graph = build_front_desk_graph(models, threshold)
    predictions: list[Prediction] = []
    for case in cases:
        state = graph.invoke({"message": case.message()})
        triage = state.get("triage")
        predictions.append(
            Prediction(
                id=case.id,
                category=triage.category if triage else None,
                confidence=triage.confidence if triage else None,
                route=state["route"],
                draft_reply=state.get("draft_reply"),
            )
        )
    return predictions


def render_report(
    report: TriageReport,
    judged: dict[str, JudgeScore | str],
    *,
    model: str,
    threshold: float,
    calls: int | None,
    when: datetime,
) -> str:
    scores = [j for j in judged.values() if isinstance(j, JudgeScore)]
    avg = average_judge(scores)
    lines = [
        "# Front desk eval: latest result",
        "",
        f"- Date: {when:%Y-%m-%d %H:%M} UTC",
        f"- Model: {model}",
        f"- Confidence threshold: {threshold}",
        f"- Model calls: {calls if calls is not None else 'not recorded (re-scored from file)'}",
        f"- Golden set: {report.total} messages ({report.clear_cases} clear, "
        f"{report.vague_total} vague)",
        "",
        "## Triage",
        "",
        f"- Category accuracy on clear messages: **{report.accuracy:.0%}** "
        f"({report.correct}/{report.clear_cases})",
        f"- Vague messages sent to clarify: {report.vague_caught}/{report.vague_total}",
        f"- Clear messages needlessly sent to clarify: {report.clear_sent_to_clarify}",
        f"- Share of all messages sent to clarify: {report.clarify_share:.0%}",
    ]
    if report.missing:
        lines.append(f"- Missing predictions: {', '.join(report.missing)}")
    header = "| expected \\ predicted | " + " | ".join((*CATEGORIES, "invalid")) + " |"
    lines += ["", "Confusion table (clear messages only):", "", header]
    lines.append("|" + " --- |" * (len(CATEGORIES) + 2))
    for expected in CATEGORIES:
        row = [str(report.confusion[expected][p]) for p in (*CATEGORIES, "invalid")]
        lines.append(f"| {expected} | " + " | ".join(row) + " |")
    lines += ["", "## Reply quality (LLM-as-judge, rubric in agents/evals/reply_rubric.md)", ""]
    if avg is None:
        lines.append("No drafts were judged.")
    else:
        lines.append(f"- Average score: **{avg:.2f} / 5** over {len(scores)} drafts")
        low = sorted(
            (k, v) for k, v in judged.items() if isinstance(v, JudgeScore) and v.score <= 2
        )
        for case_id, score in low:
            lines.append(f"- {case_id}: {score.score}, {score.reason}")
        errors = [k for k, v in judged.items() if isinstance(v, str)]
        if errors:
            lines.append(f"- Judge answers that broke the form: {', '.join(sorted(errors))}")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--live", action="store_true", help="run the real model (costs money)")
    mode.add_argument("--recorded", type=Path, help="re-score a saved predictions file (free)")
    parser.add_argument("--max-calls", type=int, default=80)
    parser.add_argument("--no-judge", action="store_true", help="skip reply grading")
    parser.add_argument("--out", type=Path, default=RESULTS_DIR / "front-desk-latest.md")
    args = parser.parse_args(argv)

    cases = load_golden()
    rubric = RUBRIC_PATH.read_text(encoding="utf-8")
    judged: dict[str, JudgeScore | str] = {}
    calls: int | None = None

    if args.recorded:
        saved = json.loads(args.recorded.read_text(encoding="utf-8"))
        predictions = [Prediction.model_validate(p) for p in saved["predictions"]]
        model_name, threshold = saved["model"], float(saved["threshold"])
        judged = {
            k: JudgeScore.model_validate(v) if isinstance(v, dict) else str(v)
            for k, v in saved.get("judged", {}).items()
        }
    else:
        load_env_file()
        try:
            settings = read_env_settings()
            if not 1 <= args.max_calls <= settings.max_live_calls:
                raise ConfigError(
                    f"--max-calls must be between 1 and {settings.max_live_calls} "
                    "(GIGOPS_MAX_LIVE_CALLS). A full run with the judge needs about 70."
                )
            chat = build_chat_model(settings)
        except ConfigError as exc:
            print(f"Config problem: {exc}", file=sys.stderr)
            return 2
        from gigops_agents.front_desk.schemas import TriageResult  # local: live path only

        budget = LiveCallBudget(args.max_calls)
        models = FrontDeskModels(
            triage=with_budget(chat.with_structured_output(TriageResult), budget),
            writer=with_budget(chat, budget),
        )
        model_name, threshold = (
            f"{settings.provider}:{settings.model}",
            settings.confidence_threshold,
        )
        try:
            predictions = run_graph(models, threshold, cases)
            if not args.no_judge:
                judge = with_budget(chat.with_structured_output(JudgeScore), budget)
                judged = judge_drafts(judge, cases, predictions, rubric)
        except LiveCallLimitError as exc:
            print(f"Stopped: {exc}", file=sys.stderr)
            return 3
        calls = budget.used
        when = datetime.now(UTC)
        record = EVALS_DIR / "recorded" / f"front_desk_{when:%Y%m%d_%H%M%S}.json"
        record.parent.mkdir(parents=True, exist_ok=True)
        record.write_text(
            json.dumps(
                {
                    "model": model_name,
                    "threshold": threshold,
                    "calls": calls,
                    "predictions": [p.model_dump() for p in predictions],
                    "judged": {
                        k: v.model_dump() if isinstance(v, JudgeScore) else v
                        for k, v in judged.items()
                    },
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        print(f"Saved predictions to {record.relative_to(AGENTS_DIR)}")

    report = score_triage(cases, predictions)
    text = render_report(
        report, judged, model=model_name, threshold=threshold, calls=calls, when=datetime.now(UTC)
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
