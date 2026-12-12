"""Stage 5: a person approves, edits or rejects a case before anything is sent.

The `needs_human` node pauses the graph with `interrupt()`. LangGraph saves the paused
state in a checkpointer (SQLite here), keyed by `thread_id`, so the case survives a
restart. A reviewer later resumes it with `Command(resume={...})`.
"""

from __future__ import annotations

import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Literal

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command, interrupt
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

from gigops_agents.config import AGENTS_DIR
from gigops_agents.front_desk.state import FrontDeskNode, FrontDeskState

DEFAULT_DB = AGENTS_DIR / ".data" / "front_desk.sqlite"

Decision = Literal["approve", "edit", "reject"]
MAX_BAD_ANSWERS = 5

# Types stored in checkpoints. Listing them lets LangGraph load them back safely after a
# restart (unlisted types log a warning now and will be blocked in a future version).
CHECKPOINT_TYPES = [
    ("gigops_agents.front_desk.schemas", "InboxMessage"),
    ("gigops_agents.front_desk.schemas", "TriageResult"),
]
# One small row per decision. Rows are kept on purpose: deleting a finished claim would let
# a late second resume of the same checkpoint claim it again. At front desk scale this is
# a few bytes per case.
CLAIMS_TABLE = """CREATE TABLE IF NOT EXISTS review_claims (
    thread_id TEXT NOT NULL,
    checkpoint_id TEXT NOT NULL,
    claimed_at REAL NOT NULL,
    PRIMARY KEY (thread_id, checkpoint_id)
)"""
# A claim older than this on a case that is STILL paused means the process died mid-resume
# (killed, power loss). The next reviewer may take it over instead of being stuck forever.
STALE_CLAIM_SECONDS = 300.0


class ReviewPayloadError(ValueError):
    """The reviewer's answer is not valid. Nothing was changed; the case is still paused."""


class NotPausedError(RuntimeError):
    """The case is not waiting for a reviewer (never paused, or already decided)."""


class ReviewDecision(BaseModel):
    """What a reviewer sends back to resume a paused case."""

    model_config = ConfigDict(extra="forbid")

    decision: Decision
    reviewer: str = Field(min_length=1, max_length=80)
    edited_reply: str | None = Field(default=None, max_length=2000)

    @field_validator("reviewer")
    @classmethod
    def _reviewer_not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("reviewer must not be blank")
        return value

    @model_validator(mode="after")
    def _reply_matches_decision(self) -> ReviewDecision:
        has_reply = bool(self.edited_reply and self.edited_reply.strip())
        if self.decision == "edit" and not has_reply:
            raise ValueError("decision 'edit' needs a non-empty edited_reply")
        if self.decision != "edit" and self.edited_reply is not None:
            raise ValueError(f"decision '{self.decision}' must not include edited_reply")
        return self


def parse_decision(payload: Any) -> ReviewDecision:
    """Validate a resume payload, turning pydantic's errors into one clear message."""
    try:
        return ReviewDecision.model_validate(payload)
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(str(p) for p in err['loc']) or 'payload'}: {err['msg']}"
            for err in exc.errors()
        )
        raise ReviewPayloadError(f"Invalid review decision: {problems}") from None


def review_request(state: FrontDeskState) -> dict[str, Any]:
    """What the reviewer sees: the case summary and the draft, if there is one."""
    message = state["message"]
    triage = state.get("triage")
    return {
        "message_id": message.id,
        "sender_role": message.sender_role,
        "text": message.text,
        "summary": triage.summary if triage else None,
        "category": triage.category if triage else None,
        "confidence": triage.confidence if triage else None,
        "draft_reply": state.get("draft_reply"),
        "draft_warnings": state.get("draft_warnings") or [],
        "draft_error": state.get("draft_error"),
        "allowed_decisions": ["approve", "edit", "reject"]
        if state.get("draft_reply")
        else ["edit", "reject"],
    }


def apply_decision(state: FrontDeskState, decision: ReviewDecision) -> dict[str, Any]:
    """Turn a valid decision into state changes. Pure, so it is easy to test."""
    base: dict[str, Any] = {"reviewer": decision.reviewer, "review_decision": decision.decision}
    if decision.decision == "reject":
        return {**base, "status": "rejected", "final_reply": None}
    if decision.decision == "edit":
        return {**base, "status": "approved", "final_reply": decision.edited_reply}
    draft = state.get("draft_reply")
    if not draft:
        raise ReviewPayloadError(
            "Invalid review decision: there is no draft to approve; use 'edit' with a reply "
            "or 'reject'"
        )
    return {**base, "status": "approved", "final_reply": draft}


