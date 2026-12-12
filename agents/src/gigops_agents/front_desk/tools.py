"""Stage 6: tools the resolve step can call to look up real facts in the GigOps API.

Each tool returns text for the model. Failures are returned as text too (never raised),
so a missing task or a down API makes the model say it cannot check, instead of crashing.
"""

from __future__ import annotations

import json
from typing import Any

from langchain_core.tools import BaseTool, tool

from gigops_agents.gigops_api import ApiUnavailableError, GigOpsApi, GigOpsApiError, NotFoundError

UNAVAILABLE = "The GigOps API is unavailable right now. Do not guess; say the team will check."


def _call(fn: Any, *args: str) -> str:
    try:
        return json.dumps(fn(*args), sort_keys=True)
    except NotFoundError:
        return f"Not found: {args[0]!r} does not exist. Do not guess details about it."
    except ApiUnavailableError:
        return UNAVAILABLE
    except GigOpsApiError as exc:
        return f"Lookup failed ({exc}). Do not guess."


def make_tools(api: GigOpsApi) -> list[BaseTool]:
    @tool
    def get_task(task_id: str) -> str:
        """Look up one task by id (for example TASK-2001): title, status, priority, job,
        assigned worker."""
        return _call(api.get_task, task_id)

    @tool
    def get_worker(worker_id: str) -> str:
        """Look up one gig worker by id (for example AG-001): name, skills, availability."""
        return _call(api.get_worker, worker_id)

    @tool
    def list_audit_for_entity(entity_id: str) -> str:
        """List the audit history for one task, job, worker or message id, newest first."""
        return _call(api.list_audit_for_entity, entity_id)

    return [get_task, get_worker, list_audit_for_entity]
