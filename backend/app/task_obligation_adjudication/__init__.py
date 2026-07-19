"""Task-obligation compiler + atomic semantic adjudication (D-111)."""

from app.task_obligation_adjudication.aggregation import (
    AGGREGATION_POLICY_VERSION,
    ARCHITECTURE_VERSION,
    FINAL_TRUSTED_FAIL,
    FINAL_TRUSTED_PASS,
    FINAL_UNSCORABLE,
    FINAL_UNTRUSTED,
    aggregate_obligation_verdict,
)
from app.task_obligation_adjudication.atomic_judgment import (
    ATOMIC_FIELD_MAP_VERSION,
    ATOMIC_PARSER_VERSION,
    ATOMIC_PROMPT_VERSION,
    ATOMIC_SCHEMA_IDENTITY,
    ATOMIC_SCHEMA_VERSION,
    ATOMIC_SYSTEM_PROMPT,
    build_atomic_user_prompt,
    parse_atomic_judgment,
)
from app.task_obligation_adjudication.candidates import obligation_candidate_pool
from app.task_obligation_adjudication.diagnosis import (
    diagnosis_summary,
    load_d110_semantic_failure_diagnosis,
)
from app.task_obligation_adjudication.fixtures import (
    run_atomic_protocol_fixtures,
    run_obligation_compiler_fixtures,
)
from app.task_obligation_adjudication.obligation_compiler import (
    COMPILER_VERSION,
    OBLIGATION_SET_ID,
    compile_task_obligation_set,
)
from app.task_obligation_adjudication.policy import (
    AUTHORIZATION_SCOPE,
    NOTICE,
    PROMOTION_STATUS,
    SELECTION_POLICY_VERSION,
    decide_terminal,
    enrich_challenge_metrics,
    enrich_screen_metrics,
    holdout_ta_qualifies,
    holdout_te_qualifies,
    rank_challenge_candidates,
    rank_screen_candidates,
)

__all__ = [
    "AGGREGATION_POLICY_VERSION",
    "ARCHITECTURE_VERSION",
    "ATOMIC_FIELD_MAP_VERSION",
    "ATOMIC_PARSER_VERSION",
    "ATOMIC_PROMPT_VERSION",
    "ATOMIC_SCHEMA_IDENTITY",
    "ATOMIC_SCHEMA_VERSION",
    "ATOMIC_SYSTEM_PROMPT",
    "AUTHORIZATION_SCOPE",
    "COMPILER_VERSION",
    "FINAL_TRUSTED_FAIL",
    "FINAL_TRUSTED_PASS",
    "FINAL_UNSCORABLE",
    "FINAL_UNTRUSTED",
    "NOTICE",
    "OBLIGATION_SET_ID",
    "PROMOTION_STATUS",
    "SELECTION_POLICY_VERSION",
    "aggregate_obligation_verdict",
    "build_atomic_user_prompt",
    "compile_task_obligation_set",
    "decide_terminal",
    "diagnosis_summary",
    "enrich_challenge_metrics",
    "enrich_screen_metrics",
    "holdout_ta_qualifies",
    "holdout_te_qualifies",
    "load_d110_semantic_failure_diagnosis",
    "obligation_candidate_pool",
    "parse_atomic_judgment",
    "rank_challenge_candidates",
    "rank_screen_candidates",
    "run_atomic_protocol_fixtures",
    "run_obligation_compiler_fixtures",
]