def make_needs_human_node(pause: bool) -> FrontDeskNode:
    """`pause=False` keeps the Stage 2 behaviour (mark escalated, stop) for graphs without a
    checkpointer, such as the batch run. `pause=True` waits for a reviewer."""

    def needs_human(state: FrontDeskState) -> dict[str, Any]:
        escalated: dict[str, Any] = {"route": "needs_human", "status": "escalated"}
        if not pause:
            return escalated
        # The node re-runs from the top on every resume, so nothing here may have side effects.
        # LangGraph keeps every resume value it was given, matched to interrupt() calls in
        # order. So a bad answer must not raise (it would be replayed forever); instead we
        # pause again, telling the reviewer what was wrong.
        # Each bad raw answer is kept and replayed on later resumes. Only reviewers can add
        # them (the helper rejects bad answers before they reach the graph), so this stays
        # small; after MAX_BAD_ANSWERS we stop asking and leave the case escalated.
        request = review_request(state)
        for _ in range(MAX_BAD_ANSWERS + 1):
            answer = interrupt(request)
            try:
                decision = parse_decision(answer)
                changes = apply_decision(state, decision)
            except ReviewPayloadError as exc:
                request = {**request, "last_error": str(exc)}
                continue
            return {"route": "needs_human", **changes}
        return {**escalated, "review_error": "too many invalid review answers"}

    return needs_human


@contextmanager
def open_checkpointer(path: Path | str = DEFAULT_DB) -> Iterator[SqliteSaver]:
    """A SQLite checkpointer on disk. The folder `agents/.data/` is git-ignored."""
    if str(path) != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), check_same_thread=False, timeout=30)
    try:
        with conn:
            conn.execute(CLAIMS_TABLE)
        yield SqliteSaver(conn, serde=JsonPlusSerializer(allowed_msgpack_modules=CHECKPOINT_TYPES))
    finally:
        conn.close()


def thread_config(thread_id: str) -> RunnableConfig:
    return {"configurable": {"thread_id": thread_id}}


def pending_review(graph: CompiledStateGraph[Any, Any, Any, Any], thread_id: str) -> Any:
    """The review request a paused case is waiting on, or None if it is not paused."""
    snapshot = graph.get_state(thread_config(thread_id))
    waiting = [pending.value for task in snapshot.tasks for pending in task.interrupts]
    return waiting[-1] if waiting else None


def resume_case(
    graph: CompiledStateGraph[Any, Any, Any, Any], thread_id: str, payload: Any
) -> dict[str, Any]:
    """Validate the reviewer's answer, then resume the paused case exactly once.

    Every real resume (scripts, and the Stage 7 HTTP route) must go through this function:
    a raw `graph.invoke(Command(resume=...))` skips the claim and is not protected against
    running twice. Work done during a resume (such as the Stage 6 audit write) must finish
    well within STALE_CLAIM_SECONDS, so keep its timeouts short."""
    decision = parse_decision(payload)  # reject bad input before touching the graph
    snapshot = graph.get_state(thread_config(thread_id))
    waiting = [pending.value for task in snapshot.tasks for pending in task.interrupts]
    if not waiting:
        raise NotPausedError(f"Case {thread_id!r} is not waiting for a reviewer.")
    request = waiting[-1]
    if decision.decision not in request["allowed_decisions"]:
        raise ReviewPayloadError(
            f"Invalid review decision: {decision.decision!r} is not allowed here "
            f"(allowed: {', '.join(request['allowed_decisions'])}); there is no draft to approve"
        )
    # Claim this exact paused checkpoint in the database before resuming. The primary key
    # makes the claim atomic across threads and processes, so if two reviewers (or a
    # double-click) resume at the same moment, only one of them wins.
    checkpoint_id = snapshot.config["configurable"]["checkpoint_id"]
    _claim(graph, thread_id, checkpoint_id)
    try:
        out: dict[str, Any] = graph.invoke(
            Command(resume=decision.model_dump()), config=thread_config(thread_id)
        )
    except BaseException:
        _release(graph, thread_id, checkpoint_id)  # nothing was decided; allow a retry
        raise
    return out


def _saver(graph: CompiledStateGraph[Any, Any, Any, Any]) -> SqliteSaver:
    saver = graph.checkpointer
    if not isinstance(saver, SqliteSaver):
        raise TypeError("resume_case needs a graph built with open_checkpointer()")
    return saver


def _claim(
    graph: CompiledStateGraph[Any, Any, Any, Any], thread_id: str, checkpoint_id: str
) -> None:
    saver = _saver(graph)
    now = time.time()
    # saver.lock: threads sharing one connection must not interleave transactions.
    # The primary key: separate connections or processes cannot both insert.
    with saver.lock, saver.conn as conn:
        try:
            conn.execute(
                "INSERT INTO review_claims (thread_id, checkpoint_id, claimed_at) VALUES (?, ?, ?)",
                (thread_id, checkpoint_id, now),
            )
            return
        except sqlite3.IntegrityError:
            taken_over = conn.execute(
                "UPDATE review_claims SET claimed_at = ? "
                "WHERE thread_id = ? AND checkpoint_id = ? AND claimed_at < ?",
                (now, thread_id, checkpoint_id, now - STALE_CLAIM_SECONDS),
            ).rowcount
    if taken_over != 1:
        raise NotPausedError(
            f"Case {thread_id!r} is not waiting for a reviewer (already being decided)."
        )


def _release(
    graph: CompiledStateGraph[Any, Any, Any, Any], thread_id: str, checkpoint_id: str
) -> None:
    saver = _saver(graph)
    with saver.lock, saver.conn as conn:
        conn.execute(
            "DELETE FROM review_claims WHERE thread_id = ? AND checkpoint_id = ?",
            (thread_id, checkpoint_id),
        )
