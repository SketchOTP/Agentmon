"""API schemas for semantic answer representation comparison (D-101)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class SemanticAnswerRepresentationComparisonRequest(BaseModel):
    request_id: str
    suite_id: str = "semantic-answer-representation-comparison"
    suite_version: str = "1"


class SemanticAnswerRepresentationTaskResponse(BaseModel):
    comparison_task_id: str
    task_index: int
    taxonomy_category: str
    variant_id: str
    content_fingerprint: str = ""
    packet_fingerprint: str = ""


class SemanticAnswerRepresentationAuthorizationResponse(BaseModel):
    authorization_id: str
    comparison_id: str
    agent_id: str = ""
    representation_version: str = "1"
    packet_version: str = "1"
    framing_profile_id: str = "direct-answerer@1"
    route: str
    requested_model: str = ""
    resolved_model: str = ""
    provider: str = ""
    transport_adapter_version: str = "exact-transport-adapter-v1"
    renderer_version: str = "semantic-answer-renderer-v1"
    status: str
    scope: str
    maximum_campaigns: int
    maximum_tasks: int
    campaigns_used: int = 0
    tasks_used: int = 0
    created_at: str
    expires_at: str


class SemanticAnswerRepresentationComparisonDetailResponse(BaseModel):
    comparison_id: str
    request_id: str
    suite_id: str
    suite_version: str
    status: str
    policy_version: str
    decision: str | None = None
    selection_reason: str = ""
    fixed_route: str = ""
    fixed_model: str = ""
    fixed_provider: str = ""
    framing_profile_id: str = "direct-answerer@1"
    representation_version: str = "1"
    packet_version: str = "1"
    renderer_version: str = "semantic-answer-renderer-v1"
    adapter_version: str = "exact-transport-adapter-v1"
    routerbot_endpoint: str = ""
    estimated_total_cost: float = 0.0
    tasks: list[SemanticAnswerRepresentationTaskResponse] = Field(default_factory=list)
    metrics: dict[str, Any] = Field(default_factory=dict)
    paired_results: dict[str, Any] = Field(default_factory=dict)
    authorization: SemanticAnswerRepresentationAuthorizationResponse | None = None
    authorization_id: str | None = None
    metric_corrections: list[dict[str, Any]] = Field(default_factory=list)
    original_recorded_decision: str | None = None
    corrected_audited_decision: str | None = None
    audited_decision: str | None = None
    correction_classification: str | None = None
    correction_timestamp: str | None = None
    source_evidence_fingerprint: str | None = None
    created_at: str
    completed_at: str | None = None


class SemanticAnswerRepresentationComparisonListResponse(BaseModel):
    comparisons: list[SemanticAnswerRepresentationComparisonDetailResponse]
    total: int


class SemanticAnswerRepresentationSchemaResponse(BaseModel):
    representation_id: str
    representation_version: str
    representation_json_schema: dict[str, Any]
