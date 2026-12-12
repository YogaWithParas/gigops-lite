"""Record the offline sample run for the web page's demo mode (no backend, as on Vercel).

uv run python -m gigops_agents.scripts.export_demo
Writes frontend/lib/ai-front-desk-demo.json. Offline fixture models only: no model call.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any

from gigops_agents.config import AGENTS_DIR
from gigops_agents.front_desk.graph import FrontDeskModels
from gigops_agents.front_desk.samples import (
    fixture_triage_model,
    fixture_writer_model,
    load_inbox,
)
from gigops_agents.service.runs import RunManager

DEMO_PATH = AGENTS_DIR.parent / "frontend" / "lib" / "ai-front-desk-demo.json"
SOURCE = "recorded demo run (offline fixture, not model output)"


def demo_run() -> dict[str, Any]:
    def models() -> FrontDeskModels:
        return FrontDeskModels(triage=fixture_triage_model(), writer=fixture_writer_model())

    with tempfile.TemporaryDirectory() as folder:
        manager = RunManager(models, SOURCE, Path(folder) / "demo.sqlite", concurrency=1)
        try:
            manager.start_run(load_inbox(), wait=True, run_id="demo")
            run = manager.get_run("demo")
        finally:
            manager.close()
    return {"source": SOURCE, **run}


def render() -> str:
    return json.dumps(demo_run(), indent=2, sort_keys=True) + "\n"


def main() -> int:
    DEMO_PATH.write_text(render(), encoding="utf-8")
    print(f"wrote {DEMO_PATH.relative_to(AGENTS_DIR.parent)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
