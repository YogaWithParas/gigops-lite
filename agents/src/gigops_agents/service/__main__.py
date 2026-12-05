"""Start the front desk service: uv run python -m gigops_agents.service [--live]."""

from __future__ import annotations

import argparse
import os
import sys

import uvicorn

from gigops_agents.config import ConfigError, load_env_file, read_settings
from gigops_agents.front_desk.graph import FrontDeskModels, build_live_models
from gigops_agents.front_desk.resolve_tools import ApiAuditSink
from gigops_agents.front_desk.samples import fixture_triage_model, fixture_writer_model
from gigops_agents.gigops_api import GigOpsApi
from gigops_agents.live import LiveCallBudget, with_budget
from gigops_agents.service.app import create_app
from gigops_agents.service.runs import RunManager


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="real model; costs money")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--no-audit", action="store_true", help="do not write ai.* events")
    args = parser.parse_args(argv)

    load_env_file()
    try:
        env = None if args.live else {**os.environ, "GIGOPS_LLM_MODEL": "offline"}
        settings = read_settings(env)
    except ConfigError as exc:
        print(f"Config problem: {exc}", file=sys.stderr)
        return 2
    api = GigOpsApi(settings.api_url)
    audit = None if args.no_audit else ApiAuditSink(api)

    if args.live:
        try:
            live = build_live_models(settings, api)
        except ConfigError as exc:
            print(f"Config problem: {exc}", file=sys.stderr)
            return 2

        def factory() -> FrontDeskModels:
            budget = LiveCallBudget(settings.max_live_calls)  # a fresh cap for every run
            return FrontDeskModels(
                triage=with_budget(live.triage, budget),
                writer=with_budget(live.writer, budget),
                tools=live.tools,
                tool_writer=with_budget(live.tool_writer, budget) if live.tool_writer else None,
            )

        source = f"live: {settings.provider}:{settings.model}"
    else:

        def factory() -> FrontDeskModels:
            return FrontDeskModels(triage=fixture_triage_model(), writer=fixture_writer_model())

        source = "offline fixture (hand-written examples, not model output)"

    manager = RunManager(
        factory,
        source,
        audit=audit,
        threshold=settings.confidence_threshold,
        concurrency=settings.batch_concurrency,
    )
    try:
        uvicorn.run(create_app(manager), host="127.0.0.1", port=args.port)
    finally:
        manager.close()
        api.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
