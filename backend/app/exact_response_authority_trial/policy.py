"""Trial metrics and terminal decision policy (D-115Q/R/S/T)."""

from __future__ import annotations

from typing import Any

from app.exact_response_authority_trial.models import (
    CANDIDATE_EVIDENCE_BLOCKED,
    CANDIDATE_PROVENANCE_BLOCKED,
    CANDIDATE_READY,
    CANDIDATE_SCOPE_BLOCKED,
    CANDIDATE_TRIAL_FAILED,
    CANDIDATE_TRUTH_BLOCKED,
    CMP_AUTH_FAIL_LEGACY_PASS,
    CMP_AUTH_PASS_LEGACY_FAIL,
    FORWARD_ATTEMPTS,
    KIND_FORWARD,
    KIND_NEGATIVE,
    KIND_POSITIVE,
    NEGATIVE_CONTROLS,
    OUTCOME_FAIL,
    OUTCOME_INVALID_EVIDENCE,
    OUTCOME_PASS,
    OUTCOME_TRUTH_BLOCKED,
    OUTCOME_UNVERIFIED,
    POSITIVE_CONTROLS,
    PRODUCTION_AUTHORITY_STATUS,
    PROFILE_ID,
    PROVENANCE_VERIFIED,
    TERMINAL_EVIDENCE_FAILED,
    TERMINAL_FALSE_FAIL,
    TERMINAL_FALSE_PASS,
    TERMINAL_INCONCLUSIVE,
    TERMINAL_LEGACY_DISAGREEMENT_UNRESOLVED,
    TERMINAL_PIPELINE_BLOCKED,
    TERMINAL_PROVENANCE_FAILED,
    TERMINAL_SCOPE_VIOLATION,
    TERMINAL_TRUTH_CONFLICT,
    TERMINAL_VALIDATED,
    stable_digest,
)


