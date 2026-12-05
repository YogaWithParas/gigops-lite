"""Runs of the front desk over an inbox, with pausable cases and live progress events.

Each message is its own case (thread_id "<run_id>:<message_id>") in the SQLite
checkpointer, so cases that need a person pause, survive a restart, and are resumed
one at a time through resume_case. (The Stage 4 Send batch cannot pause single
messages, so the service runs cases in a thread pool instead.)
"""

from __future__ import annotations

import json
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from langgraph.graph.state import CompiledStateGraph

from gigops_agents.front_desk.graph import (
    DEFAULT_THRESHOLD,
    FrontDeskModels,
    build_front_desk_graph,
)
from gigops_agents.front_desk.resolve_tools import AuditSink
from gigops_agents.front_desk.review import (
    DEFAULT_DB,
    open_checkpointer,
    resume_case,
    thread_config,
)
from gigops_agents.front_desk.schemas import InboxMessage
from gigops_agents.live import LiveCallBudget, LiveCallLimitError

MAX_MESSAGES_PER_RUN = 50
RUNS_TABLE = """CREATE TABLE IF NOT EXISTS service_runs (
    run_id TEXT PRIMARY KEY,
    created_at REAL NOT NULL,
    source TEXT NOT NULL,
    messages TEXT NOT NULL,
    stopped TEXT
)"""
# A message that failed has no useful checkpoint, so its error is stored here.
CASE_ERRORS_TABLE = """CREATE TABLE IF NOT EXISTS service_case_errors (
    case_id TEXT PRIMARY KEY,
    error TEXT NOT NULL
)"""

# Builds the models for one run (a live factory gives each run its own call budget).
ModelsFactory = Callable[[], FrontDeskModels]


class UnknownRunError(KeyError):
    pass


@dataclass
class RunEvents:
    """An append-only list of progress events that streams can wait on."""

    items: list[dict[str, Any]] = field(default_factory=list)
    finished: bool = False
    changed: threading.Condition = field(default_factory=threading.Condition)

    def publish(self, event: dict[str, Any], final: bool = False) -> None:
        with self.changed:
            self.items.append(event)
            self.finished = self.finished or final
            self.changed.notify_all()

    def follow(self, timeout: float = 15.0) -> Iterator[dict[str, Any] | None]:
        """Yield every event from the start; yield None as a keep-alive while waiting."""
        index = 0
        while True:
            with self.changed:
                if index >= len(self.items) and not self.finished:
                    self.changed.wait(timeout)
                batch = self.items[index:]
                index += len(batch)
                done = self.finished and index >= len(self.items)
            yield from batch
            if done:
                return
            if not batch:
                yield None


