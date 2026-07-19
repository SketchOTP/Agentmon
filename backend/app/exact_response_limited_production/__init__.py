"""Exact response limited production package (D-117)."""

from app.exact_response_limited_production.cohort import (
    PROBE_COHORT_ID,
    build_activation_probe_cohort,
)
from app.exact_response_limited_production.comparison import (
    apply_truth_boundary,
    classify_legacy_comparison,
    classify_production_disagreement,
)
from app.exact_response_limited_production.eligibility import (
    bound_architecture_versions,
    preflight_deployment_eligibility,
    preflight_task_eligibility,
)
from app.exact_response_limited_production.kill_switch import evaluate_kill_triggers
from app.exact_response_limited_production.models import (
    ARCHITECTURE_VERSION,
    COMPLETION_RECORD_ID,
    DEPLOYMENT_RECORD_ID,
    DOWNSTREAM_POLICY,
    MAXIMUM_DURATION_DAYS,
    MAXIMUM_TASKS,
    NOTICE,
    PERMANENT_CANDIDATE_RECORD_ID,
    PRODUCT_NOTICE,
    PRODUCTION_AUTHORITY_STATUS,
    PROFILE_ID,
    RESPONSE_NOTICE,
    SAMPLE_NATURAL_PRODUCTION,
    SAMPLE_NOTICE,
    SAMPLE_STUB_ACTIVATION_PROBE,
    raw_fingerprint,
    stable_digest,
)
from app.exact_response_limited_production.policy import (
    build_permanent_authority_candidate,
    compute_deployment_metrics,
    decide_terminal,
)
from app.exact_response_limited_production.quarantine import (
    audit_consumer_skip,
    consumer_decision,
    list_prohibited_consumers,
)
from app.exact_response_limited_production.sample import (
    build_sample_ledger_row,
    classify_sample,
)

__all__ = [
    "ARCHITECTURE_VERSION",
    "COMPLETION_RECORD_ID",
    "DEPLOYMENT_RECORD_ID",
    "DOWNSTREAM_POLICY",
    "MAXIMUM_DURATION_DAYS",
    "MAXIMUM_TASKS",
    "NOTICE",
    "PERMANENT_CANDIDATE_RECORD_ID",
    "PROBE_COHORT_ID",
    "PRODUCT_NOTICE",
    "PRODUCTION_AUTHORITY_STATUS",
    "PROFILE_ID",
    "RESPONSE_NOTICE",
    "SAMPLE_NATURAL_PRODUCTION",
    "SAMPLE_NOTICE",
    "SAMPLE_STUB_ACTIVATION_PROBE",
    "apply_truth_boundary",
    "audit_consumer_skip",
    "bound_architecture_versions",
    "build_activation_probe_cohort",
    "build_permanent_authority_candidate",
    "build_sample_ledger_row",
    "classify_legacy_comparison",
    "classify_production_disagreement",
    "classify_sample",
    "compute_deployment_metrics",
    "consumer_decision",
    "decide_terminal",
    "evaluate_kill_triggers",
    "list_prohibited_consumers",
    "preflight_deployment_eligibility",
    "preflight_task_eligibility",
    "raw_fingerprint",
    "stable_digest",
]
