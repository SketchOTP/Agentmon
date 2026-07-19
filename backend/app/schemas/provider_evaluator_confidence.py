"""Provider/evaluator confidence evidence API models (D-086)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class ProviderEvaluatorConfidenceEvidenceRecord(BaseModel):
    evidence_id: str
    evaluation_type: str
    evaluation_id: str
    task_id: str | None = None
    golden_eval_run_id: str | None = None
    evaluator_agent_id: str | None = None
    provider_id: str | None = None
    model_id: str | None = None
    model_name: str | None = None
    provider_role: str | None = None
    provider_capability_tier: str | None = None
    structured_output_requested: bool = False
    structured_output_valid: bool = False
    schema_validation_status: str = "unknown"
    runtime_confidence: float | None = None
    reliability_status: str | None = None
    reliability_score: float | None = None
    calibration_status: str | None = None
    calibration_reference: str | None = None
    fallback_used: bool = False
    retry_count: int = 0
    evidence_source: str = "runtime_observation"
    missing_fields: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
    output_fingerprint: str = ""
    observed_at: str
    created_at: str
    schema_version: str = "1"
    legacy_status: str | None = None


class ProviderEvaluatorConfidenceSummary(BaseModel):
    evaluation_evidence_count: int = 0
    evaluations_missing_confidence_count: int = 0
    untrusted_evaluation_count: int = 0
    invalid_structured_evaluation_count: int = 0
    legacy_evaluation_missing_evidence_count: int = 0
    golden_eval_runs_missing_confidence_count: int = 0


class ProviderEvaluatorConfidenceEvidenceResponse(BaseModel):
    records: list[ProviderEvaluatorConfidenceEvidenceRecord]
    total: int
    summary: ProviderEvaluatorConfidenceSummary
    inspection_note: str = (
        "Read-only evaluation trust evidence inspection. No trust overrides or mutations."
    )
