"""API schemas for semantic framing comparison (D-100)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class SemanticFramingComparisonRequest(BaseModel):
    request_id: str
    suite_id: str = "semantic-framing-comparison"
    suite_version: str = "1"


class SemanticFramingProfileResponse(BaseModel):
    profile_id: str
    fingerprint: str
    allowed_categories: list[str] = Field(default_factory=list)


class SemanticFramingTaskResponse(BaseModel):
    comparison_task_id: str
    task_index: int
    taxonomy_category: str
    variant_id: str
    content_fingerprint: str = ""


class SemanticFramingAuthorizationResponse(BaseModel):
    authorization_id: str
    comparison_id: str
    agent_id: str = ""
    framing_profile_id: str
    framing_profile_version: str = ""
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


class SemanticFramingComparisonDetailResponse(BaseModel):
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
    adapter_version: str = "exact-transport-adapter-v1"
    routerbot_endpoint: str = ""
    estimated_total_cost: float = 0.0
    tasks: list[SemanticFramingTaskResponse] = Field(default_factory=list)
    metrics: dict[str, Any] = Field(default_factory=dict)
    paired_results: dict[str, Any] = Field(default_factory=dict)
    authorization: SemanticFramingAuthorizationResponse | None = None
    authorization_id: str | None = None
    created_at: str
    completed_at: str | None = None


class SemanticFramingComparisonListResponse(BaseModel):
    comparisons: list[SemanticFramingComparisonDetailResponse]
    total: int


class SemanticFramingProfileListResponse(BaseModel):
    profiles: list[SemanticFramingProfileResponse]
