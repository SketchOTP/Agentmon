"""Brain Repair Execution API models (D-075)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

RepairDecision = Literal[
    "execute_repair",
    "skip_noop",
    "blocked",
    "unsupported_for_execution",
]


class RepairAffectedRef(BaseModel):
    type: str
    id: str
    reason: str | None = None


class BrainRepairExecutionResponse(BaseModel):
    proposal_id: str
    proposal_type: str
    decision: RepairDecision
    actor: str = "graph_curator_governance"
    affected_refs: list[RepairAffectedRef] = Field(default_factory=list)
    repaired_refs: list[RepairAffectedRef] = Field(default_factory=list)
    skipped_refs: list[RepairAffectedRef] = Field(default_factory=list)
    blocked_refs: list[RepairAffectedRef] = Field(default_factory=list)
    reason: str | None = None
    created_at: str


class BrainRepairProposalExecutionStatus(BaseModel):
    executable: bool
    last_repair_decision: str | None = None
    repaired_refs_count: int = 0
    blocked_refs_count: int = 0
    reason: str | None = None
    last_executed_at: str | None = None


class BrainRepairProposalWithExecution(BaseModel):
    proposal_id: str
    proposal_type: str
    severity: str
    status: str
    source_health_category: str
    source_signal: str
    summary: str
    recommended_action: str
    affected_refs: list[dict[str, str]] = Field(default_factory=list)
    requires_operator_review: bool = False
    requires_governance_service: bool = True
    created_from_health_report_at: str
    execution: BrainRepairProposalExecutionStatus


class BrainRepairProposalsWithExecutionResponse(BaseModel):
    overall_status: str
    proposals: list[BrainRepairProposalWithExecution] = Field(default_factory=list)
    bounds: dict[str, Any] = Field(default_factory=dict)
    inspection_note: str = Field(
        default="Brain Repair Proposals with governed execution status for sync-gap repairs.",
    )
