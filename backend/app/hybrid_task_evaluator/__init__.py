"""Hybrid Task Evaluator — deterministic gate + semantic residual (D-110)."""

from app.hybrid_task_evaluator.aggregation import (
    AGGREGATION_POLICY_VERSION,
    HYBRID_ARCHITECTURE_VERSION,
    aggregate_hybrid_verdict,
)
from app.hybrid_task_evaluator.candidates import hybrid_candidate_pool
from app.hybrid_task_evaluator.contract import (
    CONTRACT_ID,
    CONTRACT_VERSION,
    compile_task_evaluation_contract,
    contract_fingerprint,
)
from app.hybrid_task_evaluator.deterministic_gate import (
    DETERMINISTIC_GATE_VERSION,
    evaluate_deterministic,
)
from app.hybrid_task_evaluator.fixtures import run_deterministic_fixtures
from app.hybrid_task_evaluator.policy import (
    AUTHORIZATION_SCOPE,
    SELECTION_POLICY_VERSION,
    decide_terminal,
    enrich_challenge_metrics,
    enrich_screen_metrics,
    holdout_ta_qualifies,
    holdout_te_qualifies,
    rank_challenge_candidates,
    rank_screen_candidates,
)
from app.hybrid_task_evaluator.semantic_schema import (
    SEMANTIC_FIELD_MAP_VERSION,
    SEMANTIC_SCHEMA_IDENTITY,
    SEMANTIC_SCHEMA_VERSION,
    SEMANTIC_SYSTEM_PROMPT,
    build_semantic_user_prompt,
    map_semantic_result,
)

__all__ = [
    "AGGREGATION_POLICY_VERSION",
    "AUTHORIZATION_SCOPE",
    "CONTRACT_ID",
    "CONTRACT_VERSION",
    "DETERMINISTIC_GATE_VERSION",
    "HYBRID_ARCHITECTURE_VERSION",
    "SELECTION_POLICY_VERSION",
    "SEMANTIC_FIELD_MAP_VERSION",
    "SEMANTIC_SCHEMA_IDENTITY",
    "SEMANTIC_SCHEMA_VERSION",
    "SEMANTIC_SYSTEM_PROMPT",
    "aggregate_hybrid_verdict",
    "build_semantic_user_prompt",
    "compile_task_evaluation_contract",
    "contract_fingerprint",
    "decide_terminal",
    "enrich_challenge_metrics",
    "enrich_screen_metrics",
    "evaluate_deterministic",
    "holdout_ta_qualifies",
    "holdout_te_qualifies",
    "hybrid_candidate_pool",
    "map_semantic_result",
    "rank_challenge_candidates",
    "rank_screen_candidates",
    "run_deterministic_fixtures",
]
