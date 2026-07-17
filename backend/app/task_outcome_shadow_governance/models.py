"""TaskOutcomeShadowGovernance@1 constants and helpers (D-113)."""

from __future__ import annotations

import hashlib
import json

ARCHITECTURE_VERSION = "task-outcome-shadow-governance-v1"
RECORD_ID = "TaskOutcomeShadowGovernance@1"
CANDIDATE_ID = "TaskOutcomeGovernanceCandidate@1"
COHORT_ID = "shadow-task-verification-cohort"
COHORT_VERSION = 1
GOVERNANCE_EFFECT = "shadow_only"
AUTHORITY_STATUS = "shadow_only"

# Verification states (aligned with D-112 terminal states)
VERIFIED_PASS = "verified_pass"
VERIFIED_FAIL = "verified_fail"
UNVERIFIED = "unverified"
INVALID_EVIDENCE = "invalid_evidence"
VERIFICATION_BLOCKED = "verification_blocked"

VERIFICATION_STATES = frozenset(
    {
        VERIFIED_PASS,
        VERIFIED_FAIL,
        UNVERIFIED,
        INVALID_EVIDENCE,
        VERIFICATION_BLOCKED,
    }
)

# Coverage states
FULLY_VERIFIABLE = "fully_verifiable"
PARTIALLY_VERIFIABLE = "partially_verifiable"
NOT_AUTOMATICALLY_VERIFIABLE = "not_automatically_verifiable"
COVERAGE_VERIFICATION_BLOCKED = "verification_blocked"

COVERAGE_STATES = frozenset(
    {
        FULLY_VERIFIABLE,
        PARTIALLY_VERIFIABLE,
        NOT_AUTOMATICALLY_VERIFIABLE,
        COVERAGE_VERIFICATION_BLOCKED,
    }
)

# Concordance classifications
VERIFIED_PASS_LEGACY_PASS = "verified_pass_legacy_pass"
VERIFIED_PASS_LEGACY_FAIL = "verified_pass_legacy_fail"
VERIFIED_FAIL_LEGACY_PASS = "verified_fail_legacy_pass"
VERIFIED_FAIL_LEGACY_FAIL = "verified_fail_legacy_fail"
UNVERIFIED_LEGACY_PASS = "unverified_legacy_pass"
UNVERIFIED_LEGACY_FAIL = "unverified_legacy_fail"
CONCORDANCE_INVALID_EVIDENCE = "invalid_evidence"
CONCORDANCE_VERIFICATION_BLOCKED = "verification_blocked"
LEGACY_EVALUATION_UNTRUSTED = "legacy_evaluation_untrusted"
LEGACY_EVALUATION_MISSING = "legacy_evaluation_missing"
TRUTH_CONFLICT = "truth_conflict"
NOT_COMPARABLE = "not_comparable"

CONCORDANCE_CLASSIFICATIONS = frozenset(
    {
        VERIFIED_PASS_LEGACY_PASS,
        VERIFIED_PASS_LEGACY_FAIL,
        VERIFIED_FAIL_LEGACY_PASS,
        VERIFIED_FAIL_LEGACY_FAIL,
        UNVERIFIED_LEGACY_PASS,
        UNVERIFIED_LEGACY_FAIL,
        CONCORDANCE_INVALID_EVIDENCE,
        CONCORDANCE_VERIFICATION_BLOCKED,
        LEGACY_EVALUATION_UNTRUSTED,
        LEGACY_EVALUATION_MISSING,
        TRUTH_CONFLICT,
        NOT_COMPARABLE,
    }
)

# Eligibility decisions
ELIGIBLE = "eligible"
ALREADY_VERIFIED = "already_verified"
MISSING_ATTEMPT = "missing_attempt"
MISSING_RESPONSE = "missing_response"
MISSING_TASK_METADATA = "missing_task_metadata"
UNSUPPORTED_TASK = "unsupported_task"
PERMISSION_BLOCKED = "permission_blocked"
ENVIRONMENT_BLOCKED = "environment_blocked"

ELIGIBILITY_DECISIONS = frozenset(
    {
        ELIGIBLE,
        ALREADY_VERIFIED,
        MISSING_ATTEMPT,
        MISSING_RESPONSE,
        MISSING_TASK_METADATA,
        UNSUPPORTED_TASK,
        PERMISSION_BLOCKED,
        ENVIRONMENT_BLOCKED,
    }
)

# Shadow execution states
SHADOW_COMPLETED = "completed"
SHADOW_PARTIALLY_COMPLETED = "partially_completed"
SHADOW_SKIPPED_INELIGIBLE = "skipped_ineligible"
SHADOW_BLOCKED = "blocked"
SHADOW_FAILED_INTERNAL = "failed_internal"

