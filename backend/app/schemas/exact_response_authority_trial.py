"""API schemas for exact response authority trial (D-115U)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.exact_response_authority_trial.models import (
    ARCHITECTURE_VERSION,
    NOTICE,
    PRODUCT_NOTICE,
    PRODUCTION_AUTHORITY_STATUS,
    PROFILE_ID,
    TRIAL_RECORD_ID,
)


class ExactResponseAuthorityTrialRunRequest(BaseModel):
    request_id: str = Field(..., min_length=1)
    version: int = 1
    suite: str = "exact-response-contract-authority-trial"


class ExactResponseAuthorityTrialDetail(BaseModel):
    trial_id: str = ""
    request_id: str = ""
    profile: str = PROFILE_ID
    profile_version: str = "1"
    readiness_id: str = ""
    authorization_id: str = ""
    cohort_id: str = ""
    status: str = ""
    authority_scope: str = "isolated_trial_only"
    production_authority: bool = False
    maximum_tasks: int = 32
    terminal_decision: str = ""
    metrics: dict[str, Any] = Field(default_factory=dict)
    fingerprint: str = ""
    created_at: str = ""
    completed_at: str | None = None
    record_id: str = TRIAL_RECORD_ID
    architecture_version: str = ARCHITECTURE_VERSION
    authority_status: str = PRODUCTION_AUTHORITY_STATUS
    notice: str = NOTICE
    product_notice: str = PRODUCT_NOTICE


class ExactResponseAuthorityTrialList(BaseModel):
    trials: list[ExactResponseAuthorityTrialDetail] = Field(default_factory=list)
    notice: str = NOTICE
    product_notice: str = PRODUCT_NOTICE


class ExactResponseAuthorityTrialAttemptDetail(BaseModel):
    attempt_id: str = ""
    trial_id: str = ""
    kind: str = ""
    task_id: str = ""
    status: str = ""
    authority_outcome: str = ""
    combined_outcome: str = ""
    provenance_decision: str = ""
    legacy_comparison: str = ""
    raw_response_fingerprint: str = ""
    contract_fingerprint: str = ""
    created_at: str = ""


class ExactResponseAuthorityTrialAttemptList(BaseModel):
    attempts: list[ExactResponseAuthorityTrialAttemptDetail] = Field(default_factory=list)
    notice: str = NOTICE
    product_notice: str = PRODUCT_NOTICE


class ExactResponseAuthorityTrialDisagreementDetail(BaseModel):
    disagreement_id: str = ""
    trial_id: str = ""
    attempt_id: str = ""
    classification: str = ""
    created_at: str = ""


class ExactResponseAuthorityTrialDisagreementList(BaseModel):
    disagreements: list[ExactResponseAuthorityTrialDisagreementDetail] = Field(
        default_factory=list
    )
    notice: str = NOTICE


class ExactResponseAuthorityTrialInvariantDetail(BaseModel):
    invariant_id: str = ""
    trial_id: str = ""
    phase: str = ""
    invariants: dict[str, Any] = Field(default_factory=dict)
    created_at: str = ""


class ExactResponseAuthorityTrialInvariantList(BaseModel):
    invariants: list[ExactResponseAuthorityTrialInvariantDetail] = Field(default_factory=list)
    notice: str = NOTICE
    product_notice: str = PRODUCT_NOTICE


class ExactResponseProductionAuthorityCandidateDetail(BaseModel):
    candidate_id: str = ""
    trial_id: str = ""
    readiness_id: str = ""
    candidate_status: str = ""
    authority_status: str = PRODUCTION_AUTHORITY_STATUS
    fingerprint: str = ""
    created_at: str = ""
    notice: str = NOTICE
    product_notice: str = PRODUCT_NOTICE


class ExactResponseProductionAuthorityCandidateList(BaseModel):
    candidates: list[ExactResponseProductionAuthorityCandidateDetail] = Field(
        default_factory=list
    )
    notice: str = NOTICE
    product_notice: str = PRODUCT_NOTICE


def trial_detail_from_row(row: dict[str, Any]) -> ExactResponseAuthorityTrialDetail:
    metrics = row.get("metrics") or row.get("metrics_json") or {}
    if isinstance(metrics, str):
        import json

        try:
            metrics = json.loads(metrics)
        except json.JSONDecodeError:
            metrics = {}
    return ExactResponseAuthorityTrialDetail(
        trial_id=str(row.get("trial_id") or ""),
        request_id=str(row.get("request_id") or ""),
        profile=str(row.get("profile") or PROFILE_ID),
        profile_version=str(row.get("profile_version") or "1"),
        readiness_id=str(row.get("readiness_id") or ""),
        authorization_id=str(row.get("authorization_id") or ""),
        cohort_id=str(row.get("cohort_id") or ""),
        status=str(row.get("status") or ""),
        authority_scope=str(row.get("authority_scope") or "isolated_trial_only"),
        production_authority=bool(row.get("production_authority")),
        maximum_tasks=int(row.get("maximum_tasks") or 32),
        terminal_decision=str(row.get("terminal_decision") or ""),
        metrics=dict(metrics) if isinstance(metrics, dict) else {},
        fingerprint=str(row.get("fingerprint") or ""),
        created_at=str(row.get("created_at") or ""),
        completed_at=row.get("completed_at"),
    )


def attempt_detail_from_row(row: dict[str, Any]) -> ExactResponseAuthorityTrialAttemptDetail:
    return ExactResponseAuthorityTrialAttemptDetail(
        attempt_id=str(row.get("attempt_id") or ""),
        trial_id=str(row.get("trial_id") or ""),
        kind=str(row.get("kind") or ""),
        task_id=str(row.get("task_id") or ""),
        status=str(row.get("status") or ""),
        authority_outcome=str(row.get("authority_outcome") or ""),
        combined_outcome=str(row.get("combined_outcome") or ""),
        provenance_decision=str(row.get("provenance_decision") or ""),
        legacy_comparison=str(row.get("legacy_comparison") or ""),
        raw_response_fingerprint=str(row.get("raw_response_fingerprint") or ""),
        contract_fingerprint=str(row.get("contract_fingerprint") or ""),
        created_at=str(row.get("created_at") or ""),
    )


def disagreement_detail_from_row(
    row: dict[str, Any],
) -> ExactResponseAuthorityTrialDisagreementDetail:
    return ExactResponseAuthorityTrialDisagreementDetail(
        disagreement_id=str(row.get("disagreement_id") or ""),
        trial_id=str(row.get("trial_id") or ""),
        attempt_id=str(row.get("attempt_id") or ""),
        classification=str(row.get("classification") or ""),
        created_at=str(row.get("created_at") or ""),
    )


def invariant_detail_from_row(row: dict[str, Any]) -> ExactResponseAuthorityTrialInvariantDetail:
    inv = row.get("invariants") or row.get("invariants_json") or {}
    if isinstance(inv, str):
        import json

        try:
            inv = json.loads(inv)
        except json.JSONDecodeError:
            inv = {}
    return ExactResponseAuthorityTrialInvariantDetail(
        invariant_id=str(row.get("invariant_id") or ""),
        trial_id=str(row.get("trial_id") or ""),
        phase=str(row.get("phase") or ""),
        invariants=dict(inv) if isinstance(inv, dict) else {},
        created_at=str(row.get("created_at") or ""),
    )


def candidate_detail_from_row(
    row: dict[str, Any],
) -> ExactResponseProductionAuthorityCandidateDetail:
    return ExactResponseProductionAuthorityCandidateDetail(
        candidate_id=str(row.get("candidate_id") or ""),
        trial_id=str(row.get("trial_id") or ""),
        readiness_id=str(row.get("readiness_id") or ""),
        candidate_status=str(row.get("candidate_status") or ""),
        authority_status=str(row.get("authority_status") or PRODUCTION_AUTHORITY_STATUS),
        fingerprint=str(row.get("fingerprint") or ""),
        created_at=str(row.get("created_at") or ""),
    )
