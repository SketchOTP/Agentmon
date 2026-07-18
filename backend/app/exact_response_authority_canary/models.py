"""ExactResponseAuthorityCanary@1 constants (D-116)."""

from __future__ import annotations

import hashlib
import json

ARCHITECTURE_VERSION = "exact-response-authority-canary-v1"
CANARY_RECORD_ID = "ExactResponseAuthorityCanary@1"
COMPLETION_RECORD_ID = "CanaryAuthoritativeCompletion@1"
DEPLOYMENT_CANDIDATE_RECORD_ID = "ExactResponseProductionAuthorityDeploymentCandidate@1"
COHORT_ID = "exact-response-ordinary-pipeline-canary"
COHORT_VERSION = 1
PROFILE_ID = "exact_response_contract"
PROFILE_VERSION = "1"
AUTHORITY_SCOPE = "exact_response_contract_ordinary_pipeline_canary"
AUTHORITY_SCOPE_SHORT = "ordinary_pipeline_canary_only"
PRODUCTION_AUTHORITY_STATUS = "not_authorized_for_permanent_production"
DOWNSTREAM_POLICY = "exact-authority-canary-no-consumption-v1"
MAXIMUM_TASKS = 24
MAXIMUM_DURATION_HOURS = 72
MAXIMUM_MAIN_AGENT_CALLS = 24
MAXIMUM_LEGACY_TE_CALLS = 24
MAXIMUM_TRUTH_AUDITOR_CALLS = 24
MAXIMUM_AUTHORIZATIONS = 1

# Bound architecture versions (must match D-112 / D-114 / D-115 live stack)
PLAN_COMPILER_VERSION = "task-verification-plan-v1"
AGGREGATION_POLICY_VERSION = "task-verification-aggregation-v1"
EVIDENCE_SCHEMA_VERSION = "1"
RESPONSE_CONTRACT_ADAPTER_ID = "response-contract-verifier-v1"
RESPONSE_CONTRACT_ADAPTER_VERSION = "1"
D114_ARCHITECTURE_VERSION = "verification-governance-readiness-v1"
D114_POLICY_VERSION = "verification-governance-readiness-v1"
D114_READY_STATE = "ready_for_bounded_authority_trial"

NOTICE = (
    "This canary uses exact-response verification as completion authority only "
    "for eligible canary tasks."
)
PRODUCT_NOTICE = (
    "Legacy evaluation continues in dual-run mode. XP, learning, skills, badges, "
    "Golden Eval, evolution, and avatar state remain disabled for canary tasks."
)
RESPONSE_NOTICE = (
    "This completion decision is authoritative only within the bounded exact-response "
    "canary. It does not affect XP, skills, badges, Golden Eval, or evolution."
)

# Canary statuses
STATUS_CREATED = "created"
STATUS_AUTHORIZED = "authorized"
STATUS_CLAIMED = "claimed"
STATUS_ACTIVE = "active"
STATUS_PAUSED = "paused"
STATUS_KILLED = "killed"
STATUS_COMPLETED = "completed"
STATUS_EXPIRED = "expired"
STATUS_CONSUMED = "consumed"
STATUS_BLOCKED = "blocked"

CANARY_STATUSES = frozenset(
    {
        STATUS_CREATED,
        STATUS_AUTHORIZED,
        STATUS_CLAIMED,
        STATUS_ACTIVE,
        STATUS_PAUSED,
        STATUS_KILLED,
        STATUS_COMPLETED,
        STATUS_EXPIRED,
        STATUS_CONSUMED,
        STATUS_BLOCKED,
    }
)

# Kill switch
KILL_SWITCH_ARMED = "armed"
KILL_SWITCH_TRIGGERED_AUTOMATIC = "triggered_automatic"
KILL_SWITCH_TRIGGERED_OPERATOR = "triggered_operator"
KILL_SWITCH_NOT_APPLICABLE = "not_applicable"