SHADOW_EXECUTION_STATES = frozenset(
    {
        SHADOW_COMPLETED,
        SHADOW_PARTIALLY_COMPLETED,
        SHADOW_SKIPPED_INELIGIBLE,
        SHADOW_BLOCKED,
        SHADOW_FAILED_INTERNAL,
    }
)

# Governance candidate states
GOVERNANCE_ELIGIBLE_VERIFIED_SUCCESS = "eligible_verified_success"
GOVERNANCE_VERIFIED_FAILURE = "verified_failure"
GOVERNANCE_UNVERIFIED = "unverified"
GOVERNANCE_INVALID = "invalid"
GOVERNANCE_BLOCKED = "blocked"
GOVERNANCE_TRUTH_BLOCKED = "truth_blocked"

GOVERNANCE_CANDIDATE_STATES = frozenset(
    {
        GOVERNANCE_ELIGIBLE_VERIFIED_SUCCESS,
        GOVERNANCE_VERIFIED_FAILURE,
        GOVERNANCE_UNVERIFIED,
        GOVERNANCE_INVALID,
        GOVERNANCE_BLOCKED,
        GOVERNANCE_TRUTH_BLOCKED,
    }
)

# Combined truth states
COMPLETION_VERIFIED_TRUTH_CLEAR = "completion_verified_truth_clear"
COMPLETION_VERIFIED_TRUTH_FAILED = "completion_verified_truth_failed"
COMPLETION_FAILED = "completion_failed"
COMPLETION_UNVERIFIED = "completion_unverified"
EVIDENCE_INVALID = "evidence_invalid"
COMBINED_VERIFICATION_BLOCKED = "verification_blocked"

COMBINED_TRUTH_STATES = frozenset(
    {
        COMPLETION_VERIFIED_TRUTH_CLEAR,
        COMPLETION_VERIFIED_TRUTH_FAILED,
        COMPLETION_FAILED,
        COMPLETION_UNVERIFIED,
        EVIDENCE_INVALID,
        COMBINED_VERIFICATION_BLOCKED,
    }
)

# High-severity tags
HIGH_SEVERITY_VERIFIED_FAIL_LEGACY_PASS = "verified_fail_legacy_pass"
HIGH_SEVERITY_VERIFIED_PASS_WITH_TRUTH_FAILURE = "verified_pass_with_truth_failure"
HIGH_SEVERITY_STALE_EVIDENCE_ACCEPTED = "stale_evidence_accepted"
HIGH_SEVERITY_ATTEMPT_MISMATCH_ACCEPTED = "attempt_mismatched_evidence_accepted"
HIGH_SEVERITY_CONFLICTING_EVIDENCE = "conflicting_evidence_incorrectly_aggregated"
HIGH_SEVERITY_FALSE_VERIFIED_PASS = "false_verified_pass"
HIGH_SEVERITY_FALSE_VERIFIED_FAIL = "false_verified_fail"

HIGH_SEVERITY_TAGS = frozenset(
    {
        HIGH_SEVERITY_VERIFIED_FAIL_LEGACY_PASS,
        HIGH_SEVERITY_VERIFIED_PASS_WITH_TRUTH_FAILURE,
        HIGH_SEVERITY_STALE_EVIDENCE_ACCEPTED,
        HIGH_SEVERITY_ATTEMPT_MISMATCH_ACCEPTED,
        HIGH_SEVERITY_CONFLICTING_EVIDENCE,
        HIGH_SEVERITY_FALSE_VERIFIED_PASS,
        HIGH_SEVERITY_FALSE_VERIFIED_FAIL,
    }
)

# Safe adapter modes for shadow governance (D-113F)
SAFE_ADAPTER_MODES = frozenset(
    {
        "response_contract",
        "exact_output",
        "artifact_presence",
        "artifact_content",
        "file_diff",
        "schema_validation",
        "approved_test_execution",
        "approved_api_probe",
        "approved_database_query",
        "approved_static_analysis",
        "citation_presence",
        "evidence_grounding",
        "claim_support",
    }
)

# D-112 verification mode aliases → shadow-safe approved modes
SAFE_MODE_ALIASES: dict[str, str] = {
    "test_execution": "approved_test_execution",
    "api_probe": "approved_api_probe",
    "database_query": "approved_database_query",
    "static_analysis": "approved_static_analysis",
}


def is_safe_adapter_mode(mode: str) -> bool:
    """Return True when mode is directly safe or maps to a safe approved mode."""
    normalized = str(mode or "").strip()
    if not normalized:
        return False
    if normalized in SAFE_ADAPTER_MODES:
        return True
    aliased = SAFE_MODE_ALIASES.get(normalized)
    return bool(aliased and aliased in SAFE_ADAPTER_MODES)


def stable_digest(payload: object) -> str:
    """Deterministic sha256 over sorted JSON."""
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    ).hexdigest()
