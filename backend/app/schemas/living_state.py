"""Living State dashboard API models (D-072)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

TimelineEventKind = Literal[
    "battle_completed",
    "xp_gained",
    "move_proposed",
    "move_entered_probation",
    "move_became_active",
    "move_mastered",
    "move_rejected",
    "evolution_achieved",
    "avatar_genome_updated",
    "avatar_image_generated",
    "avatar_image_prompt_generated",
    "learning_cycle_completed",
    "learning_cycle_failed",
]

RiskSignalKind = Literal[
    "blocked_evolution_readiness",
    "hallucination_blocker",
    "truth_audit_blocker",
    "harmful_move",
    "rejected_move",
    "high_irrelevant_move_usage",
    "missing_signal",
    "post_battle_learning_failure",
    "avatar_image_pending_manual",
    "not_implemented",
    "golden_eval_gate",
    "selected_golden_eval_missing_confidence",
    "selected_golden_eval_untrusted",
    "selected_golden_eval_invalid_output",
    "selected_golden_eval_failed_calibration",
    "selected_golden_eval_inconsistent_linkage",
    "legacy_golden_eval_missing_confidence",
]


class LivingStateBounds(BaseModel):
    recent_battles_limit: int
    recent_xp_events_limit: int
    recent_moves_limit: int
    recent_evolution_events_limit: int
    recent_learning_cycles_limit: int
    timeline_limit: int


class LivingStateIdentity(BaseModel):
    agent_id: str
    name: str
    species_name: str
    evolution_stage: str
    created_at: str


class LivingStateGrowth(BaseModel):
    level: int
    total_xp: int
    current_level_xp: int
    xp_to_next_level: int


class LivingStateCurrentForm(BaseModel):
    evolution_stage: str
    avatar_genome_id: str | None = None
    avatar_genome_version: int | None = None
    avatar_prompt_ready: bool = False
    avatar_image_status: str | None = Field(
        default=None,
        description="generated | pending_manual_image | missing | not_implemented",
    )
    avatar_image_path: str | None = None


class LivingStateBattleSummary(BaseModel):
    task_id: str
    user_prompt: str
    status: str
    verdict: str | None = None
    xp_delta: int | None = None
    completed_at: str | None = None
    timestamp_source: str = Field(
        default="completed_at",
        description="Field used for ordering; inferred when missing.",
    )


class LivingStateMoveSummary(BaseModel):
    skill_id: str
    name: str
    status: str
    updated_at: str | None = None


class LivingStateMoveCounts(BaseModel):
    proposed: int
    probation: int
    active: int
    mastered: int
    rejected: int
    candidate: int


class LivingStateMoveGrowth(BaseModel):
    counts: LivingStateMoveCounts
    recent_proposed: list[LivingStateMoveSummary] = Field(default_factory=list)
    recent_probation: list[LivingStateMoveSummary] = Field(default_factory=list)
    recent_active: list[LivingStateMoveSummary] = Field(default_factory=list)
    recent_mastered: list[LivingStateMoveSummary] = Field(default_factory=list)


class LivingStateXpEvent(BaseModel):
    xp_id: str
    event_type: str
    xp_delta: int
    reason: str
    task_id: str | None = None
    created_at: str


class LivingStateLearningCycle(BaseModel):
    task_id: str
    ran: bool
    reason: str
    summary_lines: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    created_at: str | None = None


class LivingStateEvolutionEvent(BaseModel):
    evolution_event_id: str
    from_stage: str
    to_stage: str
    created_at: str | None = None
    timestamp_source: str = "kuzu_evolution_event"


class LivingStateAvatarEvent(BaseModel):
    genome_id: str
    event_kind: str
    created_at: str | None = None
    image_path: str | None = None
    status: str | None = None


class LivingStateRiskSignal(BaseModel):
    kind: RiskSignalKind
    label: str
    detail: str
    resource_id: str | None = None


class LivingStateTimelineEvent(BaseModel):
    kind: TimelineEventKind
    label: str
    detail: str
    timestamp: str | None = None
    timestamp_inferred: bool = False
    resource_id: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class LivingStateResponse(BaseModel):
    identity: LivingStateIdentity
    growth: LivingStateGrowth
    current_form: LivingStateCurrentForm
    recent_battles: list[LivingStateBattleSummary]
    recent_xp_events: list[LivingStateXpEvent]
    move_growth: LivingStateMoveGrowth
    recent_learning_cycles: list[LivingStateLearningCycle]
    evolution_trail: list[LivingStateEvolutionEvent]
    avatar_events: list[LivingStateAvatarEvent]
    risks_blockers: list[LivingStateRiskSignal]
    timeline: list[LivingStateTimelineEvent]
    bounds: LivingStateBounds
    inspection_note: str = Field(
        default="Read-only living state inspection. No mutations triggered.",
    )
