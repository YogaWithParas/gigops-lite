from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.runnables import RunnableLambda
from langgraph.types import Command

from gigops_agents.front_desk.graph import FrontDeskModels, build_front_desk_graph
from gigops_agents.front_desk.review import (
    NotPausedError,
    ReviewPayloadError,
    open_checkpointer,
    parse_decision,
    pending_review,
    resume_case,
    thread_config,
)
from gigops_agents.front_desk.schemas import InboxMessage, TriageResult

PAYOUT = InboxMessage(id="h1", sender_role="worker", text="My payout for task 88 is missing.")
GENERAL = InboxMessage(id="h2", sender_role="client", text="Can we get a weekly report?")
RISKY_DRAFT = "We will refund you today."  # promises money, so it must be reviewed


class Counter:
    """Counts model calls so we can prove nothing runs twice."""

    def __init__(self, reply: Any) -> None:
        self.calls = 0
        self.reply = reply

    def __call__(self, _: list[BaseMessage]) -> Any:
        self.calls += 1
        return self.reply


def models_for(category: str, draft: str = RISKY_DRAFT) -> tuple[FrontDeskModels, Counter, Counter]:
    triage = Counter({"summary": "case", "category": category, "confidence": 0.9, "reason": "r"})
    writer = Counter(AIMessage(content=draft))
    return (
        FrontDeskModels(triage=RunnableLambda(triage), writer=RunnableLambda(writer)),
        triage,
        writer,
    )


def start(db: Path, models: FrontDeskModels, message: InboxMessage, thread: str) -> dict[str, Any]:
    with open_checkpointer(db) as saver:
        graph = build_front_desk_graph(models, checkpointer=saver)
        out: dict[str, Any] = graph.invoke({"message": message}, config=thread_config(thread))
        return out


def test_payout_pauses_with_the_case_for_a_reviewer(tmp_path: Path) -> None:
    models, _, writer = models_for("payout")
    out = start(tmp_path / "cp.sqlite", models, PAYOUT, "t1")
    [paused] = out["__interrupt__"]
    assert paused.value["message_id"] == "h1"
    assert paused.value["summary"] == "case" and paused.value["category"] == "payout"
    assert paused.value["draft_reply"] is None
    assert paused.value["allowed_decisions"] == ["edit", "reject"]
    assert writer.calls == 0  # money questions never get an automatic draft
    assert "final_reply" not in out


def test_risky_draft_pauses_with_the_draft(tmp_path: Path) -> None:
    models, _, _ = models_for("general")
    out = start(tmp_path / "cp.sqlite", models, GENERAL, "t1")
    [paused] = out["__interrupt__"]
    assert paused.value["draft_reply"] == RISKY_DRAFT
    assert any("refund" in w for w in paused.value["draft_warnings"])
    assert paused.value["allowed_decisions"] == ["approve", "edit", "reject"]


def test_clean_draft_does_not_pause(tmp_path: Path) -> None:
    models, _, _ = models_for("general", draft="Here is how to set that up.")
    out = start(tmp_path / "cp.sqlite", models, GENERAL, "t1")
    assert "__interrupt__" not in out and out["status"] == "drafted"


@pytest.mark.parametrize(
    ("payload", "status", "final_reply"),
    [
        ({"decision": "approve", "reviewer": "Prateek"}, "approved", RISKY_DRAFT),
        (
            {"decision": "edit", "reviewer": "Prateek", "edited_reply": "We are checking it."},
            "approved",
            "We are checking it.",
        ),
        ({"decision": "reject", "reviewer": "Prateek"}, "rejected", None),
    ],
)
def test_state_survives_a_restart_and_resumes(
    tmp_path: Path, payload: dict[str, Any], status: str, final_reply: str | None
) -> None:
    db = tmp_path / "cp.sqlite"
    models, triage, writer = models_for("general")
    start(db, models, GENERAL, "case-1")
    # Simulated restart: a new connection and a brand-new graph object on the same file.
    with open_checkpointer(db) as saver:
        graph = build_front_desk_graph(models, checkpointer=saver)
        assert pending_review(graph, "case-1")["message_id"] == "h2"
        out = resume_case(graph, "case-1", payload)
    assert out["status"] == status
    assert out["final_reply"] == final_reply
    assert out["reviewer"] == "Prateek" and out["review_decision"] == payload["decision"]
    assert (triage.calls, writer.calls) == (1, 1)  # resuming did not redo earlier steps


def test_threads_are_kept_apart(tmp_path: Path) -> None:
    db = tmp_path / "cp.sqlite"
    models, _, _ = models_for("payout")
    start(db, models, PAYOUT, "a")
    start(db, models, PAYOUT, "b")
    with open_checkpointer(db) as saver:
        graph = build_front_desk_graph(models, checkpointer=saver)
        resume_case(graph, "a", {"decision": "reject", "reviewer": "R"})
        assert pending_review(graph, "a") is None
        assert pending_review(graph, "b") is not None


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        ({"decision": "maybe", "reviewer": "R"}, "decision"),
        ({"decision": "edit", "reviewer": "R"}, "edited_reply"),
        ({"decision": "edit", "reviewer": "R", "edited_reply": "   "}, "edited_reply"),
        ({"decision": "approve", "reviewer": "R", "edited_reply": "x"}, "must not include"),
        ({"decision": "approve", "reviewer": ""}, "reviewer"),
        ({"decision": "approve", "reviewer": "R", "extra": 1}, "extra"),
        ("approve", "payload"),
    ],
)
def test_invalid_payload_is_rejected_clearly(payload: Any, expected: str) -> None:
    with pytest.raises(ReviewPayloadError, match="Invalid review decision") as info:
        parse_decision(payload)
    assert expected in str(info.value)


