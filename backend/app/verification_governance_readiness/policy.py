"""Verification governance readiness policy (D-114G/H/J/N)."""

from __future__ import annotations

from typing import Any

from app.verification_governance_readiness.models import (
    ADAPTER_GAP,
    ADAPTER_UNRELIABLE,
    COVERAGE_INSUFFICIENT,
    EVIDENCE_INTEGRITY_BLOCKED,
    FALSE_AUTHORITY_BLOCKED,
    HIGH_SEVERITY_DISAGREEMENT_UNRESOLVED,
    INSUFFICIENT_NEGATIVE_CASES,
    INSUFFICIENT_POSITIVE_CASES,
    INSUFFICIENT_SAMPLE,
    METADATA_INSUFFICIENT_STATE,
    NOT_ELIGIBLE_FOR_AUTOMATIC_AUTHORITY,
    OVERALL_BLOCKED,
    OVERALL_INSUFFICIENT_EVIDENCE,
    OVERALL_NOT_ELIGIBLE,
    OVERALL_PARTIAL_READINESS,
    OVERALL_READY,
    POLICY_VERSION,
    READY_FOR_BOUNDED_AUTHORITY_TRIAL,
    TERMINAL_GOVERNANCE_READINESS_ADAPTER_BLOCKED,
    TERMINAL_GOVERNANCE_READINESS_COVERAGE_BLOCKED,
    TERMINAL_GOVERNANCE_READINESS_ESTABLISHED,
    TERMINAL_GOVERNANCE_READINESS_EVIDENCE_INSUFFICIENT,
    TERMINAL_GOVERNANCE_READINESS_FALSE_AUTHORITY_DETECTED,
    TERMINAL_GOVERNANCE_READINESS_INTEGRITY_FAILED,
    TERMINAL_GOVERNANCE_READINESS_METADATA_BLOCKED,
    TERMINAL_GOVERNANCE_READINESS_PARTIAL,
    TRUTH_INTERACTION_BLOCKED,
)
from app.verification_governance_readiness.profiles import get_profile

NOTICE = (
    "Readiness is category-scoped and does not change current task outcomes or rewards."
)

POSITIVE_NEGATIVE_NOTICE = (
    "A profile may be ready to prove specific failures without being ready to prove complete success."
)

# Fixed thresholds — cannot be lowered dynamically (D-114G)
MIN_ELIGIBLE_REAL_ATTEMPTS = 12
MIN_VERIFIED_PASSES = 4
MIN_VERIFIED_FAILURES = 4
FALSE_PASS_MAX = 0
FALSE_FAIL_MAX = 0
ATTEMPT_MISMATCH_ACCEPT_MAX = 0
STALE_EVIDENCE_ACCEPT_MAX = 0
CONFLICTING_EVIDENCE_ACCEPT_MAX = 0
REQUIRED_EVIDENCE_INTEGRITY_RATE_MIN = 1.0
INTERNAL_VERIFIER_FAILURE_RATE_MAX = 0.05
FULLY_VERIFIABLE_RATE_MIN = 0.80
UNVERIFIED_AMONG_FULLY_MAX = 0.10
MIN_DISTINCT_CONTEXTS = 2
MIN_DISTINCT_ARTIFACT_ENV_FPS = 2


def _threshold_snapshot() -> dict[str, Any]:
    return {
        "policy_version": POLICY_VERSION,
        "min_eligible_real_attempts": MIN_ELIGIBLE_REAL_ATTEMPTS,
        "min_verified_passes": MIN_VERIFIED_PASSES,
        "min_verified_failures": MIN_VERIFIED_FAILURES,
        "false_pass_max": FALSE_PASS_MAX,
        "false_fail_max": FALSE_FAIL_MAX,
        "attempt_mismatch_accept_max": ATTEMPT_MISMATCH_ACCEPT_MAX,
        "stale_evidence_accept_max": STALE_EVIDENCE_ACCEPT_MAX,
        "conflicting_evidence_accept_max": CONFLICTING_EVIDENCE_ACCEPT_MAX,
        "required_evidence_integrity_rate_min": REQUIRED_EVIDENCE_INTEGRITY_RATE_MIN,
        "internal_verifier_failure_rate_max": INTERNAL_VERIFIER_FAILURE_RATE_MAX,
        "fully_verifiable_rate_min": FULLY_VERIFIABLE_RATE_MIN,
        "unverified_among_fully_max": UNVERIFIED_AMONG_FULLY_MAX,
        "min_distinct_contexts": MIN_DISTINCT_CONTEXTS,
        "min_distinct_artifact_environment_fingerprints": MIN_DISTINCT_ARTIFACT_ENV_FPS,
    }


