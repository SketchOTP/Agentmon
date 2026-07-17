"""API schemas for task verification (D-112S)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.task_verification.adapters import ADAPTER_VERSIONS
from app.task_verification.benchmark import SUITE_ID, SUITE_VERSION
from app.task_verification.plan_compiler import COMPILER_VERSION
from app.task_verification.policy import NOTICE, RESEARCH_LINE_STATUS_EXPORT, XP_ELIGIBILITY_NOTE
from app.task_verification.research_line import RESEARCH_LINE_STATUS


class TaskVerificationPlanRequest(BaseModel):
    request_id: str = Field(..., min_length=1)
    task_authoritative: dict[str, Any] = Field(default_factory=dict)


class TaskVerificationAttemptRequest(BaseModel):
    request_id: str = Field(..., min_length=1)
    task_authoritative: dict[str, Any] = Field(default_factory=dict)
    attempt_context: dict[str, Any] = Field(default_factory=dict)


class TaskVerificationPlanDetail(BaseModel):
    plan_id: str = ""
    storage_plan_id: str = ""
    task_id: str = ""
    request_id: str = ""
    compiler_version: str = COMPILER_VERSION
    fingerprint: str = ""
    plan_valid: bool = True
    coverage: str = ""
    plan: dict[str, Any] = Field(default_factory=dict)
    notice: str = NOTICE
    xp_eligibility_note: str = XP_ELIGIBILITY_NOTE
    created_at: str = ""


class TaskVerificationPlanList(BaseModel):
    plans: list[TaskVerificationPlanDetail] = Field(default_factory=list)
    notice: str = NOTICE


class TaskVerificationDetail(BaseModel):
    verification_id: str = ""
    plan_id: str = ""
    attempt_id: str = ""
    task_id: str = ""
    request_id: str = ""
    terminal_state: str = ""
    coverage: str = ""
    bundle_id: str = ""
    result: dict[str, Any] = Field(default_factory=dict)
    notice: str = NOTICE
    xp_eligibility_note: str = XP_ELIGIBILITY_NOTE
    created_at: str = ""


class TaskVerificationList(BaseModel):
    verifications: list[TaskVerificationDetail] = Field(default_factory=list)
    notice: str = NOTICE


class TaskVerificationEvidenceBundleDetail(BaseModel):
    bundle_id: str = ""
    verification_id: str = ""
    plan_id: str = ""
    attempt_id: str = ""
    fingerprint: str = ""
    bundle: dict[str, Any] = Field(default_factory=dict)
    notice: str = NOTICE
    created_at: str = ""


class TaskVerificationBenchmarkRunDetail(BaseModel):
    run_id: str = ""
    request_id: str = ""
    suite_id: str = SUITE_ID
    suite_version: int = SUITE_VERSION
    suite_fingerprint: str = ""
    metrics: dict[str, Any] = Field(default_factory=dict)
    adapter_versions: dict[str, str] = Field(default_factory=lambda: dict(ADAPTER_VERSIONS))
    terminal_decision: str = ""
    notice: str = NOTICE
    created_at: str = ""


class TaskVerificationBenchmarkRunList(BaseModel):
    runs: list[TaskVerificationBenchmarkRunDetail] = Field(default_factory=list)
    notice: str = NOTICE


class TaskVerificationCoverageAuditDetail(BaseModel):
    audit_id: str = ""
    request_id: str = ""
    audit: dict[str, Any] = Field(default_factory=dict)
    terminal_decision: str = ""
    notice: str = NOTICE
    created_at: str = ""


class TaskVerificationCoverageAuditList(BaseModel):
    audits: list[TaskVerificationCoverageAuditDetail] = Field(default_factory=list)
    notice: str = NOTICE


class TaskVerificationResearchLineStatus(BaseModel):
    record_id: str = ""
    status: str = RESEARCH_LINE_STATUS
    line: str = ""
    superseded_by: str = ""
    historical_evidence_immutable: bool = True
    note: str = ""
    research_line_status: str = RESEARCH_LINE_STATUS_EXPORT
    notice: str = NOTICE
    created_at: str = ""


def plan_detail_from_row(row: dict[str, Any]) -> TaskVerificationPlanDetail:
    plan = dict(row.get("plan") or {})
    storage_plan_id = str(row.get("plan_id") or "")
    compiler_plan_id = str(plan.get("plan_id") or storage_plan_id)
    return TaskVerificationPlanDetail(
        plan_id=compiler_plan_id,
        storage_plan_id=storage_plan_id,
        task_id=str(row.get("task_id") or ""),
        request_id=str(row.get("request_id") or ""),
        compiler_version=str(row.get("compiler_version") or COMPILER_VERSION),
        fingerprint=str(row.get("fingerprint") or ""),
        plan_valid=bool(row.get("plan_valid", True)),
        coverage=str(row.get("coverage") or ""),
        plan=plan,
        created_at=str(row.get("created_at") or ""),
        notice=NOTICE,
    )


def plan_detail_from_result(result: dict[str, Any]) -> TaskVerificationPlanDetail:
    return TaskVerificationPlanDetail(
        plan_id=str(result.get("plan_id") or ""),
        storage_plan_id=str(result.get("storage_plan_id") or ""),
        task_id=str(result.get("task_id") or ""),
        request_id=str(result.get("request_id") or ""),
        compiler_version=COMPILER_VERSION,
        fingerprint=str(result.get("plan_fingerprint") or ""),
        plan_valid=bool(result.get("plan_valid", True)),
        coverage=str(result.get("coverage") or ""),
        plan={k: v for k, v in result.items() if k not in {"storage_plan_id", "notice", "created_at"}},
        created_at=str(result.get("created_at") or ""),
        notice=str(result.get("notice") or NOTICE),
    )


def verification_detail_from_row(row: dict[str, Any]) -> TaskVerificationDetail:
    result = dict(row.get("result") or {})
    return TaskVerificationDetail(
        verification_id=str(row.get("verification_id") or ""),
        plan_id=str(row.get("plan_id") or result.get("plan_id") or ""),
        attempt_id=str(row.get("attempt_id") or ""),
        task_id=str(row.get("task_id") or ""),
        request_id=str(row.get("request_id") or ""),
        terminal_state=str(row.get("terminal_state") or result.get("terminal_state") or ""),
        coverage=str(row.get("coverage") or result.get("coverage") or ""),
        bundle_id=str(row.get("bundle_id") or ""),
        result=result,
        created_at=str(row.get("created_at") or ""),
        notice=str(row.get("notice") or NOTICE),
    )


def verification_detail_from_result(result: dict[str, Any]) -> TaskVerificationDetail:
    return TaskVerificationDetail(
        verification_id=str(result.get("verification_id") or ""),
        plan_id=str(result.get("plan_id") or ""),
        attempt_id=str(result.get("attempt_id") or ""),
        task_id=str(result.get("task_id") or ""),
        request_id=str(result.get("request_id") or ""),
        terminal_state=str(result.get("terminal_state") or ""),
        coverage=str(result.get("coverage") or ""),
        bundle_id=str(result.get("bundle_id") or ""),
        result={k: v for k, v in result.items() if k not in {"plan", "bundle", "evidence_items", "notice"}},
        created_at=str(result.get("created_at") or ""),
        notice=str(result.get("notice") or NOTICE),
    )


def evidence_bundle_detail_from_row(row: dict[str, Any]) -> TaskVerificationEvidenceBundleDetail:
    return TaskVerificationEvidenceBundleDetail(
        bundle_id=str(row.get("bundle_id") or ""),
        verification_id=str(row.get("verification_id") or ""),
        plan_id=str(row.get("plan_id") or ""),
        attempt_id=str(row.get("attempt_id") or ""),
        fingerprint=str(row.get("fingerprint") or ""),
        bundle=dict(row.get("bundle") or {}),
        created_at=str(row.get("created_at") or ""),
        notice=NOTICE,
    )


def benchmark_run_detail_from_row(row: dict[str, Any]) -> TaskVerificationBenchmarkRunDetail:
    return TaskVerificationBenchmarkRunDetail(
        run_id=str(row.get("run_id") or ""),
        request_id=str(row.get("request_id") or ""),
        suite_id=str(row.get("suite_id") or SUITE_ID),
        suite_version=int(row.get("suite_version") or SUITE_VERSION),
        suite_fingerprint=str(row.get("suite_fingerprint") or ""),
        metrics=dict(row.get("metrics") or {}),
        adapter_versions=dict(row.get("adapter_versions") or ADAPTER_VERSIONS),
        terminal_decision=str(row.get("terminal_decision") or ""),
        created_at=str(row.get("created_at") or ""),
        notice=NOTICE,
    )


def benchmark_run_detail_from_result(result: dict[str, Any]) -> TaskVerificationBenchmarkRunDetail:
    return TaskVerificationBenchmarkRunDetail(
        run_id=str(result.get("run_id") or ""),
        request_id=str(result.get("request_id") or ""),
        suite_id=str(result.get("suite_id") or SUITE_ID),
        suite_version=int(result.get("suite_version") or SUITE_VERSION),
        suite_fingerprint=str(result.get("suite_fingerprint") or ""),
        metrics=dict(result.get("metrics") or {}),
        adapter_versions=dict(result.get("adapter_versions") or ADAPTER_VERSIONS),
        terminal_decision=str(result.get("terminal_decision") or ""),
        created_at=str(result.get("created_at") or ""),
        notice=str(result.get("notice") or NOTICE),
    )


def coverage_audit_detail_from_row(row: dict[str, Any]) -> TaskVerificationCoverageAuditDetail:
    return TaskVerificationCoverageAuditDetail(
        audit_id=str(row.get("audit_id") or ""),
        request_id=str(row.get("request_id") or ""),
        audit=dict(row.get("audit") or {}),
        terminal_decision=str(row.get("terminal_decision") or ""),
        created_at=str(row.get("created_at") or ""),
        notice=NOTICE,
    )


def coverage_audit_detail_from_result(result: dict[str, Any]) -> TaskVerificationCoverageAuditDetail:
    return TaskVerificationCoverageAuditDetail(
        audit_id=str(result.get("audit_id") or ""),
        request_id=str(result.get("request_id") or ""),
        audit=dict(result.get("audit") or {}),
        terminal_decision=str(result.get("terminal_decision") or ""),
        created_at=str(result.get("created_at") or ""),
        notice=str(result.get("notice") or NOTICE),
    )


def research_line_status_from_row(row: dict[str, Any]) -> TaskVerificationResearchLineStatus:
    return TaskVerificationResearchLineStatus(
        record_id=str(row.get("record_id") or ""),
        status=str(row.get("status") or RESEARCH_LINE_STATUS),
        line=str(row.get("line") or ""),
        superseded_by=str(row.get("superseded_by") or ""),
        historical_evidence_immutable=bool(row.get("historical_evidence_immutable", True)),
        note=str(row.get("note") or ""),
        created_at=str(row.get("created_at") or ""),
        notice=NOTICE,
    )
