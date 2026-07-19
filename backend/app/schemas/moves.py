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


class ProbationTrialSummary(BaseModel):
    trial_status: str = ""
    trial_evidence_count: int = 0
    undetermined_count: int = 0
    hallucination_involvement: bool = False
    average_task_score: float | None = None
    probation_decision: str = ""
    probation_decision_reason: str = ""
    evidence_task_ids: list[str] = Field(default_factory=list)
    reviewed_at: str | None = None


class MasteryGovernanceSummary(BaseModel):
    mastery_status: str = ""
    mastery_decision: str = ""
    mastery_decision_reason: str = ""
    evidence_count: int = 0
    blocking_reasons: list[str] = Field(default_factory=list)
    reviewed_at: str | None = None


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
    probation_trial: ProbationTrialSummary = Field(default_factory=ProbationTrialSummary)
    mastery_readiness_label: str = ""
    mastery_readiness_score: float = 0.0
    mastery_readiness_reason: str = ""
    mastery_blocking_reasons: list[str] = Field(default_factory=list)
    mastery_evidence_task_ids: list[str] = Field(default_factory=list)
    mastery_governance: MasteryGovernanceSummary = Field(
        default_factory=MasteryGovernanceSummary
    )
    mastery_xp_awarded: bool = False
    mastery_xp_delta: int = 0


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
    duplicate_verdict: str = ""
    evaluation_verdict: str = ""
    librarian_decision: str = ""
    librarian_reason: str = ""
    governance_evaluated_at: str | None = None
    usefulness_score: int = 0
    safety_score: int = 0
    repeatability_score: int = 0
    scope_score: int = 0


class SkillsmithGovernanceDecision(BaseModel):
    skill_id: str
    name: str
    previous_status: str
    new_status: str
    duplicate_verdict: str
    duplicate_risk: str
    evaluation_verdict: str
    librarian_decision: str
    librarian_reason: str
    evaluated_at: str


class SkillsmithGovernanceScanResponse(BaseModel):
    evaluated_count: int
    promoted_to_probation: int
    rejected_count: int
    needs_revision_count: int
    decisions: list[SkillsmithGovernanceDecision]


class SkillsmithProposalsResponse(BaseModel):
    proposals: list[SkillsmithProposal]
    total: int


class SkillsmithProposalScanResponse(BaseModel):
    proposals_created: int
    proposals: list[SkillsmithProposal]
    skipped_duplicate: int
    skipped_insufficient_evidence: int


class ProbationReviewDecision(BaseModel):
    skill_id: str
    name: str
    previous_status: str
    new_status: str
    trial_status: str
    probation_usage_count: int
    helped_count: int
    hurt_count: int
    irrelevant_count: int
    undetermined_count: int
    hallucination_involvement: bool
    average_task_score: float | None = None
    evidence_task_ids: list[str] = Field(default_factory=list)
    librarian_decision: str
    librarian_reason: str
    reviewed_at: str


class ProbationReviewScanResponse(BaseModel):
    reviewed_count: int
    promoted_to_active: int
    continued_probation: int
    rejected_count: int
    quarantined_count: int
    decisions: list[ProbationReviewDecision]


class MasteryReviewDecision(BaseModel):
    skill_id: str
    name: str
    previous_status: str
    new_status: str
    readiness_label: str
    readiness_score: float
    evidence_task_ids: list[str] = Field(default_factory=list)
    blocking_reasons: list[str] = Field(default_factory=list)
    decision: str
    reason: str
    reviewed_at: str


class MasteryReviewScanResponse(BaseModel):
    reviewed_count: int
    promoted_to_mastered: int
    continued_active: int
    blocked_count: int
    needs_more_evidence_count: int
    decisions: list[MasteryReviewDecision]
