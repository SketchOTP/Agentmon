"""API schemas for semantic micro-operation comparison (D-102)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class SemanticMicroOperationComparisonRequest(BaseModel):
    request_id: str
    suite_id: str = "semantic-micro-operation-comparison"
    suite_version: str = "1"


class SemanticMicroOperationTaskResponse(BaseModel):
    comparison_task_id: str
    task_index: int
    taxonomy_category: str
    variant_id: str
    content_fingerprint: str = ""
    packet_fingerprint: str = ""


class SemanticMicroOperationStageRunResponse(BaseModel):
    stage_run_id: str
    comparison_task_id: str
    arm: str
    stage: str
    contract_version: str = ""
    schema_fingerprint: str = ""
    raw_response_fingerprint: str = ""
    parsed_payload_fingerprint: str = ""
    validation_result: str = ""
    evaluator_pece_id: str = ""
    status: str
    created_at: str


class SemanticMicroOperationAuthorizationResponse(BaseModel):
    authorization_id: str
    comparison_id: str
    agent_id: str = ""
    workflow_version: str = "semantic-micro-operation-workflow@1"
    packet_version: str = "1"
    framing_profile_id: str = "direct-answerer@1"
    route: str
    requested_model: str = ""
    resolved_model: str = ""
    provider: str = ""
    transport_adapter_version: str = "exact-transport-adapter-v1"
    renderer_version: str = "semantic-micro-answer-renderer-v1"
    status: str
    scope: str
    maximum_campaigns: int
    maximum_tasks: int
    campaigns_used: int = 0
    tasks_used: int = 0
    created_at: str
    expires_at: str


class SemanticMicroOperationComparisonDetailResponse(BaseModel):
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
    workflow_version: str = "semantic-micro-operation-workflow@1"
    packet_version: str = "1"
    renderer_version: str = "semantic-micro-answer-renderer-v1"
    adapter_version: str = "exact-transport-adapter-v1"
    routerbot_endpoint: str = ""
    estimated_total_cost: float = 0.0
    tasks: list[SemanticMicroOperationTaskResponse] = Field(default_factory=list)
    stage_runs: list[SemanticMicroOperationStageRunResponse] = Field(default_factory=list)
    metrics: dict[str, Any] = Field(default_factory=dict)
    paired_results: dict[str, Any] = Field(default_factory=dict)
    authorization: SemanticMicroOperationAuthorizationResponse | None = None
    authorization_id: str | None = None
    created_at: str
    completed_at: str | None = None


class SemanticMicroOperationComparisonListResponse(BaseModel):
    comparisons: list[SemanticMicroOperationComparisonDetailResponse]
    total: int


class SemanticMicroOperationContractsResponse(BaseModel):
    workflow_version: str
    evidence_selection_id: str
    evidence_selection_version: str
    answerability_id: str
    answerability_version: str
    answer_payload_id: str
    answer_payload_version: str
    renderer_version: str
    evidence_selection_json_schema: dict[str, Any]
    answerability_decision_json_schema: dict[str, Any]
    semantic_answer_payload_json_schema: dict[str, Any]
