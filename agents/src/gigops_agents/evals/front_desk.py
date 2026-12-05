"""Stage 3: score the front desk against a labelled golden set.

Two parts:
1. Triage scoring (pure maths, no model): accuracy, a confusion table, and how often
   messages are sent to clarify.
2. Reply scoring with an LLM-as-judge: a second model grades each draft from 1 to 5
   against evals/reply_rubric.md.

    uv run python -m gigops_agents.evals.front_desk --live                    # triage + drafts
    uv run python -m gigops_agents.evals.front_desk --live --resume <record>  # continue at cap
    uv run python -m gigops_agents.evals.front_desk --judge <record>          # grade drafts
    uv run python -m gigops_agents.evals.front_desk --recorded <record>       # re-score, free

Every live pass stops at GIGOPS_MAX_LIVE_CALLS and saves after each answer. If the cap is
hit on a draft, that case's triage call is repeated on --resume (at most one extra call).
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from langchain_core.exceptions import OutputParserException
from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from langchain_core.runnables import Runnable
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from gigops_agents.config import AGENTS_DIR, ConfigError, build_chat_model, load_env_file
from gigops_agents.config import read_settings as read_env_settings
from gigops_agents.front_desk.graph import FrontDeskModels, build_front_desk_graph
from gigops_agents.front_desk.schemas import Category, InboxMessage, SenderRole, TriageResult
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
    already: dict[str, JudgeScore | str] | None = None,
    on_result: Callable[[str, JudgeScore | str], None] | None = None,
) -> dict[str, JudgeScore | str]:
    """Grade every draft not graded yet. A judge answer that breaks its form is recorded
    as an error string instead of crashing the run (the real structured-output wrapper
    raises inside invoke, so invoke and validation are guarded together)."""
    by_id = {c.id: c for c in cases}
    results: dict[str, JudgeScore | str] = dict(already or {})
    for pred in predictions:
        if not pred.draft_reply or pred.id not in by_id or pred.id in results:
            continue
        verdict: JudgeScore | str
        try:
            raw = judge.invoke(judge_prompt(rubric, by_id[pred.id], pred.draft_reply))
            verdict = JudgeScore.model_validate(
                raw.model_dump() if isinstance(raw, BaseModel) else raw
            )
        except (ValidationError, OutputParserException, ValueError) as exc:
            verdict = f"invalid judge output: {type(exc).__name__}"
        results[pred.id] = verdict
        if on_result:
            on_result(pred.id, verdict)
    return results


def to_prediction(case: GoldenCase, state: dict[str, Any]) -> Prediction:
    triage = state.get("triage")
    return Prediction(
        id=case.id,
        category=triage.category if triage else None,
        confidence=triage.confidence if triage else None,
        route=state["route"],
        draft_reply=state.get("draft_reply"),
    )


def run_graph(
    models: FrontDeskModels,
    threshold: float,
    cases: Sequence[GoldenCase],
    on_prediction: Callable[[Prediction], None] | None = None,
) -> list[Prediction]:
    """Run each case through the graph. `on_prediction` is called after every case, so a
    live run can save progress and never lose paid-for answers if it stops early."""
    graph = build_front_desk_graph(models, threshold)
    predictions: list[Prediction] = []
    for case in cases:
        prediction = to_prediction(case, graph.invoke({"message": case.message()}))
        predictions.append(prediction)
        if on_prediction:
            on_prediction(prediction)
    return predictions


def render_report(
    report: TriageReport,
    judged: dict[str, JudgeScore | str],
    *,
    model: str,
    threshold: float,
    calls: int | None,
    when: datetime,
    judge_model: str | None = None,
) -> str:
    scores = [j for j in judged.values() if isinstance(j, JudgeScore)]
    avg = average_judge(scores)
    lines = [
        "# Front desk eval: latest result",
        "",
        f"- Run date: {when:%Y-%m-%d %H:%M} UTC",
        f"- Model: {model}",
        f"- Confidence threshold: {threshold}",
        f"- Model calls: {calls if calls is not None else 'not recorded'}",
        f"- Judge model: {judge_model or 'not run'}",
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
    if judge_model and judge_model == model:
        lines.append(
            "Note: the judge is the same model that wrote the drafts, so scores may be "
            "flattering (self-preference). Set GIGOPS_JUDGE_MODEL to use a different one."
        )
        lines.append("")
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


class Record:
    """A live run saved to disk after every answer, so nothing paid for is ever lost."""

    def __init__(self, path: Path, data: dict[str, Any]) -> None:
        self.path = path
        self.data = data

    @classmethod
    def new(cls, path: Path, model: str, threshold: float) -> Record:
        data: dict[str, Any] = {
            "model": model,
            "threshold": threshold,
            "run_at": datetime.now(UTC).isoformat(),
            "calls": 0,
            "predictions": [],
            "judge_model": None,
            "judged": {},
        }
        return cls(path, data)

    @classmethod
    def load(cls, path: Path) -> Record:
        return cls(path, json.loads(path.read_text(encoding="utf-8")))

    def predictions(self) -> list[Prediction]:
        return [Prediction.model_validate(p) for p in self.data["predictions"]]

    def judged(self) -> dict[str, JudgeScore | str]:
        return {
            k: JudgeScore.model_validate(v) if isinstance(v, dict) else str(v)
            for k, v in self.data.get("judged", {}).items()
        }

    def add_prediction(self, prediction: Prediction) -> None:
        self.data["predictions"].append(prediction.model_dump())
        self.save()

    def add_judgement(self, case_id: str, verdict: JudgeScore | str) -> None:
        self.data["judged"][case_id] = (
            verdict.model_dump() if isinstance(verdict, JudgeScore) else verdict
        )
        self.save()

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data, indent=2), encoding="utf-8")


def _report(record: Record, cases: Sequence[GoldenCase], out: Path) -> str:
    data = record.data
    text = render_report(
        score_triage(cases, record.predictions()),
        record.judged(),
        model=data["model"],
        threshold=float(data["threshold"]),
        calls=data.get("calls"),
        when=datetime.fromisoformat(data["run_at"]),
        judge_model=data.get("judge_model"),
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    return text


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--live", action="store_true", help="triage + drafts, real model (costs)")
    mode.add_argument(
        "--judge", type=Path, metavar="RECORD", help="grade drafts in a record (costs)"
    )
    mode.add_argument("--recorded", type=Path, metavar="RECORD", help="re-score a record (free)")
    parser.add_argument("--resume", type=Path, metavar="RECORD", help="with --live: continue a run")
    parser.add_argument("--max-calls", type=int, help="defaults to GIGOPS_MAX_LIVE_CALLS")
    parser.add_argument("--out", type=Path, default=RESULTS_DIR / "front-desk-latest.md")
    args = parser.parse_args(argv)
    if args.resume and not args.live:
        parser.error("--resume only works with --live")

    cases = load_golden()
    if args.recorded:
        print(_report(Record.load(args.recorded), cases, args.out))
        return 0

    load_env_file()
    try:
        settings = read_env_settings()
        max_calls = settings.max_live_calls if args.max_calls is None else args.max_calls
        if not 1 <= max_calls <= settings.max_live_calls:
            raise ConfigError(
                f"--max-calls must be between 1 and {settings.max_live_calls} "
                "(GIGOPS_MAX_LIVE_CALLS). Long evals stop at the cap and continue with --resume."
            )
        chat = build_chat_model(settings)
    except ConfigError as exc:
        print(f"Config problem: {exc}", file=sys.stderr)
        return 2

    budget = LiveCallBudget(max_calls)
    if args.judge:
        record = Record.load(args.judge)
        judge_name = settings.judge_model or settings.model
        judge_chat = (
            chat
            if judge_name == settings.model
            else build_chat_model(replace(settings, model=judge_name))
        )
        judge_label = f"{settings.provider}:{judge_name}"
        if record.data.get("judge_model") not in (None, judge_label):
            print(
                f"Config problem: this record was judged by {record.data['judge_model']}, "
                f"not {judge_label}. Use one judge per record.",
                file=sys.stderr,
            )
            return 2
        record.data["judge_model"] = judge_label
        try:
            judge_drafts(
                with_budget(judge_chat.with_structured_output(JudgeScore), budget),
                cases,
                record.predictions(),
                RUBRIC_PATH.read_text(encoding="utf-8"),
                already=record.judged(),
                on_result=record.add_judgement,
            )
        except LiveCallLimitError as exc:
            print(
                f"Stopped: {exc}\nSaved progress. Continue with --judge {record.path}",
                file=sys.stderr,
            )
            return 3
        finally:
            record.data["calls"] = int(record.data.get("calls") or 0) + budget.used
            record.save()
        print(_report(record, cases, args.out))
        return 0

    model_name = f"{settings.provider}:{settings.model}"
    if args.resume:
        record = Record.load(args.resume)
    else:
        stamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
        record = Record.new(
            EVALS_DIR / "recorded" / f"front_desk_{stamp}.json",
            model_name,
            settings.confidence_threshold,
        )
    if record.data["model"] != model_name:
        print(
            f"Config problem: record was made with {record.data['model']}, not {model_name}.",
            file=sys.stderr,
        )
        return 2
    done = {p.id for p in record.predictions()}
    todo = [c for c in cases if c.id not in done]
    models = FrontDeskModels(
        triage=with_budget(chat.with_structured_output(TriageResult), budget),
        writer=with_budget(chat, budget),
    )
    try:
        run_graph(
            models, float(record.data["threshold"]), todo, on_prediction=record.add_prediction
        )
    except LiveCallLimitError as exc:
        print(
            f"Stopped: {exc}\nSaved {len(record.data['predictions'])}/{len(cases)} predictions. "
            f"Continue with --live --resume {record.path}",
            file=sys.stderr,
        )
        return 3
    finally:
        record.data["calls"] = int(record.data.get("calls") or 0) + budget.used
        record.save()
    print(f"Saved predictions to {record.path}")
    print(_report(record, cases, args.out))
    print(f"Next (optional, costs): grade the drafts with --judge {record.path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
