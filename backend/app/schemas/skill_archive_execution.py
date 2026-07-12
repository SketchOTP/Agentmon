"""Skill Archive Execution API models (D-081)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

SkillArchiveDecision = Literal[
    "archive_skill",
    "skip_already_archived",
    "already_archived",
    "blocked_pinned",
    "blocked_mastered",
    "blocked_core_skill",
    "blocked_missing_candidate",
    "blocked_missing_retain_skill",
    "blocked_low_confidence",
    "blocked_no_clear_weaker_skill",
    "unsupported_for_execution",
]


class SkillArchiveSkillRef(BaseModel):
    type: str = "skill"
    id: str
    name: str | None = None


class SkillArchiveExecutionResponse(BaseModel):
    proposal_id: str
    proposal_type: str
    decision: SkillArchiveDecision
    actor: str = "librarian_archive_governance"
    candidate_skill: SkillArchiveSkillRef | None = None
    retain_skill: SkillArchiveSkillRef | None = None
    tombstone_id: str | None = None
    reason: str | None = None
    created_at: str


class SkillArchiveProposalExecutionStatus(BaseModel):
    executable: bool
    execution_state: str | None = None
    outcome_review_status: str | None = None
    last_decision: str | None = None
    archived_candidate_id: str | None = None
    tombstone_id: str | None = None
    blocked_reason: str | None = None
    last_executed_at: str | None = None
