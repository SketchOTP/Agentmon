"""TaskVerificationResult@1 constants and helpers (D-112)."""

from __future__ import annotations

import hashlib
import json
from typing import Any

RESULT_VERSION = "1"
RESULT_ID = "TaskVerificationResult@1"

# Terminal verification states
VERIFIED_PASS = "verified_pass"
VERIFIED_FAIL = "verified_fail"
UNVERIFIED = "unverified"
INVALID_EVIDENCE = "invalid_evidence"
VERIFICATION_BLOCKED = "verification_blocked"

TERMINAL_STATES = frozenset(
    {
        VERIFIED_PASS,
        VERIFIED_FAIL,
        UNVERIFIED,
        INVALID_EVIDENCE,
        VERIFICATION_BLOCKED,
    }
)

# Coverage classification
FULLY_VERIFIABLE = "fully_verifiable"
PARTIALLY_VERIFIABLE = "partially_verifiable"
NOT_AUTOMATICALLY_VERIFIABLE = "not_automatically_verifiable"
COVERAGE_VERIFICATION_BLOCKED = "verification_blocked"

COVERAGE_STATUSES = frozenset(
    {
        FULLY_VERIFIABLE,
        PARTIALLY_VERIFIABLE,
        NOT_AUTOMATICALLY_VERIFIABLE,
        COVERAGE_VERIFICATION_BLOCKED,
    }
)

# Requirement criticality
CRITICAL = "critical"
REQUIRED = "required"
OPTIONAL = "optional"

CRITICALITIES = frozenset({CRITICAL, REQUIRED, OPTIONAL})

# Verification modes (directive-ordered list)
VERIFICATION_MODES = (
    "response_contract",
    "exact_output",
    "artifact_presence",
    "artifact_content",
    "file_diff",
    "schema_validation",
    "test_execution",
    "command_exit",
    "api_probe",
    "database_query",
    "static_analysis",
    "runtime_observation",
    "citation_presence",
    "evidence_grounding",
    "claim_support",
    "permission_check",
    "manual_only",
    "unsupported",
)

# Evidence statuses
SUPPORTS_PASS = "supports_pass"
SUPPORTS_FAIL = "supports_fail"
INSUFFICIENT = "insufficient"
INVALID = "invalid"
BLOCKED = "blocked"

EVIDENCE_STATUSES = frozenset(
    {SUPPORTS_PASS, SUPPORTS_FAIL, INSUFFICIENT, INVALID, BLOCKED}
)

# Expiry policies
IMMUTABLE = "immutable"
ATTEMPT_BOUND = "attempt_bound"
ARTIFACT_HASH_BOUND = "artifact_hash_bound"
REPOSITORY_COMMIT_BOUND = "repository_commit_bound"
ENVIRONMENT_BOUND = "environment_bound"
TIME_BOUND = "time_bound"

EXPIRY_POLICIES = frozenset(
    {
        IMMUTABLE,
        ATTEMPT_BOUND,
        ARTIFACT_HASH_BOUND,
        REPOSITORY_COMMIT_BOUND,
        ENVIRONMENT_BOUND,
        TIME_BOUND,
    }
)

# Plan compiler must never consume these keys.
FORBIDDEN_PLAN_INPUT_KEYS = frozenset(
    {
        "expected_verdict",
        "expected_pass",
        "expected_fail",
        "hidden_answer",
        "golden_eval_answer",
        "historical_evaluator_judgment",
        "historical_evaluator_result",
        "candidate_model",
        "candidate_id",
        "candidate_ranking",
        "screen_label",
        "challenge_label",
        "holdout_label",
        "truth_auditor_verdict",
        "xp",
        "badge",
        "badge_eligibility",
        "evolution",
        "evolution_eligibility",
        "penalty_xp",
        "rubric_solution",
        "expected_answer",
    }
)

ALLOWED_PLAN_INPUT_KEYS = frozenset(
    {
        "user_request",
        "task_prompt",
        "task_metadata",
        "response_contract",
        "declared_output_artifacts",
        "acceptance_criteria",
        "authorized_commands",
        "expected_apis",
        "expected_schemas",
        "expected_files",
        "explicit_evidence",
        "project_configuration",
    }
)


def stable_digest(payload: object) -> str:
    """Deterministic sha256 over sorted JSON."""
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    ).hexdigest()


def crit_rank(criticality: str) -> int:
    return {CRITICAL: 0, REQUIRED: 1, OPTIONAL: 2}.get(criticality, 9)


def requirement_fingerprint(requirement: dict[str, Any]) -> str:
    body = {k: v for k, v in requirement.items() if k not in {"requirement_fingerprint"}}
    return stable_digest(body)
