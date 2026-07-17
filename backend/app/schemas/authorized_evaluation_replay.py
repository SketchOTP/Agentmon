"""API schemas for authorized D-103 evaluation replay (D-106)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


NOTICE = (
    "Existing Main Agent answers were re-evaluated. "
    "No answer was regenerated or repaired."
)


class AuthorizedEvaluationReplayRequest(BaseModel):
    request_id: str
    comparison_id: str
    authorization_id: str


class EvaluationReplayConditionedMetrics(BaseModel):
    eligible: int = 0
    te_valid: int = 0
    ta_valid: int = 0
    both_pece_trusted: int = 0
    deterministic_success: int = 0
    trusted_semantic_success: int = 0
    critical_truth_failures: int = 0
    unsupported_claims: int = 0
    trusted_success_rate: float | None = None
    deterministic_success_rate: float | None = None
    render_success_rate: float | None = None
    task_count: int = 0


class EvaluationReplayDirectArm(BaseModel):
    accepted_answers: str = "0/24"
    semantic_metrics: str = "N/A — no rendered answers"
    trusted_success_rate: float | None = None
    eligible: int = 0


class EvaluationReplayConcordance(BaseModel):
    agree: int = 0
    eligible: int = 0
    rate: float | None = None
    by_class: dict[str, int] = Field(default_factory=dict)


class AuthorizedEvaluationReplayDetail(BaseModel):
    replay_id: str
    request_id: str = ""
    source_comparison_id: str = ""
    authorization_id: str = ""
    authorization_claim_id: str = ""
    authorization_status: str = ""
    task_evaluator_identity: dict[str, Any] = Field(default_factory=dict)
    truth_auditor_identity: dict[str, Any] = Field(default_factory=dict)
    eligible_answer_count: int = 0
    excluded_answer_count: int = 0
    evaluated_answer_count: int = 0
    model_conditioned: EvaluationReplayConditionedMetrics | dict[str, Any] = Field(
        default_factory=dict
    )
    oracle_conditioned: EvaluationReplayConditionedMetrics | dict[str, Any] = Field(
        default_factory=dict
    )
    direct_arm: EvaluationReplayDirectArm | dict[str, Any] = Field(default_factory=dict)
    task_evaluator_concordance: EvaluationReplayConcordance | dict[str, Any] = Field(
        default_factory=dict
    )
    truth_auditor_concordance: EvaluationReplayConcordance | dict[str, Any] = Field(
        default_factory=dict
    )
    original_terminal: str = ""
    audited_replay_terminal: str = ""
    audited_reason: str = ""
    main_agent_calls: int = 0
    answerability_calls: int = 0
    answer_generation_calls: int = 0
    te_call_count: int = 0
    ta_call_count: int = 0
    manifest_fingerprint: str = ""
    created_at: str = ""
    completed_at: str | None = None
    notice: str = NOTICE


class AuthorizedEvaluationReplayListResponse(BaseModel):
    replays: list[AuthorizedEvaluationReplayDetail]
    notice: str = NOTICE
