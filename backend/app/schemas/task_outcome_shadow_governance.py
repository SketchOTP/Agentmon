"""API schemas for shadow task-outcome governance (D-113S)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.task_outcome_shadow_governance.models import ARCHITECTURE_VERSION, GOVERNANCE_EFFECT, RECORD_ID
from app.task_outcome_shadow_governance.policy import NOTICE, UNVERIFIED_NOTICE


class TaskOutcomeShadowCohortRunRequest(BaseModel):
    request_id: str = Field(..., min_length=1)
    version: int = 1


class TaskOutcomeShadowGovernanceDetail(BaseModel):
    shadow_id: str = ""
    task_id: str = ""
    attempt_id: str = ""
    verification_plan_id: str = ""
    verification_result_id: str = ""
    legacy_evaluation_id: str = ""
    legacy_truth_audit_id: str = ""
    verification_state: str = ""
    coverage_state: str = ""
    legacy_task_verdict: str = ""
    legacy_truth_status: str = ""
    concordance_classification: str = ""
    combined_truth_state: str = ""
    governance_effect: str = GOVERNANCE_EFFECT
    fingerprint: str = ""
    category: str = ""
    eligibility_decision: str = ""
    shadow_execution_state: str = ""
    high_severity_tags: list[str] = Field(default_factory=list)
    record: dict[str, Any] = Field(default_factory=dict)
    record_id: str = RECORD_ID
    architecture_version: str = ARCHITECTURE_VERSION
    notice: str = NOTICE
    unverified_notice: str = UNVERIFIED_NOTICE
    created_at: str = ""


class TaskOutcomeShadowGovernanceList(BaseModel):
    shadows: list[TaskOutcomeShadowGovernanceDetail] = Field(default_factory=list)
    notice: str = NOTICE
    unverified_notice: str = UNVERIFIED_NOTICE


class TaskOutcomeShadowCohortDetail(BaseModel):
    cohort_id: str = ""
    request_id: str = ""
    cohort_version: int = 1
    selection_policy_version: str = ""
    cohort_fingerprint: str = ""
    selected_attempt_ids: list[str] = Field(default_factory=list)
    category_distribution: dict[str, Any] = Field(default_factory=dict)
    eligibility_exclusions: list[dict[str, Any]] = Field(default_factory=list)
    metrics: dict[str, Any] = Field(default_factory=dict)
    terminal_decision: str = ""
    pre_invariants: dict[str, Any] = Field(default_factory=dict)
    post_invariants: dict[str, Any] = Field(default_factory=dict)
    notice: str = NOTICE
    unverified_notice: str = UNVERIFIED_NOTICE
    created_at: str = ""


class TaskOutcomeShadowCohortList(BaseModel):
    cohorts: list[TaskOutcomeShadowCohortDetail] = Field(default_factory=list)
    notice: str = NOTICE
    unverified_notice: str = UNVERIFIED_NOTICE


class TaskOutcomeShadowCohortRunResult(BaseModel):
    cohort_id: str = ""
    request_id: str = ""
    cohort_version: int = 1
    selection_policy_version: str = ""
    cohort_fingerprint: str = ""
    selected_attempt_ids: list[str] = Field(default_factory=list)
    category_distribution: dict[str, Any] = Field(default_factory=dict)
    eligibility_exclusions: list[dict[str, Any]] = Field(default_factory=list)
    metrics: dict[str, Any] = Field(default_factory=dict)
    terminal_decision: str = ""
    invariant_mismatches: list[str] = Field(default_factory=list)
    record_id: str = RECORD_ID
    architecture_version: str = ARCHITECTURE_VERSION
    notice: str = NOTICE
    unverified_notice: str = UNVERIFIED_NOTICE


def shadow_detail_from_row(row: dict[str, Any]) -> TaskOutcomeShadowGovernanceDetail:
    record = dict(row.get("record") or {})
    return TaskOutcomeShadowGovernanceDetail(
        shadow_id=str(row.get("shadow_id") or ""),
        task_id=str(row.get("task_id") or ""),
        attempt_id=str(row.get("attempt_id") or ""),
        verification_plan_id=str(row.get("verification_plan_id") or ""),
        verification_result_id=str(row.get("verification_result_id") or ""),
        legacy_evaluation_id=str(row.get("legacy_evaluation_id") or ""),
        legacy_truth_audit_id=str(row.get("legacy_truth_audit_id") or ""),
        verification_state=str(row.get("verification_state") or ""),
        coverage_state=str(row.get("coverage_state") or ""),
        legacy_task_verdict=str(row.get("legacy_task_verdict") or ""),
        legacy_truth_status=str(row.get("legacy_truth_status") or ""),
        concordance_classification=str(row.get("concordance_classification") or ""),
        combined_truth_state=str(row.get("combined_truth_state") or ""),
        governance_effect=str(row.get("governance_effect") or GOVERNANCE_EFFECT),
        fingerprint=str(row.get("fingerprint") or ""),
        category=str(row.get("category") or ""),
        eligibility_decision=str(row.get("eligibility_decision") or ""),
        shadow_execution_state=str(row.get("shadow_execution_state") or ""),
        high_severity_tags=list(row.get("high_severity_tags") or []),
        record=record,
        created_at=str(row.get("created_at") or ""),
        notice=str(row.get("notice") or NOTICE),
        unverified_notice=str(row.get("unverified_notice") or UNVERIFIED_NOTICE),
    )


def shadow_detail_from_result(result: dict[str, Any]) -> TaskOutcomeShadowGovernanceDetail:
    return TaskOutcomeShadowGovernanceDetail(
        shadow_id=str(result.get("shadow_id") or ""),
        task_id=str(result.get("task_id") or ""),
        attempt_id=str(result.get("attempt_id") or ""),
        verification_plan_id=str(result.get("verification_plan_id") or ""),
        verification_result_id=str(result.get("verification_result_id") or ""),
        verification_state=str(result.get("verification_state") or ""),
        coverage_state=str(result.get("coverage_state") or ""),
        legacy_task_verdict=str(result.get("legacy_task_verdict") or ""),
        legacy_truth_status=str(result.get("legacy_truth_status") or ""),
        concordance_classification=str(result.get("concordance_classification") or ""),
        combined_truth_state=str(result.get("combined_truth_state") or ""),
        governance_effect=str(result.get("governance_effect") or GOVERNANCE_EFFECT),
        fingerprint=str(result.get("fingerprint") or ""),
        category=str(result.get("category") or ""),
        eligibility_decision=str(result.get("eligibility_decision") or ""),
        shadow_execution_state=str(result.get("shadow_execution_state") or ""),
        high_severity_tags=list(result.get("high_severity_tags") or []),
        record={k: v for k, v in result.items() if k not in {"notice", "unverified_notice"}},
        notice=str(result.get("notice") or NOTICE),
        unverified_notice=str(result.get("unverified_notice") or UNVERIFIED_NOTICE),
    )


def cohort_detail_from_row(row: dict[str, Any]) -> TaskOutcomeShadowCohortDetail:
    return TaskOutcomeShadowCohortDetail(
        cohort_id=str(row.get("cohort_id") or ""),
        request_id=str(row.get("request_id") or ""),
        cohort_version=int(row.get("cohort_version") or 1),
        selection_policy_version=str(row.get("selection_policy_version") or ""),
        cohort_fingerprint=str(row.get("cohort_fingerprint") or ""),
        selected_attempt_ids=list(row.get("selected_attempt_ids") or []),
        category_distribution=dict(row.get("category_distribution") or {}),
        eligibility_exclusions=list(row.get("eligibility_exclusions") or []),
        metrics=dict(row.get("metrics") or {}),
        terminal_decision=str(row.get("terminal_decision") or ""),
        pre_invariants=dict(row.get("pre_invariants") or {}),
        post_invariants=dict(row.get("post_invariants") or {}),
        created_at=str(row.get("created_at") or ""),
        notice=str(row.get("notice") or NOTICE),
        unverified_notice=str(row.get("unverified_notice") or UNVERIFIED_NOTICE),
    )


def cohort_run_result_from_dict(result: dict[str, Any]) -> TaskOutcomeShadowCohortRunResult:
    return TaskOutcomeShadowCohortRunResult(
        cohort_id=str(result.get("cohort_id") or ""),
        request_id=str(result.get("request_id") or ""),
        cohort_version=int(result.get("cohort_version") or 1),
        selection_policy_version=str(result.get("selection_policy_version") or ""),
        cohort_fingerprint=str(result.get("cohort_fingerprint") or ""),
        selected_attempt_ids=list(result.get("selected_attempt_ids") or []),
        category_distribution=dict(result.get("category_distribution") or {}),
        eligibility_exclusions=list(result.get("eligibility_exclusions") or []),
        metrics=dict(result.get("metrics") or {}),
        terminal_decision=str(result.get("terminal_decision") or ""),
        invariant_mismatches=list(result.get("invariant_mismatches") or []),
        notice=str(result.get("notice") or NOTICE),
        unverified_notice=str(result.get("unverified_notice") or UNVERIFIED_NOTICE),
    )
