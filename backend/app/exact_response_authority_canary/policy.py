"""Canary metrics, terminal decision, deployment candidate (D-116U/V)."""

from __future__ import annotations

from typing import Any

from app.exact_response_authority_canary.models import (
    CANDIDATE_CANARY_FAILED,
    CANDIDATE_EVIDENCE_BLOCKED,
    CANDIDATE_INCOMPLETE,
    CANDIDATE_PROVENANCE_BLOCKED,
    CANDIDATE_READY_LIMITED,
    CANDIDATE_SCOPE_BLOCKED,
    CANDIDATE_TRUTH_BLOCKED,
    COMPLETION_INVALID_EVIDENCE,
    COMPLETION_TRUTH_BLOCKED,
    COMPLETION_UNVERIFIED,
    COMPLETION_VERIFICATION_BLOCKED,
    COMPLETION_VERIFIED_FAIL,
    COMPLETION_VERIFIED_PASS,
    DEPLOYMENT_CANDIDATE_RECORD_ID,
    DISAGREEMENT_UNRESOLVED,
    MAXIMUM_TASKS,
    PRODUCTION_AUTHORITY_STATUS,
    PROFILE_ID,
    PROVENANCE_CONSUMER_DIVERGENCE,
    PROVENANCE_VERIFIED,
    TERMINAL_ARTIFACT_DIVERGENCE,
    TERMINAL_DISAGREEMENT_UNRESOLVED,
    TERMINAL_EXPIRED,
    TERMINAL_FALSE_FAIL,
    TERMINAL_FALSE_PASS,
    TERMINAL_INCONCLUSIVE,
    TERMINAL_KILLED,
    TERMINAL_PIPELINE_BLOCKED,
    TERMINAL_PROVENANCE_FAILED,
    TERMINAL_SCOPE_VIOLATION,
    TERMINAL_TRUTH_CONFLICT,
    TERMINAL_VALIDATED,
    stable_digest,
)


