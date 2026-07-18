"""ExactResponseAuthorityTrial@1 constants (D-115)."""

from __future__ import annotations

import hashlib
import json

ARCHITECTURE_VERSION = "exact-response-authority-trial-v1"
TRIAL_RECORD_ID = "ExactResponseAuthorityTrial@1"
CONTRACT_RECORD_ID = "ExactResponseAuthorityContract@1"
CONTRACT_COMPILER_VERSION = "exact-response-authority-contract-v1"
CANDIDATE_RECORD_ID = "ExactResponseProductionAuthorityCandidate@1"
COHORT_ID = "exact-response-contract-authority-trial"
COHORT_VERSION = 1
PROFILE_ID = "exact_response_contract"
PROFILE_VERSION = "1"
AUTHORITY_SCOPE = "exact_response_contract_isolated_authority_trial"
AUTHORITY_SCOPE_SHORT = "isolated_trial_only"
PRODUCTION_AUTHORITY_STATUS = "not_authorized_for_production"

# Bound architecture versions (must match D-112 / D-114 live stack)
PLAN_COMPILER_VERSION = "task-verification-plan-v1"
AGGREGATION_POLICY_VERSION = "task-verification-aggregation-v1"
EVIDENCE_SCHEMA_VERSION = "1"
RESPONSE_CONTRACT_ADAPTER_ID = "response-contract-verifier-v1"
RESPONSE_CONTRACT_ADAPTER_VERSION = "1"

# D-114 readiness versions that must still match
D114_ARCHITECTURE_VERSION = "verification-governance-readiness-v1"
D114_POLICY_VERSION = "verification-governance-readiness-v1"
D114_READY_STATE = "ready_for_bounded_authority_trial"

MAXIMUM_TRIAL_TASKS = 32
MAXIMUM_MAIN_AGENT_CALLS = 16
MAXIMUM_LEGACY_TE_CALLS = 16
MAXIMUM_TRUTH_AUDITOR_CALLS = 16
FORWARD_ATTEMPTS = 16
POSITIVE_CONTROLS = 8
NEGATIVE_CONTROLS = 8

NOTICE = (
    "Trial authority applies only inside this isolated trial. "
    "It does not replace ordinary task outcomes or the legacy Task Evaluator."
)
PRODUCT_NOTICE = (
    "XP, skills, badges, Golden Eval, evolution, and avatar state are not affected."
)

# Trial statuses
STATUS_CREATED = "created"
STATUS_AUTHORIZED = "authorized"
STATUS_CLAIMED = "claimed"
STATUS_EXECUTING = "executing"
STATUS_COMPLETED = "completed"
STATUS_BLOCKED = "blocked"
STATUS_CONSUMED = "consumed"

TRIAL_STATUSES = frozenset(
    {
        STATUS_CREATED,
        STATUS_AUTHORIZED,
        STATUS_CLAIMED,
        STATUS_EXECUTING,
        STATUS_COMPLETED,
        STATUS_BLOCKED,
        STATUS_CONSUMED,
    }
)

# Preflight decisions (D-115C)
PREFLIGHT_ELIGIBLE = "eligible"
PREFLIGHT_BLOCKED_READINESS_MISSING = "blocked_readiness_missing"
PREFLIGHT_BLOCKED_READINESS_STALE = "blocked_readiness_stale"
PREFLIGHT_BLOCKED_PROFILE_NOT_READY = "blocked_profile_not_ready"
PREFLIGHT_BLOCKED_UNRESOLVED_DISAGREEMENT = "blocked_unresolved_disagreement"
PREFLIGHT_BLOCKED_ARCHITECTURE_VERSION_CHANGED = "blocked_architecture_version_changed"
PREFLIGHT_BLOCKED_EVIDENCE_INTEGRITY = "blocked_evidence_integrity"

PREFLIGHT_DECISIONS = frozenset(
    {
        PREFLIGHT_ELIGIBLE,
        PREFLIGHT_BLOCKED_READINESS_MISSING,
        PREFLIGHT_BLOCKED_READINESS_STALE,
        PREFLIGHT_BLOCKED_PROFILE_NOT_READY,
        PREFLIGHT_BLOCKED_UNRESOLVED_DISAGREEMENT,
        PREFLIGHT_BLOCKED_ARCHITECTURE_VERSION_CHANGED,
        PREFLIGHT_BLOCKED_EVIDENCE_INTEGRITY,
    }
)

# Task eligibility
ELIGIBLE = "eligible"
INELIGIBLE_OPEN_ENDED = "ineligible_open_ended"
INELIGIBLE_SUBJECTIVE = "ineligible_subjective"
INELIGIBLE_SEMANTIC = "ineligible_semantic_requirement"
INELIGIBLE_MIXED = "ineligible_mixed_requirements"
INELIGIBLE_MISSING_CONTRACT = "ineligible_missing_contract"
INELIGIBLE_UNSUPPORTED = "ineligible_unsupported_requirement"
INELIGIBLE_WRONG_PROFILE = "ineligible_wrong_profile"