# Preflight decisions (D-116D)
PREFLIGHT_ELIGIBLE = "eligible"
PREFLIGHT_BLOCKED_READINESS_MISSING = "blocked_readiness_missing"
PREFLIGHT_BLOCKED_READINESS_STALE = "blocked_readiness_stale"
PREFLIGHT_BLOCKED_TRIAL_MISSING = "blocked_trial_missing"
PREFLIGHT_BLOCKED_TRIAL_NOT_VALIDATED = "blocked_trial_not_validated"
PREFLIGHT_BLOCKED_CANDIDATE_MISSING = "blocked_candidate_missing"
PREFLIGHT_BLOCKED_CANDIDATE_NOT_READY = "blocked_candidate_not_ready"
PREFLIGHT_BLOCKED_ARCHITECTURE_VERSION_CHANGED = "blocked_architecture_version_changed"
PREFLIGHT_BLOCKED_EVIDENCE_INTEGRITY = "blocked_evidence_integrity"
PREFLIGHT_BLOCKED_PROVENANCE_INTEGRITY = "blocked_provenance_integrity"

PREFLIGHT_DECISIONS = frozenset(
    {
        PREFLIGHT_ELIGIBLE,
        PREFLIGHT_BLOCKED_READINESS_MISSING,
        PREFLIGHT_BLOCKED_READINESS_STALE,
        PREFLIGHT_BLOCKED_TRIAL_MISSING,
        PREFLIGHT_BLOCKED_TRIAL_NOT_VALIDATED,
        PREFLIGHT_BLOCKED_CANDIDATE_MISSING,
        PREFLIGHT_BLOCKED_CANDIDATE_NOT_READY,
        PREFLIGHT_BLOCKED_ARCHITECTURE_VERSION_CHANGED,
        PREFLIGHT_BLOCKED_EVIDENCE_INTEGRITY,
        PREFLIGHT_BLOCKED_PROVENANCE_INTEGRITY,
    }
)

# Task eligibility (D-116E)
ELIGIBLE_EXACT_RESPONSE_CONTRACT = "eligible_exact_response_contract"
INELIGIBLE_OPEN_ENDED = "ineligible_open_ended"
INELIGIBLE_SUBJECTIVE = "ineligible_subjective"
INELIGIBLE_SEMANTIC = "ineligible_semantic_requirement"
INELIGIBLE_MIXED = "ineligible_mixed_requirements"
INELIGIBLE_MISSING_CONTRACT = "ineligible_missing_contract"
INELIGIBLE_UNSUPPORTED = "ineligible_unsupported_requirement"
INELIGIBLE_WRONG_PROFILE = "ineligible_wrong_profile"

# Completion decisions (D-116)
COMPLETION_VERIFIED_PASS = "verified_pass"
COMPLETION_VERIFIED_FAIL = "verified_fail"
COMPLETION_UNVERIFIED = "unverified"
COMPLETION_INVALID_EVIDENCE = "invalid_evidence"
COMPLETION_VERIFICATION_BLOCKED = "verification_blocked"
COMPLETION_TRUTH_BLOCKED = "truth_blocked"

# Authority outcomes from D-115 evaluator (reused)
AUTH_OUTCOME_PASS = "trial_authoritative_pass"
AUTH_OUTCOME_FAIL = "trial_authoritative_fail"
AUTH_OUTCOME_UNVERIFIED = "trial_unverified"
AUTH_OUTCOME_INVALID_EVIDENCE = "trial_invalid_evidence"
AUTH_OUTCOME_BLOCKED = "trial_blocked"
AUTH_OUTCOME_TRUTH_BLOCKED = "trial_truth_blocked"

# Provenance (reused labels)
PROVENANCE_VERIFIED = "verified"
PROVENANCE_CONSUMER_DIVERGENCE = "consumer_artifact_divergence"

# Terminal decisions (D-116V)
TERMINAL_VALIDATED = "exact_response_authority_canary_validated"
TERMINAL_FALSE_PASS = "exact_response_authority_canary_false_pass"
TERMINAL_FALSE_FAIL = "exact_response_authority_canary_false_fail"
TERMINAL_PROVENANCE_FAILED = "exact_response_authority_canary_provenance_failed"
TERMINAL_ARTIFACT_DIVERGENCE = "exact_response_authority_canary_artifact_divergence"
TERMINAL_DISAGREEMENT_UNRESOLVED = "exact_response_authority_canary_disagreement_unresolved"
TERMINAL_TRUTH_CONFLICT = "exact_response_authority_canary_truth_conflict"
TERMINAL_SCOPE_VIOLATION = "exact_response_authority_canary_scope_violation"
TERMINAL_KILLED = "exact_response_authority_canary_killed"
TERMINAL_EXPIRED = "exact_response_authority_canary_expired"
TERMINAL_PIPELINE_BLOCKED = "exact_response_authority_canary_pipeline_blocked"
TERMINAL_INCONCLUSIVE = "exact_response_authority_canary_inconclusive"

