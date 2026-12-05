"""Stage 0 smoke script: one tiny model call, only with --live.

uv run python -m gigops_agents.scripts.hello            # dry run, no cost
uv run python -m gigops_agents.scripts.hello --live     # one real call
"""

from __future__ import annotations

import argparse
import sys

from gigops_agents.config import ConfigError, build_chat_model, load_env_file, read_settings
from gigops_agents.live import LiveCallBudget


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="make one real model call")
    parser.add_argument("--max-calls", type=int, default=1)
    args = parser.parse_args(argv)

    load_env_file()
    try:
        settings = read_settings()
    except ConfigError as exc:
        print(f"Config problem: {exc}", file=sys.stderr)
        return 2

    if not args.live:
        print(f"Dry run. Would call {settings.provider}:{settings.model}. Add --live to call it.")
        return 0

    if not 1 <= args.max_calls <= settings.max_live_calls:
        print(
            f"--max-calls must be between 1 and {settings.max_live_calls} (GIGOPS_MAX_LIVE_CALLS).",
            file=sys.stderr,
        )
        return 2

    try:
        model = build_chat_model(settings)
    except ConfigError as exc:
        print(f"Config problem: {exc}", file=sys.stderr)
        return 2

    budget = LiveCallBudget(args.max_calls)
    budget.take()
    reply = model.invoke("Reply with exactly: GigOps agents are online.")
    print(f"Model: {settings.provider}:{settings.model}")
    print(f"Reply: {reply.text}")
    print(f"Token usage: {getattr(reply, 'usage_metadata', None)}")
    print(f"Live calls used: {budget.used}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
