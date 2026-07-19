"""API schemas for RouterBot capability comparison (D-097)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class RouterBotCapabilityComparisonRequest(BaseModel):
    request_id: str
    suite_id: str = "routerbot-remediation-comparison"
    suite_version: str = "1"
    run_confirmation: bool = True


class RouterBotCandidateResponse(BaseModel):
    candidate_id: str
    route: str
    requested_model_id: str
    resolved_model_id: str = ""
    provider: str = ""
    eligibility: str
    eligibility_reason: str = ""
    is_baseline: bool = False
    metrics: dict[str, Any] = Field(default_factory=dict)


class RouterBotComparisonTaskResponse(BaseModel):
    comparison_task_id: str
    task_index: int
    taxonomy_category: str
    variant_id: str
    overlap_status: str = "accepted"


class RouterBotRemediationAuthorizationResponse(BaseModel):
    authorization_id: str
    comparison_id: str
    route: str
    requested_model: str
    resolved_model: str
    provider: str
    status: str
    scope: str
    maximum_campaigns: int
    maximum_tasks: int
    campaigns_used: int = 0
    tasks_used: int = 0
    fallback_policy: dict[str, Any] = Field(default_factory=dict)
    confirmation_decision: str = ""
    created_at: str
    expires_at: str


class RouterBotCapabilityComparisonDetailResponse(BaseModel):
    comparison_id: str
    request_id: str
    suite_id: str
    suite_version: str
    status: str
    policy_version: str
    decision: str | None = None
    baseline_route: str = ""
    baseline_model: str = ""
    baseline_provider: str = ""
    routerbot_endpoint: str = ""
    routerbot_health: dict[str, Any] = Field(default_factory=dict)
    circuit_state: dict[str, Any] = Field(default_factory=dict)
    lm_studio_failsafe: dict[str, Any] = Field(default_factory=dict)
    global_config_invariant: dict[str, Any] = Field(default_factory=dict)
    candidates: list[RouterBotCandidateResponse] = Field(default_factory=list)
    tasks: list[RouterBotComparisonTaskResponse] = Field(default_factory=list)
    metrics: dict[str, Any] = Field(default_factory=dict)
    selected_candidate: dict[str, Any] | None = None
    authorization: RouterBotRemediationAuthorizationResponse | None = None
    fallback_order: list[str] = Field(default_factory=list)
    estimated_total_cost: float = 0.0
    confirmation_decision: str = ""
    created_at: str
    completed_at: str | None = None


class RouterBotCapabilityComparisonListResponse(BaseModel):
    comparisons: list[RouterBotCapabilityComparisonDetailResponse]
    total: int
