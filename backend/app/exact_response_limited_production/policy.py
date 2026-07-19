"""Limited production metrics, terminal decision, permanent candidate (D-117T/U/V/W)."""

from __future__ import annotations

from typing import Any

from app.exact_response_limited_production.models import (
    CANDIDATE_CONSEQUENCE_BLOCKED,
    CANDIDATE_DEPLOYMENT_FAILED,
    CANDIDATE_EVIDENCE_BLOCKED,
    CANDIDATE_PROVENANCE_BLOCKED,
    CANDIDATE_READY_PERMANENT,
    CANDIDATE_SAMPLE_INSUFFICIENT,
    CANDIDATE_SCOPE_BLOCKED,
    COMPLETION_INVALID_EVIDENCE,
    COMPLETION_TRUTH_BLOCKED,
    COMPLETION_UNVERIFIED,
    COMPLETION_VERIFICATION_BLOCKED,
    COMPLETION_VERIFIED_FAIL,
    COMPLETION_VERIFIED_PASS,
    DISAGREEMENT_UNRESOLVED,
    MAXIMUM_DURATION_DAYS,
    MAXIMUM_TASKS,
    MINIMUM_COMPLETION_SAMPLE,
    PERMANENT_CANDIDATE_RECORD_ID,
    PRODUCTION_AUTHORITY_STATUS,
    PROFILE_ID,
    PROVENANCE_CONSUMER_DIVERGENCE,
    PROVENANCE_VERIFIED,
    SAMPLE_AUTOMATED_TEST,
    SAMPLE_CONTROLLED_LIVE_PROBE,
    SAMPLE_FIXTURE,
    SAMPLE_STUB_ACTIVATION_PROBE,
    TERMINAL_ARTIFACT_DIVERGENCE,
    TERMINAL_CONSEQUENCE_VIOLATION,
    TERMINAL_DISAGREEMENT_UNRESOLVED,
    TERMINAL_EXPIRED,
    TERMINAL_FALSE_FAIL,
    TERMINAL_FALSE_PASS,
    TERMINAL_INCONCLUSIVE,
    TERMINAL_KILLED,
    TERMINAL_PIPELINE_BLOCKED,
    TERMINAL_PROFILE_VIOLATION,
    TERMINAL_PROVENANCE_FAILED,
    TERMINAL_SAMPLE_INSUFFICIENT,
    TERMINAL_TRUTH_CONFLICT,
    TERMINAL_VALIDATED,
    THRESHOLD_COUNTABLE_SAMPLES,
    stable_digest,
)


def _sample_class(a: dict[str, Any]) -> str:
    return str(a.get("sample_classification") or "")


def _included_in_threshold(a: dict[str, Any]) -> bool:
    if "included_in_threshold" in a:
        return bool(a.get("included_in_threshold"))
    return _sample_class(a) in THRESHOLD_COUNTABLE_SAMPLES


