from __future__ import annotations

import threading
import time
from typing import Any

import pytest
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.runnables import RunnableLambda

from gigops_agents.front_desk.batch import ItemResult, order_results, run_batch
from gigops_agents.front_desk.graph import FrontDeskModels
from gigops_agents.front_desk.samples import (
    fixture_triage_model,
    fixture_writer_model,
    load_inbox,
)
from gigops_agents.front_desk.schemas import InboxMessage
from gigops_agents.live import LiveCallBudget, LiveCallLimitError, with_budget


def inbox(n: int) -> list[InboxMessage]:
    return [
        InboxMessage(id=f"x{i:02d}", sender_role="client", text=f"question {i}") for i in range(n)
    ]


def triage_for(fail_on: str | None = None, delay: float = 0.0) -> RunnableLambda[Any, Any]:
    def answer(prompt: list[BaseMessage]) -> Any:
        text = str(prompt[-1].content)
        if delay:
            time.sleep(delay)
        if fail_on and text.endswith(fail_on):
            raise ConnectionError("provider timed out")
        return {"summary": "s", "category": "general", "confidence": 0.9, "reason": "r"}

    return RunnableLambda(answer)


WRITER = RunnableLambda(lambda _: AIMessage(content="Here is how."))


def test_n_messages_give_n_results_in_inbox_order() -> None:
    messages = inbox(9)

    # Early messages finish last; LangGraph still merges in send order, and we sort as well.
    def slow_first(prompt: list[BaseMessage]) -> Any:
        number = int(str(prompt[-1].content).rsplit(" ", 1)[1])
        time.sleep(0.01 * (9 - number))
        return {"summary": "s", "category": "general", "confidence": 0.9, "reason": "r"}

    results, summary = run_batch(
        FrontDeskModels(triage=RunnableLambda(slow_first), writer=WRITER), messages, concurrency=9
    )
    assert [r.message_id for r in results] == [m.id for m in messages]
    assert all(r.status == "ok" and r.route == "resolve" for r in results)
    assert summary == {"total": 9, "resolve": 9}


def test_one_failure_does_not_stop_the_batch() -> None:
    messages = inbox(5)
    models = FrontDeskModels(triage=triage_for(fail_on="question 2"), writer=WRITER)
    results, summary = run_batch(models, messages)
    failed = [r for r in results if r.status == "error"]
    assert [r.message_id for r in failed] == ["x02"]
    assert failed[0].error is not None and "ConnectionError" in failed[0].error
    assert sum(r.status == "ok" for r in results) == 4
    assert summary == {"total": 5, "resolve": 4, "error": 1}


def test_spending_cap_stops_the_whole_batch() -> None:
    budget = LiveCallBudget(3)
    models = FrontDeskModels(triage=with_budget(triage_for(), budget), writer=WRITER)
    with pytest.raises(LiveCallLimitError):
        run_batch(models, inbox(6), concurrency=1)


@pytest.mark.parametrize("limit", [1, 2, 3])
def test_concurrency_limit_is_respected(limit: int) -> None:
    lock = threading.Lock()
    active = 0
    peak = 0

    def tracked(prompt: list[BaseMessage]) -> Any:
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
        time.sleep(0.03)
        with lock:
            active -= 1
        return {"summary": "s", "category": "payout", "confidence": 0.9, "reason": "r"}

    models = FrontDeskModels(triage=RunnableLambda(tracked), writer=WRITER)
    run_batch(models, inbox(8), concurrency=limit)
    assert peak <= limit
    if limit > 1:
        assert peak > 1, "messages should actually run in parallel"


def test_empty_inbox_and_bad_concurrency() -> None:
    models = FrontDeskModels(triage=triage_for(), writer=WRITER)
    assert run_batch(models, []) == ([], {"total": 0})
    with pytest.raises(ValueError):
        run_batch(models, inbox(1), concurrency=0)


def test_sample_inbox_combined_report() -> None:
    models = FrontDeskModels(triage=fixture_triage_model(), writer=fixture_writer_model())
    results, summary = run_batch(models, load_inbox())
    assert len(results) == 10
    assert summary == {"total": 10, "needs_human": 4, "resolve": 4, "clarify": 2}


def test_order_results_sorts_shuffled_input() -> None:
    shuffled = [
        ItemResult(position=p, message_id=f"x{p}", status="ok", route="resolve")
        for p in (2, 0, 3, 1)
    ]
    assert [r.position for r in order_results(shuffled)] == [0, 1, 2, 3]


def test_budget_is_exact_under_threads() -> None:
    from concurrent.futures import ThreadPoolExecutor

    budget = LiveCallBudget(25)

    def try_take(_: int) -> bool:
        try:
            budget.take()
        except LiveCallLimitError:
            return False
        return True

    with ThreadPoolExecutor(max_workers=16) as pool:
        outcomes = list(pool.map(try_take, range(200)))
    assert sum(outcomes) == 25 and budget.used == 25


def test_concurrency_setting_is_read(monkeypatch: pytest.MonkeyPatch) -> None:
    from gigops_agents.config import ConfigError, read_settings

    base = {"GIGOPS_LLM_PROVIDER": "anthropic", "GIGOPS_LLM_MODEL": "m"}
    assert read_settings(base).batch_concurrency == 4
    assert read_settings({**base, "GIGOPS_BATCH_CONCURRENCY": "2"}).batch_concurrency == 2
    with pytest.raises(ConfigError):
        read_settings({**base, "GIGOPS_BATCH_CONCURRENCY": "0"})
