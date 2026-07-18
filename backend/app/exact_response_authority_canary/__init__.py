"""Exact response authority canary package (D-116)."""

from app.exact_response_authority_canary.cohort import build_canary_cohort
from app.exact_response_authority_canary.comparison import (
    apply_truth_boundary,
    classify_canary_disagreement,
    classify_legacy_comparison,
)
from app.exact_response_authority_canary.eligibility import (
    bound_architecture_versions,
    preflight_canary_eligibility,
    preflight_task_eligibility,
)
from app.exact_response_authority_canary.kill_switch import evaluate_kill_triggers
from app.exact_response_authority_canary.models import (
    ARCHITECTURE_VERSION,
    CANARY_RECORD_ID,
    COHORT_ID,
    COMPLETION_RECORD_ID,
    DEPLOYMENT_CANDIDATE_RECORD_ID,
    DOWNSTREAM_POLICY,
    MAXIMUM_TASKS,
    NOTICE,
    PRODUCT_NOTICE,
    PRODUCTION_AUTHORITY_STATUS,
    PROFILE_ID,
    RESPONSE_NOTICE,
    stable_digest,
    raw_fingerprint,
)
from app.exact_response_authority_canary.policy import (
    build_deployment_candidate,
    compute_canary_metrics,
    decide_terminal,
)
from app.exact_response_authority_canary.quarantine import (
    audit_consumer_skip,
    consumer_decision,
    list_prohibited_consumers,
)

__all__ = [
    "ARCHITECTURE_VERSION",
    "CANARY_RECORD_ID",
    "COHORT_ID",
    "COMPLETION_RECORD_ID",
    "DEPLOYMENT_CANDIDATE_RECORD_ID",
    "DOWNSTREAM_POLICY",
    "MAXIMUM_TASKS",
    "NOTICE",
    "PRODUCT_NOTICE",
    "PRODUCTION_AUTHORITY_STATUS",
    "PROFILE_ID",
    "RESPONSE_NOTICE",
    "apply_truth_boundary",
    "audit_consumer_skip",
    "bound_architecture_versions",
    "build_canary_cohort",
    "build_deployment_candidate",
    "classify_canary_disagreement",
    "classify_legacy_comparison",
    "compute_canary_metrics",
    "consumer_decision",
    "decide_terminal",
    "evaluate_kill_triggers",
    "list_prohibited_consumers",
    "preflight_canary_eligibility",
    "preflight_task_eligibility",
    "raw_fingerprint",
    "stable_digest",
]
