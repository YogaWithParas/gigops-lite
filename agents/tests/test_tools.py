from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.runnables import RunnableLambda

from gigops_agents.front_desk.graph import FrontDeskModels, build_front_desk_graph
from gigops_agents.front_desk.resolve_tools import LIMIT_NOTE, MAX_TOOL_CALLS, unsupported_ids
from gigops_agents.front_desk.review import open_checkpointer, resume_case, thread_config
from gigops_agents.front_desk.schemas import InboxMessage
from gigops_agents.front_desk.tools import UNAVAILABLE, make_tools
from gigops_agents.gigops_api import (
    ApiUnavailableError,
    GigOpsApi,
    GigOpsApiError,
    NotFoundError,
)

TASK = {
    "id": "TASK-2001",
    "jobId": "JOB-1001",
    "title": "Label chat for login issue",
    "status": "assigned",
    "priority": "high",
    "assignedAgentId": "AG-001",
}
WORKER = {"id": "AG-001", "name": "Ari Patel", "availability": "available"}


def fake_api(handler: Any = None) -> GigOpsApi:
    """A GigOps API on httpx.MockTransport: no network, no server."""

    def default(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/tasks/TASK-2001":
            return httpx.Response(200, json={"requestId": "r", "data": TASK})
        if path == "/agents/AG-001":
            return httpx.Response(200, json={"requestId": "r", "data": WORKER})
        if path.startswith("/audit/entities/"):
            return httpx.Response(200, json={"requestId": "r", "data": []})
        if path == "/audit" and request.method == "POST":
            return httpx.Response(201, json={"requestId": "r", "data": json.loads(request.content)})
        return httpx.Response(404, json={"requestId": "r", "error": {"code": "NOT_FOUND"}})

    return GigOpsApi("http://api.test", transport=httpx.MockTransport(handler or default))


def down(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("connection refused", request=request)


# ---- the HTTP client -------------------------------------------------------------------


def test_client_reads_records() -> None:
    api = fake_api()
    assert api.get_task("TASK-2001")["title"] == TASK["title"]
    assert api.get_worker("AG-001")["name"] == "Ari Patel"
    assert api.list_audit_for_entity("TASK-2001") == []


@pytest.mark.parametrize(
    ("handler", "error"),
    [
        (down, ApiUnavailableError),
        (lambda r: httpx.Response(503, json={}), ApiUnavailableError),
        (lambda r: httpx.Response(404, json={}), NotFoundError),
        (lambda r: httpx.Response(400, json={}), GigOpsApiError),
        (lambda r: httpx.Response(200, text="<html>"), GigOpsApiError),
        (lambda r: httpx.Response(200, json={"no": "data"}), GigOpsApiError),
    ],
)
def test_client_turns_failures_into_clear_errors(handler: Any, error: type[Exception]) -> None:
    with pytest.raises(error):
        fake_api(handler).get_task("TASK-2001")


def test_client_refuses_odd_ids_and_non_ai_events() -> None:
    api = fake_api()
    for bad in ["../agents", "TASK 1", "", "x" * 81]:
        with pytest.raises(NotFoundError):
            api.get_task(bad)
    with pytest.raises(ValueError):
        api.post_audit("payout.queued", "message", "m1", "nope")


def test_timeout_is_short_and_counts_as_unavailable() -> None:
    def slow(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("too slow", request=request)

    with pytest.raises(ApiUnavailableError):
        fake_api(slow).get_task("TASK-2001")


# ---- the tools -------------------------------------------------------------------------


def tool_named(api: GigOpsApi, name: str) -> Any:
    return next(t for t in make_tools(api) if t.name == name)


def test_tools_return_facts_or_safe_text() -> None:
    api = fake_api()
    assert json.loads(tool_named(api, "get_task").invoke({"task_id": "TASK-2001"})) == TASK
    missing = tool_named(api, "get_task").invoke({"task_id": "TASK-9999"})
    assert missing.startswith("Not found") and "Do not guess" in missing
    assert tool_named(fake_api(down), "get_worker").invoke({"worker_id": "AG-001"}) == UNAVAILABLE


# ---- the resolve loop in the graph ---------------------------------------------------------

MESSAGE = InboxMessage(
    id="m42", sender_role="worker", text="TASK-2001 is still not showing in my queue."
)


def call(name: str, args: dict[str, str], n: int = 1) -> dict[str, Any]:
    return {"name": name, "args": args, "id": f"call-{name}-{n}"}


class Script:
    """A scripted model: returns the given answers in order and records every prompt."""

    def __init__(self, *answers: AIMessage) -> None:
        self.answers = list(answers)
        self.prompts: list[list[BaseMessage]] = []

    def __call__(self, prompt: list[BaseMessage]) -> AIMessage:
        self.prompts.append(prompt)
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        # A fresh message (new id) each time, like a real model; same-id messages would be
        # merged by the add_messages reducer.
        return answer.model_copy(update={"id": None}, deep=True)


def triage_as(category: str) -> RunnableLambda[Any, Any]:
    return RunnableLambda(
        lambda _: {"summary": "s", "category": category, "confidence": 0.9, "reason": "r"}
    )


class RecordingAudit:
    def __init__(self, fail: bool = False) -> None:
        self.events: list[tuple[str, str, str]] = []
        self.fail = fail

    def record(self, event_type: str, entity_type: str, entity_id: str, summary: str) -> None:
        if self.fail:
            raise ApiUnavailableError("GigOps API unreachable: ConnectError")
        self.events.append((event_type, entity_id, summary))


def models_with(
    api: GigOpsApi, tool_writer: Script, writer: Script | None = None
) -> FrontDeskModels:
    return FrontDeskModels(
        triage=triage_as("task_ops"),
        writer=RunnableLambda(writer or Script(AIMessage(content="unused"))),
        tools=make_tools(api),
        tool_writer=RunnableLambda(tool_writer),
    )


def tool_texts(state: dict[str, Any]) -> list[str]:
    return [str(m.content) for m in state["resolve_messages"] if isinstance(m, ToolMessage)]


def test_reply_quotes_only_facts_from_tool_results() -> None:
    script = Script(
        AIMessage(content="", tool_calls=[call("get_task", {"task_id": "TASK-2001"})]),
        AIMessage(content="", tool_calls=[call("get_worker", {"worker_id": "AG-001"})]),
        AIMessage(
            content="TASK-2001 (Label chat for login issue) is assigned to Ari Patel. "
            "The team is looking into why it is missing from your queue."
        ),
    )
    state = build_front_desk_graph(models_with(fake_api(), script)).invoke({"message": MESSAGE})
    assert state["status"] == "drafted" and state["draft_warnings"] == []
    results = " ".join(tool_texts(state))
    for fact in ["Label chat for login issue", "Ari Patel", "assigned"]:
        assert fact in state["draft_reply"] and fact in results
        assert fact not in MESSAGE.text  # so it can only have come from a tool
    assert state["tool_calls_used"] == 2
    # The model saw each tool result before writing.
    assert any(isinstance(m, ToolMessage) for m in script.prompts[-1])


def test_unconfirmed_id_in_reply_goes_to_a_person() -> None:
    script = Script(
        AIMessage(content="", tool_calls=[call("get_task", {"task_id": "TASK-9999"})]),
        AIMessage(content="TASK-9999 belongs to JOB-1001 and is being fixed."),
    )
    state = build_front_desk_graph(models_with(fake_api(), script)).invoke({"message": MESSAGE})
    assert tool_texts(state)[0].startswith("Not found")
    assert state["route"] == "needs_human"
    assert any("TASK-9999" in w for w in state["draft_warnings"])
    assert any("JOB-1001" in w for w in state["draft_warnings"])


def test_api_down_is_handled_and_the_model_is_told_not_to_guess() -> None:
    script = Script(
        AIMessage(content="", tool_calls=[call("get_task", {"task_id": "TASK-2001"})]),
        AIMessage(content="Thanks for flagging this. The team will check your queue."),
    )
    state = build_front_desk_graph(models_with(fake_api(down), script)).invoke({"message": MESSAGE})
    assert tool_texts(state) == [UNAVAILABLE]
    assert state["status"] == "drafted" and state["draft_warnings"] == []


def test_tool_call_cap_stops_the_loop() -> None:
    greedy = Script(
        AIMessage(
            content="",
            tool_calls=[
                call("get_task", {"task_id": "TASK-2001"}, 1),
                call("list_audit_for_entity", {"entity_id": "TASK-2001"}, 2),
                call("get_worker", {"worker_id": "AG-001"}, 3),
            ],
        )
    )
    final = Script(AIMessage(content="The team is checking your queue now."))
    state = build_front_desk_graph(models_with(fake_api(), greedy, final)).invoke(
        {"message": MESSAGE}
    )
    texts = tool_texts(state)
    assert sum(not t.startswith("Skipped") for t in texts) == MAX_TOOL_CALLS
    assert sum(t.startswith("Skipped") for t in texts) == 2  # every call still got an answer
    assert len(greedy.prompts) == 2  # asked twice, then the cap switched to the plain writer
    [capped_prompt] = final.prompts
    assert LIMIT_NOTE in str(capped_prompt[-1].content)
    # The plain writer has no tools bound, so its prompt must hold no tool calls or tool
    # results (providers reject those without tools); the results come as plain text.
    assert not any(isinstance(m, ToolMessage) for m in capped_prompt)
    assert not any(isinstance(m, AIMessage) and m.tool_calls for m in capped_prompt)
    assert "Ari Patel" in str(capped_prompt[-1].content)
    assert state["draft_reply"] == "The team is checking your queue now."


def test_unsupported_ids_helper() -> None:
    assert unsupported_ids("See TASK-1 and AG-2", "about TASK-1", ['{"id": "AG-2"}']) == []
    assert unsupported_ids("See AG-2", "hi", ["Not found: AG-2"]) == ["AG-2"]


def test_models_need_both_tools_and_tool_writer() -> None:
    with pytest.raises(ValueError):
        FrontDeskModels(
            triage=triage_as("general"),
            writer=RunnableLambda(lambda _: ""),
            tools=make_tools(fake_api()),
        )


# ---- audit events ------------------------------------------------------------------------


def test_audit_events_for_a_reviewed_case(tmp_path: Path) -> None:
    audit = RecordingAudit()
    models = FrontDeskModels(triage=triage_as("payout"), writer=RunnableLambda(lambda _: ""))
    payout = InboxMessage(id="m07", sender_role="worker", text="My payout is missing.")
    with open_checkpointer(tmp_path / "cp.sqlite") as saver:
        graph = build_front_desk_graph(models, checkpointer=saver, audit=audit)
        graph.invoke({"message": payout}, config=thread_config("c1"))
        assert [e[0] for e in audit.events] == ["ai.triage.completed", "ai.review.requested"]
        resume_case(graph, "c1", {"decision": "reject", "reviewer": "Prateek"})
    assert [e[0] for e in audit.events] == [
        "ai.triage.completed",
        "ai.review.requested",
        "ai.review.decided",
    ]
    assert all(entity == "m07" for _, entity, _ in audit.events)
    assert audit.events[0][2] == "Triaged as payout (confidence 0.90)"
    assert audit.events[2][2] == "reject by Prateek"


def test_audit_through_the_api_client() -> None:
    posted: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        posted.append(body)
        return httpx.Response(201, json={"requestId": "r", "data": body})

    from gigops_agents.front_desk.resolve_tools import ApiAuditSink

    models = FrontDeskModels(triage=triage_as("payout"), writer=RunnableLambda(lambda _: ""))
    sink = ApiAuditSink(fake_api(handler))
    build_front_desk_graph(models, audit=sink).invoke({"message": MESSAGE})
    assert [p["eventType"] for p in posted] == ["ai.triage.completed", "ai.review.requested"]
    assert posted[0] == {
        "eventType": "ai.triage.completed",
        "entityType": "message",
        "entityId": "m42",
        "summary": "Triaged as payout (confidence 0.90)",
    }


def test_audit_failure_never_stops_a_case() -> None:
    models = FrontDeskModels(triage=triage_as("payout"), writer=RunnableLambda(lambda _: ""))
    state = build_front_desk_graph(models, audit=RecordingAudit(fail=True)).invoke(
        {"message": MESSAGE}
    )
    assert state["status"] == "escalated"
    assert len(state["audit_errors"]) == 2
    assert all("unreachable" in e for e in state["audit_errors"])


def test_script_with_api_needs_live(capsys: pytest.CaptureFixture[str]) -> None:
    from gigops_agents.scripts import triage_samples

    assert triage_samples.main(["--with-api"]) == 2
    assert "needs --live" in capsys.readouterr().err


def test_quoted_record_text_is_not_a_money_promise() -> None:
    from gigops_agents.front_desk.resolve_tools import check_tool_draft

    record = json.dumps({"id": "TASK-2001", "title": "Label chat for refund request"})
    draft = "TASK-2001 (Label chat for refund request) is in your queue."
    assert check_tool_draft(draft, [record]) == []
    assert check_tool_draft(draft + " We will refund you.", [record]) != []
    assert check_tool_draft(draft, []) != []  # not quoted from a record: flagged


def test_tool_errors_do_not_confirm_ids() -> None:
    assert unsupported_ids("See TASK-77", "hi", ["Error: bad id TASK-77, please fix"]) == [
        "TASK-77"
    ]


def test_batch_results_keep_audit_errors() -> None:
    from gigops_agents.front_desk.batch import run_batch

    models = FrontDeskModels(triage=triage_as("payout"), writer=RunnableLambda(lambda _: ""))
    results, _ = run_batch(models, [MESSAGE], audit=RecordingAudit(fail=True))
    assert len(results[0].audit_errors) == 2


def test_free_text_and_ai_events_never_confirm_ids_or_excuse_money() -> None:
    from gigops_agents.front_desk.resolve_tools import check_tool_draft

    history = json.dumps(
        [
            {
                "eventType": "ai.review.requested",
                "entityId": "TASK-9999",
                "summary": "Review needed: mentions TASK-9999; we will refund you",
            },
            {"eventType": "task.assigned", "entityId": "TASK-2001", "summary": "JOB-5 note"},
        ]
    )
    assert unsupported_ids("TASK-9999 and TASK-2001 and JOB-5", "hi", [history]) == [
        "JOB-5",
        "TASK-9999",
    ]
    assert check_tool_draft("Good news: we will refund you.", [history]) != []
    payment_note = json.dumps({"id": "TASK-1", "summary": "We will refund the client"})
    assert check_tool_draft("We will refund the client.", [payment_note]) != []
