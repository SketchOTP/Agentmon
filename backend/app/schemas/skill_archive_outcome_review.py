"""Skill Archive Outcome Review API models (D-082). Read-only integrity inspection."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

ArchiveOutcomeReviewStatus = Literal[
    "verified",
    "watch",
    "inconsistent",
    "blocked",
    "missing_signal",
    "limited",
]

ArchiveOutcomeExecutionDecision = Literal[
    "archive_skill",
    "skip_already_archived",
    "already_archived",
]


class ArchiveOutcomeSkillRef(BaseModel):
    id: str
    name: str
    current_status: str


class ArchiveOutcomeReviewChecks(BaseModel):
    candidate_row_preserved: bool = False
    candidate_archived: bool = False
    candidate_fields_unchanged: bool = False
    retain_skill_unchanged: bool = False
    single_tombstone_exists: bool = False
    kuzu_tombstone_link_exists: bool = False
    candidate_selector_ineligible: bool = False
    retain_skill_not_boosted: bool = False
    proposal_not_reexecutable: bool = False
    xp_unchanged: bool = False


class ArchiveOutcomeReviewEvidence(BaseModel):
    tombstone_id: str | None = None
    audit_log_id: int | None = None
    dedupe_readiness_id: str | None = None
    kuzu_relationship_supported: bool = True
    kuzu_available: bool = True
    skill_archived_as_supported: bool = False


class SkillArchiveOutcomeReview(BaseModel):
    review_id: str
    proposal_id: str
    execution_decision: ArchiveOutcomeExecutionDecision
    status: ArchiveOutcomeReviewStatus
    candidate_skill: ArchiveOutcomeSkillRef
    retain_skill: ArchiveOutcomeSkillRef
    checks: ArchiveOutcomeReviewChecks
    missing_signals: list[str] = Field(default_factory=list)
    inconsistencies: list[str] = Field(default_factory=list)
    evidence: ArchiveOutcomeReviewEvidence
    recommended_action: str
    repair_execution_supported: bool = False


class SkillArchiveOutcomeReviewsResponse(BaseModel):
    overall_status: ArchiveOutcomeReviewStatus | Literal["healthy"] = "healthy"
    reviews: list[SkillArchiveOutcomeReview] = Field(default_factory=list)
    missing_signals: list[str] = Field(default_factory=list)
    bounds: dict[str, int] = Field(default_factory=dict)
    inspection_note: str = Field(
        default=(
            "Read-only Archive Outcome Review. Inspects archive execution integrity "
            "across SQLite, tombstones, Kuzu, selector eligibility, and proposals. "
            "No repair or mutation."
        ),
    )


class ArchiveOutcomeHealthCategory(BaseModel):
    status: Literal["healthy", "watch", "degraded", "blocked", "missing_signal", "limited"]
    archive_execution_count: dict[str, Any]
    verified_archive_outcome_count: dict[str, Any]
    inconsistent_archive_outcome_count: dict[str, Any]
    missing_archive_tombstone_count: dict[str, Any]
    duplicate_archive_tombstone_count: dict[str, Any]
    archived_skill_selector_leak_count: dict[str, Any]
    archive_outcome_health_status: dict[str, Any]
    readiness_influence_note: str = ""