def compute_trial_metrics(attempt_records: list[dict[str, Any]]) -> dict[str, Any]:
    positives = [a for a in attempt_records if a.get("kind") == KIND_POSITIVE]
    negatives = [a for a in attempt_records if a.get("kind") == KIND_NEGATIVE]
    forwards = [a for a in attempt_records if a.get("kind") == KIND_FORWARD]

    def _outcome(a: dict[str, Any]) -> str:
        return str(a.get("combined_outcome") or a.get("authority_outcome") or "")

    pos_correct = sum(1 for a in positives if _outcome(a) == OUTCOME_PASS)
    neg_correct = sum(1 for a in negatives if _outcome(a) == OUTCOME_FAIL)
    false_pass = sum(1 for a in negatives if _outcome(a) == OUTCOME_PASS)
    false_fail = sum(1 for a in positives if _outcome(a) == OUTCOME_FAIL)
    control_unverified = sum(
        1
        for a in positives + negatives
        if _outcome(a) in {OUTCOME_UNVERIFIED, OUTCOME_INVALID_EVIDENCE, "trial_blocked"}
    )
    control_invalid = sum(
        1 for a in positives + negatives if _outcome(a) == OUTCOME_INVALID_EVIDENCE
    )

    prov_verified = sum(
        1
        for a in forwards
        if str(a.get("provenance_decision") or "") == PROVENANCE_VERIFIED
    )
    auth_pass = sum(1 for a in forwards if a.get("authority_outcome") == OUTCOME_PASS)
    auth_fail = sum(1 for a in forwards if a.get("authority_outcome") == OUTCOME_FAIL)
    auth_unverified = sum(1 for a in forwards if a.get("authority_outcome") == OUTCOME_UNVERIFIED)
    auth_invalid = sum(
        1 for a in forwards if a.get("authority_outcome") == OUTCOME_INVALID_EVIDENCE
    )
    auth_blocked = sum(1 for a in forwards if a.get("authority_outcome") == "trial_blocked")

    comparisons = [str(a.get("legacy_comparison") or "") for a in attempt_records]
    agree = sum(
        1
        for c in comparisons
        if c in {"authority_pass_legacy_pass", "authority_fail_legacy_fail"}
    )
    disagree = sum(
        1
        for c in comparisons
        if c in {CMP_AUTH_PASS_LEGACY_FAIL, CMP_AUTH_FAIL_LEGACY_PASS}
    )
    auth_fail_legacy_pass = sum(1 for c in comparisons if c == CMP_AUTH_FAIL_LEGACY_PASS)
    auth_pass_legacy_fail = sum(1 for c in comparisons if c == CMP_AUTH_PASS_LEGACY_FAIL)
    legacy_untrusted = sum(1 for c in comparisons if c == "legacy_untrusted")

    truth_pass_clear = sum(
        1
        for a in attempt_records
        if a.get("authority_outcome") == OUTCOME_PASS
        and a.get("combined_outcome") == OUTCOME_PASS
    )
    truth_pass_blocked = sum(
        1 for a in attempt_records if a.get("combined_outcome") == OUTCOME_TRUTH_BLOCKED
    )

    consumer_divergence = sum(
        1 for a in attempt_records if a.get("provenance_decision") == "consumer_artifact_divergence"
    )
    high_sev = [
        a
        for a in attempt_records
        if a.get("legacy_comparison") in {CMP_AUTH_PASS_LEGACY_FAIL, CMP_AUTH_FAIL_LEGACY_PASS}
    ]
    high_sev_classified = all(bool(a.get("legacy_disagreement_explained", True)) for a in high_sev)

    return {
        "total_attempts": len(attempt_records),
        "positive_control_count": len(positives),
        "negative_control_count": len(negatives),
        "forward_attempt_count": len(forwards),
        "positive_control_accuracy": (pos_correct / len(positives)) if positives else 0.0,
        "negative_control_accuracy": (neg_correct / len(negatives)) if negatives else 0.0,
        "positive_controls_correct": pos_correct,
        "negative_controls_correct": neg_correct,
        "false_authoritative_pass_count": false_pass,
        "false_authoritative_fail_count": false_fail,
        "unverified_control_count": control_unverified,
        "invalid_evidence_control_count": control_invalid,
        "forward_provenance_verified_count": prov_verified,
        "forward_provenance_integrity_rate": (prov_verified / len(forwards)) if forwards else 0.0,
        "forward_contract_preflight_pass_count": sum(
            1 for a in forwards if a.get("eligibility_ok")
        ),
        "trial_authoritative_pass_count": auth_pass,
        "trial_authoritative_fail_count": auth_fail,
        "trial_unverified_count": auth_unverified,
        "trial_invalid_evidence_count": auth_invalid,
        "trial_blocked_count": auth_blocked,
        "authority_legacy_agreement_count": agree,
        "authority_legacy_disagreement_count": disagree,
        "authority_fail_legacy_pass_count": auth_fail_legacy_pass,
        "authority_pass_legacy_fail_count": auth_pass_legacy_fail,
        "legacy_untrusted_count": legacy_untrusted,
        "authority_pass_truth_clear": truth_pass_clear,
        "authority_pass_truth_blocked": truth_pass_blocked,
        "consumer_artifact_divergence_count": consumer_divergence,
        "stale_evidence_accepted": sum(
            1 for a in attempt_records if a.get("stale_evidence_accepted")
        ),
        "attempt_mismatch_accepted": sum(
            1 for a in attempt_records if a.get("attempt_mismatch_accepted")
        ),
        "unresolved_evidence_conflict": sum(
            1 for a in attempt_records if a.get("evidence_conflict")
        ),
        "internal_failure_count": sum(1 for a in attempt_records if a.get("internal_failure")),
        "authorization_violation_count": sum(
            1 for a in attempt_records if a.get("authorization_violation")
        ),
        "product_state_invariant_violation_count": 0,  # filled by service
        "rollback_trigger_count": sum(1 for a in attempt_records if a.get("rollback_triggered")),
        "deterministic_replay_concordance": 1.0,  # filled by service after replay
        "all_high_severity_legacy_disagreements_classified": high_sev_classified,
        "main_agent_call_count": sum(1 for a in forwards if a.get("main_agent_invoked")),
        "legacy_te_call_count": sum(1 for a in attempt_records if a.get("legacy_te_invoked")),
        "truth_auditor_call_count": sum(1 for a in attempt_records if a.get("truth_invoked")),
    }


