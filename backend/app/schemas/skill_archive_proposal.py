"""Skill Archive Proposal API models (D-080/D-081)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.skill_archive_execution import SkillArchiveProposalExecutionStatus

SkillArchiveProposalType = Literal[
    "archive_duplicate_skill_candidate",
    "review_duplicate_skill_pair",
    "review_tombstone_resurrection_candidate",
    "keep_both_due_to_distinct_usage",
    "blocked_due_to_pinned_or_mastered_skill",
    "blocked_due_to_low_confidence_evidence",
]

SkillArchiveProposalSeverity = Literal["low", "medium", "high", "blocked"]
SkillArchiveProposalStatus = Literal["proposed"]


class SkillArchiveSkillRef(BaseModel):
    id: str
    name: str


class SkillArchiveEvidence(BaseModel):
    dedupe_readiness_id: str
    dedupe_link_type: str
    similarity_reasons: list[str] = Field(default_factory=list)
    usage_comparison: dict[str, Any] = Field(default_factory=dict)
    lifecycle_signals: dict[str, Any] = Field(default_factory=dict)


class SkillArchiveProposalOutcomeReviewSummary(BaseModel):
    review_id: str
    status: str
    recommended_action: str
    inconsistencies: list[str] = Field(default_factory=list)
    missing_signals: list[str] = Field(default_factory=list)


class SkillArchiveProposal(BaseModel):
    proposal_id: str
    proposal_type: SkillArchiveProposalType
    status: SkillArchiveProposalStatus = "proposed"
    severity: SkillArchiveProposalSeverity
    candidate_skill: SkillArchiveSkillRef
    retain_skill: SkillArchiveSkillRef
    reasons: list[str] = Field(default_factory=list)
    blocking_reasons: list[str] = Field(default_factory=list)
    evidence: SkillArchiveEvidence
    recommended_action: str
    execution_supported: bool = False
    execution: SkillArchiveProposalExecutionStatus | None = None
    outcome_review: SkillArchiveProposalOutcomeReviewSummary | None = None


class SkillArchiveProposalsResponse(BaseModel):
    overall_status: str
    proposals: list[SkillArchiveProposal] = Field(default_factory=list)
    missing_signals: list[str] = Field(default_factory=list)
    bounds: dict[str, int] = Field(default_factory=dict)
    inspection_note: str = Field(
        default=(
            "Skill Archive Proposals with governed execution for "
            "archive_duplicate_skill_candidate only."
        ),
    )
