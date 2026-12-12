"""A small counter that stops a live run before it spends more than allowed."""

from __future__ import annotations

import threading
from typing import Any

from langchain_core.runnables import Runnable, RunnableLambda


class LiveCallLimitError(RuntimeError):
    """Raised when a live run tries to make more real model calls than its cap."""


class LiveCallBudget:
    """Count real model calls and refuse to go past `max_calls`."""

    def __init__(self, max_calls: int) -> None:
        if max_calls < 1:
            raise ValueError("max_calls must be at least 1")
        self.max_calls = max_calls
        self.used = 0
        self._lock = threading.Lock()  # parallel branches share one budget

    def take(self) -> None:
        """Reserve one call. Call this BEFORE each real model call."""
        with self._lock:
            if self.used >= self.max_calls:
                raise LiveCallLimitError(
                    f"Live-call cap reached ({self.max_calls}). Raise --max-calls only if the "
                    "spend limit in docs/agents/NEEDS_YOU.md allows it."
                )
            self.used += 1


def with_budget(runnable: Runnable[Any, Any], budget: LiveCallBudget) -> Runnable[Any, Any]:
    """Wrap a model so each call first takes one unit from the budget."""

    def call(value: Any) -> Any:
        budget.take()
        return runnable.invoke(value)

    return RunnableLambda(call)