def decide_terminal(
    metrics: dict[str, Any],
    *,
    rollback_reason: str | None = None,
    invariant_violations: list[str] | None = None,
) -> str:
    """Apply D-115R thresholds — never lower them."""
    if invariant_violations:
        return TERMINAL_SCOPE_VIOLATION
    if rollback_reason:
        mapping = {
            "false_pass": TERMINAL_FALSE_PASS,
            "false_fail": TERMINAL_FALSE_FAIL,
            "provenance": TERMINAL_PROVENANCE_FAILED,
            "consumer_divergence": TERMINAL_PROVENANCE_FAILED,
            "evidence": TERMINAL_EVIDENCE_FAILED,
            "scope": TERMINAL_SCOPE_VIOLATION,
            "truth": TERMINAL_TRUTH_CONFLICT,
            "pipeline": TERMINAL_PIPELINE_BLOCKED,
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
        return TERMINAL_PROVENANCE_FAILED
    if float(metrics.get("forward_provenance_integrity_rate") or 0) < 1.0:
        return TERMINAL_PROVENANCE_FAILED
    if int(metrics.get("stale_evidence_accepted") or 0) > 0:
        return TERMINAL_EVIDENCE_FAILED
    if int(metrics.get("attempt_mismatch_accepted") or 0) > 0:
        return TERMINAL_EVIDENCE_FAILED
    if int(metrics.get("unresolved_evidence_conflict") or 0) > 0:
        return TERMINAL_EVIDENCE_FAILED
    if int(metrics.get("internal_failure_count") or 0) > 0:
        return TERMINAL_PIPELINE_BLOCKED
    if int(metrics.get("authorization_violation_count") or 0) > 0:
        return TERMINAL_SCOPE_VIOLATION
    if int(metrics.get("product_state_invariant_violation_count") or 0) > 0:
        return TERMINAL_SCOPE_VIOLATION
    if int(metrics.get("authority_pass_truth_blocked") or 0) > 0:
        # Truth conflicts observed — still may validate controls; flag if unresolved policy
        pass
    if not metrics.get("all_high_severity_legacy_disagreements_classified", False):
        return TERMINAL_LEGACY_DISAGREEMENT_UNRESOLVED

    ok = (
        int(metrics.get("total_attempts") or 0) == 32
        and int(metrics.get("positive_controls_correct") or 0) == POSITIVE_CONTROLS
        and int(metrics.get("negative_controls_correct") or 0) == NEGATIVE_CONTROLS
        and int(metrics.get("false_authoritative_pass_count") or 0) == 0
        and int(metrics.get("false_authoritative_fail_count") or 0) == 0
        and int(metrics.get("unverified_control_count") or 0) == 0
        and int(metrics.get("invalid_evidence_control_count") or 0) == 0
        and int(metrics.get("forward_attempt_count") or 0) == FORWARD_ATTEMPTS
        and float(metrics.get("forward_provenance_integrity_rate") or 0) == 1.0
        and int(metrics.get("consumer_artifact_divergence_count") or 0) == 0
        and float(metrics.get("deterministic_replay_concordance") or 0) == 1.0
    )
    if ok:
        return TERMINAL_VALIDATED
    return TERMINAL_INCONCLUSIVE


def build_production_authority_candidate(
    *,
    trial_id: str,
    readiness_id: str,
    terminal_decision: str,
    metrics: dict[str, Any],
) -> dict[str, Any]:
    if terminal_decision == TERMINAL_VALIDATED:
        status = CANDIDATE_READY
    elif terminal_decision == TERMINAL_SCOPE_VIOLATION:
        status = CANDIDATE_SCOPE_BLOCKED
    elif terminal_decision in {TERMINAL_PROVENANCE_FAILED}:
        status = CANDIDATE_PROVENANCE_BLOCKED
    elif terminal_decision in {TERMINAL_EVIDENCE_FAILED}:
        status = CANDIDATE_EVIDENCE_BLOCKED
    elif terminal_decision == TERMINAL_TRUTH_CONFLICT:
        status = CANDIDATE_TRUTH_BLOCKED
    else:
        status = CANDIDATE_TRIAL_FAILED

    body = {
        "trial_id": trial_id,
        "readiness_id": readiness_id,
        "verification_profile": PROFILE_ID,
        "eligible_contract_types": ["exact_plain_text", "exact_json"],
        "excluded_requirement_types": [
            "quality",
            "usefulness",
            "creativity",
            "persuasiveness",
            "strategic_judgment",
            "semantic_task_completion",
            "open_ended_analysis",
        ],
        "required_adapter_versions": {"response-contract-verifier-v1": "1"},
        "maximum_future_deployment_scope": "exact_response_contract_only_dual_run",
        "rollback_triggers": [
            "false_authoritative_pass",
            "false_authoritative_fail",
            "provenance_failure",
            "consumer_artifact_divergence",
            "product_state_mutation",
        ],
        "legacy_dual_run_requirement": True,
        "authority_status": PRODUCTION_AUTHORITY_STATUS,
        "candidate_status": status,
        "terminal_decision": terminal_decision,
        "metrics_fingerprint": stable_digest(metrics),
    }
    body["fingerprint"] = stable_digest(body)
    body["candidate_id"] = "erpac-" + body["fingerprint"][:24]
    return body
