"""API schemas for evaluator calibration (D-104X)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class EvaluatorCalibrationRunRequest(BaseModel):
    request_id: str
    corpus_id: str = "evaluator-calibration-corpus"
    corpus_version: str = "1"
    partition: str = Field(default="confirmation", pattern="^(diagnostic|confirmation)$")
    repeat_count: int = Field(default=2, ge=1, le=5)
    task_evaluator_prompt_version: str = "task-evaluator-calibrated@1"
    truth_auditor_prompt_version: str = "truth-auditor-calibrated@1"


class EvaluatorCalibrationRunSummary(BaseModel):
    run_id: str
    request_id: str
    corpus_version: str
    partition: str
    terminal_decision: str
    authorization_id: str | None = None
    created_at: str
    task_evaluator_metrics: dict[str, Any] = Field(default_factory=dict)
    truth_auditor_metrics: dict[str, Any] = Field(default_factory=dict)


class EvaluatorCalibrationRunListResponse(BaseModel):
    runs: list[EvaluatorCalibrationRunSummary]
    notice: str = (
        "Evaluator calibration judges the judges. It does not repair Main Agent answers."
    )


class EvaluatorCalibrationRunDetailResponse(BaseModel):
    run_id: str
    request_id: str
    corpus_id: str
    corpus_version: str
    corpus_fingerprint: str = ""
    partition: str
    repeat_count: int = 2
    diagnostic_case_count: int = 0
    confirmation_case_count: int = 0
    task_evaluator_identity: dict[str, Any] = Field(default_factory=dict)
    truth_auditor_identity: dict[str, Any] = Field(default_factory=dict)
    task_evaluator_prompt_version: str = ""
    truth_auditor_prompt_version: str = ""
    task_evaluator_metrics: dict[str, Any] = Field(default_factory=dict)
    truth_auditor_metrics: dict[str, Any] = Field(default_factory=dict)
    stability: dict[str, Any] = Field(default_factory=dict)
    role_leakage: dict[str, Any] = Field(default_factory=dict)
    oracle_validation: dict[str, Any] = Field(default_factory=dict)
    denominator: dict[str, Any] = Field(default_factory=dict)
    estimated_calls: int = 0
    estimated_cost: float = 0.0
    scored_fallback_count: int = 0
    terminal_decision: str = ""
    authorization_id: str | None = None
    created_at: str = ""
    confusion: list[dict[str, Any]] = Field(default_factory=list)
    role_audits: list[dict[str, Any]] = Field(default_factory=list)
    notice: str = (
        "Evaluator calibration judges the judges. It does not repair Main Agent answers."
    )


class EvaluatorCalibrationCorpusResponse(BaseModel):
    corpus_id: str
    corpus_version: str
    corpus_fingerprint: str
    diagnostic_case_count: int
    confirmation_case_count: int
    class_balance: dict[str, Any] = Field(default_factory=dict)
    cases: list[dict[str, Any]] = Field(default_factory=list)
    notice: str = (
        "Evaluator calibration judges the judges. It does not repair Main Agent answers."
    )


class EvaluatorRoleAuditListResponse(BaseModel):
    audits: list[dict[str, Any]] = Field(default_factory=list)