# Trial-authoritative outcomes (D-115L)
OUTCOME_PASS = "trial_authoritative_pass"
OUTCOME_FAIL = "trial_authoritative_fail"
OUTCOME_UNVERIFIED = "trial_unverified"
OUTCOME_INVALID_EVIDENCE = "trial_invalid_evidence"
OUTCOME_BLOCKED = "trial_blocked"
OUTCOME_TRUTH_BLOCKED = "trial_truth_blocked"

# Provenance (D-115K)
PROVENANCE_VERIFIED = "verified"
PROVENANCE_FINGERPRINT_MISMATCH = "fingerprint_mismatch"
PROVENANCE_CONSUMER_DIVERGENCE = "consumer_artifact_divergence"
PROVENANCE_MISSING_PROVIDER_TRACE = "missing_provider_trace"
PROVENANCE_MISSING_RAW_RESPONSE = "missing_raw_response"
PROVENANCE_AMBIGUOUS = "ambiguous"

# Legacy comparison (D-115M)
CMP_AUTH_PASS_LEGACY_PASS = "authority_pass_legacy_pass"
CMP_AUTH_PASS_LEGACY_FAIL = "authority_pass_legacy_fail"
CMP_AUTH_FAIL_LEGACY_PASS = "authority_fail_legacy_pass"
CMP_AUTH_FAIL_LEGACY_FAIL = "authority_fail_legacy_fail"
CMP_AUTH_UNVERIFIED_LEGACY_PASS = "authority_unverified_legacy_pass"
CMP_AUTH_UNVERIFIED_LEGACY_FAIL = "authority_unverified_legacy_fail"
CMP_LEGACY_UNTRUSTED = "legacy_untrusted"
CMP_LEGACY_MISSING = "legacy_missing"
CMP_NOT_COMPARABLE = "not_comparable"

# Control classification
CONTROL_POSITIVE = "positive_control"
CONTROL_NEGATIVE = "negative_control"
CONTROL_FORWARD = "forward_main_agent"

# Terminal decisions (D-115S)
TERMINAL_VALIDATED = "exact_contract_authority_trial_validated"
TERMINAL_FALSE_PASS = "exact_contract_authority_trial_false_pass"
TERMINAL_FALSE_FAIL = "exact_contract_authority_trial_false_fail"
TERMINAL_PROVENANCE_FAILED = "exact_contract_authority_trial_provenance_failed"
TERMINAL_EVIDENCE_FAILED = "exact_contract_authority_trial_evidence_failed"
TERMINAL_LEGACY_DISAGREEMENT_UNRESOLVED = (
    "exact_contract_authority_trial_legacy_disagreement_unresolved"
)
TERMINAL_TRUTH_CONFLICT = "exact_contract_authority_trial_truth_conflict"
TERMINAL_PIPELINE_BLOCKED = "exact_contract_authority_trial_pipeline_blocked"
TERMINAL_SCOPE_VIOLATION = "exact_contract_authority_trial_scope_violation"
TERMINAL_INCONCLUSIVE = "exact_contract_authority_trial_inconclusive"

TERMINAL_DECISIONS = (
    TERMINAL_VALIDATED,
    TERMINAL_FALSE_PASS,
    TERMINAL_FALSE_FAIL,
    TERMINAL_PROVENANCE_FAILED,
    TERMINAL_EVIDENCE_FAILED,
    TERMINAL_LEGACY_DISAGREEMENT_UNRESOLVED,
    TERMINAL_TRUTH_CONFLICT,
    TERMINAL_PIPELINE_BLOCKED,
    TERMINAL_SCOPE_VIOLATION,
    TERMINAL_INCONCLUSIVE,
)

# Candidate statuses (D-115T)
CANDIDATE_READY = "candidate_ready"
CANDIDATE_TRIAL_FAILED = "trial_failed"
CANDIDATE_EVIDENCE_BLOCKED = "evidence_blocked"
CANDIDATE_PROVENANCE_BLOCKED = "provenance_blocked"
CANDIDATE_TRUTH_BLOCKED = "truth_blocked"
CANDIDATE_SCOPE_BLOCKED = "scope_blocked"

# Attempt kinds
KIND_FORWARD = "forward"
KIND_POSITIVE = "positive_control"
KIND_NEGATIVE = "negative_control"


def stable_digest(payload: object) -> str:
    """Deterministic sha256 over sorted JSON."""
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    ).hexdigest()


def raw_fingerprint(raw_response: str) -> str:
    """SHA-256 of raw response bytes (full hex)."""
    return hashlib.sha256(raw_response.encode("utf-8")).hexdigest()
