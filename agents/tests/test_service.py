from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from langchain_core.runnables import RunnableLambda

from gigops_agents.front_desk.graph import FrontDeskModels
from gigops_agents.front_desk.samples import fixture_triage_model, fixture_writer_model
from gigops_agents.live import LiveCallBudget, with_budget
from gigops_agents.service.app import create_app
from gigops_agents.service.runs import RunManager


class Audit:
    def __init__(self) -> None:
        self.events: list[tuple[str, str]] = []
        self.lock = threading.Lock()

    def record(self, event_type: str, entity_type: str, entity_id: str, summary: str) -> None:
        with self.lock:
            self.events.append((event_type, entity_id))


def fixture_models() -> FrontDeskModels:
    return FrontDeskModels(triage=fixture_triage_model(), writer=fixture_writer_model())


@pytest.fixture
def audit() -> Audit:
    return Audit()


@pytest.fixture
def manager(tmp_path: Path, audit: Audit) -> Iterator[RunManager]:
    m = RunManager(fixture_models, "offline fixture", tmp_path / "cp.sqlite", audit=audit)
    yield m
    m.close()


@pytest.fixture
def client(manager: RunManager) -> TestClient:
    return TestClient(create_app(manager))


def finished_run(client: TestClient, body: dict[str, Any] | None = None) -> dict[str, Any]:
    started = client.post("/runs", json=body)
    assert started.status_code == 202
    run_id = started.json()["run_id"]
    events = read_events(client, run_id)
    assert events[-1]["type"] == "run_done"
    run: dict[str, Any] = client.get(f"/runs/{run_id}").json()
    return run


def read_events(client: TestClient, run_id: str) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    with client.stream("GET", f"/runs/{run_id}/events") as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        for line in response.iter_lines():
            if line.startswith("data: "):
                events.append(json.loads(line[len("data: ") :]))
    return events


def test_health(client: TestClient) -> None:
    assert client.get("/health").json() == {"status": "ok", "source": "offline fixture"}


def test_sample_run_streams_every_case_then_finishes(client: TestClient) -> None:
    started = client.post("/runs").json()
    events = read_events(client, started["run_id"])
    assert events[0]["type"] == "run_started" and events[0]["total"] == 10
    cases = [e["case"] for e in events if e["type"] == "case"]
    assert sorted(c["message"]["id"] for c in cases) == [f"m{i:02d}" for i in range(1, 11)]
    assert events[-1]["type"] == "run_done"
    assert events[-1]["summary"] == {
        "total": 10,
        "waiting_for_review": 4,
        "drafted": 4,
        "awaiting_info": 2,
    }


def test_get_run_lists_cases_in_inbox_order(client: TestClient) -> None:
    run = finished_run(client)
    assert [c["message"]["id"] for c in run["cases"]] == [f"m{i:02d}" for i in range(1, 11)]
    assert run["running"] is False
    paused = [c for c in run["cases"] if c["state"] == "waiting_for_review"]
    assert all(c["review_request"]["allowed_decisions"] for c in paused)


def test_review_queue_and_resume(client: TestClient, audit: Audit) -> None:
    run = finished_run(client)
    queue = client.get("/review-queue").json()["cases"]
    assert len(queue) == 4 and all(c["run_id"] == run["run_id"] for c in queue)
    case = queue[0]
    message_id = case["message"]["id"]
    url = f"/runs/{run['run_id']}/cases/{message_id}/resume"
    bad = client.post(url, json={"decision": "edit", "reviewer": "P"})
    assert bad.status_code == 400 and "edited_reply" in bad.json()["detail"]
    ok = client.post(url, json={"decision": "edit", "reviewer": "P", "edited_reply": "On it."})
    assert ok.status_code == 200
    assert ok.json()["state"] == "approved" and ok.json()["final_reply"] == "On it."
    again = client.post(url, json={"decision": "reject", "reviewer": "Q"})
    assert again.status_code == 409
    assert len(client.get("/review-queue").json()["cases"]) == 3
    # The resume wrote ai.review.decided through the same audit sink (Stage 6 carry-over).
    assert ("ai.review.decided", message_id) in audit.events


def test_custom_messages_and_validation(client: TestClient) -> None:
    run = finished_run(
        client, {"messages": [{"id": "z1", "sender_role": "client", "text": "Hello there"}]}
    )
    assert [c["message"]["id"] for c in run["cases"]] == ["z1"]
    too_many = [{"id": f"q{i}", "sender_role": "client", "text": "x"} for i in range(51)]
    assert client.post("/runs", json={"messages": too_many}).status_code == 422
    dup = [{"id": "d", "sender_role": "client", "text": "x"}] * 2
    assert client.post("/runs", json={"messages": dup}).status_code == 400
    assert client.post("/runs", json={"messages": [{"id": "x"}]}).status_code == 422


