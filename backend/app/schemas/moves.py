"""Moves API models."""

from __future__ import annotations

from pydantic import BaseModel, Field


class MoveSkillUsage(BaseModel):
    usage_count: int = 0
    helped_count: int = 0
    hurt_count: int = 0
    irrelevant_count: int = 0
    last_used_at: str | None = None
    last_task_id: str | None = None


class MoveSkill(BaseModel):
    id: str
    name: str
    purpose: str
    domain: str
    status: str = "candidate"
    trust_level: str = "untrusted"
    usage: MoveSkillUsage = Field(default_factory=MoveSkillUsage)
    readiness_label: str = "unproven"
    readiness_reason: str = "No battle usage yet."
    lifecycle_proposal: str = "keep_unproven"
    lifecycle_proposal_reason: str = "No battle usage yet."
    allowed_lifecycle_actions: list[str] = Field(default_factory=list)


class MovesResponse(BaseModel):
    agent_level: int
    slot_capacity: int
    skills: list[MoveSkill]
    total: int


class CreateMoveRequest(BaseModel):
    name: str = Field(min_length=1)
    purpose: str = Field(min_length=1)
    domain: str = "general"
    procedure: str = ""


class PatchMoveRequest(BaseModel):
    status: str | None = None
    pinned: bool | None = None


class ArchiveMoveRequest(BaseModel):
    removal_reason: str = Field(min_length=1)
    embedding_hash: str = Field(min_length=1)


class ArchiveMoveResponse(BaseModel):
    skill_id: str
    tombstone_id: str


class MoveLifecycleActionRequest(BaseModel):
    action: str = Field(min_length=1)


class MoveLifecycleActionResponse(BaseModel):
    skill_id: str
    action: str
    previous_status: str
    new_status: str
    proposal_at_time: str
    reason: str
    tombstone_id: str | None = None


class SkillsmithProposal(BaseModel):
    id: str
    name: str
    purpose: str
    domain: str
    procedure: str
    status: str
    evidence_task_ids: list[str] = Field(default_factory=list)
    evidence_task_count: int = 0
    confidence: float = 0.0
    proposal_reason: str = ""
    duplicate_risk: str = "low"
    safety_notes: str = ""


class SkillsmithProposalsResponse(BaseModel):
    proposals: list[SkillsmithProposal]
    total: int


class SkillsmithProposalScanResponse(BaseModel):
    proposals_created: int
    proposals: list[SkillsmithProposal]
    skipped_duplicate: int
    skipped_insufficient_evidence: int
