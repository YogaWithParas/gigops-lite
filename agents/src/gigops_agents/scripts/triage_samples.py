"""Stage 1: run the triage graph over the sample inbox and print a table.

uv run python -m gigops_agents.scripts.triage_samples                       # offline fixture
uv run python -m gigops_agents.scripts.triage_samples --live --max-calls 10 # real model
"""

from __future__ import annotations

import argparse
import sys

from gigops_agents.config import ConfigError, load_env_file, read_settings
from gigops_agents.front_desk.graph import build_live_triage_model, build_triage_graph
from gigops_agents.front_desk.samples import fixture_triage_model, load_inbox
from gigops_agents.front_desk.triage import TriageModel
from gigops_agents.live import LiveCallBudget, with_budget


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="use the real model (costs money)")
    parser.add_argument("--max-calls", type=int, default=10)
    args = parser.parse_args(argv)

    inbox = load_inbox()
    model: TriageModel
    if args.live:
        load_env_file()
        try:
            settings = read_settings()
            if not 1 <= args.max_calls <= settings.max_live_calls:
                raise ConfigError(
                    f"--max-calls must be between 1 and {settings.max_live_calls} "
                    "(GIGOPS_MAX_LIVE_CALLS)."
                )
            model = with_budget(build_live_triage_model(settings), LiveCallBudget(args.max_calls))
        except ConfigError as exc:
            print(f"Config problem: {exc}", file=sys.stderr)
            return 2
        source = f"live: {settings.provider}:{settings.model}"
    else:
        model = fixture_triage_model()
        source = "offline fixture (hand-written examples, not model output)"

    graph = build_triage_graph(model)
    print(f"Source: {source}\n")
    print(f"{'id':<4} {'category':<11} {'conf':>5}  summary")
    for message in inbox:
        state = graph.invoke({"message": message})
        result = state.get("triage")
        if result is None:
            print(f"{message.id:<4} {'(invalid)':<11} {'-':>5}  {state.get('triage_error')}")
        else:
            conf = f"{result.confidence:.2f}"
            print(f"{message.id:<4} {result.category:<11} {conf:>5}  {result.summary}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
