"""Run the front desk graph over the sample inbox and print where each message goes.

uv run python -m gigops_agents.scripts.triage_samples                       # offline fixture
uv run python -m gigops_agents.scripts.triage_samples --live --max-calls 20 # real model
"""

from __future__ import annotations

import argparse
import os
import sys

from gigops_agents.config import ConfigError, load_env_file, read_settings
from gigops_agents.front_desk.graph import (
    DEFAULT_THRESHOLD,
    FrontDeskModels,
    build_front_desk_graph,
    build_live_models,
)
from gigops_agents.front_desk.samples import (
    fixture_triage_model,
    fixture_writer_model,
    load_inbox,
)
from gigops_agents.live import LiveCallBudget, LiveCallLimitError, with_budget


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="use the real model (costs money)")
    parser.add_argument("--max-calls", type=int, default=20)
    args = parser.parse_args(argv)

    inbox = load_inbox()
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
            live = build_live_models(settings)
        except ConfigError as exc:
            print(f"Config problem: {exc}", file=sys.stderr)
            return 2
        budget = LiveCallBudget(args.max_calls)  # one budget shared by both models
        models = FrontDeskModels(
            triage=with_budget(live.triage, budget), writer=with_budget(live.writer, budget)
        )
        threshold = settings.confidence_threshold
        source = f"live: {settings.provider}:{settings.model}"
    else:
        load_env_file()
        try:  # offline runs still honour GIGOPS_CONFIDENCE_THRESHOLD when it is set
            threshold = read_settings(
                {**os.environ, "GIGOPS_LLM_MODEL": "offline"}
            ).confidence_threshold
        except ConfigError as exc:
            print(f"Config problem: {exc}", file=sys.stderr)
            return 2
        models = FrontDeskModels(triage=fixture_triage_model(), writer=fixture_writer_model())
        source = "offline fixture (hand-written examples, not model output)"

    graph = build_front_desk_graph(models, threshold)
    print(f"Source: {source}   Confidence threshold: {threshold}\n")
    print(f"{'id':<4} {'category':<11} {'conf':>5}  {'route':<12} output")
    for message in inbox:
        try:
            state = graph.invoke({"message": message})
        except LiveCallLimitError as exc:
            print(f"\nStopped: {exc}", file=sys.stderr)
            return 3
        except Exception as exc:  # network or provider error: stop cleanly, no traceback
            print(f"\nStopped at {message.id}: {type(exc).__name__}: {exc}", file=sys.stderr)
            return 4
        triage = state.get("triage")
        category = triage.category if triage else "(invalid)"
        conf = f"{triage.confidence:.2f}" if triage else "-"
        output = (
            state.get("clarifying_question")
            or state.get("draft_reply")
            or ("escalated to a person" if state.get("status") == "escalated" else "")
        )
        print(f"{message.id:<4} {category:<11} {conf:>5}  {state['route']:<12} {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
