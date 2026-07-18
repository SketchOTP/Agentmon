"""API schemas for verification governance readiness (D-114O)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.verification_governance_readiness.models import (
    ARCHITECTURE_VERSION,
    AUTHORITY_STATUS,
    READINESS_RECORD_ID,
)
from app.verification_governance_readiness.policy import NOTICE, POSITIVE_NEGATIVE_NOTICE


class VerificationGovernanceReadinessCohortRunRequest(BaseModel):
    request_id: str = Field(..., min_length=1)
    version: int = 1


class VerificationGovernanceProfileDetail(BaseModel):
    profile_id: str = ""
    version: str = "1"
    description: str = ""
    required_verification_modes: list[str] = Field(default_factory=list)
    required_adapter_ids: list[str] = Field(default_factory=list)
    allowed_unsupported_requirements: int = 0
    truth_audit_required: bool = False
    eligible_for_positive_authority: bool = True
    eligible_for_negative_authority: bool = True
    fingerprint: str = ""
    notice: str = NOTICE
    positive_negative_notice: str = POSITIVE_NEGATIVE_NOTICE


class VerificationGovernanceProfileList(BaseModel):
    profiles: list[VerificationGovernanceProfileDetail] = Field(default_factory=list)
    notice: str = NOTICE
    positive_negative_notice: str = POSITIVE_NEGATIVE_NOTICE


class VerificationGovernanceReadinessDetail(BaseModel):
    readiness_id: str = ""
    profile_id: str = ""
    profile_version: str = "1"
    cohort_id: str = ""
    policy_version: str = ""
    positive_authority_state: str = ""
    negative_authority_state: str = ""
    overall_state: str = ""
    metrics: dict[str, Any] = Field(default_factory=dict)
    blocking_reasons: list[str] = Field(default_factory=list)
    high_severity_disagreements: list[dict[str, Any]] = Field(default_factory=list)
    authority_status: str = AUTHORITY_STATUS
    fingerprint: str = ""
    created_at: str = ""
    record_id: str = READINESS_RECORD_ID
    architecture_version: str = ARCHITECTURE_VERSION
    notice: str = NOTICE
    positive_negative_notice: str = POSITIVE_NEGATIVE_NOTICE


class VerificationGovernanceReadinessList(BaseModel):
    readiness: list[VerificationGovernanceReadinessDetail] = Field(default_factory=list)
    notice: str = NOTICE
    positive_negative_notice: str = POSITIVE_NEGATIVE_NOTICE


class VerificationGovernanceReadinessCohortDetail(BaseModel):
    cohort_id: str = ""
    request_id: str = ""
    cohort_version: int = 1
    selection_policy_version: str = ""
    cohort_fingerprint: str = ""
    selected_attempt_ids: list[str] = Field(default_factory=list)
    profile_distribution: dict[str, Any] = Field(default_factory=dict)
    exclusion_reasons: list[dict[str, Any]] = Field(default_factory=list)
    metrics: dict[str, Any] = Field(default_factory=dict)
    terminal_decision: str = ""
    pre_invariants: dict[str, Any] = Field(default_factory=dict)
    post_invariants: dict[str, Any] = Field(default_factory=dict)
    notice: str = NOTICE
    positive_negative_notice: str = POSITIVE_NEGATIVE_NOTICE
    created_at: str = ""


class VerificationGovernanceReadinessCohortList(BaseModel):
    cohorts: list[VerificationGovernanceReadinessCohortDetail] = Field(default_factory=list)
    notice: str = NOTICE
    positive_negative_notice: str = POSITIVE_NEGATIVE_NOTICE


class VerificationGovernanceReadinessCohortRunResult(BaseModel):
    cohort_id: str = ""
    request_id: str = ""
    cohort_version: int = 1
    selection_policy_version: str = ""
    cohort_fingerprint: str = ""
    selected_attempt_ids: list[str] = Field(default_factory=list)
    profile_distribution: dict[str, Any] = Field(default_factory=dict)
    exclusion_reasons: list[dict[str, Any]] = Field(default_factory=list)
    metrics: dict[str, Any] = Field(default_factory=dict)
    readiness_records: list[VerificationGovernanceReadinessDetail] = Field(default_factory=list)
    terminal_decision: str = ""
    invariant_mismatches: list[str] = Field(default_factory=list)
    record_id: str = READINESS_RECORD_ID
    architecture_version: str = ARCHITECTURE_VERSION
    authority_status: str = AUTHORITY_STATUS
    notice: str = NOTICE
    positive_negative_notice: str = POSITIVE_NEGATIVE_NOTICE


def profile_detail_from_dict(row: dict[str, Any]) -> VerificationGovernanceProfileDetail:
    return VerificationGovernanceProfileDetail(
        profile_id=str(row.get("profile_id") or ""),
        version=str(row.get("version") or "1"),
        description=str(row.get("description") or ""),
        required_verification_modes=list(row.get("required_verification_modes") or []),
        required_adapter_ids=list(row.get("required_adapter_ids") or []),
        allowed_unsupported_requirements=int(row.get("allowed_unsupported_requirements") or 0),
        truth_audit_required=bool(row.get("truth_audit_required")),
        eligible_for_positive_authority=bool(row.get("eligible_for_positive_authority", True)),
        eligible_for_negative_authority=bool(row.get("eligible_for_negative_authority", True)),
        fingerprint=str(row.get("fingerprint") or ""),
    )


def readiness_detail_from_row(row: dict[str, Any]) -> VerificationGovernanceReadinessDetail:
    return VerificationGovernanceReadinessDetail(
        readiness_id=str(row.get("readiness_id") or ""),
        profile_id=str(row.get("profile_id") or ""),
        profile_version=str(row.get("profile_version") or "1"),
        cohort_id=str(row.get("cohort_id") or ""),
        policy_version=str(row.get("policy_version") or ""),
        positive_authority_state=str(row.get("positive_authority_state") or ""),
        negative_authority_state=str(row.get("negative_authority_state") or ""),
        overall_state=str(row.get("overall_state") or ""),
        metrics=dict(row.get("metrics") or {}),
        blocking_reasons=list(row.get("blocking_reasons") or []),
        high_severity_disagreements=list(row.get("high_severity_disagreements") or []),
        authority_status=str(row.get("authority_status") or AUTHORITY_STATUS),
        fingerprint=str(row.get("fingerprint") or ""),
        created_at=str(row.get("created_at") or ""),
    )


def cohort_detail_from_row(row: dict[str, Any]) -> VerificationGovernanceReadinessCohortDetail:
    return VerificationGovernanceReadinessCohortDetail(
        cohort_id=str(row.get("cohort_id") or ""),
        request_id=str(row.get("request_id") or ""),
        cohort_version=int(row.get("cohort_version") or 1),
        selection_policy_version=str(row.get("selection_policy_version") or ""),
        cohort_fingerprint=str(row.get("cohort_fingerprint") or ""),
        selected_attempt_ids=list(row.get("selected_attempt_ids") or []),
        profile_distribution=dict(row.get("profile_distribution") or {}),
        exclusion_reasons=list(row.get("exclusion_reasons") or []),
        metrics=dict(row.get("metrics") or {}),
        terminal_decision=str(row.get("terminal_decision") or ""),
        pre_invariants=dict(row.get("pre_invariants") or {}),
        post_invariants=dict(row.get("post_invariants") or {}),
        created_at=str(row.get("created_at") or ""),
    )


def cohort_run_result_from_dict(result: dict[str, Any]) -> VerificationGovernanceReadinessCohortRunResult:
    readiness_records = [
        readiness_detail_from_row(r) for r in (result.get("readiness_records") or [])
    ]
    return VerificationGovernanceReadinessCohortRunResult(
        cohort_id=str(result.get("cohort_id") or ""),
        request_id=str(result.get("request_id") or ""),
        cohort_version=int(result.get("cohort_version") or 1),
        selection_policy_version=str(result.get("selection_policy_version") or ""),
        cohort_fingerprint=str(result.get("cohort_fingerprint") or ""),
        selected_attempt_ids=list(result.get("selected_attempt_ids") or []),
        profile_distribution=dict(result.get("profile_distribution") or {}),
        exclusion_reasons=list(result.get("exclusion_reasons") or []),
        metrics=dict(result.get("metrics") or {}),
        readiness_records=readiness_records,
        terminal_decision=str(result.get("terminal_decision") or ""),
        invariant_mismatches=list(result.get("invariant_mismatches") or []),
    )
