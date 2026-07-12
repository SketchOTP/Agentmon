"""Brain Repair Proposal API models (D-074) — recommendations only, no execution."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

ProposalType = Literal[
    "repair_sqlite_kuzu_sync_gap",
    "investigate_orphan_task_attempts",
    "investigate_missing_evaluations",
    "investigate_missing_truth_audits",
    "review_harmful_moves",
    "review_high_irrelevant_moves",
    "review_stale_unknowns",
    "review_embedding_missing_signal",
    "review_kuzu_limited_signal",
    "review_learning_cycle_failures",
    "review_duplicate_evidence",
]

ProposalSeverity = Literal["low", "medium", "high", "blocked"]
ProposalStatus = Literal["proposed"]


class AffectedRef(BaseModel):
    type: str
    id: str


class BrainRepairProposalExecutionStatus(BaseModel):
    executable: bool = False
    last_repair_decision: str | None = None
    repaired_refs_count: int = 0
    blocked_refs_count: int = 0
    reason: str | None = None
    last_executed_at: str | None = None


class BrainRepairProposal(BaseModel):
    proposal_id: str
    proposal_type: ProposalType
    severity: ProposalSeverity
    status: ProposalStatus = "proposed"
    source_health_category: str
    source_signal: str
    summary: str
    recommended_action: str
    affected_refs: list[AffectedRef] = Field(default_factory=list)
    requires_operator_review: bool = False
    requires_governance_service: bool = True
    created_from_health_report_at: str
    execution: BrainRepairProposalExecutionStatus | None = None


class BrainRepairProposalsResponse(BaseModel):
    overall_status: str
    proposals: list[BrainRepairProposal] = Field(default_factory=list)
    bounds: dict[str, Any] = Field(default_factory=dict)
    inspection_note: str = Field(
        default="Read-only Brain Repair Proposals. No repair or mutation triggered.",
    )
