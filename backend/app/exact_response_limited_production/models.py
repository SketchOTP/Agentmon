"""ExactResponseProductionAuthorityDeployment@1 constants (D-117)."""

from __future__ import annotations

import hashlib
import json

ARCHITECTURE_VERSION = "exact-response-limited-production-v1"
DEPLOYMENT_RECORD_ID = "ExactResponseProductionAuthorityDeployment@1"
COMPLETION_RECORD_ID = "ExactResponseProductionCompletion@1"
PERMANENT_CANDIDATE_RECORD_ID = "ExactResponsePermanentAuthorityCandidate@1"
PROBE_COHORT_ID = "exact-response-limited-production-activation-probe"
PROFILE_ID = "exact_response_contract"
PROFILE_VERSION = "1"
AUTHORITY_SCOPE = "exact_response_contract_limited_production"
AUTHORITY_SCOPE_SHORT = "limited_production_exact_response_only"
PRODUCTION_AUTHORITY_STATUS = "not_authorized_for_unbounded_operation"
DOWNSTREAM_POLICY = "exact-response-authority-consequence-hold-v1"
MAXIMUM_TASKS = 100
MAXIMUM_DURATION_DAYS = 14
MINIMUM_COMPLETION_SAMPLE = 60
MAXIMUM_MAIN_AGENT_CALLS = 100
MAXIMUM_LEGACY_TE_CALLS = 100
MAXIMUM_TRUTH_AUDITOR_CALLS = 100
MAXIMUM_AUTHORIZATIONS = 1
MAXIMUM_ACTIVE_DEPLOYMENTS = 1

# Bound architecture versions (must match D-112 / D-114 / D-115 / D-116 live stack)
PLAN_COMPILER_VERSION = "task-verification-plan-v1"
AGGREGATION_POLICY_VERSION = "task-verification-aggregation-v1"
EVIDENCE_SCHEMA_VERSION = "1"
RESPONSE_CONTRACT_ADAPTER_ID = "response-contract-verifier-v1"
RESPONSE_CONTRACT_ADAPTER_VERSION = "1"
D114_ARCHITECTURE_VERSION = "verification-governance-readiness-v1"
D114_POLICY_VERSION = "verification-governance-readiness-v1"
D114_READY_STATE = "ready_for_bounded_authority_trial"
D116_ARCHITECTURE_VERSION = "exact-response-authority-canary-v1"
D116_TERMINAL_VALIDATED = "exact_response_authority_canary_validated"
D116_CANDIDATE_READY = "candidate_ready_for_limited_production"

NOTICE = (
    "Exact-response verification is the official completion authority only for "
    "eligible deterministic tasks in this bounded deployment."
)
PRODUCT_NOTICE = (
    "XP, learning, skills, unknowns, badges, Golden Eval, evolution, and avatar "
    "consequences remain disabled for these tasks."
)
RESPONSE_NOTICE = (
    "This completion decision is authoritative only within the bounded exact-response "
    "limited production deployment. It does not affect XP, skills, badges, Golden Eval, "
    "or evolution."
)
SAMPLE_NOTICE = (
    "Stubbed activation probes prove deployment mechanics but do not count toward "
    "permanent-authority evidence."
)

# Sample classifications (D-117C-B)
SAMPLE_NATURAL_PRODUCTION = "natural_production"
SAMPLE_CONTROLLED_LIVE_PROBE = "controlled_live_probe"
SAMPLE_STUB_ACTIVATION_PROBE = "stub_activation_probe"
SAMPLE_AUTOMATED_TEST = "automated_test"
SAMPLE_FIXTURE = "fixture"
SAMPLE_IDEMPOTENT_REPLAY = "idempotent_replay"
SAMPLE_ADMINISTRATIVE = "administrative"
SAMPLE_INELIGIBLE_TASK = "ineligible_task"
SAMPLE_INVALID_ATTEMPT = "invalid_attempt"

SAMPLE_CLASSIFICATIONS = frozenset(
    {
        SAMPLE_NATURAL_PRODUCTION,
        SAMPLE_CONTROLLED_LIVE_PROBE,
        SAMPLE_STUB_ACTIVATION_PROBE,
        SAMPLE_AUTOMATED_TEST,
        SAMPLE_FIXTURE,
        SAMPLE_IDEMPOTENT_REPLAY,
        SAMPLE_ADMINISTRATIVE,
        SAMPLE_INELIGIBLE_TASK,
        SAMPLE_INVALID_ATTEMPT,
    }
)
THRESHOLD_COUNTABLE_SAMPLES = frozenset({SAMPLE_NATURAL_PRODUCTION})

