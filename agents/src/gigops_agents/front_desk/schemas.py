"""The fixed "form" the triage model must fill in, and the inbox message shape."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Category = Literal["payout", "qa_dispute", "task_ops", "general"]
SenderRole = Literal["client", "worker"]


class InboxMessage(BaseModel):
    """One message that arrived in the GigOps ops inbox."""

    model_config = ConfigDict(extra="forbid")

    # Safe in URLs (the API proxy and the review page put ids in paths).
    id: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9_-]+$")
    sender_role: SenderRole
    text: str = Field(min_length=1)


class TriageResult(BaseModel):
    """What the triage model must return for every message (structured output)."""

    model_config = ConfigDict(extra="forbid")

    summary: str = Field(min_length=1, max_length=300, description="One-sentence summary.")
    category: Category = Field(description="Exactly one of the four categories.")
    confidence: float = Field(ge=0.0, le=1.0, description="How sure, from 0 to 1.")
    reason: str = Field(min_length=1, max_length=300, description="Why this category.")
