"""Schemas for Golden Eval remediation campaigns (D-093, D-096)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class GoldenEvalRemediationCampaignRequest(BaseModel):
    source_run_id: str = Field(min_length=1)
    campaign_request_id: str = Field(min_length=1)
    policy_version: str = "ge-remediation-v1"
    auto_rerun: bool = True
    rerun_request_id: str = "d093-remediation-rerun-1"


class GoldenEvalRemediationTaskResponse(BaseModel):
    remediation_task_id: str
    campaign_id: str
    gap_id: str
    taxonomy_category: str
    taxonomy_version: str
    variant_id: str
    domain: str
    difficulty: str = "normal"
    wave: str = ""
    truth_audit_required: bool = False
    content_overlap_status: str = "accepted"
    battle_task_id: str | None = None
    outcome_classification: str | None = None
    outcome: dict[str, Any] = Field(default_factory=dict)
    behavior_metrics: dict[str, Any] = Field(default_factory=dict)
    behavior_metrics_trust_status: str = ""
    evaluator_shape_detected: bool = False
    prompt_audit_decision: str = ""
    created_at: str | None = None
    completed_at: str | None = None


class GoldenEvalRemediationCampaignDetailResponse(BaseModel):
    campaign_id: str | None = None
    governance_decision: str | None = None
    status: str | None = None
    agent_id: str | None = None
    source_run_id: str | None = None
    suite_id: str | None = None
    suite_version: str | None = None
    campaign_request_id: str | None = None
    policy_version: str | None = None
    current_wave: str = ""
    task_count: int = 0
    completed_task_count: int = 0
    trusted_success_count: int = 0
    trusted_failure_count: int = 0
    untrusted_result_count: int = 0
    critical_truth_failure_count: int = 0
    rerun_eligible: bool = False
    rerun_run_id: str | None = None
    progress: dict[str, Any] = Field(default_factory=dict)
    wave_progress: dict[str, Any] = Field(default_factory=dict)
    blocking_reasons: list[str] = Field(default_factory=list)
    prompt_contract_status: str = ""
    response_contract_fingerprint: str = ""
    category_metrics: dict[str, Any] = Field(default_factory=dict)
    behavior_delta: dict[str, Any] = Field(default_factory=dict)
    evaluator_shape_count: int = 0
    provider_capability_decision: str = ""
    target_holdout_satisfied: bool = False
    tasks: list[GoldenEvalRemediationTaskResponse] = Field(default_factory=list)
    rejected_tasks: list[dict[str, Any]] = Field(default_factory=list)
    created_at: str | None = None
    started_at: str | None = None
    completed_at: str | None = None


class GoldenEvalRemediationCampaignListResponse(BaseModel):
    campaigns: list[GoldenEvalRemediationCampaignDetailResponse]
    total: int


class GoldenEvalPromptContractAuditResponse(BaseModel):
    campaign_id: str
    prompt_contract_status: str
    battle_audits: list[dict[str, Any]] = Field(default_factory=list)
