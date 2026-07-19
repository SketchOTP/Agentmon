"""Legacy Task Evaluator comparison + Truth Auditor boundary (D-115M/N)."""

from __future__ import annotations

from typing import Any

from app.exact_response_authority_trial.models import (
    CMP_AUTH_FAIL_LEGACY_FAIL,
    CMP_AUTH_FAIL_LEGACY_PASS,
    CMP_AUTH_PASS_LEGACY_FAIL,
    CMP_AUTH_PASS_LEGACY_PASS,
    CMP_AUTH_UNVERIFIED_LEGACY_FAIL,
    CMP_AUTH_UNVERIFIED_LEGACY_PASS,
    CMP_LEGACY_MISSING,
    CMP_LEGACY_UNTRUSTED,
    CMP_NOT_COMPARABLE,
    OUTCOME_FAIL,
    OUTCOME_PASS,
    OUTCOME_TRUTH_BLOCKED,
    OUTCOME_UNVERIFIED,
)


def classify_legacy_comparison(
    *,
    authority_outcome: str,
    legacy_verdict: str | None,
    legacy_trusted: bool | None,
    legacy_missing: bool = False,
) -> dict[str, Any]:
    """Compare trial authority outcome to legacy TE without either overriding the other."""
    if legacy_missing or legacy_verdict is None:
        return {
            "classification": CMP_LEGACY_MISSING,
            "authority_outcome": authority_outcome,
            "legacy_verdict": None,
            "legacy_trusted": legacy_trusted,
        }

    if legacy_trusted is False:
        return {
            "classification": CMP_LEGACY_UNTRUSTED,
            "authority_outcome": authority_outcome,
            "legacy_verdict": legacy_verdict,
            "legacy_trusted": False,
        }

    legacy_pass = str(legacy_verdict).lower() in {
        "pass",
        "excellent",
        "good",
        "weak_pass",
        "success",
        "passed",
    }
    legacy_fail = str(legacy_verdict).lower() in {
        "fail",
        "poor",
        "bad",
        "fail_closed",
        "severe_fail",
        "failed",
    }

    auth_pass = authority_outcome == OUTCOME_PASS
    auth_fail = authority_outcome == OUTCOME_FAIL
    auth_unverified = authority_outcome in {
        OUTCOME_UNVERIFIED,
        "trial_invalid_evidence",
        "trial_blocked",
        OUTCOME_TRUTH_BLOCKED,
    }

    if auth_pass and legacy_pass:
        cls = CMP_AUTH_PASS_LEGACY_PASS
    elif auth_pass and legacy_fail:
        cls = CMP_AUTH_PASS_LEGACY_FAIL
    elif auth_fail and legacy_pass:
        cls = CMP_AUTH_FAIL_LEGACY_PASS
    elif auth_fail and legacy_fail:
        cls = CMP_AUTH_FAIL_LEGACY_FAIL
    elif auth_unverified and legacy_pass:
        cls = CMP_AUTH_UNVERIFIED_LEGACY_PASS
    elif auth_unverified and legacy_fail:
        cls = CMP_AUTH_UNVERIFIED_LEGACY_FAIL
    else:
        cls = CMP_NOT_COMPARABLE

    return {
        "classification": cls,
        "authority_outcome": authority_outcome,
        "legacy_verdict": legacy_verdict,
        "legacy_trusted": legacy_trusted,
        "high_severity": cls
        in {
            CMP_AUTH_PASS_LEGACY_FAIL,
            CMP_AUTH_FAIL_LEGACY_PASS,
        },
        "explained": True,  # D-115 records always classify; inspectable
    }


def apply_truth_boundary(
    *,
    authority_outcome: str,
    truth_trusted: bool | None,
    truth_critical_failure: bool,
) -> dict[str, Any]:
    """Contract pass + trusted critical truth failure → trial_truth_blocked.

    Truth safety alone cannot establish contract completion.
    """
    if authority_outcome == OUTCOME_PASS and truth_trusted and truth_critical_failure:
        return {
            "combined_outcome": OUTCOME_TRUTH_BLOCKED,
            "authority_outcome": authority_outcome,
            "truth_blocked": True,
            "truth_alone_insufficient": True,
        }
    if authority_outcome != OUTCOME_PASS:
        return {
            "combined_outcome": authority_outcome,
            "authority_outcome": authority_outcome,
            "truth_blocked": False,
            "truth_alone_insufficient": True,
            "note": "contract_failure_stands_regardless_of_truth",
        }
    return {
        "combined_outcome": authority_outcome,
        "authority_outcome": authority_outcome,
        "truth_blocked": False,
        "truth_alone_insufficient": True,
    }
