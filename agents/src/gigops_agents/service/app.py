"""FastAPI app for the front desk. The TS api/ proxies to it under /ai/front-desk/.

uv run python -m gigops_agents.service                # offline fixture models, free
uv run python -m gigops_agents.service --live         # real model (costs; capped per run)
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from gigops_agents.front_desk.review import NotPausedError, ReviewPayloadError
from gigops_agents.front_desk.samples import load_inbox
from gigops_agents.front_desk.schemas import InboxMessage
from gigops_agents.service.runs import MAX_MESSAGES_PER_RUN, RunManager, UnknownRunError


class StartRun(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Leave out to run the 10 sample messages.
    messages: list[InboxMessage] | None = Field(default=None, max_length=MAX_MESSAGES_PER_RUN)


def sse(event: dict[str, Any] | None) -> str:
    """One server-sent event. None becomes a comment line that keeps the connection open."""
    if event is None:
        return ": keep-alive\n\n"
    return f"event: {event['type']}\ndata: {json.dumps(event)}\n\n"


def create_app(manager: RunManager) -> FastAPI:
    app = FastAPI(title="GigOps front desk", version="0.1.0")

    @app.get("/health")
    def health() -> dict[str, Any]:
        info: dict[str, Any] = {"status": "ok", "source": manager.source}
        if manager.budget is not None:
            info["live_calls_left"] = manager.budget.max_calls - manager.budget.used
        return info

    @app.post("/runs", status_code=202)
    def start_run(body: StartRun | None = None) -> dict[str, Any]:
        messages = body.messages if body is not None and body.messages is not None else load_inbox()
        try:
            run_id = manager.start_run(messages)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
        return {"run_id": run_id, "source": manager.source, "total": len(messages)}

    @app.get("/runs")
    def list_runs() -> dict[str, Any]:
        return {"runs": manager.run_ids()}

    @app.get("/runs/{run_id}")
    def get_run(run_id: str) -> dict[str, Any]:
        try:
            return manager.get_run(run_id)
        except UnknownRunError:
            raise HTTPException(status_code=404, detail=f"run {run_id} not found") from None

    @app.get("/runs/{run_id}/events")
    def run_events(run_id: str) -> StreamingResponse:
        events = manager.events.get(run_id)
        if events is None:
            # Unknown, or started before a restart: send the current state and finish.
            try:
                snapshot = manager.get_run(run_id)
            except UnknownRunError:
                raise HTTPException(status_code=404, detail=f"run {run_id} not found") from None

            def replay() -> Iterator[str]:
                for case in snapshot["cases"]:
                    yield sse({"type": "case", "case": case})
                yield sse({"type": "run_done", "run_id": run_id, "summary": snapshot["summary"]})

            return StreamingResponse(replay(), media_type="text/event-stream")
        stream = (sse(event) for event in events.follow())
        return StreamingResponse(
            stream,
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.post("/runs/{run_id}/cases/{message_id}/resume")
    def resume(run_id: str, message_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            return manager.resume(run_id, message_id, payload)
        except UnknownRunError:
            raise HTTPException(status_code=404, detail="case not found") from None
        except ReviewPayloadError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
        except NotPausedError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from None

    @app.get("/review-queue")
    def review_queue() -> dict[str, Any]:
        return {"cases": manager.review_queue()}

    return app
