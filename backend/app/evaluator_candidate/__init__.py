"""Evaluator candidate selection subsystem (D-105).

Discovers, screens, and confirms independent Task Evaluator and Truth Auditor
candidates against frozen answers without Main Agent calls.
"""

from app.evaluator_candidate.discovery import (
    EvaluatorCandidate,
    discover_evaluator_candidates,
    freeze_candidate_manifest,
)
from app.evaluator_candidate.holdout import (
    HOLDOUT_CORPUS_ID,
    HOLDOUT_CORPUS_VERSION,
    HOLDOUT_PARTITION,
    build_holdout_partition,
    holdout_fingerprint,
    holdout_summary,
    validate_holdout_class_balance,
)
from app.evaluator_candidate.policy import (
    SCREENING_POLICY_ID,
    TASK_EVALUATOR_SCREENING_POLICY,
    TASK_EVALUATOR_SELECTION_POLICY,
    TASK_EVALUATOR_SELECTION_POLICY_ID,
    TRUTH_AUDITOR_SCREENING_POLICY,
    TRUTH_AUDITOR_SELECTION_POLICY,
    TRUTH_AUDITOR_SELECTION_POLICY_ID,
    EvaluatorCandidateScreeningPolicy,
    EvaluatorCandidateSelectionPolicy,
)

from app.evaluator_candidate.ranking import (
    rank_task_evaluator_candidates,
    rank_truth_auditor_candidates,
    select_finalists,
)

__all__ = [
    "EvaluatorCandidate",
    "discover_evaluator_candidates",
    "freeze_candidate_manifest",
    "rank_task_evaluator_candidates",
    "rank_truth_auditor_candidates",
    "select_finalists",
    "HOLDOUT_CORPUS_ID",
    "HOLDOUT_CORPUS_VERSION",
    "HOLDOUT_PARTITION",
    "SCREENING_POLICY_ID",
    "TASK_EVALUATOR_SCREENING_POLICY",
    "TASK_EVALUATOR_SELECTION_POLICY",
    "TASK_EVALUATOR_SELECTION_POLICY_ID",
    "TRUTH_AUDITOR_SCREENING_POLICY",
    "TRUTH_AUDITOR_SELECTION_POLICY",
    "TRUTH_AUDITOR_SELECTION_POLICY_ID",
    "EvaluatorCandidateScreeningPolicy",
    "EvaluatorCandidateSelectionPolicy",
    "build_holdout_partition",
    "holdout_fingerprint",
    "holdout_summary",
    "validate_holdout_class_balance",
]
