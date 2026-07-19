"""Shadow task-outcome governance policy notices and terminal decisions (D-113)."""

from __future__ import annotations

NOTICE = (
    "Shadow verification does not change task outcomes, XP, badges, skills, Golden Eval, or evolution."
)

UNVERIFIED_NOTICE = (
    "Unverified means objective proof is insufficient. It does not mean the task passed or failed."
)

# Architecture-level terminal decisions (D-113O/P)
TERMINAL_SHADOW_GOVERNANCE_VALIDATED = "shadow_governance_validated"
TERMINAL_SHADOW_GOVERNANCE_COVERAGE_INSUFFICIENT = "shadow_governance_coverage_insufficient"
TERMINAL_SHADOW_GOVERNANCE_EVIDENCE_INTEGRITY_FAILED = "shadow_governance_evidence_integrity_failed"
TERMINAL_SHADOW_GOVERNANCE_FALSE_AUTHORITY_DETECTED = "shadow_governance_false_authority_detected"
TERMINAL_SHADOW_GOVERNANCE_PIPELINE_BLOCKED = "shadow_governance_pipeline_blocked"
TERMINAL_SHADOW_GOVERNANCE_ADAPTER_GAP = "shadow_governance_adapter_gap"
TERMINAL_SHADOW_GOVERNANCE_TASK_METADATA_INSUFFICIENT = "shadow_governance_task_metadata_insufficient"

TERMINAL_DECISIONS = (
    TERMINAL_SHADOW_GOVERNANCE_VALIDATED,
    TERMINAL_SHADOW_GOVERNANCE_COVERAGE_INSUFFICIENT,
    TERMINAL_SHADOW_GOVERNANCE_EVIDENCE_INTEGRITY_FAILED,
    TERMINAL_SHADOW_GOVERNANCE_FALSE_AUTHORITY_DETECTED,
    TERMINAL_SHADOW_GOVERNANCE_PIPELINE_BLOCKED,
    TERMINAL_SHADOW_GOVERNANCE_ADAPTER_GAP,
    TERMINAL_SHADOW_GOVERNANCE_TASK_METADATA_INSUFFICIENT,
)

# Acceptance thresholds (D-113P)
FALSE_PASS_MAX = 0
FALSE_FAIL_MAX = 0
ATTEMPT_MISMATCH_ACCEPT_MAX = 0
STALE_ACCEPT_MAX = 0
INTERNAL_FAILURE_RATE_MAX = 0.05
COVERAGE_MIN = 0.60
MIN_VERIFIED_DECISIONS = 12


def decide_terminal(metrics: dict) -> str:
    """Apply D-113O/P priority order to cohort metrics."""
    false_pass = int(metrics.get("false_verified_pass_count") or 0)
    false_fail = int(metrics.get("false_verified_fail_count") or 0)
    if false_pass > FALSE_PASS_MAX or false_fail > FALSE_FAIL_MAX:
        return TERMINAL_SHADOW_GOVERNANCE_FALSE_AUTHORITY_DETECTED

    attempt_mismatch = int(metrics.get("attempt_mismatch_accepted_count") or 0)
    stale_accepted = int(metrics.get("stale_evidence_accepted_count") or 0)
    if attempt_mismatch > ATTEMPT_MISMATCH_ACCEPT_MAX or stale_accepted > STALE_ACCEPT_MAX:
        return TERMINAL_SHADOW_GOVERNANCE_EVIDENCE_INTEGRITY_FAILED

    internal_rate = float(metrics.get("internal_failure_rate") or 0.0)
    if internal_rate > INTERNAL_FAILURE_RATE_MAX:
        return TERMINAL_SHADOW_GOVERNANCE_PIPELINE_BLOCKED

    if bool(metrics.get("adapter_gap")):
        return TERMINAL_SHADOW_GOVERNANCE_ADAPTER_GAP

    if bool(metrics.get("metadata_insufficient")):
        return TERMINAL_SHADOW_GOVERNANCE_TASK_METADATA_INSUFFICIENT

    eligible = int(metrics.get("eligible_count") or 0)
    fully = int(metrics.get("fully_verifiable_count") or 0)
    partially = int(metrics.get("partially_verifiable_count") or 0)
    verified_pass = int(metrics.get("verified_pass_count") or 0)
    verified_fail = int(metrics.get("verified_fail_count") or 0)
    verified_decisions = int(
        metrics.get("verified_decision_count")
        if metrics.get("verified_decision_count") is not None
        else verified_pass + verified_fail
    )

    if metrics.get("coverage_rate") is not None:
        coverage_rate = float(metrics.get("coverage_rate") or 0.0)
    elif metrics.get("verifiable_coverage_rate") is not None:
        coverage_rate = float(metrics.get("verifiable_coverage_rate") or 0.0)
    else:
        coverage_rate = (fully + partially) / eligible if eligible > 0 else 0.0
    if coverage_rate < COVERAGE_MIN or verified_decisions < MIN_VERIFIED_DECISIONS:
        return TERMINAL_SHADOW_GOVERNANCE_COVERAGE_INSUFFICIENT

    unexplained = int(metrics.get("high_severity_unexplained_count") or 0)
    if unexplained > 0:
        return TERMINAL_SHADOW_GOVERNANCE_EVIDENCE_INTEGRITY_FAILED

    return TERMINAL_SHADOW_GOVERNANCE_VALIDATED