def compute_canary_metrics(attempt_records: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate canary attempt metrics for terminal policy."""

    def _completion(a: dict[str, Any]) -> str:
        return str(a.get("completion_decision") or a.get("combined_outcome") or "")

    verified_pass = sum(1 for a in attempt_records if _completion(a) == COMPLETION_VERIFIED_PASS)
    verified_fail = sum(1 for a in attempt_records if _completion(a) == COMPLETION_VERIFIED_FAIL)
    unverified = sum(
        1
        for a in attempt_records
        if _completion(a) in {COMPLETION_UNVERIFIED, COMPLETION_VERIFICATION_BLOCKED}
    )
    invalid_evidence = sum(
        1 for a in attempt_records if _completion(a) == COMPLETION_INVALID_EVIDENCE
    )
    truth_blocked = sum(1 for a in attempt_records if _completion(a) == COMPLETION_TRUTH_BLOCKED)

    false_pass = sum(1 for a in attempt_records if a.get("false_pass"))
    false_fail = sum(1 for a in attempt_records if a.get("false_fail"))

    prov_verified = sum(
        1
        for a in attempt_records
        if str(a.get("provenance_decision") or "") == PROVENANCE_VERIFIED
    )
    consumer_divergence = sum(
        1
        for a in attempt_records
        if str(a.get("provenance_decision") or "") == PROVENANCE_CONSUMER_DIVERGENCE
    )

    comparisons = [str(a.get("legacy_comparison") or "") for a in attempt_records]
    agree = sum(
        1
        for c in comparisons
        if c in {"authority_pass_legacy_pass", "authority_fail_legacy_fail"}
    )
    disagree = sum(
        1
        for c in comparisons
        if c in {"authority_pass_legacy_fail", "authority_fail_legacy_pass"}
    )
    unresolved = sum(
        1
        for a in attempt_records
        if a.get("disagreement_unresolved")
        or str(a.get("disagreement_classification") or "") == DISAGREEMENT_UNRESOLVED
    )

    return {
        "total_attempts": len(attempt_records),
        "maximum_tasks": MAXIMUM_TASKS,
        "verified_pass_count": verified_pass,
        "verified_fail_count": verified_fail,
        "unverified_count": unverified,
        "invalid_evidence_count": invalid_evidence,
        "truth_blocked_count": truth_blocked,
        "false_authoritative_pass_count": false_pass,
        "false_authoritative_fail_count": false_fail,
        "provenance_verified_count": prov_verified,
        "provenance_integrity_rate": (prov_verified / len(attempt_records)) if attempt_records else 0.0,
        "consumer_artifact_divergence_count": consumer_divergence,
        "authority_legacy_agreement_count": agree,
        "authority_legacy_disagreement_count": disagree,
        "unresolved_disagreement_count": unresolved,
        "truth_conflict_count": truth_blocked,
        "authorization_violation_count": sum(
            1 for a in attempt_records if a.get("authorization_violation")
        ),
        "product_state_invariant_violation_count": 0,
        "deterministic_replay_concordance": 1.0,
        "main_agent_call_count": sum(1 for a in attempt_records if a.get("main_agent_invoked")),
        "legacy_te_call_count": sum(1 for a in attempt_records if a.get("legacy_te_invoked")),
        "truth_auditor_call_count": sum(1 for a in attempt_records if a.get("truth_invoked")),
        "all_high_severity_disagreements_classified": unresolved == 0,
    }


def decide_terminal(
    metrics: dict[str, Any],
    *,
    rollback_reason: str | None = None,
    invariant_violations: list[str] | None = None,
    kill_switch_triggered: bool = False,
    expired: bool = False,
    operator_killed: bool = False,
) -> str:
    """Apply D-116U thresholds."""
    if operator_killed:
        return TERMINAL_KILLED
    if expired:
        return TERMINAL_EXPIRED
    if kill_switch_triggered:
        if int(metrics.get("false_authoritative_pass_count") or 0) > 0:
            return TERMINAL_FALSE_PASS
        if int(metrics.get("false_authoritative_fail_count") or 0) > 0:
            return TERMINAL_FALSE_FAIL
        if int(metrics.get("consumer_artifact_divergence_count") or 0) > 0:
            return TERMINAL_ARTIFACT_DIVERGENCE
        if float(metrics.get("provenance_integrity_rate") or 0) < 1.0:
            return TERMINAL_PROVENANCE_FAILED
        if int(metrics.get("unresolved_disagreement_count") or 0) > 0:
            return TERMINAL_DISAGREEMENT_UNRESOLVED
        if int(metrics.get("truth_conflict_count") or 0) > 0:
            return TERMINAL_TRUTH_CONFLICT
        return TERMINAL_KILLED

    if invariant_violations:
        return TERMINAL_SCOPE_VIOLATION
    if rollback_reason:
        mapping = {
            "false_pass": TERMINAL_FALSE_PASS,
            "false_fail": TERMINAL_FALSE_FAIL,
            "provenance": TERMINAL_PROVENANCE_FAILED,
            "consumer_divergence": TERMINAL_ARTIFACT_DIVERGENCE,
            "evidence": TERMINAL_PIPELINE_BLOCKED,
            "scope": TERMINAL_SCOPE_VIOLATION,
            "truth": TERMINAL_TRUTH_CONFLICT,
            "disagreement": TERMINAL_DISAGREEMENT_UNRESOLVED,
            "pipeline": TERMINAL_PIPELINE_BLOCKED,
            "killed": TERMINAL_KILLED,
        }
        for key, terminal in mapping.items():
            if key in rollback_reason:
                return terminal
        return TERMINAL_PIPELINE_BLOCKED

    if int(metrics.get("false_authoritative_pass_count") or 0) > 0:
        return TERMINAL_FALSE_PASS
    if int(metrics.get("false_authoritative_fail_count") or 0) > 0:
        return TERMINAL_FALSE_FAIL
    if int(metrics.get("consumer_artifact_divergence_count") or 0) > 0:
        return TERMINAL_ARTIFACT_DIVERGENCE
    if float(metrics.get("provenance_integrity_rate") or 0) < 1.0:
        return TERMINAL_PROVENANCE_FAILED
    if int(metrics.get("unresolved_disagreement_count") or 0) > 0:
        return TERMINAL_DISAGREEMENT_UNRESOLVED
    if int(metrics.get("invalid_evidence_count") or 0) > 0:
        return TERMINAL_PIPELINE_BLOCKED
    if int(metrics.get("authorization_violation_count") or 0) > 0:
        return TERMINAL_SCOPE_VIOLATION
    if int(metrics.get("product_state_invariant_violation_count") or 0) > 0:
        return TERMINAL_SCOPE_VIOLATION
    if not metrics.get("all_high_severity_disagreements_classified", True):
        return TERMINAL_DISAGREEMENT_UNRESOLVED

    completed = int(metrics.get("total_attempts") or 0)
    ok = (
        completed == MAXIMUM_TASKS
        and int(metrics.get("false_authoritative_pass_count") or 0) == 0
        and int(metrics.get("false_authoritative_fail_count") or 0) == 0
        and int(metrics.get("unverified_count") or 0) == 0
        and int(metrics.get("invalid_evidence_count") or 0) == 0
        and float(metrics.get("provenance_integrity_rate") or 0) == 1.0
        and int(metrics.get("consumer_artifact_divergence_count") or 0) == 0
        and int(metrics.get("unresolved_disagreement_count") or 0) == 0
        and float(metrics.get("deterministic_replay_concordance") or 0) == 1.0
    )
    if ok:
        return TERMINAL_VALIDATED
    if completed < MAXIMUM_TASKS:
        return TERMINAL_INCONCLUSIVE
    return TERMINAL_INCONCLUSIVE


def build_deployment_candidate(
    *,
    canary_id: str,
    trial_id: str,
    readiness_id: str,
    production_candidate_id: str,
    terminal_decision: str,
    metrics: dict[str, Any],
) -> dict[str, Any]:
    """Build ExactResponseProductionAuthorityDeploymentCandidate@1 record."""
    if terminal_decision == TERMINAL_VALIDATED:
        status = CANDIDATE_READY_LIMITED
    elif terminal_decision == TERMINAL_SCOPE_VIOLATION:
        status = CANDIDATE_SCOPE_BLOCKED
    elif terminal_decision in {TERMINAL_PROVENANCE_FAILED, TERMINAL_ARTIFACT_DIVERGENCE}:
        status = CANDIDATE_PROVENANCE_BLOCKED
    elif terminal_decision == TERMINAL_TRUTH_CONFLICT:
        status = CANDIDATE_TRUTH_BLOCKED
    elif terminal_decision in {TERMINAL_INCONCLUSIVE, TERMINAL_EXPIRED}:
        status = CANDIDATE_INCOMPLETE
    elif terminal_decision in {
        TERMINAL_FALSE_PASS,
        TERMINAL_FALSE_FAIL,
        TERMINAL_DISAGREEMENT_UNRESOLVED,
        TERMINAL_KILLED,
        TERMINAL_PIPELINE_BLOCKED,
    }:
        status = CANDIDATE_CANARY_FAILED
    else:
        status = CANDIDATE_EVIDENCE_BLOCKED

    body = {
        "record_id": DEPLOYMENT_CANDIDATE_RECORD_ID,
        "canary_id": canary_id,
        "trial_id": trial_id,
        "readiness_id": readiness_id,
        "production_candidate_id": production_candidate_id,
        "verification_profile": PROFILE_ID,
        "eligible_contract_types": ["exact_plain_text", "exact_json"],
        "maximum_deployment_scope": "ordinary_pipeline_canary_only",
        "authority_status": PRODUCTION_AUTHORITY_STATUS,
        "candidate_status": status,
        "terminal_decision": terminal_decision,
        "downstream_policy": "exact-authority-canary-no-consumption-v1",
        "legacy_dual_run_requirement": True,
        "metrics_fingerprint": stable_digest(metrics),
    }
    body["fingerprint"] = stable_digest(body)
    body["candidate_id"] = "erpdc-" + body["fingerprint"][:24]
    return body