def test_invalid_payload_leaves_the_case_paused(tmp_path: Path) -> None:
    db = tmp_path / "cp.sqlite"
    models, _, _ = models_for("payout")
    start(db, models, PAYOUT, "t1")
    with open_checkpointer(db) as saver:
        graph = build_front_desk_graph(models, checkpointer=saver)
        with pytest.raises(ReviewPayloadError):
            resume_case(graph, "t1", {"decision": "edit", "reviewer": "R"})
        # Approving is not allowed when there is no draft; checked inside the node too.
        with pytest.raises(ReviewPayloadError, match="no draft to approve"):
            resume_case(graph, "t1", {"decision": "approve", "reviewer": "R"})
        # A raw Command that skips our helper is checked by the node, which pauses again
        # and says what was wrong instead of crashing.
        again = graph.invoke(Command(resume={"decision": "nope"}), config=thread_config("t1"))
        assert "Invalid review decision" in again["__interrupt__"][0].value["last_error"]
        assert pending_review(graph, "t1")["last_error"].startswith("Invalid review decision")
        out = resume_case(graph, "t1", {"decision": "edit", "reviewer": "R", "edited_reply": "Hi"})
    assert out["status"] == "approved" and out["final_reply"] == "Hi"


def test_resuming_twice_does_not_run_the_step_twice(tmp_path: Path) -> None:
    db = tmp_path / "cp.sqlite"
    models, triage, writer = models_for("general")
    start(db, models, GENERAL, "t1")
    with open_checkpointer(db) as saver:
        graph = build_front_desk_graph(models, checkpointer=saver)
        first = resume_case(graph, "t1", {"decision": "approve", "reviewer": "A"})
        with pytest.raises(NotPausedError):
            resume_case(graph, "t1", {"decision": "reject", "reviewer": "B"})
        after = graph.get_state(thread_config("t1")).values
    assert first["status"] == after["status"] == "approved"
    assert after["reviewer"] == "A"
    assert (triage.calls, writer.calls) == (1, 1)


def test_unknown_thread_is_not_paused(tmp_path: Path) -> None:
    models, _, _ = models_for("payout")
    with open_checkpointer(tmp_path / "cp.sqlite") as saver:
        graph = build_front_desk_graph(models, checkpointer=saver)
        with pytest.raises(NotPausedError):
            resume_case(graph, "nope", {"decision": "reject", "reviewer": "R"})


def test_without_a_checkpointer_needs_human_just_escalates() -> None:
    models, _, _ = models_for("payout")
    out = build_front_desk_graph(models).invoke({"message": PAYOUT})
    assert out["status"] == "escalated" and "__interrupt__" not in out