def _shared_integrity_state(metrics: dict[str, Any]) -> tuple[str | None, list[str]]:
    """Shared integrity / false-authority gates for both dimensions."""
    false_pass = int(metrics.get("false_verified_pass_count") or 0)
    false_fail = int(metrics.get("false_verified_fail_count") or 0)
    if false_pass > FALSE_PASS_MAX or false_fail > FALSE_FAIL_MAX:
        return FALSE_AUTHORITY_BLOCKED, ["false_authority_detected"]

    if int(metrics.get("attempt_mismatch_accepted") or 0) > ATTEMPT_MISMATCH_ACCEPT_MAX:
        return EVIDENCE_INTEGRITY_BLOCKED, ["attempt_mismatch_accepted"]
    if int(metrics.get("stale_evidence_accepted") or 0) > STALE_EVIDENCE_ACCEPT_MAX:
        return EVIDENCE_INTEGRITY_BLOCKED, ["stale_evidence_accepted"]
    if int(metrics.get("conflicting_evidence") or 0) > CONFLICTING_EVIDENCE_ACCEPT_MAX:
        return EVIDENCE_INTEGRITY_BLOCKED, ["conflicting_evidence_incorrectly_accepted"]
    if float(metrics.get("required_evidence_integrity_rate") or 0.0) < REQUIRED_EVIDENCE_INTEGRITY_RATE_MIN:
        return EVIDENCE_INTEGRITY_BLOCKED, ["required_evidence_integrity_rate"]
    if float(metrics.get("internal_verifier_failure_rate") or 0.0) > INTERNAL_VERIFIER_FAILURE_RATE_MAX:
        return EVIDENCE_INTEGRITY_BLOCKED, ["internal_verifier_failure_rate"]

    if not metrics.get("all_high_severity_disagreements_explained", True):
        return HIGH_SEVERITY_DISAGREEMENT_UNRESOLVED, ["high_severity_disagreement_unresolved"]

    return None, []


def evaluate_authority_dimension(
    metrics: dict[str, Any],
    *,
    profile: dict[str, Any],
    dimension: str,
) -> tuple[str, list[str]]:
    """Evaluate positive or negative authority readiness independently (D-114J)."""
    eligible = int(metrics.get("eligible_attempts") or 0)
    verified_passes = int(metrics.get("verified_passes") or 0)
    verified_failures = int(metrics.get("verified_failures") or 0)

    if not profile.get("eligible_for_positive_authority", True) and dimension == "positive":
        return NOT_ELIGIBLE_FOR_AUTOMATIC_AUTHORITY, ["profile_not_eligible_for_positive_authority"]
    if not profile.get("eligible_for_negative_authority", True) and dimension == "negative":
        return NOT_ELIGIBLE_FOR_AUTOMATIC_AUTHORITY, ["profile_not_eligible_for_negative_authority"]

    hard_state, hard_reasons = _shared_integrity_state(metrics)
    if hard_state is not None:
        return hard_state, hard_reasons

    if int(metrics.get("metadata_insufficient_attempts") or 0) > 0 and eligible == 0:
        return METADATA_INSUFFICIENT_STATE, ["metadata_insufficient"]

    adapter_inv = int(metrics.get("adapter_invocation_count") or 0)
    adapter_blocked = int(metrics.get("adapter_blocked_count") or 0)
    adapter_invalid = int(metrics.get("adapter_invalid_count") or 0)
    if int(metrics.get("unsupported_required_requirements") or 0) > 0 and eligible > 0:
        if verified_passes + verified_failures == 0:
            return ADAPTER_GAP, ["adapter_gap"]
    if adapter_inv > 0 and (adapter_blocked + adapter_invalid) / adapter_inv > 0.5:
        return ADAPTER_UNRELIABLE, ["adapter_unreliable"]

    if eligible > 0 and float(metrics.get("fully_verifiable_rate") or 0.0) < FULLY_VERIFIABLE_RATE_MIN:
        return COVERAGE_INSUFFICIENT, ["fully_verifiable_rate"]
    if float(metrics.get("unverified_rate_among_fully_verifiable") or 0.0) > UNVERIFIED_AMONG_FULLY_MAX:
        return COVERAGE_INSUFFICIENT, ["unverified_among_fully_verifiable"]

    if profile.get("involves_factual_claims") and dimension == "positive":
        if int(metrics.get("verified_pass_truth_critical_failure_count") or 0) > 0:
            return TRUTH_INTERACTION_BLOCKED, ["verified_pass_truth_critical_failure"]

    if eligible < MIN_ELIGIBLE_REAL_ATTEMPTS:
        return INSUFFICIENT_SAMPLE, ["insufficient_eligible_real_attempts"]

    if profile.get("requires_distinct_contexts"):
        context_reasons: list[str] = []
        if int(metrics.get("distinct_task_contexts") or 0) < MIN_DISTINCT_CONTEXTS:
            context_reasons.append("insufficient_distinct_task_contexts")
        if int(metrics.get("distinct_artifact_environment_fingerprints") or 0) < MIN_DISTINCT_ARTIFACT_ENV_FPS:
            context_reasons.append("insufficient_distinct_artifact_environment_fingerprints")
        if context_reasons:
            return INSUFFICIENT_SAMPLE, context_reasons

    # Dimension-specific sample gates (independent — D-114J)
    if dimension == "positive":
        if verified_passes < MIN_VERIFIED_PASSES:
            return INSUFFICIENT_POSITIVE_CASES, ["insufficient_verified_passes"]
    else:
        if verified_failures < MIN_VERIFIED_FAILURES:
            return INSUFFICIENT_NEGATIVE_CASES, ["insufficient_verified_failures"]

    return READY_FOR_BOUNDED_AUTHORITY_TRIAL, []