# Deployment statuses
STATUS_CREATED = "created"
STATUS_AUTHORIZED = "authorized"
STATUS_CLAIMED = "claimed"
STATUS_ACTIVE = "active"
STATUS_PAUSED = "paused"
STATUS_KILLED = "killed"
STATUS_COMPLETED = "completed"
STATUS_EXPIRED = "expired"
STATUS_ROLLED_BACK = "rolled_back"
STATUS_CONSUMED = "consumed"
STATUS_BLOCKED = "blocked"

DEPLOYMENT_STATUSES = frozenset(
    {
        STATUS_CREATED,
        STATUS_AUTHORIZED,
        STATUS_CLAIMED,
        STATUS_ACTIVE,
        STATUS_PAUSED,
        STATUS_KILLED,
        STATUS_COMPLETED,
        STATUS_EXPIRED,
        STATUS_ROLLED_BACK,
        STATUS_CONSUMED,
        STATUS_BLOCKED,
    }
)

# Kill switch
KILL_SWITCH_ARMED = "armed"
KILL_SWITCH_TRIGGERED_AUTOMATIC = "triggered_automatic"
KILL_SWITCH_TRIGGERED_OPERATOR = "triggered_operator"
KILL_SWITCH_COMPLETED_WITHOUT_TRIGGER = "completed_without_trigger"
KILL_SWITCH_NOT_APPLICABLE = "not_applicable"

# Preflight decisions (D-117D)
PREFLIGHT_ELIGIBLE = "eligible"
PREFLIGHT_BLOCKED_READINESS_STALE = "blocked_readiness_stale"
PREFLIGHT_BLOCKED_TRIAL_INVALID = "blocked_trial_invalid"
PREFLIGHT_BLOCKED_CANARY_INVALID = "blocked_canary_invalid"
PREFLIGHT_BLOCKED_CANDIDATE_NOT_READY = "blocked_candidate_not_ready"
PREFLIGHT_BLOCKED_ARCHITECTURE_DRIFT = "blocked_architecture_drift"
PREFLIGHT_BLOCKED_ADAPTER_DRIFT = "blocked_adapter_drift"
PREFLIGHT_BLOCKED_EVIDENCE_INTEGRITY = "blocked_evidence_integrity"
PREFLIGHT_BLOCKED_PROVENANCE_INTEGRITY = "blocked_provenance_integrity"
PREFLIGHT_BLOCKED_UNRESOLVED_DISAGREEMENT = "blocked_unresolved_disagreement"

PREFLIGHT_DECISIONS = frozenset(
    {
        PREFLIGHT_ELIGIBLE,
        PREFLIGHT_BLOCKED_READINESS_STALE,
        PREFLIGHT_BLOCKED_TRIAL_INVALID,
        PREFLIGHT_BLOCKED_CANARY_INVALID,
        PREFLIGHT_BLOCKED_CANDIDATE_NOT_READY,
        PREFLIGHT_BLOCKED_ARCHITECTURE_DRIFT,
        PREFLIGHT_BLOCKED_ADAPTER_DRIFT,
        PREFLIGHT_BLOCKED_EVIDENCE_INTEGRITY,
        PREFLIGHT_BLOCKED_PROVENANCE_INTEGRITY,
        PREFLIGHT_BLOCKED_UNRESOLVED_DISAGREEMENT,
    }
)

# Task eligibility (D-117E)
ELIGIBLE_EXACT_RESPONSE_CONTRACT = "eligible_exact_response_contract"
INELIGIBLE_MISSING_CONTRACT = "ineligible_missing_contract"
INELIGIBLE_INCOMPLETE_CONTRACT = "ineligible_incomplete_contract"
INELIGIBLE_SEMANTIC = "ineligible_semantic_requirement"
INELIGIBLE_SUBJECTIVE = "ineligible_subjective_requirement"
INELIGIBLE_EXTERNAL_STATE = "ineligible_external_state"
INELIGIBLE_MIXED = "ineligible_mixed_task"
INELIGIBLE_UNSUPPORTED_NORMALIZATION = "ineligible_unsupported_normalization"
INELIGIBLE_PROFILE_MISMATCH = "ineligible_profile_mismatch"
INELIGIBLE_OPEN_ENDED = "ineligible_open_ended"
DEPLOYMENT_INACTIVE = "deployment_inactive"

# Completion decisions
COMPLETION_VERIFIED_PASS = "verified_pass"
COMPLETION_VERIFIED_FAIL = "verified_fail"
COMPLETION_UNVERIFIED = "unverified"
COMPLETION_INVALID_EVIDENCE = "invalid_evidence"
COMPLETION_VERIFICATION_BLOCKED = "verification_blocked"
COMPLETION_TRUTH_BLOCKED = "truth_blocked"