TERMINAL_DECISIONS = (
    TERMINAL_VALIDATED,
    TERMINAL_FALSE_PASS,
    TERMINAL_FALSE_FAIL,
    TERMINAL_PROVENANCE_FAILED,
    TERMINAL_ARTIFACT_DIVERGENCE,
    TERMINAL_DISAGREEMENT_UNRESOLVED,
    TERMINAL_TRUTH_CONFLICT,
    TERMINAL_SCOPE_VIOLATION,
    TERMINAL_KILLED,
    TERMINAL_EXPIRED,
    TERMINAL_PIPELINE_BLOCKED,
    TERMINAL_INCONCLUSIVE,
)

# Candidate statuses (D-116)
CANDIDATE_READY_LIMITED = "candidate_ready_for_limited_production"
CANDIDATE_CANARY_FAILED = "canary_failed"
CANDIDATE_INCOMPLETE = "canary_incomplete"
CANDIDATE_EVIDENCE_BLOCKED = "evidence_blocked"
CANDIDATE_PROVENANCE_BLOCKED = "provenance_blocked"
CANDIDATE_TRUTH_BLOCKED = "truth_blocked"
CANDIDATE_SCOPE_BLOCKED = "scope_blocked"

# Disagreement classifications (D-116O)
DISAGREEMENT_AUTH_PASS_LEGACY_FAIL = "disagreement_authority_pass_legacy_fail"
DISAGREEMENT_AUTH_FAIL_LEGACY_PASS = "disagreement_authority_fail_legacy_pass"
DISAGREEMENT_AUTH_UNVERIFIED_LEGACY_PASS = "disagreement_authority_unverified_legacy_pass"
DISAGREEMENT_AUTH_UNVERIFIED_LEGACY_FAIL = "disagreement_authority_unverified_legacy_fail"
DISAGREEMENT_LEGACY_UNTRUSTED = "disagreement_legacy_untrusted"
DISAGREEMENT_LEGACY_MISSING = "disagreement_legacy_missing"
DISAGREEMENT_NOT_COMPARABLE = "disagreement_not_comparable"
DISAGREEMENT_UNRESOLVED = "disagreement_unresolved"

HIGH_SEVERITY_DISAGREEMENTS = frozenset(
    {
        DISAGREEMENT_AUTH_PASS_LEGACY_FAIL,
        DISAGREEMENT_AUTH_FAIL_LEGACY_PASS,
        DISAGREEMENT_UNRESOLVED,
    }
)

# Quarantine consumer skip decision
CONSUMER_SKIPPED_CANARY = "skipped_canary"


def stable_digest(payload: object) -> str:
    """Deterministic sha256 over sorted JSON."""
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    ).hexdigest()


def raw_fingerprint(raw_response: str) -> str:
    """SHA-256 of raw response bytes (full hex)."""
    return hashlib.sha256(raw_response.encode("utf-8")).hexdigest()


def map_authority_to_completion(authority_outcome: str) -> str:
    """Map D-115 authority outcome to D-116 completion decision."""
    mapping = {
        AUTH_OUTCOME_PASS: COMPLETION_VERIFIED_PASS,
        AUTH_OUTCOME_FAIL: COMPLETION_VERIFIED_FAIL,
        AUTH_OUTCOME_UNVERIFIED: COMPLETION_UNVERIFIED,
        AUTH_OUTCOME_INVALID_EVIDENCE: COMPLETION_INVALID_EVIDENCE,
        AUTH_OUTCOME_BLOCKED: COMPLETION_VERIFICATION_BLOCKED,
        AUTH_OUTCOME_TRUTH_BLOCKED: COMPLETION_TRUTH_BLOCKED,
    }
    return mapping.get(authority_outcome, COMPLETION_UNVERIFIED)
