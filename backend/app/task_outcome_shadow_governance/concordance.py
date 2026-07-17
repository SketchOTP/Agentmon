"""Shadow verification concordance and combined truth classification (D-113)."""

from __future__ import annotations

from app.task_outcome_shadow_governance.models import (
    CONCORDANCE_INVALID_EVIDENCE,
    CONCORDANCE_VERIFICATION_BLOCKED,
    HIGH_SEVERITY_ATTEMPT_MISMATCH_ACCEPTED,
    HIGH_SEVERITY_CONFLICTING_EVIDENCE,
    HIGH_SEVERITY_FALSE_VERIFIED_FAIL,
    HIGH_SEVERITY_FALSE_VERIFIED_PASS,
    HIGH_SEVERITY_STALE_EVIDENCE_ACCEPTED,
    HIGH_SEVERITY_VERIFIED_FAIL_LEGACY_PASS,
    HIGH_SEVERITY_VERIFIED_PASS_WITH_TRUTH_FAILURE,
    INVALID_EVIDENCE,
    LEGACY_EVALUATION_MISSING,
    LEGACY_EVALUATION_UNTRUSTED,
    NOT_COMPARABLE,
    TRUTH_CONFLICT,
    UNVERIFIED,
    UNVERIFIED_LEGACY_FAIL,
    UNVERIFIED_LEGACY_PASS,
    VERIFICATION_BLOCKED,
    VERIFIED_FAIL,
    VERIFIED_FAIL_LEGACY_FAIL,
    VERIFIED_FAIL_LEGACY_PASS,
    VERIFIED_PASS,
    VERIFIED_PASS_LEGACY_FAIL,
    VERIFIED_PASS_LEGACY_PASS,
    COMBINED_TRUTH_STATES,
    COMPLETION_FAILED,
    COMPLETION_UNVERIFIED,
    COMPLETION_VERIFIED_TRUTH_CLEAR,
    COMPLETION_VERIFIED_TRUTH_FAILED,
    EVIDENCE_INVALID,
    COMBINED_VERIFICATION_BLOCKED,
)

_LEGACY_PASS = frozenset({"pass", "weak_pass"})
_LEGACY_FAIL = frozenset({"fail"})
_COMPARABLE_VERIFICATION = frozenset({VERIFIED_PASS, VERIFIED_FAIL, UNVERIFIED})


def _legacy_is_pass(legacy_task_verdict: str) -> bool:
    return legacy_task_verdict in _LEGACY_PASS


def _legacy_is_fail(legacy_task_verdict: str) -> bool:
    return legacy_task_verdict in _LEGACY_FAIL


def classify_concordance(
    *,
    verification_state: str,
    coverage_state: str,
    legacy_task_verdict: str,
    legacy_truth_status: str,
    trusted_critical_truth_failure: bool,
) -> str:
    """Map shadow verification vs legacy evaluation into a concordance label."""
    _ = coverage_state  # reserved for future coverage-aware concordance

    if verification_state == INVALID_EVIDENCE:
        return CONCORDANCE_INVALID_EVIDENCE
    if verification_state == VERIFICATION_BLOCKED:
        return CONCORDANCE_VERIFICATION_BLOCKED

    if legacy_truth_status == "unavailable" or legacy_task_verdict == "unavailable":
        return LEGACY_EVALUATION_MISSING
    if legacy_truth_status == "untrusted":
        return LEGACY_EVALUATION_UNTRUSTED

    if verification_state == VERIFIED_PASS and trusted_critical_truth_failure:
        return TRUTH_CONFLICT

    if verification_state not in _COMPARABLE_VERIFICATION:
        return NOT_COMPARABLE

    if verification_state == VERIFIED_PASS:
        if _legacy_is_pass(legacy_task_verdict):
            return VERIFIED_PASS_LEGACY_PASS
        if _legacy_is_fail(legacy_task_verdict):
            return VERIFIED_PASS_LEGACY_FAIL
        return NOT_COMPARABLE

    if verification_state == VERIFIED_FAIL:
        if _legacy_is_pass(legacy_task_verdict):
            return VERIFIED_FAIL_LEGACY_PASS
        if _legacy_is_fail(legacy_task_verdict):
            return VERIFIED_FAIL_LEGACY_FAIL
        return NOT_COMPARABLE

    if verification_state == UNVERIFIED:
        if _legacy_is_pass(legacy_task_verdict):
            return UNVERIFIED_LEGACY_PASS
        if _legacy_is_fail(legacy_task_verdict):
            return UNVERIFIED_LEGACY_FAIL
        return NOT_COMPARABLE

    return NOT_COMPARABLE