# Official completion status mapping
OFFICIAL_PASSED = "passed"
OFFICIAL_FAILED = "failed"
OFFICIAL_UNVERIFIED = "unverified"
OFFICIAL_BLOCKED = "blocked"
OFFICIAL_TRUTH_BLOCKED = "truth_blocked"

AUTHORITY_SOURCE = "exact_response_verifier"
DOWNSTREAM_WITHHELD = "withheld"
CONSUMER_WITHHELD = "withheld_exact_response_authority_deployment"

# Authority outcomes from D-115 evaluator (reused)
AUTH_OUTCOME_PASS = "trial_authoritative_pass"
AUTH_OUTCOME_FAIL = "trial_authoritative_fail"
AUTH_OUTCOME_UNVERIFIED = "trial_unverified"
AUTH_OUTCOME_INVALID_EVIDENCE = "trial_invalid_evidence"
AUTH_OUTCOME_BLOCKED = "trial_blocked"
AUTH_OUTCOME_TRUTH_BLOCKED = "trial_truth_blocked"

PROVENANCE_VERIFIED = "verified"
PROVENANCE_CONSUMER_DIVERGENCE = "consumer_artifact_divergence"

# Terminal decisions (D-117V)
TERMINAL_VALIDATED = "exact_response_limited_production_validated"
TERMINAL_SAMPLE_INSUFFICIENT = "exact_response_limited_production_sample_insufficient"
TERMINAL_FALSE_PASS = "exact_response_limited_production_false_pass"
TERMINAL_FALSE_FAIL = "exact_response_limited_production_false_fail"
TERMINAL_PROFILE_VIOLATION = "exact_response_limited_production_profile_violation"
TERMINAL_PROVENANCE_FAILED = "exact_response_limited_production_provenance_failed"
TERMINAL_ARTIFACT_DIVERGENCE = "exact_response_limited_production_artifact_divergence"
TERMINAL_DISAGREEMENT_UNRESOLVED = "exact_response_limited_production_disagreement_unresolved"
TERMINAL_TRUTH_CONFLICT = "exact_response_limited_production_truth_conflict"
TERMINAL_CONSEQUENCE_VIOLATION = "exact_response_limited_production_consequence_violation"
TERMINAL_KILLED = "exact_response_limited_production_killed"
TERMINAL_EXPIRED = "exact_response_limited_production_expired"
TERMINAL_PIPELINE_BLOCKED = "exact_response_limited_production_pipeline_blocked"
TERMINAL_INCONCLUSIVE = "exact_response_limited_production_inconclusive"

TERMINAL_DECISIONS = (
    TERMINAL_VALIDATED,
    TERMINAL_SAMPLE_INSUFFICIENT,
    TERMINAL_FALSE_PASS,
    TERMINAL_FALSE_FAIL,
    TERMINAL_PROFILE_VIOLATION,
    TERMINAL_PROVENANCE_FAILED,
    TERMINAL_ARTIFACT_DIVERGENCE,
    TERMINAL_DISAGREEMENT_UNRESOLVED,
    TERMINAL_TRUTH_CONFLICT,
    TERMINAL_CONSEQUENCE_VIOLATION,
    TERMINAL_KILLED,
    TERMINAL_EXPIRED,
    TERMINAL_PIPELINE_BLOCKED,
    TERMINAL_INCONCLUSIVE,
)

# Permanent candidate statuses (D-117W)
CANDIDATE_READY_PERMANENT = "candidate_ready_for_permanent_completion_authority"
CANDIDATE_SAMPLE_INSUFFICIENT = "sample_insufficient"
CANDIDATE_DEPLOYMENT_FAILED = "deployment_failed"
CANDIDATE_EVIDENCE_BLOCKED = "evidence_blocked"
CANDIDATE_PROVENANCE_BLOCKED = "provenance_blocked"
CANDIDATE_CONSEQUENCE_BLOCKED = "consequence_blocked"
CANDIDATE_SCOPE_BLOCKED = "scope_blocked"

