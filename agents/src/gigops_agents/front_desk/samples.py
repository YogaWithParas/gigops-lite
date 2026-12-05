"""Load the sample inbox and the offline fixture outputs."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.runnables import RunnableLambda

from gigops_agents.config import AGENTS_DIR
from gigops_agents.front_desk.prompts import CLARIFY_SYSTEM_PROMPT
from gigops_agents.front_desk.routing import WriterModel
from gigops_agents.front_desk.schemas import InboxMessage
from gigops_agents.front_desk.triage import TriageModel

DATA_DIR = AGENTS_DIR / "data"


def load_inbox(path: Path | None = None) -> list[InboxMessage]:
    raw = json.loads((path or DATA_DIR / "inbox_samples.json").read_text(encoding="utf-8"))
    return [InboxMessage.model_validate(item) for item in raw]


def fixture_triage_model(path: Path | None = None) -> TriageModel:
    """An offline stand-in that returns hand-written outputs, matched by message text."""
    outputs: dict[str, Any] = json.loads(
        (path or DATA_DIR / "triage_fixture_outputs.json").read_text(encoding="utf-8")
    )
    by_text = {m.text: outputs[m.id] for m in load_inbox() if m.id in outputs}

    def answer(prompt: list[BaseMessage]) -> Any:
        last = str(prompt[-1].content)
        for text, output in by_text.items():
            if last.endswith(text):
                return output
        raise ValueError("no fixture output for this message")

    return RunnableLambda(answer)


def fixture_writer_model() -> WriterModel:
    """An offline stand-in for the writer: returns a labelled placeholder, never real advice."""

    def answer(prompt: list[BaseMessage]) -> AIMessage:
        kind = "question" if prompt[0].content == CLARIFY_SYSTEM_PROMPT else "reply"
        return AIMessage(content=f"[offline example {kind}: run with --live for a real draft]")

    return RunnableLambda(answer)
