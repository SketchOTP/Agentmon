"""API schemas for transport adaptation comparison (D-099)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class TransportAdaptationComparisonRequest(BaseModel):
    request_id: str
    suite_id: str = "transport-adaptation-comparison"
    suite_version: str = "1"


class TransportAdaptationModelResponse(BaseModel):
    model_id: str
    route: str
    role: str = ""
    capability_summary_json: str = "{}"


class TransportAdaptationTaskResponse(BaseModel):
    comparison_task_id: str
    task_index: int
    taxonomy_category: str
    variant_id: str
    content_fingerprint: str = ""


class TransportAdaptationAuthorizationResponse(BaseModel):
    authorization_id: str
    comparison_id: str
    route: str
    requested_model: str = ""
    resolved_model: str = ""
    provider: str = ""
    enforcement_mode: str = ""
    adapter_version: str
    schema_compiler_version: str = ""
    status: str
    scope: str
    maximum_campaigns: int
    maximum_tasks: int
    campaigns_used: int = 0
    tasks_used: int = 0
    created_at: str
    expires_at: str


class TransportAdaptationRecordResponse(BaseModel):
    adaptation_id: str
    provider_trace_id: str
    task_id: str
    battle_id: str = ""
    raw_response_fingerprint: str
    expected_output_mode: str
    task_schema_fingerprint: str
    classification: str
    decision: str
    adapted_envelope_fingerprint: str
    task_payload_valid: bool
    created_at: str
    adapter_version: str


class TransportAdaptationCorrectionResponse(BaseModel):
    correction_id: str
    comparison_id: str
    original_metrics_fingerprint: str = ""
    corrected_metrics_fingerprint: str = ""
    correction_reason: str = ""
    source_evidence_fingerprint: str = ""
    code_version: str = ""
    created_at: str


class TransportAdaptationComparisonDetailResponse(BaseModel):
    comparison_id: str
    request_id: str
    suite_id: str
    suite_version: str
    status: str
    policy_version: str
    decision: str | None = None
    selection_reason: str = ""
    adapter_version: str = "exact-transport-adapter-v1"
    routerbot_endpoint: str = ""
    estimated_total_cost: float = 0.0
    models: list[TransportAdaptationModelResponse] = Field(default_factory=list)
    tasks: list[TransportAdaptationTaskResponse] = Field(default_factory=list)
    metrics: dict[str, Any] = Field(default_factory=dict)
    authorization: TransportAdaptationAuthorizationResponse | None = None
    authorization_id: str | None = None
    metric_corrections: list[TransportAdaptationCorrectionResponse] = Field(default_factory=list)
    original_recorded_decision: str | None = None
    corrected_audited_decision: str | None = None
    correction_reason: str | None = None
    correction_timestamp: str | None = None
    created_at: str
    completed_at: str | None = None


class TransportAdaptationComparisonListResponse(BaseModel):
    comparisons: list[TransportAdaptationComparisonDetailResponse]
    total: int


class TransportAdaptationListResponse(BaseModel):
    adaptations: list[TransportAdaptationRecordResponse]
    total: int
