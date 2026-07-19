"""Governance candidate derivation from shadow verification outcomes (D-113J)."""

from __future__ import annotations

from app.task_outcome_shadow_governance.models import (
    AUTHORITY_STATUS,
    CANDIDATE_ID,
    GOVERNANCE_BLOCKED,
    GOVERNANCE_ELIGIBLE_VERIFIED_SUCCESS,
    GOVERNANCE_INVALID,
    GOVERNANCE_TRUTH_BLOCKED,
    GOVERNANCE_UNVERIFIED,
    GOVERNANCE_VERIFIED_FAILURE,
    GOVERNANCE_EFFECT,
    INVALID_EVIDENCE,
    UNVERIFIED,
    VERIFICATION_BLOCKED,
    VERIFIED_FAIL,
    VERIFIED_PASS,
)


def derive_governance_candidate(
    *,
    verification_state: str,
    trusted_critical_truth_failure: bool,
) -> dict:
    """Map verification outcome to a shadow governance candidate record."""
    if trusted_critical_truth_failure:
        state = GOVERNANCE_TRUTH_BLOCKED
    elif verification_state == VERIFIED_PASS:
        state = GOVERNANCE_ELIGIBLE_VERIFIED_SUCCESS
    elif verification_state == VERIFIED_FAIL:
        state = GOVERNANCE_VERIFIED_FAILURE
    elif verification_state == UNVERIFIED:
        state = GOVERNANCE_UNVERIFIED
    elif verification_state == INVALID_EVIDENCE:
        state = GOVERNANCE_INVALID
    elif verification_state == VERIFICATION_BLOCKED:
        state = GOVERNANCE_BLOCKED
    else:
        state = GOVERNANCE_UNVERIFIED

    return {
        "candidate_id": CANDIDATE_ID,
        "governance_candidate_state": state,
        "authority_status": AUTHORITY_STATUS,
        "governance_effect": GOVERNANCE_EFFECT,
        "verification_state": verification_state,
        "trusted_critical_truth_failure": trusted_critical_truth_failure,
    }