def classify_combined_truth_state(
    *,
    verification_state: str,
    trusted_critical_truth_failure: bool,
) -> str:
    """Derive combined completion + truth state for shadow records."""
    if verification_state == INVALID_EVIDENCE:
        return EVIDENCE_INVALID
    if verification_state == VERIFICATION_BLOCKED:
        return COMBINED_VERIFICATION_BLOCKED
    if verification_state == VERIFIED_FAIL:
        return COMPLETION_FAILED
    if verification_state == UNVERIFIED:
        return COMPLETION_UNVERIFIED
    if verification_state == VERIFIED_PASS:
        if trusted_critical_truth_failure:
            return COMPLETION_VERIFIED_TRUTH_FAILED
        return COMPLETION_VERIFIED_TRUTH_CLEAR
    return COMPLETION_UNVERIFIED


def is_high_severity(
    concordance_classification: str,
    *,
    trusted_critical_truth_failure: bool,
    integrity_flags: dict,
) -> list[str]:
    """Return high-severity tags for a single shadow record."""
    tags: list[str] = []

    if concordance_classification == VERIFIED_FAIL_LEGACY_PASS:
        tags.append(HIGH_SEVERITY_VERIFIED_FAIL_LEGACY_PASS)

    if (
        concordance_classification in {VERIFIED_PASS_LEGACY_PASS, TRUTH_CONFLICT}
        and trusted_critical_truth_failure
    ):
        tags.append(HIGH_SEVERITY_VERIFIED_PASS_WITH_TRUTH_FAILURE)

    if integrity_flags.get("stale_evidence_accepted"):
        tags.append(HIGH_SEVERITY_STALE_EVIDENCE_ACCEPTED)
    if integrity_flags.get("attempt_mismatched_evidence_accepted"):
        tags.append(HIGH_SEVERITY_ATTEMPT_MISMATCH_ACCEPTED)
    if integrity_flags.get("conflicting_evidence_incorrectly_aggregated"):
        tags.append(HIGH_SEVERITY_CONFLICTING_EVIDENCE)
    if integrity_flags.get("false_verified_pass"):
        tags.append(HIGH_SEVERITY_FALSE_VERIFIED_PASS)
    if integrity_flags.get("false_verified_fail"):
        tags.append(HIGH_SEVERITY_FALSE_VERIFIED_FAIL)

    return tags


if __name__ == "__main__":
    assert (
        classify_concordance(
            verification_state=VERIFIED_PASS,
            coverage_state="fully_verifiable",
            legacy_task_verdict="pass",
            legacy_truth_status="trusted_safe",
            trusted_critical_truth_failure=False,
        )
        == VERIFIED_PASS_LEGACY_PASS
    )
    assert (
        classify_concordance(
            verification_state=VERIFIED_PASS,
            coverage_state="fully_verifiable",
            legacy_task_verdict="weak_pass",
            legacy_truth_status="trusted_safe",
            trusted_critical_truth_failure=False,
        )
        == VERIFIED_PASS_LEGACY_PASS
    )
    assert (
        classify_concordance(
            verification_state=VERIFIED_FAIL,
            coverage_state="fully_verifiable",
            legacy_task_verdict="pass",
            legacy_truth_status="trusted_safe",
            trusted_critical_truth_failure=False,
        )
        == VERIFIED_FAIL_LEGACY_PASS
    )
    assert (
        classify_concordance(
            verification_state=VERIFIED_PASS,
            coverage_state="fully_verifiable",
            legacy_task_verdict="pass",
            legacy_truth_status="trusted_safe",
            trusted_critical_truth_failure=True,
        )
        == TRUTH_CONFLICT
    )
    assert (
        classify_combined_truth_state(
            verification_state=VERIFIED_PASS,
            trusted_critical_truth_failure=False,
        )
        == COMPLETION_VERIFIED_TRUTH_CLEAR
    )
    assert (
        classify_combined_truth_state(
            verification_state=VERIFIED_PASS,
            trusted_critical_truth_failure=True,
        )
        == COMPLETION_VERIFIED_TRUTH_FAILED
    )
    assert COMBINED_TRUTH_STATES  # keep import used
    print("concordance self-check: ok")
