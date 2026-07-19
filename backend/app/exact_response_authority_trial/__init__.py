"""Exact response authority trial package (D-115)."""

from app.exact_response_authority_trial.cohort import build_authority_trial_cohort
from app.exact_response_authority_trial.contract import compile_exact_response_authority_contract
from app.exact_response_authority_trial.eligibility import (
    preflight_readiness,
    preflight_task_eligibility,
)
from app.exact_response_authority_trial.evaluator import evaluate_exact_authority
from app.exact_response_authority_trial.models import (
    ARCHITECTURE_VERSION,
    NOTICE,
    PRODUCT_NOTICE,
    PRODUCTION_AUTHORITY_STATUS,
    PROFILE_ID,
    TRIAL_RECORD_ID,
)
from app.exact_response_authority_trial.policy import (
    build_production_authority_candidate,
    compute_trial_metrics,
    decide_terminal,
)

__all__ = [
    "ARCHITECTURE_VERSION",
    "NOTICE",
    "PRODUCT_NOTICE",
    "PRODUCTION_AUTHORITY_STATUS",
    "PROFILE_ID",
    "TRIAL_RECORD_ID",
    "build_authority_trial_cohort",
    "build_production_authority_candidate",
    "compile_exact_response_authority_contract",
    "compute_trial_metrics",
    "decide_terminal",
    "evaluate_exact_authority",
    "preflight_readiness",
    "preflight_task_eligibility",
]
