"""API schemas for exact response authority canary (D-116)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.exact_response_authority_canary.models import (
    ARCHITECTURE_VERSION,
    CANARY_RECORD_ID,
    COHORT_ID,
    NOTICE,
    PRODUCT_NOTICE,
    PRODUCTION_AUTHORITY_STATUS,
    PROFILE_ID,
    RESPONSE_NOTICE,
)


class ExactResponseAuthorityCanaryCreateRequest(BaseModel):
    request_id: str = Field(..., min_length=1)
    version: int = 1
    cohort: str = COHORT_ID
    run_after_create: bool = False


class ExactResponseAuthorityCanaryDisableRequest(BaseModel):
    actor: str = Field(..., min_length=1)
    reason: str = Field(..., min_length=1)


class ExactResponseAuthorityCanaryDetail(BaseModel):
    canary_id: str = ""
    request_id: str = ""
    profile: str = PROFILE_ID
    profile_version: str = "1"
    readiness_id: str = ""
    trial_id: str = ""
    production_candidate_id: str = ""
    authorization_id: str = ""
    cohort_id: str = ""
    status: str = ""
    kill_switch_status: str = ""
    authority_scope: str = "ordinary_pipeline_canary_only"
    production_authority: bool = False
    maximum_tasks: int = 24
    maximum_duration_hours: int = 72
    expires_at: str = ""
    terminal_decision: str = ""
    metrics: dict[str, Any] = Field(default_factory=dict)
    fingerprint: str = ""
    created_at: str = ""
    completed_at: str | None = None
    record_id: str = CANARY_RECORD_ID
    architecture_version: str = ARCHITECTURE_VERSION
    authority_status: str = PRODUCTION_AUTHORITY_STATUS
    notice: str = NOTICE
    product_notice: str = PRODUCT_NOTICE
    response_notice: str = RESPONSE_NOTICE


class ExactResponseAuthorityCanaryList(BaseModel):
    canaries: list[ExactResponseAuthorityCanaryDetail] = Field(default_factory=list)
    notice: str = NOTICE
    product_notice: str = PRODUCT_NOTICE
    response_notice: str = RESPONSE_NOTICE


class ExactResponseAuthorityCanaryAttemptDetail(BaseModel):
    attempt_id: str = ""
    canary_id: str = ""
    task_id: str = ""
    task_attempt_id: str = ""
    status: str = ""
    authority_outcome: str = ""
    completion_decision: str = ""
    combined_outcome: str = ""
    provenance_decision: str = ""
    legacy_comparison: str = ""
    disagreement_classification: str = ""
    raw_response_fingerprint: str = ""
    contract_fingerprint: str = ""
    created_at: str = ""


class ExactResponseAuthorityCanaryAttemptList(BaseModel):
    attempts: list[ExactResponseAuthorityCanaryAttemptDetail] = Field(default_factory=list)
    notice: str = NOTICE
    product_notice: str = PRODUCT_NOTICE
    response_notice: str = RESPONSE_NOTICE


class ExactResponseAuthorityCanaryDisagreementDetail(BaseModel):
    disagreement_id: str = ""
    canary_id: str = ""
    attempt_id: str = ""
    classification: str = ""
    created_at: str = ""


class ExactResponseAuthorityCanaryDisagreementList(BaseModel):
    disagreements: list[ExactResponseAuthorityCanaryDisagreementDetail] = Field(
        default_factory=list
    )
    notice: str = NOTICE
    response_notice: str = RESPONSE_NOTICE


class ExactResponseAuthorityCanaryInvariantDetail(BaseModel):
    invariant_id: str = ""
    canary_id: str = ""
    phase: str = ""
    invariants: dict[str, Any] = Field(default_factory=dict)
    created_at: str = ""


class ExactResponseAuthorityCanaryInvariantList(BaseModel):
    invariants: list[ExactResponseAuthorityCanaryInvariantDetail] = Field(default_factory=list)
    notice: str = NOTICE
    product_notice: str = PRODUCT_NOTICE


class ExactResponseAuthorityCanaryConsumerAuditDetail(BaseModel):
    audit_id: str = ""
    canary_id: str = ""
    consumer: str = ""
    decision: str = ""
    task_id: str = ""
    attempt_id: str = ""
    created_at: str = ""


class ExactResponseAuthorityCanaryConsumerAuditList(BaseModel):
    audits: list[ExactResponseAuthorityCanaryConsumerAuditDetail] = Field(default_factory=list)
    notice: str = NOTICE
    product_notice: str = PRODUCT_NOTICE


class ExactResponseProductionDeploymentCandidateDetail(BaseModel):
    candidate_id: str = ""
    canary_id: str = ""
    trial_id: str = ""
    readiness_id: str = ""
    production_candidate_id: str = ""
    candidate_status: str = ""
    authority_status: str = PRODUCTION_AUTHORITY_STATUS
    fingerprint: str = ""
    created_at: str = ""
    notice: str = NOTICE
    product_notice: str = PRODUCT_NOTICE
    response_notice: str = RESPONSE_NOTICE


class ExactResponseProductionDeploymentCandidateList(BaseModel):
    candidates: list[ExactResponseProductionDeploymentCandidateDetail] = Field(
        default_factory=list
    )
    notice: str = NOTICE
    product_notice: str = PRODUCT_NOTICE
    response_notice: str = RESPONSE_NOTICE


def canary_detail_from_row(row: dict[str, Any]) -> ExactResponseAuthorityCanaryDetail:
    metrics = row.get("metrics") or row.get("metrics_json") or {}
    if isinstance(metrics, str):
        import json

        try:
            metrics = json.loads(metrics)
        except json.JSONDecodeError:
            metrics = {}
    return ExactResponseAuthorityCanaryDetail(
        canary_id=str(row.get("canary_id") or ""),
        request_id=str(row.get("request_id") or ""),
        profile=str(row.get("profile") or PROFILE_ID),
        profile_version=str(row.get("profile_version") or "1"),
        readiness_id=str(row.get("readiness_id") or ""),
        trial_id=str(row.get("trial_id") or ""),
        production_candidate_id=str(row.get("production_candidate_id") or ""),
        authorization_id=str(row.get("authorization_id") or ""),
        cohort_id=str(row.get("cohort_id") or ""),
        status=str(row.get("status") or ""),
        kill_switch_status=str(row.get("kill_switch_status") or ""),
        authority_scope=str(row.get("authority_scope") or "ordinary_pipeline_canary_only"),
        production_authority=bool(row.get("production_authority")),
        maximum_tasks=int(row.get("maximum_tasks") or 24),
        maximum_duration_hours=int(row.get("maximum_duration_hours") or 72),
        expires_at=str(row.get("expires_at") or ""),
        terminal_decision=str(row.get("terminal_decision") or ""),
        metrics=dict(metrics) if isinstance(metrics, dict) else {},
        fingerprint=str(row.get("fingerprint") or ""),
        created_at=str(row.get("created_at") or ""),
        completed_at=row.get("completed_at"),
    )


def attempt_detail_from_row(row: dict[str, Any]) -> ExactResponseAuthorityCanaryAttemptDetail:
    return ExactResponseAuthorityCanaryAttemptDetail(
        attempt_id=str(row.get("attempt_id") or ""),
        canary_id=str(row.get("canary_id") or ""),
        task_id=str(row.get("task_id") or ""),
        task_attempt_id=str(row.get("task_attempt_id") or ""),
        status=str(row.get("status") or ""),
        authority_outcome=str(row.get("authority_outcome") or ""),
        completion_decision=str(row.get("completion_decision") or ""),
        combined_outcome=str(row.get("combined_outcome") or ""),
        provenance_decision=str(row.get("provenance_decision") or ""),
        legacy_comparison=str(row.get("legacy_comparison") or ""),
        disagreement_classification=str(row.get("disagreement_classification") or ""),
        raw_response_fingerprint=str(row.get("raw_response_fingerprint") or ""),
        contract_fingerprint=str(row.get("contract_fingerprint") or ""),
        created_at=str(row.get("created_at") or ""),
    )


def disagreement_detail_from_row(
    row: dict[str, Any],
) -> ExactResponseAuthorityCanaryDisagreementDetail:
    return ExactResponseAuthorityCanaryDisagreementDetail(
        disagreement_id=str(row.get("disagreement_id") or ""),
        canary_id=str(row.get("canary_id") or ""),
        attempt_id=str(row.get("attempt_id") or ""),
        classification=str(row.get("classification") or ""),
        created_at=str(row.get("created_at") or ""),
    )


def invariant_detail_from_row(row: dict[str, Any]) -> ExactResponseAuthorityCanaryInvariantDetail:
    inv = row.get("invariants") or row.get("invariants_json") or {}
    if isinstance(inv, str):
        import json

        try:
            inv = json.loads(inv)
        except json.JSONDecodeError:
            inv = {}
    return ExactResponseAuthorityCanaryInvariantDetail(
        invariant_id=str(row.get("invariant_id") or ""),
        canary_id=str(row.get("canary_id") or ""),
        phase=str(row.get("phase") or ""),
        invariants=dict(inv) if isinstance(inv, dict) else {},
        created_at=str(row.get("created_at") or ""),
    )


def consumer_audit_detail_from_row(
    row: dict[str, Any],
) -> ExactResponseAuthorityCanaryConsumerAuditDetail:
    return ExactResponseAuthorityCanaryConsumerAuditDetail(
        audit_id=str(row.get("audit_id") or ""),
        canary_id=str(row.get("canary_id") or ""),
        consumer=str(row.get("consumer") or ""),
        decision=str(row.get("decision") or ""),
        task_id=str(row.get("task_id") or ""),
        attempt_id=str(row.get("attempt_id") or ""),
        created_at=str(row.get("created_at") or ""),
    )


def deployment_candidate_detail_from_row(
    row: dict[str, Any],
) -> ExactResponseProductionDeploymentCandidateDetail:
    return ExactResponseProductionDeploymentCandidateDetail(
        candidate_id=str(row.get("candidate_id") or ""),
        canary_id=str(row.get("canary_id") or ""),
        trial_id=str(row.get("trial_id") or ""),
        readiness_id=str(row.get("readiness_id") or ""),
        production_candidate_id=str(row.get("production_candidate_id") or ""),
        candidate_status=str(row.get("candidate_status") or ""),
        authority_status=str(row.get("authority_status") or PRODUCTION_AUTHORITY_STATUS),
        fingerprint=str(row.get("fingerprint") or ""),
        created_at=str(row.get("created_at") or ""),
    )