# Disagreement classifications (D-117K) — primary labels
DISAGREEMENT_LEGACY_FALSE_PASS = "legacy_false_pass"
DISAGREEMENT_LEGACY_FALSE_FAIL = "legacy_false_fail"
DISAGREEMENT_LEGACY_CONTRACT_MISINTERPRETATION = "legacy_contract_misinterpretation"
DISAGREEMENT_LEGACY_UNTRUSTED = "legacy_untrusted"
DISAGREEMENT_VERIFIER_PLAN_DEFECT = "verifier_plan_defect"
DISAGREEMENT_VERIFIER_ADAPTER_DEFECT = "verifier_adapter_defect"
DISAGREEMENT_CANONICAL_ARTIFACT_DIVERGENCE = "canonical_artifact_divergence"
DISAGREEMENT_TRUTH_DIMENSION_DIFFERENCE = "truth_dimension_difference"
DISAGREEMENT_UNRESOLVED = "unresolved"

# Concordance labels (D-117J)
CONCORDANCE_AUTH_PASS_LEGACY_PASS = "authority_pass_legacy_pass"
CONCORDANCE_AUTH_PASS_LEGACY_FAIL = "authority_pass_legacy_fail"
CONCORDANCE_AUTH_FAIL_LEGACY_PASS = "authority_fail_legacy_pass"
CONCORDANCE_AUTH_FAIL_LEGACY_FAIL = "authority_fail_legacy_fail"
CONCORDANCE_AUTH_UNVERIFIED_LEGACY_PASS = "authority_unverified_legacy_pass"
CONCORDANCE_AUTH_UNVERIFIED_LEGACY_FAIL = "authority_unverified_legacy_fail"
CONCORDANCE_LEGACY_UNTRUSTED = "legacy_untrusted"
CONCORDANCE_LEGACY_MISSING = "legacy_missing"
CONCORDANCE_ARTIFACT_NOT_COMPARABLE = "artifact_not_comparable"

# Legacy canary disagreement labels kept for mapping
DISAGREEMENT_AUTH_PASS_LEGACY_FAIL = "disagreement_authority_pass_legacy_fail"
DISAGREEMENT_AUTH_FAIL_LEGACY_PASS = "disagreement_authority_fail_legacy_pass"
DISAGREEMENT_AUTH_UNVERIFIED_LEGACY_PASS = "disagreement_authority_unverified_legacy_pass"
DISAGREEMENT_AUTH_UNVERIFIED_LEGACY_FAIL = "disagreement_authority_unverified_legacy_fail"
DISAGREEMENT_LEGACY_MISSING = "disagreement_legacy_missing"
DISAGREEMENT_NOT_COMPARABLE = "disagreement_not_comparable"

HIGH_SEVERITY_DISAGREEMENTS = frozenset(
    {
        DISAGREEMENT_LEGACY_FALSE_PASS,
        DISAGREEMENT_LEGACY_FALSE_FAIL,
        DISAGREEMENT_UNRESOLVED,
        DISAGREEMENT_AUTH_PASS_LEGACY_FAIL,
        DISAGREEMENT_AUTH_FAIL_LEGACY_PASS,
    }
)


def stable_digest(payload: object) -> str:
    """Deterministic sha256 over sorted JSON."""
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    ).hexdigest()


def raw_fingerprint(raw_response: str) -> str:
    """SHA-256 of raw response bytes (full hex)."""
    return hashlib.sha256(raw_response.encode("utf-8")).hexdigest()


def map_authority_to_completion(authority_outcome: str) -> str:
    """Map D-115 authority outcome to D-117 completion decision."""
    mapping = {
        AUTH_OUTCOME_PASS: COMPLETION_VERIFIED_PASS,
        AUTH_OUTCOME_FAIL: COMPLETION_VERIFIED_FAIL,
        AUTH_OUTCOME_UNVERIFIED: COMPLETION_UNVERIFIED,
        AUTH_OUTCOME_INVALID_EVIDENCE: COMPLETION_INVALID_EVIDENCE,
        AUTH_OUTCOME_BLOCKED: COMPLETION_VERIFICATION_BLOCKED,
        AUTH_OUTCOME_TRUTH_BLOCKED: COMPLETION_TRUTH_BLOCKED,
    }
    return mapping.get(authority_outcome, COMPLETION_UNVERIFIED)


def map_completion_to_official(completion_decision: str) -> str:
    """Map completion decision to official completion status."""
    mapping = {
        COMPLETION_VERIFIED_PASS: OFFICIAL_PASSED,
        COMPLETION_VERIFIED_FAIL: OFFICIAL_FAILED,
        COMPLETION_UNVERIFIED: OFFICIAL_UNVERIFIED,
        COMPLETION_INVALID_EVIDENCE: OFFICIAL_BLOCKED,
        COMPLETION_VERIFICATION_BLOCKED: OFFICIAL_BLOCKED,
        COMPLETION_TRUTH_BLOCKED: OFFICIAL_TRUTH_BLOCKED,
    }
    return mapping.get(completion_decision, OFFICIAL_UNVERIFIED)
