"""API schemas for contract enforcement comparison (D-098)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class ContractEnforcementComparisonRequest(BaseModel):
    request_id: str
    suite_id: str = "contract-enforcement-comparison"
    suite_version: str = "1"


class ContractEnforcementModelResponse(BaseModel):
    model_id: str
    route: str
    role: str = ""
    capability_summary_json: str = "{}"


class ContractEnforcementTaskResponse(BaseModel):
    comparison_task_id: str
    task_index: int
    taxonomy_category: str
    variant_id: str
    content_fingerprint: str = ""


class ContractEnforcementAuthorizationResponse(BaseModel):
    authorization_id: str
    comparison_id: str
    route: str
    enforcement_mode: str
    status: str
    scope: str
    maximum_campaigns: int
    maximum_tasks: int
    campaigns_used: int = 0
    tasks_used: int = 0
    created_at: str
    expires_at: str


class ProviderContractCapabilityResponse(BaseModel):
    capability_id: str
    route: str
    provider: str
    requested_model: str
    probe_name: str
    status: str
    evidence_json: str = "{}"
    created_at: str


class ContractEnforcementComparisonDetailResponse(BaseModel):
    comparison_id: str
    request_id: str
    suite_id: str
    suite_version: str
    status: str
    policy_version: str
    decision: str | None = None
    selection_reason: str = ""
    routerbot_endpoint: str = ""
    estimated_total_cost: float = 0.0
    models: list[ContractEnforcementModelResponse] = Field(default_factory=list)
    tasks: list[ContractEnforcementTaskResponse] = Field(default_factory=list)
    metrics: dict[str, Any] = Field(default_factory=dict)
    authorization: ContractEnforcementAuthorizationResponse | None = None
    authorization_id: str | None = None
    created_at: str
    completed_at: str | None = None


class ContractEnforcementComparisonListResponse(BaseModel):
    comparisons: list[ContractEnforcementComparisonDetailResponse]
    total: int


class ProviderContractCapabilityListResponse(BaseModel):
    capabilities: list[ProviderContractCapabilityResponse]
    total: int