def test_unknown_run_and_case(client: TestClient) -> None:
    assert client.get("/runs/nope").status_code == 404
    assert client.get("/runs/nope/events").status_code == 404
    run = finished_run(client)
    resume = {"decision": "reject", "reviewer": "R"}
    assert client.post(f"/runs/{run['run_id']}/cases/zz/resume", json=resume).status_code == 404


def test_one_failing_message_does_not_stop_the_run(tmp_path: Path) -> None:
    def triage(prompt: Any) -> Any:
        if "boom" in str(prompt[-1].content):
            raise ConnectionError("provider timed out")
        return {"summary": "s", "category": "general", "confidence": 0.9, "reason": "r"}

    def factory() -> FrontDeskModels:
        return FrontDeskModels(
            triage=RunnableLambda(triage), writer=RunnableLambda(lambda _: "Here is how.")
        )

    manager = RunManager(factory, "test", tmp_path / "cp.sqlite")
    try:
        client = TestClient(create_app(manager))
        body = {
            "messages": [
                {"id": "a", "sender_role": "client", "text": "fine"},
                {"id": "b", "sender_role": "client", "text": "boom"},
            ]
        }
        run_id = client.post("/runs", json=body).json()["run_id"]
        events = read_events(client, run_id)
        states = {e["case"]["message"]["id"]: e["case"] for e in events if e["type"] == "case"}
        assert states["a"]["state"] == "drafted"
        assert states["b"]["state"] == "error" and "ConnectionError" in states["b"]["error"]
    finally:
        manager.close()


def test_live_cap_stops_a_run_and_says_so(tmp_path: Path) -> None:
    def factory() -> FrontDeskModels:
        budget = LiveCallBudget(2)
        triage = RunnableLambda(
            lambda _: {"summary": "s", "category": "payout", "confidence": 0.9, "reason": "r"}
        )
        return FrontDeskModels(triage=with_budget(triage, budget), writer=RunnableLambda(str))

    manager = RunManager(factory, "test", tmp_path / "cp.sqlite", concurrency=1)
    try:
        client = TestClient(create_app(manager))
        body = {
            "messages": [{"id": f"p{i}", "sender_role": "worker", "text": "x"} for i in range(4)]
        }
        run_id = client.post("/runs", json=body).json()["run_id"]
        done = read_events(client, run_id)[-1]
        assert "cap reached" in done["summary"]["stopped"]
        assert done["summary"]["waiting_for_review"] == 2 and done["summary"]["queued"] == 2
    finally:
        manager.close()


def test_runs_and_cases_survive_a_service_restart(tmp_path: Path) -> None:
    db = tmp_path / "cp.sqlite"
    first = RunManager(fixture_models, "offline", db)
    run_id = first.start_run(fixture_inbox(), wait=True)
    first.close()
    second = RunManager(fixture_models, "offline", db)
    try:
        client = TestClient(create_app(second))
        assert len(client.get(f"/runs/{run_id}").json()["cases"]) == 10
        events = read_events(client, run_id)  # replayed from storage
        assert events[-1]["type"] == "run_done"
        queue = client.get("/review-queue").json()["cases"]
        url = f"/runs/{run_id}/cases/{queue[0]['message']['id']}/resume"
        assert client.post(url, json={"decision": "reject", "reviewer": "R"}).status_code == 200
    finally:
        second.close()


def fixture_inbox() -> list[Any]:
    from gigops_agents.front_desk.samples import load_inbox

    return load_inbox()


def test_demo_fixture_is_up_to_date() -> None:
    from gigops_agents.scripts import export_demo

    assert export_demo.DEMO_PATH.read_text(encoding="utf-8") == export_demo.render(), (
        "Demo changed: run `uv run python -m gigops_agents.scripts.export_demo`"
    )
    demo = json.loads(export_demo.render())
    assert demo["summary"]["waiting_for_review"] == 4 and len(demo["cases"]) == 10


