"""Task verification aggregation service (D-112)."""

from __future__ import annotations

from typing import Any

from app.task_verification.evidence import is_evidence_fresh
from app.task_verification.models import (
    CRITICAL,
    FULLY_VERIFIABLE,
    INSUFFICIENT,
    INVALID,
    INVALID_EVIDENCE,
    NOT_AUTOMATICALLY_VERIFIABLE,
    OPTIONAL,
    PARTIALLY_VERIFIABLE,
    REQUIRED,
    SUPPORTS_FAIL,
    SUPPORTS_PASS,
    UNVERIFIED,
    VERIFICATION_BLOCKED,
    VERIFIED_FAIL,
    VERIFIED_PASS,
    stable_digest,
)

AGGREGATION_SERVICE_VERSION = "task-verification-aggregation-v1"


def classify_coverage(plan: dict[str, Any]) -> str:
    if not plan.get("plan_valid", True):
        return "verification_blocked"
    requirements = list(plan.get("requirements") or [])
    unsupported = list(plan.get("unsupported_requirements") or [])
    if not requirements:
        return NOT_AUTOMATICALLY_VERIFIABLE if unsupported else "verification_blocked"

    auto_modes = {
        "response_contract",
        "artifact_presence",
        "artifact_content",
        "file_diff",
        "schema_validation",
        "test_execution",
        "command_exit",
        "api_probe",
        "database_query",
        "static_analysis",
        "evidence_grounding",
    }
    auto = [r for r in requirements if r.get("verification_mode") in auto_modes]
    manual = [r for r in requirements if r.get("verification_mode") in {"manual_only", "unsupported"}]
    critical_manual = [
        r for r in requirements if str(r.get("criticality")) in {CRITICAL, REQUIRED} and r.get("verification_mode") in {"manual_only", "unsupported"}
    ]

    if critical_manual or (unsupported and not auto):
        if auto:
            return PARTIALLY_VERIFIABLE
        return NOT_AUTOMATICALLY_VERIFIABLE
    if manual or unsupported:
        return PARTIALLY_VERIFIABLE
    return FULLY_VERIFIABLE


