"""Brain Dedupe Execution API models (D-077)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

DedupeDecision = Literal[
    "execute_link",
    "skip_existing_link",
    "blocked_low_confidence",
    "blocked_missing_candidate",
    "unsupported_for_execution",
]


class DedupeLinkedRef(BaseModel):
    type: str
    id: str
    reason: str | None = None


class BrainDedupeExecutionResponse(BaseModel):
    proposal_id: str
    proposal_type: str
    decision: DedupeDecision
    actor: str = "graph_deduper_governance"
    candidate_refs: list[DedupeLinkedRef] = Field(default_factory=list)
    linked_refs: list[DedupeLinkedRef] = Field(default_factory=list)
    skipped_refs: list[DedupeLinkedRef] = Field(default_factory=list)
    blocked_refs: list[DedupeLinkedRef] = Field(default_factory=list)
    reason: str | None = None
    warning: bool = False
    created_at: str


class BrainDedupeProposalExecutionStatus(BaseModel):
    executable: bool
    last_decision: str | None = None
    linked_refs_count: int = 0
    blocked_reason: str | None = None
    last_executed_at: str | None = None
