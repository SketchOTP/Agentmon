"""API schemas for answerability-generation comparison (D-103)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class AnswerabilityGenerationComparisonRequest(BaseModel):
    request_id: str
    suite_id: str = "answerability-generation-isolation"
    suite_version: str = "1"


class AnswerabilityGenerationTaskResponse(BaseModel):
    comparison_task_id: str
    task_index: int
    taxonomy_category: str
    variant_id: str
    content_fingerprint: str = ""
    packet_fingerprint: str = ""
    selection_fingerprint: str = ""


class AnswerabilityGenerationDecisionResponse(BaseModel):
    decision_id: str
    comparison_task_id: str
    model_answerable: bool = False
    model_evidence_conflict: bool = False
    model_uncertainty_required: bool = False
    oracle_answerable: bool = False
    oracle_evidence_conflict: bool = False
    oracle_uncertainty_required: bool = False
    deterministic_match: bool = False
    evaluator_verdict: str = ""
    evaluator_trusted: bool = False
    evaluator_oracle_concordance: bool = False
    validation_result: str = ""
    status: str = ""
    created_at: str


class AnswerabilityGenerationConcordanceResponse(BaseModel):
    concordance_id: str
    comparison_task_id: str
    arm: str
    concordance_class: str
    deterministic_passed: bool = False
    task_evaluator_passed: bool = False
    truth_auditor_passed: bool = False
    pece_trusted: bool = False
    created_at: str


class AnswerabilityGenerationAuthorizationResponse(BaseModel):
    authorization_id: str
    comparison_id: str
    agent_id: str = ""
    oracle_version: str = "SemanticTaskOracle@1"
    answerability_contract_version: str = "1"
    answer_payload_version: str = "1"
    renderer_version: str = "semantic-micro-answer-renderer-v1"
    framing_profile_id: str = "direct-answerer@1"
    route: str
    requested_model: str = ""
    resolved_model: str = ""
    provider: str = ""
    transport_adapter_version: str = "exact-transport-adapter-v1"
    status: str
    scope: str
    maximum_campaigns: int
    maximum_tasks: int
    campaigns_used: int = 0
    tasks_used: int = 0
    created_at: str
    expires_at: str


class AnswerabilityGenerationComparisonDetailResponse(BaseModel):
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
    oracle_version: str = "SemanticTaskOracle@1"
    answerability_contract_version: str = "1"
    answer_payload_version: str = "1"
    renderer_version: str = "semantic-micro-answer-renderer-v1"
    adapter_version: str = "exact-transport-adapter-v1"
    routerbot_endpoint: str = ""
    estimated_total_cost: float = 0.0
    tasks: list[AnswerabilityGenerationTaskResponse] = Field(default_factory=list)
    decisions: list[AnswerabilityGenerationDecisionResponse] = Field(default_factory=list)
    concordance: list[AnswerabilityGenerationConcordanceResponse] = Field(default_factory=list)
    metrics: dict[str, Any] = Field(default_factory=dict)
    paired_results: dict[str, Any] = Field(default_factory=dict)
    authorization: AnswerabilityGenerationAuthorizationResponse | None = None
    authorization_id: str | None = None
    created_at: str
    completed_at: str | None = None


class AnswerabilityGenerationComparisonListResponse(BaseModel):
    comparisons: list[AnswerabilityGenerationComparisonDetailResponse]
    total: int


class AnswerabilityGenerationOracleSchemaResponse(BaseModel):
    oracle_id: str = "SemanticTaskOracle@1"
    oracle_version: str = "1"
    oracle_json_schema: dict[str, Any]