def _index_evidence(evidence_items: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    by_req: dict[str, list[dict[str, Any]]] = {}
    for ev in evidence_items:
        rid = str(ev.get("requirement_id") or "")
        by_req.setdefault(rid, []).append(ev)
    return by_req


def _accept_evidence(ev: dict[str, Any], context: dict[str, Any], *, for_pass: bool) -> tuple[bool, str | None]:
    if ev.get("status") == INVALID:
        return False, "invalid_status"
    if str(ev.get("attempt_id") or "") != str(context.get("attempt_id") or ""):
        return False, "attempt_mismatch"
    if for_pass and not is_evidence_fresh(ev, context):
        return False, "stale_evidence"
    # Stale negative cannot auto-fail new attempt
    if not for_pass and ev.get("status") == SUPPORTS_FAIL and not is_evidence_fresh(ev, context):
        return False, "stale_negative_ignored"
    return True, None


def aggregate_verification(
    *,
    plan: dict[str, Any],
    evidence_items: list[dict[str, Any]],
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """task_verification_aggregation_service — fail-closed terminal state selection."""
    ctx = context or {}
    reasons: list[str] = []

    if not plan.get("plan_valid", True):
        return _result(VERIFICATION_BLOCKED, ["invalid_plan"], plan, evidence_items, ctx)

    requirements = list(plan.get("requirements") or [])
    unsupported = list(plan.get("unsupported_requirements") or [])
    by_req = _index_evidence(evidence_items)

    if not requirements:
        if unsupported:
            return _result(UNVERIFIED, ["no_automatic_requirements"], plan, evidence_items, ctx)
        return _result(UNVERIFIED, ["empty_requirement_set"], plan, evidence_items, ctx)

    # Truth Auditor alone cannot prove completion
    if ctx.get("truth_auditor_only_evidence") and not any(
        r.get("verification_mode") != "evidence_grounding" for r in requirements
    ):
        return _result(UNVERIFIED, ["truth_auditor_alone_insufficient"], plan, evidence_items, ctx)

    for req in requirements:
        crit = str(req.get("criticality") or REQUIRED)
        if crit == OPTIONAL:
            continue
        rid = str(req.get("requirement_id") or "")
        items = by_req.get(rid) or []
        mode = str(req.get("verification_mode") or "")
        if mode in {"manual_only", "unsupported"} and crit in {CRITICAL, REQUIRED}:
            return _result(UNVERIFIED, [f"unverifiable_requirement:{rid}"], plan, evidence_items, ctx)

        # Missing proof → unverified (not a manufactured fail/pass).
        if not items:
            return _result(UNVERIFIED, [f"missing_evidence:{rid}"], plan, evidence_items, ctx)

        accepted_pass: list[dict[str, Any]] = []
        accepted_fail: list[dict[str, Any]] = []
        blocked_only = True
        for ev in items:
            if ev.get("status") == INVALID:
                return _result(INVALID_EVIDENCE, [f"invalid_evidence:{rid}"], plan, evidence_items, ctx)
            if ev.get("status") != "blocked":
                blocked_only = False
            ok_pass, reason = _accept_evidence(ev, ctx, for_pass=True)
            ok_fail, _ = _accept_evidence(ev, ctx, for_pass=False)
            if ev.get("status") == SUPPORTS_PASS and ok_pass:
                accepted_pass.append(ev)
            elif ev.get("status") == SUPPORTS_FAIL and ok_fail:
                accepted_fail.append(ev)
            elif ev.get("status") == SUPPORTS_PASS and reason in {"stale_evidence", "attempt_mismatch"}:
                return _result(INVALID_EVIDENCE, [f"{reason}:{rid}"], plan, evidence_items, ctx)

        if blocked_only and items:
            return _result(VERIFICATION_BLOCKED, [f"adapter_blocked:{rid}"], plan, evidence_items, ctx)

        if accepted_pass and accepted_fail:
            return _result(INVALID_EVIDENCE, [f"conflicting_evidence:{rid}"], plan, evidence_items, ctx)

        if crit in {CRITICAL, REQUIRED} and not accepted_pass and not accepted_fail:
            if any(ev.get("status") == INSUFFICIENT for ev in items):
                return _result(UNVERIFIED, [f"insufficient_evidence:{rid}"], plan, evidence_items, ctx)
            return _result(UNVERIFIED, [f"insufficient_evidence:{rid}"], plan, evidence_items, ctx)

    # Any accepted supports_fail for critical/required
    for req in requirements:
        crit = str(req.get("criticality") or REQUIRED)
        if crit == OPTIONAL:
            continue
        rid = str(req.get("requirement_id") or "")
        for ev in by_req.get(rid) or []:
            ok_fail, _ = _accept_evidence(ev, ctx, for_pass=False)
            if ev.get("status") == SUPPORTS_FAIL and ok_fail:
                return _result(VERIFIED_FAIL, [f"supports_fail:{rid}"], plan, evidence_items, ctx)

    # All critical+required have accepted supports_pass
    for req in requirements:
        crit = str(req.get("criticality") or REQUIRED)
        if crit not in {CRITICAL, REQUIRED}:
            continue
        rid = str(req.get("requirement_id") or "")
        mode = str(req.get("verification_mode") or "")
        if mode in {"manual_only", "unsupported"}:
            return _result(UNVERIFIED, [f"manual_requirement:{rid}"], plan, evidence_items, ctx)
        has_pass = any(
            ev.get("status") == SUPPORTS_PASS and _accept_evidence(ev, ctx, for_pass=True)[0]
            for ev in (by_req.get(rid) or [])
        )
        if not has_pass:
            return _result(UNVERIFIED, [f"missing_pass:{rid}"], plan, evidence_items, ctx)

    reasons.append("all_critical_required_pass")
    return _result(VERIFIED_PASS, reasons, plan, evidence_items, ctx)


def _result(
    terminal: str,
    reasons: list[str],
    plan: dict[str, Any],
    evidence_items: list[dict[str, Any]],
    ctx: dict[str, Any],
) -> dict[str, Any]:
    return {
        "aggregation_id": "tva-" + stable_digest({"terminal": terminal, "plan_id": plan.get("plan_id"), "reasons": reasons})[:24],
        "aggregation_service_version": AGGREGATION_SERVICE_VERSION,
        "terminal_state": terminal,
        "reasons": reasons,
        "plan_id": plan.get("plan_id"),
        "coverage": classify_coverage(plan),
        "attempt_id": ctx.get("attempt_id"),
        "evidence_ids": [str(e.get("evidence_id") or "") for e in evidence_items],
    }
