"""VerificationGovernanceProfile@1 catalog (D-114C)."""

from __future__ import annotations

from typing import Any

from app.verification_governance_readiness.models import (
    PROFILE_API_OPERATION,
    PROFILE_ARTIFACT_DELIVERY,
    PROFILE_CODE_CHANGE_WITH_TESTS,
    PROFILE_DATABASE_OPERATION,
    PROFILE_EVIDENCE_GROUNDED_FACTUAL,
    PROFILE_EXACT_RESPONSE_CONTRACT,
    PROFILE_RECORD_ID,
    stable_digest,
)

PROFILE_VERSION = "1"


def _profile(
    *,
    profile_id: str,
    description: str,
    required_verification_modes: list[str],
    required_adapter_ids: list[str],
    allowed_unsupported_requirements: int = 0,
    truth_audit_required: bool = False,
    eligible_for_positive_authority: bool = True,
    eligible_for_negative_authority: bool = True,
    involves_factual_claims: bool = False,
    requires_distinct_contexts: bool = False,
    open_ended_default_ineligible: bool = False,
) -> dict[str, Any]:
    body = {
        "profile_id": profile_id,
        "version": PROFILE_VERSION,
        "description": description,
        "required_verification_modes": list(required_verification_modes),
        "required_adapter_ids": list(required_adapter_ids),
        "allowed_unsupported_requirements": int(allowed_unsupported_requirements),
        "truth_audit_required": bool(truth_audit_required),
        "eligible_for_positive_authority": bool(eligible_for_positive_authority),
        "eligible_for_negative_authority": bool(eligible_for_negative_authority),
        "involves_factual_claims": bool(involves_factual_claims),
        "requires_distinct_contexts": bool(requires_distinct_contexts),
        "open_ended_default_ineligible": bool(open_ended_default_ineligible),
        "record_id": PROFILE_RECORD_ID,
    }
    body["fingerprint"] = stable_digest(
        {k: body[k] for k in sorted(body.keys()) if k != "fingerprint"}
    )
    return body


PROFILES: dict[str, dict[str, Any]] = {
    PROFILE_EXACT_RESPONSE_CONTRACT: _profile(
        profile_id=PROFILE_EXACT_RESPONSE_CONTRACT,
        description="Tasks whose required response structure can be verified deterministically.",
        required_verification_modes=["response_contract"],
        required_adapter_ids=["response-contract-verifier-v1"],
    ),
    PROFILE_ARTIFACT_DELIVERY: _profile(
        profile_id=PROFILE_ARTIFACT_DELIVERY,
        description="Tasks that require artifact presence and content verification.",
        required_verification_modes=["artifact_presence", "artifact_content"],
        required_adapter_ids=[
            "artifact-presence-verifier-v1",
            "artifact-content-verifier-v1",
        ],
        requires_distinct_contexts=True,
    ),
    PROFILE_CODE_CHANGE_WITH_TESTS: _profile(
        profile_id=PROFILE_CODE_CHANGE_WITH_TESTS,
        description="Tasks requiring file-diff binding plus approved test execution.",
        required_verification_modes=["file_diff", "test_execution"],
        required_adapter_ids=[
            "file-diff-verifier-v1",
            "test-execution-verifier-v1",
        ],
        requires_distinct_contexts=True,
    ),
    PROFILE_API_OPERATION: _profile(
        profile_id=PROFILE_API_OPERATION,
        description="Tasks requiring approved API probe evidence.",
        required_verification_modes=["api_probe"],
        required_adapter_ids=["api-probe-verifier-v1"],
        requires_distinct_contexts=True,
    ),
    PROFILE_DATABASE_OPERATION: _profile(
        profile_id=PROFILE_DATABASE_OPERATION,
        description="Tasks requiring approved database query evidence.",
        required_verification_modes=["database_query"],
        required_adapter_ids=["database-query-verifier-v1"],
        requires_distinct_contexts=True,
    ),
    PROFILE_EVIDENCE_GROUNDED_FACTUAL: _profile(
        profile_id=PROFILE_EVIDENCE_GROUNDED_FACTUAL,
        description="Tasks requiring evidence-grounded factual claim support.",
        required_verification_modes=["evidence_grounding", "claim_support"],
        required_adapter_ids=["evidence-grounding-verifier-v1"],
        truth_audit_required=True,
        involves_factual_claims=True,
    ),
}


def list_profiles() -> list[dict[str, Any]]:
    """Return versioned profiles in deterministic order."""
    return [dict(PROFILES[pid]) for pid in sorted(PROFILES.keys())]


def get_profile(profile_id: str) -> dict[str, Any] | None:
    profile = PROFILES.get(str(profile_id or ""))
    return dict(profile) if profile else None


def profile_fingerprint(profile_id: str) -> str:
    profile = get_profile(profile_id)
    return str(profile.get("fingerprint") or "") if profile else ""
