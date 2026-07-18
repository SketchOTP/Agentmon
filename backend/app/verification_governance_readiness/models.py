"""VerificationGovernanceProfile@1 / Readiness@1 constants (D-114)."""

from __future__ import annotations

import hashlib
import json

ARCHITECTURE_VERSION = "verification-governance-readiness-v1"
PROFILE_RECORD_ID = "VerificationGovernanceProfile@1"
READINESS_RECORD_ID = "VerificationGovernanceReadiness@1"
COHORT_ID = "verification-governance-readiness-cohort"
COHORT_VERSION = 1
SELECTION_POLICY_VERSION = "verification-governance-readiness-cohort@1"
POLICY_VERSION = "verification-governance-readiness-v1"
AUTHORITY_STATUS = "read_only_recommendation"

# Profile IDs
PROFILE_EXACT_RESPONSE_CONTRACT = "exact_response_contract"
PROFILE_ARTIFACT_DELIVERY = "artifact_delivery"
PROFILE_CODE_CHANGE_WITH_TESTS = "code_change_with_tests"
PROFILE_API_OPERATION = "api_operation"
PROFILE_DATABASE_OPERATION = "database_operation"
PROFILE_EVIDENCE_GROUNDED_FACTUAL = "evidence_grounded_factual"

PROFILE_IDS = (
    PROFILE_EXACT_RESPONSE_CONTRACT,
    PROFILE_ARTIFACT_DELIVERY,
    PROFILE_CODE_CHANGE_WITH_TESTS,
    PROFILE_API_OPERATION,
    PROFILE_DATABASE_OPERATION,
    PROFILE_EVIDENCE_GROUNDED_FACTUAL,
)

# Assignment states
ASSIGNED = "assigned"
MULTIPLE_PROFILES = "multiple_profiles"
NO_MATCHING_PROFILE = "no_matching_profile"
PROFILE_REQUIREMENTS_INCOMPLETE = "profile_requirements_incomplete"
UNSUPPORTED_REQUIRED_REQUIREMENT = "unsupported_required_requirement"
METADATA_INSUFFICIENT = "metadata_insufficient"

ASSIGNMENT_STATES = frozenset(
    {
        ASSIGNED,
        MULTIPLE_PROFILES,
        NO_MATCHING_PROFILE,
        PROFILE_REQUIREMENTS_INCOMPLETE,
        UNSUPPORTED_REQUIRED_REQUIREMENT,
        METADATA_INSUFFICIENT,
    }
)

# Profile readiness states (D-114H)
READY_FOR_BOUNDED_AUTHORITY_TRIAL = "ready_for_bounded_authority_trial"
INSUFFICIENT_SAMPLE = "insufficient_sample"
INSUFFICIENT_POSITIVE_CASES = "insufficient_positive_cases"
INSUFFICIENT_NEGATIVE_CASES = "insufficient_negative_cases"
COVERAGE_INSUFFICIENT = "coverage_insufficient"
METADATA_INSUFFICIENT_STATE = "metadata_insufficient"
ADAPTER_GAP = "adapter_gap"
ADAPTER_UNRELIABLE = "adapter_unreliable"
EVIDENCE_INTEGRITY_BLOCKED = "evidence_integrity_blocked"
FALSE_AUTHORITY_BLOCKED = "false_authority_blocked"
TRUTH_INTERACTION_BLOCKED = "truth_interaction_blocked"
HIGH_SEVERITY_DISAGREEMENT_UNRESOLVED = "high_severity_disagreement_unresolved"
NOT_ELIGIBLE_FOR_AUTOMATIC_AUTHORITY = "not_eligible_for_automatic_authority"

PROFILE_READINESS_STATES = frozenset(
    {
        READY_FOR_BOUNDED_AUTHORITY_TRIAL,
        INSUFFICIENT_SAMPLE,
        INSUFFICIENT_POSITIVE_CASES,
        INSUFFICIENT_NEGATIVE_CASES,
        COVERAGE_INSUFFICIENT,
        METADATA_INSUFFICIENT_STATE,
        ADAPTER_GAP,
        ADAPTER_UNRELIABLE,
        EVIDENCE_INTEGRITY_BLOCKED,
        FALSE_AUTHORITY_BLOCKED,
        TRUTH_INTERACTION_BLOCKED,
        HIGH_SEVERITY_DISAGREEMENT_UNRESOLVED,
        NOT_ELIGIBLE_FOR_AUTOMATIC_AUTHORITY,
    }
)

# Overall readiness states (D-114K)
OVERALL_READY = "ready"
OVERALL_PARTIAL_READINESS = "partial_readiness"
OVERALL_BLOCKED = "blocked"
OVERALL_INSUFFICIENT_EVIDENCE = "insufficient_evidence"
OVERALL_NOT_ELIGIBLE = "not_eligible"

OVERALL_STATES = frozenset(
    {
        OVERALL_READY,
        OVERALL_PARTIAL_READINESS,
        OVERALL_BLOCKED,
        OVERALL_INSUFFICIENT_EVIDENCE,
        OVERALL_NOT_ELIGIBLE,
    }
)

# Terminal decisions (D-114N)
TERMINAL_GOVERNANCE_READINESS_ESTABLISHED = "governance_readiness_established"
TERMINAL_GOVERNANCE_READINESS_PARTIAL = "governance_readiness_partial"
TERMINAL_GOVERNANCE_READINESS_EVIDENCE_INSUFFICIENT = "governance_readiness_evidence_insufficient"
TERMINAL_GOVERNANCE_READINESS_COVERAGE_BLOCKED = "governance_readiness_coverage_blocked"
TERMINAL_GOVERNANCE_READINESS_METADATA_BLOCKED = "governance_readiness_metadata_blocked"
TERMINAL_GOVERNANCE_READINESS_ADAPTER_BLOCKED = "governance_readiness_adapter_blocked"
TERMINAL_GOVERNANCE_READINESS_INTEGRITY_FAILED = "governance_readiness_integrity_failed"
TERMINAL_GOVERNANCE_READINESS_FALSE_AUTHORITY_DETECTED = "governance_readiness_false_authority_detected"

TERMINAL_DECISIONS = (
    TERMINAL_GOVERNANCE_READINESS_ESTABLISHED,
    TERMINAL_GOVERNANCE_READINESS_PARTIAL,
    TERMINAL_GOVERNANCE_READINESS_EVIDENCE_INSUFFICIENT,
    TERMINAL_GOVERNANCE_READINESS_COVERAGE_BLOCKED,
    TERMINAL_GOVERNANCE_READINESS_METADATA_BLOCKED,
    TERMINAL_GOVERNANCE_READINESS_ADAPTER_BLOCKED,
    TERMINAL_GOVERNANCE_READINESS_INTEGRITY_FAILED,
    TERMINAL_GOVERNANCE_READINESS_FALSE_AUTHORITY_DETECTED,
)

# Source markers
SOURCE_SHADOW = "shadow_verification"
SOURCE_ORDINARY_SHADOW = "ordinary_shadow_verification"
SOURCE_BENCHMARK_FIXTURE = "benchmark_fixture"


def stable_digest(payload: object) -> str:
    """Deterministic sha256 over sorted JSON."""
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    ).hexdigest()
