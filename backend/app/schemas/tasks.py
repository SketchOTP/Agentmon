"""Task submission API models."""

from __future__ import annotations

from pydantic import BaseModel, Field, field_validator

from app.schemas.validation_schemas import contains_prompt_injection, reject_prompt_injection_fields
from app.services.xp_service import HALLUCINATION_RATE_DESCRIPTION


class TaskSubmitRequest(BaseModel):
    prompt: str
    task_type: str = "battle"
    difficulty: str = "normal"
    domain: str = "general"
    skill_ids: list[str] | None = None

    @field_validator("prompt")
    @classmethod
    def guard_prompt(cls, value: str) -> str:
        reject_prompt_injection_fields(prompt=value)
        if not value.strip():
            raise ValueError("prompt must not be empty")
        return value


class PostBattleLearningSummary(BaseModel):
    ran: bool = False
    reason: str = ""
    skillsmith: dict[str, object] = Field(default_factory=dict)
    governance: dict[str, object] = Field(default_factory=dict)
    probation_review: dict[str, object] = Field(default_factory=dict)
    errors: list[str] = Field(default_factory=list)
    summary_lines: list[str] = Field(default_factory=list)


class TaskMoveUsageSummary(BaseModel):
    skill_id: str
    skill_name: str
    selection_mode: str
    selection_reason: str
    applied: bool
    helped: bool
    hurt: bool
    irrelevant: bool
    outcome: str


class TaskSubmitResponse(BaseModel):
    task_id: str
    status: str
    xp_delta: int | None = None
    attempt_status: str | None = None
    evaluation_status: str | None = None
    output: str | None = None
    selection_mode: str | None = None
    selection_reason: str | None = None
    move_usage: list[TaskMoveUsageSummary] = Field(default_factory=list)
    post_battle_learning: PostBattleLearningSummary | None = None


class TaskAttemptSummary(BaseModel):
    output: str
    model_used: str
    latency_ms: float | None = None


class TaskEvaluationSummary(BaseModel):
    completion_score: int
    factuality_score: int
    instruction_score: int
    usefulness_score: int
    conciseness_score: int
    verdict: str


class TaskTruthAuditSummary(BaseModel):
    hallucination_detected: bool = Field(
        description=(
            "Whether the Truth Auditor flagged hallucination on this attempt. "
            "Contributes to agent hallucination_rate when aggregated over "
            f"completed audits. {HALLUCINATION_RATE_DESCRIPTION}"
        ),
    )
    fake_source_detected: bool
    unsupported_claims_json: list[str]
    penalty_xp: int


class TaskUnknownSummary(BaseModel):
    description: str
    unknown_type: str
    priority: str
    status: str


class TaskHistoryItem(BaseModel):
    id: str
    user_prompt: str
    status: str
    started_at: str | None = None
    completed_at: str | None = None
    difficulty: str
    domain: str
    attempt: TaskAttemptSummary | None = None
    evaluation: TaskEvaluationSummary | None = None
    truth_audit: TaskTruthAuditSummary | None = Field(
        default=None,
        description=(
            "Completed truth audit for this attempt; null when no truth_audits "
            "record exists (pending, failed, or missing audit). Such attempts "
            "are excluded from agent hallucination_rate."
        ),
    )
    unknowns: list[TaskUnknownSummary] = Field(default_factory=list)
    xp_delta: int | None = None
    selection_mode: str | None = None
    selection_reason: str | None = None
    move_usage: list[TaskMoveUsageSummary] = Field(default_factory=list)
    post_battle_learning: PostBattleLearningSummary | None = None


class TaskListResponse(BaseModel):
    tasks: list[TaskHistoryItem]
    limit: int
    offset: int
    total: int