class RunManager:
    def __init__(
        self,
        models_factory: ModelsFactory,
        source: str,
        db_path: Path | str = DEFAULT_DB,
        audit: AuditSink | None = None,
        threshold: float = DEFAULT_THRESHOLD,
        concurrency: int = 4,
        budget: LiveCallBudget | None = None,
    ) -> None:
        if concurrency < 1:
            raise ValueError("concurrency must be at least 1")
        self.models_factory = models_factory
        self.budget = budget  # the whole service's live-call budget, shown in /health
        self.source = source
        self.audit = audit
        self.threshold = threshold
        self.concurrency = concurrency
        self._stack = ExitStack()
        self.saver = self._stack.enter_context(open_checkpointer(db_path))
        with self.saver.lock, self.saver.conn as conn:
            conn.execute(RUNS_TABLE)
            conn.execute(CASE_ERRORS_TABLE)
            # Databases made before the `stopped` column existed get it added in place.
            columns = {row[1] for row in conn.execute("PRAGMA table_info(service_runs)")}
            if "stopped" not in columns:
                conn.execute("ALTER TABLE service_runs ADD COLUMN stopped TEXT")
        # Resumes never call a model, so one graph built with the default models serves them.
        self.graph = self._graph(models_factory())
        self.events: dict[str, RunEvents] = {}
        self._lock = threading.Lock()

    def close(self) -> None:
        self._stack.close()

    def _graph(self, models: FrontDeskModels) -> CompiledStateGraph[Any, Any, Any, Any]:
        return build_front_desk_graph(
            models, self.threshold, checkpointer=self.saver, audit=self.audit
        )

    # ---- runs --------------------------------------------------------------------------

    def start_run(
        self, messages: list[InboxMessage], wait: bool = False, run_id: str | None = None
    ) -> str:
        if not 1 <= len(messages) <= MAX_MESSAGES_PER_RUN:
            raise ValueError(f"a run needs 1 to {MAX_MESSAGES_PER_RUN} messages")
        if len({m.id for m in messages}) != len(messages):
            raise ValueError("message ids must be unique within a run")
        run_id = run_id or uuid.uuid4().hex[:12]
        payload = json.dumps([m.model_dump() for m in messages])
        with self.saver.lock, self.saver.conn as conn:
            conn.execute(
                "INSERT INTO service_runs (run_id, created_at, source, messages) VALUES (?,?,?,?)",
                (run_id, time.time(), self.source, payload),
            )
        events = RunEvents()
        with self._lock:
            self.events[run_id] = events
        events.publish({"type": "run_started", "run_id": run_id, "total": len(messages)})
        worker = threading.Thread(
            target=self._execute, args=(run_id, messages, events), daemon=True
        )
        worker.start()
        if wait:
            worker.join()
        return run_id

    def _execute(self, run_id: str, messages: list[InboxMessage], events: RunEvents) -> None:
        stopped: list[str] = []
        try:
            self._execute_cases(run_id, messages, events, stopped)
        except Exception as exc:  # never leave a stream waiting forever
            stopped.append(f"run failed: {type(exc).__name__}: {exc}"[:300])
        finally:
            if stopped:
                with self.saver.lock, self.saver.conn as conn:
                    conn.execute(
                        "UPDATE service_runs SET stopped = ? WHERE run_id = ?", (stopped[0], run_id)
                    )
            try:
                summary = self.get_run(run_id)["summary"]
            except Exception:
                summary = {"stopped": stopped[0] if stopped else "unknown"}
            events.publish({"type": "run_done", "run_id": run_id, "summary": summary}, final=True)

    def _execute_cases(
        self, run_id: str, messages: list[InboxMessage], events: RunEvents, stopped: list[str]
    ) -> None:
        graph = self._graph(self.models_factory())  # fresh models for each run

        def one(message: InboxMessage) -> None:
            case_id = f"{run_id}:{message.id}"
            if stopped:
                return
            try:
                graph.invoke({"message": message}, config=thread_config(case_id))
                events.publish({"type": "case", "case": self.case_view(case_id, message)})
            except LiveCallLimitError as exc:
                stopped.append(str(exc))
            except Exception as exc:  # one bad message never stops the run
                error = f"{type(exc).__name__}: {exc}"[:300]
                with self.saver.lock, self.saver.conn as conn:
                    conn.execute(
                        "INSERT OR REPLACE INTO service_case_errors (case_id, error) VALUES (?, ?)",
                        (case_id, error),
                    )
                events.publish({"type": "case", "case": self.case_view(case_id, message)})

        with ThreadPoolExecutor(max_workers=self.concurrency) as pool:
            list(pool.map(one, messages))

    def _messages(self, run_id: str) -> list[InboxMessage]:
        return self._run_row(run_id)[0]

    def _run_row(self, run_id: str) -> tuple[list[InboxMessage], str | None]:
        with self.saver.lock:
            row = self.saver.conn.execute(
                "SELECT messages, stopped FROM service_runs WHERE run_id = ?", (run_id,)
            ).fetchone()
        if row is None:
            raise UnknownRunError(run_id)
        return [InboxMessage.model_validate(m) for m in json.loads(row[0])], row[1]

    def run_ids(self) -> list[str]:
        with self.saver.lock:
            rows = self.saver.conn.execute(
                "SELECT run_id FROM service_runs ORDER BY created_at DESC"
            ).fetchall()
        return [r[0] for r in rows]

    def get_run(self, run_id: str) -> dict[str, Any]:
        messages, stopped = self._run_row(run_id)
        cases = [self.case_view(f"{run_id}:{m.id}", m) for m in messages]
        summary: dict[str, Any] = {"total": len(cases)}
        for case in cases:
            summary[case["state"]] = summary.get(case["state"], 0) + 1
        if stopped:
            summary["stopped"] = stopped
        events = self.events.get(run_id)
        running = events is not None and not events.finished
        return {"run_id": run_id, "running": running, "cases": cases, "summary": summary}

    # ---- cases -------------------------------------------------------------------------

    def case_view(self, case_id: str, message: InboxMessage) -> dict[str, Any]:
        snapshot = self.graph.get_state(thread_config(case_id))
        values = snapshot.values
        pending = [p.value for task in snapshot.tasks for p in task.interrupts]
        triage = values.get("triage")
        with self.saver.lock:
            failed = self.saver.conn.execute(
                "SELECT error FROM service_case_errors WHERE case_id = ?", (case_id,)
            ).fetchone()
        if failed is not None and not pending:
            state = "error"
        elif not values:
            state = "queued"
        elif pending:
            state = "waiting_for_review"
        else:
            state = str(values.get("status") or "queued")
        return {
            "case_id": case_id,
            "message": message.model_dump(),
            "state": state,
            "route": values.get("route"),
            "category": triage.category if triage else None,
            "confidence": triage.confidence if triage else None,
            "clarifying_question": values.get("clarifying_question"),
            "draft_reply": values.get("draft_reply"),
            "draft_warnings": values.get("draft_warnings") or [],
            "draft_error": values.get("draft_error"),
            "final_reply": values.get("final_reply"),
            "reviewer": values.get("reviewer"),
            "review_decision": values.get("review_decision"),
            "review_request": pending[-1] if pending else None,
            "audit_errors": values.get("audit_errors") or [],
            "error": failed[0] if failed is not None else None,
        }

    def resume(self, run_id: str, message_id: str, payload: Any) -> dict[str, Any]:
        messages = {m.id: m for m in self._messages(run_id)}
        if message_id not in messages:
            raise UnknownRunError(f"{run_id}:{message_id}")
        case_id = f"{run_id}:{message_id}"
        resume_case(self.graph, case_id, payload)
        view = self.case_view(case_id, messages[message_id])
        events = self.events.get(run_id)
        if events is not None and not events.finished:
            events.publish({"type": "case", "case": view})
        return view

    def review_queue(self) -> list[dict[str, Any]]:
        waiting: list[dict[str, Any]] = []
        for run_id in self.run_ids():
            for message in self._messages(run_id):
                view = self.case_view(f"{run_id}:{message.id}", message)
                if view["state"] == "waiting_for_review":
                    waiting.append({"run_id": run_id, **view})
        return waiting
