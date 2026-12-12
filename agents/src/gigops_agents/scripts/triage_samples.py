"""Triage the sample inbox in parallel and print a combined report.

uv run python -m gigops_agents.scripts.triage_samples                       # offline fixture
uv run python -m gigops_agents.scripts.triage_samples --live --max-calls 20 # real model
"""

from __future__ import annotations

import argparse
import os
import sys

from gigops_agents.config import ConfigError, load_env_file, read_settings
from gigops_agents.front_desk.batch import run_batch
from gigops_agents.front_desk.graph import (
    DEFAULT_THRESHOLD,
    FrontDeskModels,
    build_live_models,
)
from gigops_agents.front_desk.resolve_tools import ApiAuditSink
from gigops_agents.front_desk.samples import (
    fixture_triage_model,
    fixture_writer_model,
    load_inbox,
)
from gigops_agents.gigops_api import GigOpsApi
from gigops_agents.live import LiveCallBudget, LiveCallLimitError, with_budget


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="use the real model (costs money)")
    parser.add_argument("--max-calls", type=int, default=20)
    parser.add_argument(
        "--with-api",
        action="store_true",
        help="live only: let replies look up facts in the GigOps API (GIGOPS_API_URL) and "
        "write ai.* audit events there. Start the API first: cd api && npm run dev",
    )
    parser.add_argument(
        "--concurrency", type=int, default=None, help="default: GIGOPS_BATCH_CONCURRENCY (4)"
    )
    args = parser.parse_args(argv)

    inbox = load_inbox()
    audit: ApiAuditSink | None = None
    if args.with_api and not args.live:
        print("--with-api needs --live (offline runs never call the API)", file=sys.stderr)
        return 2
    threshold = DEFAULT_THRESHOLD
    if args.live:
        load_env_file()
        try:
            settings = read_settings()
            if not 1 <= args.max_calls <= settings.max_live_calls:
                raise ConfigError(
                    f"--max-calls must be between 1 and {settings.max_live_calls} "
                    "(GIGOPS_MAX_LIVE_CALLS)."
                )
            api = GigOpsApi(settings.api_url) if args.with_api else None
            live = build_live_models(settings, api)
            audit = ApiAuditSink(api) if api is not None else None
        except ConfigError as exc:
            print(f"Config problem: {exc}", file=sys.stderr)
            return 2
        budget = LiveCallBudget(args.max_calls)  # one budget shared by both models
        models = FrontDeskModels(
            triage=with_budget(live.triage, budget),
            writer=with_budget(live.writer, budget),
            tools=live.tools,
            tool_writer=with_budget(live.tool_writer, budget) if live.tool_writer else None,
        )
        threshold = settings.confidence_threshold
        concurrency = settings.batch_concurrency
        source = f"live: {settings.provider}:{settings.model}"
    else:
        load_env_file()
        try:  # offline runs still honour GIGOPS_CONFIDENCE_THRESHOLD when it is set
            offline_settings = read_settings({**os.environ, "GIGOPS_LLM_MODEL": "offline"})
            threshold = offline_settings.confidence_threshold
            concurrency = offline_settings.batch_concurrency
        except ConfigError as exc:
            print(f"Config problem: {exc}", file=sys.stderr)
            return 2
        models = FrontDeskModels(triage=fixture_triage_model(), writer=fixture_writer_model())
        source = "offline fixture (hand-written examples, not model output)"

    if args.concurrency is not None:
        concurrency = args.concurrency
    if concurrency < 1:
        print("--concurrency must be at least 1", file=sys.stderr)
        return 2
    print(f"Source: {source}   Confidence threshold: {threshold}\n")
    try:
        results, summary = run_batch(models, inbox, threshold, concurrency, audit)
    except LiveCallLimitError as exc:
        print(f"\nStopped: {exc}", file=sys.stderr)
        return 3
    finally:
        if audit is not None:
            audit.api.close()
    print(f"{'id':<4} {'category':<11} {'conf':>5}  {'route':<12} output")
    for r in results:
        if r.status == "error":
            print(f"{r.message_id:<4} {'-':<11} {'-':>5}  {'error':<12} {r.error}")
            continue
        conf = f"{r.confidence:.2f}" if r.confidence is not None else "-"
        output = (
            r.clarifying_question
            or r.draft_reply
            or ("escalated to a person" if r.route == "needs_human" else "")
        )
        if r.draft_warnings:
            output += f"  [check: {'; '.join(r.draft_warnings)}]"
        print(
            f"{r.message_id:<4} {r.category or '(invalid)':<11} {conf:>5}  {r.route:<12} {output}"
        )
    counts = ", ".join(f"{k} {v}" for k, v in summary.items() if k != "total")
    print(f"\nCombined report: {summary['total']} messages: {counts}")
    audit_failures = sum(len(r.audit_errors) for r in results)
    if audit_failures:
        print(f"{audit_failures} audit write(s) failed (the cases still ran).", file=sys.stderr)
    errors = summary.get("error", 0)
    if errors:
        print(f"{errors} message(s) failed; see the error rows above.", file=sys.stderr)
        return 4
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