def test_failed_message_stays_an_error_after_the_run(tmp_path: Path) -> None:
    def triage(prompt: Any) -> Any:
        if "boom" in str(prompt[-1].content):
            raise ConnectionError("provider timed out")
        return {"summary": "s", "category": "general", "confidence": 0.9, "reason": "r"}

    def factory() -> FrontDeskModels:
        return FrontDeskModels(
            triage=RunnableLambda(triage), writer=RunnableLambda(lambda _: "Here is how.")
        )

    manager = RunManager(factory, "test", tmp_path / "cp.sqlite")
    try:
        client = TestClient(create_app(manager))
        body = {
            "messages": [
                {"id": "a", "sender_role": "client", "text": "fine"},
                {"id": "b", "sender_role": "client", "text": "boom"},
            ]
        }
        run_id = client.post("/runs", json=body).json()["run_id"]
        done = read_events(client, run_id)[-1]
        assert done["summary"] == {"total": 2, "drafted": 1, "error": 1}
        run = client.get(f"/runs/{run_id}").json()
        assert run["summary"] == {"total": 2, "drafted": 1, "error": 1}
        b = next(c for c in run["cases"] if c["message"]["id"] == "b")
        assert b["state"] == "error" and "ConnectionError" in b["error"]
    finally:
        manager.close()


def test_a_service_wide_budget_stops_later_runs(tmp_path: Path) -> None:
    total = LiveCallBudget(3)
    triage = RunnableLambda(
        lambda _: {"summary": "s", "category": "payout", "confidence": 0.9, "reason": "r"}
    )

    def factory() -> FrontDeskModels:
        return FrontDeskModels(triage=with_budget(triage, total), writer=RunnableLambda(str))

    manager = RunManager(factory, "test", tmp_path / "cp.sqlite", concurrency=1, budget=total)
    try:
        client = TestClient(create_app(manager))
        body = {
            "messages": [{"id": f"p{i}", "sender_role": "worker", "text": "x"} for i in range(2)]
        }
        first = client.post("/runs", json=body).json()["run_id"]
        assert "stopped" not in read_events(client, first)[-1]["summary"]
        assert client.get("/health").json()["live_calls_left"] == 1
        second = client.post("/runs", json=body).json()["run_id"]
        assert "cap reached" in read_events(client, second)[-1]["summary"]["stopped"]
        assert "cap reached" in client.get(f"/runs/{second}").json()["summary"]["stopped"]
        assert client.get("/health").json()["live_calls_left"] == 0
    finally:
        manager.close()


def test_live_service_needs_max_calls(capsys: pytest.CaptureFixture[str]) -> None:
    from gigops_agents.service.__main__ import main

    assert main(["--live"]) == 2
    assert "--max-calls" in capsys.readouterr().err


def test_empty_message_list_is_rejected_not_replaced(client: TestClient) -> None:
    assert client.post("/runs", json={"messages": []}).status_code == 400


def test_message_ids_must_be_url_safe(client: TestClient) -> None:
    bad = {"messages": [{"id": "m.1", "sender_role": "client", "text": "x"}]}
    assert client.post("/runs", json=bad).status_code == 422


def test_run_done_is_sent_even_if_the_run_itself_fails(tmp_path: Path) -> None:
    calls = {"n": 0}

    def factory() -> FrontDeskModels:
        calls["n"] += 1
        if calls["n"] > 1:  # the first call builds the resume graph; the run's call fails
            raise RuntimeError("could not build models")
        return fixture_models()

    manager = RunManager(factory, "test", tmp_path / "cp.sqlite")
    try:
        client = TestClient(create_app(manager))
        run_id = client.post("/runs").json()["run_id"]
        done = read_events(client, run_id)[-1]
        assert done["type"] == "run_done" and "could not build models" in done["summary"]["stopped"]
        assert client.get(f"/runs/{run_id}").json()["running"] is False
    finally:
        manager.close()


def test_live_service_max_calls_is_limited_to_the_session_cap(
    capsys: pytest.CaptureFixture[str],
) -> None:
    from gigops_agents.service.__main__ import main

    assert main(["--live", "--max-calls", "201"]) == 2
    assert "between 1 and 200" in capsys.readouterr().err


def test_old_database_gets_the_stopped_column(tmp_path: Path) -> None:
    import sqlite3

    db = tmp_path / "cp.sqlite"
    conn = sqlite3.connect(db)
    conn.execute(
        "CREATE TABLE service_runs (run_id TEXT PRIMARY KEY, created_at REAL NOT NULL, "
        "source TEXT NOT NULL, messages TEXT NOT NULL)"
    )
    conn.commit()
    conn.close()
    manager = RunManager(fixture_models, "offline", db)
    try:
        run_id = manager.start_run(fixture_inbox()[:2], wait=True)
        assert manager.get_run(run_id)["summary"]["total"] == 2
    finally:
        manager.close()
