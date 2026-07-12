"""Brain Dedupe Proposal API models (D-076) — candidate duplicates only, no execution."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

DedupeProposalType = Literal[
    "duplicate_skills",
    "duplicate_unknowns",
    "duplicate_knowledge_claims",
    "duplicate_kuzu_nodes",
    "duplicate_tombstone_resurrection_risk",
]

DedupeProposalSeverity = Literal["low", "medium", "high", "blocked"]
DedupeProposalStatus = Literal["proposed"]


class DedupeCandidateRef(BaseModel):
    type: str
    id: str
    label: str


class DedupeSimilarityEvidence(BaseModel):
    exact_name: bool = False
    normalized_name: bool = False
    embedding_similarity: float | None = None
    procedure_similarity: float | None = None
    schema_similarity: float | None = None
    usage_context_similarity: float | None = None
    tombstone_similarity: float | None = None


class UnsupportedMetric(BaseModel):
    metric: str
    status: Literal["missing_signal", "unsupported_metric", "limited"]
    reason: str


class BrainDedupeProposalExecutionStatus(BaseModel):
    executable: bool
    last_decision: str | None = None
    linked_refs_count: int = 0
    blocked_reason: str | None = None
    last_executed_at: str | None = None


class BrainDedupeReadinessInfluence(BaseModel):
    readiness_id: str
    readiness_label: str
    link_type: str
    base_severity: str
    adjusted_severity: str
    allowed_influence: list[str] = Field(default_factory=list)
    forbidden_influence: list[str] = Field(default_factory=list)
    explanation: str


class BrainDedupeProposal(BaseModel):
    proposal_id: str
    proposal_type: DedupeProposalType
    severity: DedupeProposalSeverity
    status: DedupeProposalStatus = "proposed"
    candidate_a: DedupeCandidateRef
    candidate_b: DedupeCandidateRef
    similarity: DedupeSimilarityEvidence
    reasons: list[str] = Field(default_factory=list)
    recommended_action: str
    execution_supported: bool = False
    execution: BrainDedupeProposalExecutionStatus | None = None
    readiness_influence: BrainDedupeReadinessInfluence | None = None


class BrainDedupeProposalsResponse(BaseModel):
    overall_status: str
    proposals: list[BrainDedupeProposal] = Field(default_factory=list)
    unsupported_metrics: list[UnsupportedMetric] = Field(default_factory=list)
    missing_signals: list[str] = Field(default_factory=list)
    bounds: dict[str, Any] = Field(default_factory=dict)
    inspection_note: str = Field(
        default="Read-only Brain Dedupe Proposals. No merge or mutation triggered.",
    )