def evaluate_profile_readiness(
    metrics: dict[str, Any],
    *,
    profile_id: str,
    open_ended_not_eligible: bool = False,
) -> dict[str, Any]:
    """Apply positive and negative readiness policies independently."""
    profile = get_profile(profile_id) or {
        "profile_id": profile_id,
        "eligible_for_positive_authority": True,
        "eligible_for_negative_authority": True,
        "involves_factual_claims": False,
        "requires_distinct_contexts": False,
    }

    if open_ended_not_eligible:
        return {
            "profile_id": profile_id,
            "positive_authority_state": NOT_ELIGIBLE_FOR_AUTOMATIC_AUTHORITY,
            "negative_authority_state": NOT_ELIGIBLE_FOR_AUTOMATIC_AUTHORITY,
            "overall_state": OVERALL_NOT_ELIGIBLE,
            "blocking_reasons": ["open_ended_not_eligible_for_automatic_authority"],
            "positive_authority_ready": False,
            "negative_authority_ready": False,
            "policy_version": POLICY_VERSION,
            "thresholds": _threshold_snapshot(),
        }

    pos_state, pos_reasons = evaluate_authority_dimension(metrics, profile=profile, dimension="positive")
    neg_state, neg_reasons = evaluate_authority_dimension(metrics, profile=profile, dimension="negative")

    pos_ready = pos_state == READY_FOR_BOUNDED_AUTHORITY_TRIAL
    neg_ready = neg_state == READY_FOR_BOUNDED_AUTHORITY_TRIAL
    blocking = sorted(set(pos_reasons + neg_reasons))

    hard_block_states = {
        FALSE_AUTHORITY_BLOCKED,
        EVIDENCE_INTEGRITY_BLOCKED,
        TRUTH_INTERACTION_BLOCKED,
        HIGH_SEVERITY_DISAGREEMENT_UNRESOLVED,
        ADAPTER_GAP,
        ADAPTER_UNRELIABLE,
        COVERAGE_INSUFFICIENT,
        METADATA_INSUFFICIENT_STATE,
        NOT_ELIGIBLE_FOR_AUTOMATIC_AUTHORITY,
    }

    if pos_state in hard_block_states or neg_state in hard_block_states:
        if NOT_ELIGIBLE_FOR_AUTOMATIC_AUTHORITY in {pos_state, neg_state} and not (
            pos_ready or neg_ready
        ):
            overall = OVERALL_NOT_ELIGIBLE
        else:
            overall = OVERALL_BLOCKED
    elif pos_ready and neg_ready:
        overall = OVERALL_READY
    elif pos_ready or neg_ready:
        overall = OVERALL_PARTIAL_READINESS
    else:
        overall = OVERALL_INSUFFICIENT_EVIDENCE

    return {
        "profile_id": profile_id,
        "positive_authority_state": pos_state,
        "negative_authority_state": neg_state,
        "overall_state": overall,
        "blocking_reasons": blocking,
        "positive_authority_ready": pos_ready,
        "negative_authority_ready": neg_ready,
        "policy_version": POLICY_VERSION,
        "thresholds": _threshold_snapshot(),
    }


def decide_terminal(profile_results: list[dict[str, Any]]) -> str:
    """Derive cohort-level terminal decision from per-profile readiness (D-114N)."""
    if not profile_results:
        return TERMINAL_GOVERNANCE_READINESS_EVIDENCE_INSUFFICIENT

    states_pos = [str(r.get("positive_authority_state") or "") for r in profile_results]
    states_neg = [str(r.get("negative_authority_state") or "") for r in profile_results]
    all_states = states_pos + states_neg

    if FALSE_AUTHORITY_BLOCKED in all_states:
        return TERMINAL_GOVERNANCE_READINESS_FALSE_AUTHORITY_DETECTED
    if EVIDENCE_INTEGRITY_BLOCKED in all_states:
        return TERMINAL_GOVERNANCE_READINESS_INTEGRITY_FAILED

    full_ready = any(
        r.get("positive_authority_ready") and r.get("negative_authority_ready") for r in profile_results
    )
    if full_ready:
        return TERMINAL_GOVERNANCE_READINESS_ESTABLISHED

    partial = any(r.get("positive_authority_ready") or r.get("negative_authority_ready") for r in profile_results)
    if partial:
        return TERMINAL_GOVERNANCE_READINESS_PARTIAL

    if ADAPTER_GAP in all_states or ADAPTER_UNRELIABLE in all_states:
        return TERMINAL_GOVERNANCE_READINESS_ADAPTER_BLOCKED
    if COVERAGE_INSUFFICIENT in all_states:
        return TERMINAL_GOVERNANCE_READINESS_COVERAGE_BLOCKED
    if METADATA_INSUFFICIENT_STATE in all_states:
        return TERMINAL_GOVERNANCE_READINESS_METADATA_BLOCKED

    return TERMINAL_GOVERNANCE_READINESS_EVIDENCE_INSUFFICIENT