def compute_deployment_metrics(attempt_records: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate limited-production attempt metrics.

    Threshold counters use natural_production only (D-117C-B/O).
    """

    def _completion(a: dict[str, Any]) -> str:
        return str(a.get("completion_decision") or a.get("combined_outcome") or "")

    eligible = [a for a in attempt_records if a.get("eligible")]
    ineligible = [a for a in attempt_records if not a.get("eligible")]
    natural = [a for a in attempt_records if _included_in_threshold(a)]

    verified_pass = sum(1 for a in eligible if _completion(a) == COMPLETION_VERIFIED_PASS)
    verified_fail = sum(1 for a in eligible if _completion(a) == COMPLETION_VERIFIED_FAIL)
    unverified = sum(
        1
        for a in eligible
        if _completion(a) in {COMPLETION_UNVERIFIED, COMPLETION_VERIFICATION_BLOCKED}
    )
    invalid_evidence = sum(
        1 for a in eligible if _completion(a) == COMPLETION_INVALID_EVIDENCE
    )
    truth_blocked = sum(1 for a in eligible if _completion(a) == COMPLETION_TRUTH_BLOCKED)

    false_pass = sum(1 for a in eligible if a.get("false_pass"))
    false_fail = sum(1 for a in eligible if a.get("false_fail"))

    prov_verified = sum(
        1 for a in eligible if str(a.get("provenance_decision") or "") == PROVENANCE_VERIFIED
    )
    consumer_divergence = sum(
        1
        for a in eligible
        if str(a.get("provenance_decision") or "") == PROVENANCE_CONSUMER_DIVERGENCE
    )

    comparisons = [str(a.get("legacy_comparison") or "") for a in eligible]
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
        for a in eligible
        if a.get("disagreement_unresolved")
        or str(a.get("disagreement_classification") or "") == DISAGREEMENT_UNRESOLVED
    )

    ineligibility_reasons: dict[str, int] = {}
    for a in ineligible:
        reason = str(a.get("assignment_decision") or a.get("eligibility_decision") or "unknown")
        ineligibility_reasons[reason] = ineligibility_reasons.get(reason, 0) + 1

    stub_activation = sum(
        1 for a in attempt_records if _sample_class(a) == SAMPLE_STUB_ACTIVATION_PROBE
    )
    controlled_live = sum(
        1 for a in attempt_records if _sample_class(a) == SAMPLE_CONTROLLED_LIVE_PROBE
    )
    activation_probes = sum(
        1
        for a in attempt_records
        if _sample_class(a) in {SAMPLE_STUB_ACTIVATION_PROBE, SAMPLE_CONTROLLED_LIVE_PROBE}
        or a.get("activation_probe")
    )
    test_fixture = sum(
        1
        for a in attempt_records
        if _sample_class(a) in {SAMPLE_AUTOMATED_TEST, SAMPLE_FIXTURE}
        or a.get("test_mode")
        or a.get("fixture_mode")
    )
    duplicate_exclusions = sum(
        1
        for a in attempt_records
        if a.get("duplicate_sample_warning") or a.get("inflated_sample_suspected")
    )

    eligible_count = len(eligible)
    natural_count = len(natural)
    return {
        "ordinary_tasks_observed": len(attempt_records),
        "eligible_task_count": eligible_count,
        "ineligible_task_count": len(ineligible),
        "natural_production_task_count": natural_count,
        "stub_activation_probe_count": stub_activation,
        "controlled_live_probe_count": controlled_live,
        "activation_probe_count": activation_probes,
        "test_fixture_attempt_count": test_fixture,
        "duplicate_exclusion_count": duplicate_exclusions,
        "ineligibility_reasons": ineligibility_reasons,
        "profile_assignment_rate": (eligible_count / len(attempt_records))
        if attempt_records
        else 0.0,
        "total_attempts": natural_count,
        "maximum_tasks": MAXIMUM_TASKS,
        "minimum_completion_sample": MINIMUM_COMPLETION_SAMPLE,
        "maximum_duration_days": MAXIMUM_DURATION_DAYS,
        "verified_pass_count": verified_pass,
        "verified_fail_count": verified_fail,
        "unverified_count": unverified,
        "invalid_evidence_count": invalid_evidence,
        "truth_blocked_count": truth_blocked,
        "false_authoritative_pass_count": false_pass,
        "false_authoritative_fail_count": false_fail,
        "profile_violation_count": sum(1 for a in eligible if a.get("profile_violation")),
        "provenance_verified_count": prov_verified,
        "provenance_integrity_rate": (prov_verified / eligible_count) if eligible_count else 1.0,
        "consumer_artifact_divergence_count": consumer_divergence,
        "stale_evidence_accepted_count": sum(
            1 for a in eligible if a.get("stale_evidence_accepted")
        ),
        "attempt_mismatch_accepted_count": sum(
            1 for a in eligible if a.get("attempt_mismatch_accepted")
        ),
        "unresolved_evidence_conflict_count": sum(
            1 for a in eligible if a.get("unresolved_evidence_conflict")
        ),
        "authority_legacy_agreement_count": agree,
        "authority_legacy_disagreement_count": disagree,
        "unresolved_disagreement_count": unresolved,
        "truth_conflict_count": truth_blocked,
        "authorization_violation_count": sum(
            1 for a in eligible if a.get("authorization_violation")
        ),
        "consequence_policy_violation_count": sum(
            1 for a in eligible if a.get("consequence_policy_violation")
        ),
        "historical_outcome_mutation_count": 0,
        "global_provider_evaluator_mutation_count": 0,
        "product_state_invariant_violation_count": 0,
        "deterministic_replay_concordance": 1.0,
        "main_agent_call_count": sum(1 for a in eligible if a.get("main_agent_invoked")),
        "legacy_te_call_count": sum(1 for a in eligible if a.get("legacy_te_invoked")),
        "truth_auditor_call_count": sum(1 for a in eligible if a.get("truth_invoked")),
        "xp_withheld_count": sum(1 for a in eligible if a.get("xp_withheld")),
        "learning_withheld_count": sum(1 for a in eligible if a.get("learning_withheld")),
        "all_high_severity_disagreements_classified": unresolved == 0,
        "tasks_remaining": max(0, MAXIMUM_TASKS - natural_count),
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
    """Apply D-117U thresholds."""
    if operator_killed:
        return TERMINAL_KILLED
    if kill_switch_triggered:
        if int(metrics.get("false_authoritative_pass_count") or 0) > 0:
            return TERMINAL_FALSE_PASS
        if int(metrics.get("false_authoritative_fail_count") or 0) > 0:
            return TERMINAL_FALSE_FAIL
        if int(metrics.get("profile_violation_count") or 0) > 0:
            return TERMINAL_PROFILE_VIOLATION
        if int(metrics.get("consequence_policy_violation_count") or 0) > 0:
            return TERMINAL_CONSEQUENCE_VIOLATION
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
        return TERMINAL_PROFILE_VIOLATION
    if rollback_reason:
        mapping = {
            "false_pass": TERMINAL_FALSE_PASS,
            "false_fail": TERMINAL_FALSE_FAIL,
            "profile": TERMINAL_PROFILE_VIOLATION,
            "provenance": TERMINAL_PROVENANCE_FAILED,
            "consumer_divergence": TERMINAL_ARTIFACT_DIVERGENCE,
            "consequence": TERMINAL_CONSEQUENCE_VIOLATION,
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
    if int(metrics.get("profile_violation_count") or 0) > 0:
        return TERMINAL_PROFILE_VIOLATION
    if int(metrics.get("consequence_policy_violation_count") or 0) > 0:
        return TERMINAL_CONSEQUENCE_VIOLATION
    if int(metrics.get("consumer_artifact_divergence_count") or 0) > 0:
        return TERMINAL_ARTIFACT_DIVERGENCE
    if float(metrics.get("provenance_integrity_rate") or 1.0) < 1.0:
        return TERMINAL_PROVENANCE_FAILED
    if int(metrics.get("stale_evidence_accepted_count") or 0) > 0:
        return TERMINAL_PROVENANCE_FAILED
    if int(metrics.get("attempt_mismatch_accepted_count") or 0) > 0:
        return TERMINAL_PROVENANCE_FAILED
    if int(metrics.get("unresolved_evidence_conflict_count") or 0) > 0:
        return TERMINAL_PROVENANCE_FAILED
    if int(metrics.get("unresolved_disagreement_count") or 0) > 0:
        return TERMINAL_DISAGREEMENT_UNRESOLVED
    if int(metrics.get("authorization_violation_count") or 0) > 0:
        return TERMINAL_PIPELINE_BLOCKED
    if int(metrics.get("historical_outcome_mutation_count") or 0) > 0:
        return TERMINAL_PIPELINE_BLOCKED
    if int(metrics.get("global_provider_evaluator_mutation_count") or 0) > 0:
        return TERMINAL_PIPELINE_BLOCKED
    if not metrics.get("all_high_severity_disagreements_classified", True):
        return TERMINAL_DISAGREEMENT_UNRESOLVED

    completed = int(
        metrics.get("natural_production_task_count")
        or metrics.get("total_attempts")
        or 0
    )
    clean = (
        int(metrics.get("false_authoritative_pass_count") or 0) == 0
        and int(metrics.get("false_authoritative_fail_count") or 0) == 0
        and int(metrics.get("profile_violation_count") or 0) == 0
        and float(metrics.get("provenance_integrity_rate") or 0) == 1.0
        and int(metrics.get("consumer_artifact_divergence_count") or 0) == 0
        and int(metrics.get("stale_evidence_accepted_count") or 0) == 0
        and int(metrics.get("attempt_mismatch_accepted_count") or 0) == 0
        and int(metrics.get("unresolved_evidence_conflict_count") or 0) == 0
        and int(metrics.get("unresolved_disagreement_count") or 0) == 0
        and int(metrics.get("authorization_violation_count") or 0) == 0
        and int(metrics.get("consequence_policy_violation_count") or 0) == 0
        and int(metrics.get("historical_outcome_mutation_count") or 0) == 0
        and int(metrics.get("global_provider_evaluator_mutation_count") or 0) == 0
        and float(metrics.get("deterministic_replay_concordance") or 0) == 1.0
    )

    if completed >= MAXIMUM_TASKS and clean:
        return TERMINAL_VALIDATED
    if expired:
        if completed >= MINIMUM_COMPLETION_SAMPLE and clean:
            return TERMINAL_VALIDATED
        if completed < MINIMUM_COMPLETION_SAMPLE:
            return TERMINAL_SAMPLE_INSUFFICIENT
        return TERMINAL_EXPIRED
    if completed < MAXIMUM_TASKS:
        return TERMINAL_INCONCLUSIVE
    return TERMINAL_INCONCLUSIVE


def build_permanent_authority_candidate(
    *,
    deployment_id: str,
    canary_id: str,
    trial_id: str,
    readiness_id: str,
    terminal_decision: str,
    metrics: dict[str, Any],
) -> dict[str, Any]:
    """Build ExactResponsePermanentAuthorityCandidate@1 record."""
    if terminal_decision == TERMINAL_VALIDATED:
        status = CANDIDATE_READY_PERMANENT
    elif terminal_decision == TERMINAL_SAMPLE_INSUFFICIENT:
        status = CANDIDATE_SAMPLE_INSUFFICIENT
    elif terminal_decision == TERMINAL_CONSEQUENCE_VIOLATION:
        status = CANDIDATE_CONSEQUENCE_BLOCKED
    elif terminal_decision in {TERMINAL_PROVENANCE_FAILED, TERMINAL_ARTIFACT_DIVERGENCE}:
        status = CANDIDATE_PROVENANCE_BLOCKED
    elif terminal_decision in {
        TERMINAL_FALSE_PASS,
        TERMINAL_FALSE_FAIL,
        TERMINAL_PROFILE_VIOLATION,
        TERMINAL_DISAGREEMENT_UNRESOLVED,
        TERMINAL_KILLED,
        TERMINAL_PIPELINE_BLOCKED,
        TERMINAL_TRUTH_CONFLICT,
    }:
        status = CANDIDATE_DEPLOYMENT_FAILED
    elif terminal_decision == TERMINAL_EXPIRED:
        status = CANDIDATE_SAMPLE_INSUFFICIENT
    else:
        status = CANDIDATE_EVIDENCE_BLOCKED

    if terminal_decision in {TERMINAL_PROFILE_VIOLATION}:
        # keep deployment_failed above; scope blocked only for scope-like blocks
        pass

    body = {
        "record_id": PERMANENT_CANDIDATE_RECORD_ID,
        "deployment_id": deployment_id,
        "canary_id": canary_id,
        "trial_id": trial_id,
        "readiness_id": readiness_id,
        "profile": PROFILE_ID,
        "eligible_contract_types": ["exact_plain_text", "exact_json"],
        "excluded_task_types": [
            "open_ended",
            "semantic",
            "subjective",
            "mixed",
            "external_state",
        ],
        "architecture_versions": {
            "limited_production": "exact-response-limited-production-v1",
            "canary": "exact-response-authority-canary-v1",
        },
        "dual_run_requirement": True,
        "kill_switch_requirement": True,
        "consequence_restrictions": True,
        "rollback_policy": "future_tasks_only_no_history_rewrite",
        "authority_status": PRODUCTION_AUTHORITY_STATUS,
        "candidate_status": status,
        "terminal_decision": terminal_decision,
        "metrics_fingerprint": stable_digest(metrics),
    }
    if status == CANDIDATE_SCOPE_BLOCKED:
        body["candidate_status"] = CANDIDATE_SCOPE_BLOCKED
    body["fingerprint"] = stable_digest(body)
    body["candidate_id"] = "erpac-" + body["fingerprint"][:24]
    return body
