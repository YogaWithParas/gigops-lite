"""Pause cases for a person, then approve, edit or reject them (Stage 5).

  uv run python -m gigops_agents.scripts.review_cases start            # offline sample inbox
  uv run python -m gigops_agents.scripts.review_cases list
  uv run python -m gigops_agents.scripts.review_cases decide demo:m03 --decision edit \\
      --reviewer Prateek --reply "We are checking your payout and will update you today."

State is saved in agents/.data/front_desk.sqlite, so you can stop and come back later.
Offline only; live review runs come with the Stage 7 service.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from gigops_agents.front_desk.graph import FrontDeskModels, build_front_desk_graph
from gigops_agents.front_desk.review import (
    DEFAULT_DB,
    NotPausedError,
    ReviewPayloadError,
    open_checkpointer,
    pending_review,
    resume_case,
    thread_config,
)
from gigops_agents.front_desk.samples import (
    fixture_triage_model,
    fixture_writer_model,
    load_inbox,
)


def _models() -> FrontDeskModels:
    return FrontDeskModels(triage=fixture_triage_model(), writer=fixture_writer_model())


def _threads(saver: Any) -> list[str]:
    seen: dict[str, None] = {}
    for item in saver.list(None):
        seen.setdefault(item.config["configurable"]["thread_id"], None)
    return sorted(seen)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    sub = parser.add_subparsers(dest="command", required=True)
    start = sub.add_parser("start", help="run the sample inbox; money and risky drafts pause")
    start.add_argument("--run", default="demo", help="prefix for case ids (default: demo)")
    sub.add_parser("list", help="show cases waiting for a reviewer")
    decide = sub.add_parser("decide", help="approve, edit or reject one paused case")
    decide.add_argument("case")
    decide.add_argument("--decision", required=True)
    decide.add_argument("--reviewer", required=True)
    decide.add_argument("--reply", default=None, help="the edited reply (for --decision edit)")
    args = parser.parse_args(argv)

    with open_checkpointer(args.db) as saver:
        graph = build_front_desk_graph(_models(), checkpointer=saver)
        if args.command == "start":
            for message in load_inbox():
                case = f"{args.run}:{message.id}"
                if graph.get_state(thread_config(case)).values:
                    print(f"{case:<10} already started")
                    continue
                out = graph.invoke({"message": message}, config=thread_config(case))
                triage = out.get("triage")
                category = triage.category if triage else "(invalid)"
                state = "PAUSED for review" if "__interrupt__" in out else out.get("status", "")
                print(f"{case:<10} {category:<11} {out.get('route', 'needs_human'):<12} {state}")
            return 0
        if args.command == "list":
            waiting = [(t, pending_review(graph, t)) for t in _threads(saver)]
            waiting = [(t, r) for t, r in waiting if r is not None]
            if not waiting:
                print("No cases are waiting for a reviewer.")
            for case, request in waiting:
                print(f"\n{case}\n{json.dumps(request, indent=2)}")
            return 0
        payload: dict[str, Any] = {"decision": args.decision, "reviewer": args.reviewer}
        if args.reply is not None:
            payload["edited_reply"] = args.reply
        try:
            out = resume_case(graph, args.case, payload)
        except (ReviewPayloadError, NotPausedError) as exc:
            print(str(exc), file=sys.stderr)
            return 2
        print(f"{args.case}: {out['status']} by {out['reviewer']}")
        print(f"Reply to send: {out['final_reply'] or '(none)'}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