def test_review_script_round_trip(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from gigops_agents.scripts import review_cases

    db = ["--db", str(tmp_path / "cp.sqlite")]
    assert review_cases.main([*db, "start"]) == 0
    started = capsys.readouterr().out
    assert started.count("PAUSED for review") >= 4  # the 4 payout and QA dispute samples
    assert review_cases.main([*db, "start"]) == 0  # running again does not redo cases
    assert "already started" in capsys.readouterr().out
    assert review_cases.main([*db, "list"]) == 0
    listed = capsys.readouterr().out
    case = next(line for line in listed.splitlines() if line.startswith("demo:"))
    bad = review_cases.main([*db, "decide", case, "--decision", "edit", "--reviewer", "P"])
    assert bad == 2 and "edited_reply" in capsys.readouterr().err
    ok = ["decide", case, "--decision", "edit", "--reviewer", "P", "--reply", "On it."]
    assert review_cases.main([*db, *ok]) == 0
    assert "approved by P" in capsys.readouterr().out
    assert review_cases.main([*db, *ok]) == 2
    assert "not waiting" in capsys.readouterr().err


@pytest.mark.parametrize("category", ["general", "task_ops"])
@pytest.mark.parametrize("confidence", [0.9, 0.2])  # 0.9 -> resolve, 0.2 -> clarify
def test_empty_writer_text_pauses_for_a_person(
    tmp_path: Path, category: str, confidence: float
) -> None:
    triage = Counter(
        {"summary": "s", "category": category, "confidence": confidence, "reason": "r"}
    )
    models = FrontDeskModels(
        triage=RunnableLambda(triage), writer=RunnableLambda(Counter(AIMessage(content="  ")))
    )
    out = start(tmp_path / "cp.sqlite", models, GENERAL, "t1")
    [paused] = out["__interrupt__"]
    assert paused.value["draft_error"] is not None
    assert paused.value["allowed_decisions"] == ["edit", "reject"]


def test_two_resumes_at_the_same_moment_only_one_wins(tmp_path: Path) -> None:
    import threading

    db = tmp_path / "cp.sqlite"
    models, _, _ = models_for("general")
    start(db, models, GENERAL, "t1")
    barrier = threading.Barrier(2)
    outcomes: dict[str, str] = {}

    def reviewer(name: str, decision: str) -> None:
        with open_checkpointer(db) as saver:  # separate connection, like a second process
            graph = build_front_desk_graph(models, checkpointer=saver)
            barrier.wait()
            try:
                resume_case(graph, "t1", {"decision": decision, "reviewer": name})
                outcomes[name] = "won"
            except NotPausedError:
                outcomes[name] = "refused"

    threads = [
        threading.Thread(target=reviewer, args=("A", "approve")),
        threading.Thread(target=reviewer, args=("B", "reject")),
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(outcomes.values()) == ["refused", "won"]
    winner = next(name for name, result in outcomes.items() if result == "won")
    with open_checkpointer(db) as saver:
        final = build_front_desk_graph(models, checkpointer=saver).get_state(thread_config("t1"))
    assert final.values["reviewer"] == winner


def test_reload_logs_no_unregistered_type_warning(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    from langgraph.checkpoint.serde import jsonplus

    monkeypatch.setattr(jsonplus, "_warned_unregistered_types", set())
    db = tmp_path / "cp.sqlite"
    models, _, _ = models_for("payout")
    start(db, models, PAYOUT, "t1")
    with caplog.at_level("WARNING"), open_checkpointer(db) as saver:
        graph = build_front_desk_graph(models, checkpointer=saver)
        assert pending_review(graph, "t1") is not None
        values = graph.get_state(thread_config("t1")).values
    assert "unregistered type" not in caplog.text
    # The saved objects come back as the real types, not plain dicts.
    assert isinstance(values["message"], InboxMessage)
    assert isinstance(values["triage"], TriageResult)


def test_blank_reviewer_is_rejected() -> None:
    with pytest.raises(ReviewPayloadError, match="reviewer"):
        parse_decision({"decision": "reject", "reviewer": "   "})
    assert parse_decision({"decision": "reject", "reviewer": " Ana "}).reviewer == "Ana"


def test_too_many_bad_raw_answers_leave_it_escalated(tmp_path: Path) -> None:
    from gigops_agents.front_desk.review import MAX_BAD_ANSWERS

    db = tmp_path / "cp.sqlite"
    models, _, _ = models_for("payout")
    start(db, models, PAYOUT, "t1")
    with open_checkpointer(db) as saver:
        graph = build_front_desk_graph(models, checkpointer=saver)
        for _ in range(MAX_BAD_ANSWERS + 1):
            out = graph.invoke(Command(resume="junk"), config=thread_config("t1"))
    assert "__interrupt__" not in out
    assert out["status"] == "escalated" and out["review_error"]


def test_concurrent_resumes_through_one_shared_checkpointer(tmp_path: Path) -> None:
    import threading

    db = tmp_path / "cp.sqlite"
    models, _, _ = models_for("payout")
    cases = [f"c{i}" for i in range(15)]
    for case in cases:
        start(db, models, PAYOUT, case)
    wins: dict[str, list[str]] = {case: [] for case in cases}
    errors: list[BaseException] = []
    with open_checkpointer(db) as saver:  # one connection shared by every thread
        graph = build_front_desk_graph(models, checkpointer=saver)

        def reviewer(case: str, name: str, barrier: threading.Barrier) -> None:
            barrier.wait()
            try:
                resume_case(graph, case, {"decision": "reject", "reviewer": name})
                wins[case].append(name)
            except NotPausedError:
                pass
            except BaseException as exc:  # any raw sqlite error is a failure
                errors.append(exc)

        threads = []
        for case in cases:
            barrier = threading.Barrier(2)
            threads += [threading.Thread(target=reviewer, args=(case, n, barrier)) for n in "AB"]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert errors == []
        assert all(len(w) == 1 for w in wins.values()), wins
        assert all(pending_review(graph, case) is None for case in cases)


def test_stale_claim_from_a_crash_can_be_taken_over(tmp_path: Path) -> None:
    from gigops_agents.front_desk import review

    db = tmp_path / "cp.sqlite"
    models, _, _ = models_for("payout")
    start(db, models, PAYOUT, "t1")
    with open_checkpointer(db) as saver:
        graph = build_front_desk_graph(models, checkpointer=saver)
        checkpoint_id = graph.get_state(thread_config("t1")).config["configurable"]["checkpoint_id"]
        review._claim(graph, "t1", checkpoint_id)  # a resume that then "crashed"
        with pytest.raises(NotPausedError, match="already being decided"):
            resume_case(graph, "t1", {"decision": "reject", "reviewer": "R"})
        with saver.conn as conn:  # pretend the crash was long ago
            conn.execute("UPDATE review_claims SET claimed_at = claimed_at - 3600")
        out = resume_case(graph, "t1", {"decision": "reject", "reviewer": "R"})
    assert out["status"] == "rejected"
