"""Canonical response provenance for trial attempts (D-115K)."""

from __future__ import annotations

from typing import Any

from app.exact_response_authority_trial.models import (
    PROVENANCE_AMBIGUOUS,
    PROVENANCE_CONSUMER_DIVERGENCE,
    PROVENANCE_FINGERPRINT_MISMATCH,
    PROVENANCE_MISSING_PROVIDER_TRACE,
    PROVENANCE_MISSING_RAW_RESPONSE,
    PROVENANCE_VERIFIED,
    raw_fingerprint,
)


def verify_response_provenance(
    *,
    attempt: dict[str, Any],
    raw_response: str | None,
    provider_request_id: str | None,
    provider_raw_fingerprint: str | None,
    verifier_input_fingerprint: str | None,
    legacy_input_fingerprint: str | None,
    truth_input_fingerprint: str | None = None,
    contract_fingerprint: str | None = None,
    task_contract_fingerprint: str | None = None,
    control: bool = False,
) -> dict[str, Any]:
    """Prove canonical raw-response linkage for forward (and control) attempts."""
    reasons: list[str] = []

    if raw_response is None:
        return {
            "decision": PROVENANCE_MISSING_RAW_RESPONSE,
            "verified": False,
            "reasons": ["missing_raw_response"],
            "raw_response_fingerprint": "",
        }

    if not isinstance(raw_response, str):
        return {
            "decision": PROVENANCE_AMBIGUOUS,
            "verified": False,
            "reasons": ["raw_response_not_str"],
            "raw_response_fingerprint": "",
        }

    computed = raw_fingerprint(raw_response)

    if not control:
        if not provider_request_id:
            return {
                "decision": PROVENANCE_MISSING_PROVIDER_TRACE,
                "verified": False,
                "reasons": ["missing_provider_request_id"],
                "raw_response_fingerprint": computed,
            }
        if not provider_raw_fingerprint:
            return {
                "decision": PROVENANCE_MISSING_PROVIDER_TRACE,
                "verified": False,
                "reasons": ["missing_provider_raw_fingerprint"],
                "raw_response_fingerprint": computed,
            }
        # Provider may store truncated fingerprint (first 32 hex) — accept prefix match
        pref = str(provider_raw_fingerprint)
        if pref != computed and not computed.startswith(pref) and not pref.startswith(computed[:32]):
            return {
                "decision": PROVENANCE_FINGERPRINT_MISMATCH,
                "verified": False,
                "reasons": ["provider_raw_fingerprint_mismatch"],
                "raw_response_fingerprint": computed,
            }

    if verifier_input_fingerprint and verifier_input_fingerprint != computed:
        return {
            "decision": PROVENANCE_CONSUMER_DIVERGENCE,
            "verified": False,
            "reasons": ["verifier_input_divergence"],
            "raw_response_fingerprint": computed,
            "rollback_trigger": True,
        }

    if legacy_input_fingerprint and legacy_input_fingerprint != computed:
        return {
            "decision": PROVENANCE_CONSUMER_DIVERGENCE,
            "verified": False,
            "reasons": ["legacy_input_divergence"],
            "raw_response_fingerprint": computed,
            "rollback_trigger": True,
        }

    if truth_input_fingerprint and truth_input_fingerprint != computed:
        return {
            "decision": PROVENANCE_CONSUMER_DIVERGENCE,
            "verified": False,
            "reasons": ["truth_input_divergence"],
            "raw_response_fingerprint": computed,
            "rollback_trigger": True,
        }

    if (
        contract_fingerprint
        and task_contract_fingerprint
        and contract_fingerprint != task_contract_fingerprint
    ):
        return {
            "decision": PROVENANCE_FINGERPRINT_MISMATCH,
            "verified": False,
            "reasons": ["contract_fingerprint_mismatch"],
            "raw_response_fingerprint": computed,
        }

    return {
        "decision": PROVENANCE_VERIFIED,
        "verified": True,
        "reasons": reasons,
        "raw_response_fingerprint": computed,
        "provider_request_id": provider_request_id or ("control" if control else ""),
        "rollback_trigger": False,
    }
