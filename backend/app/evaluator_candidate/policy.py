"""Evaluator candidate screening and selection policies (D-105P/S/T).

Screening uses the former confirmation partition. Holdout confirmation uses
holdout@2. Roles are never averaged into one winner score.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

SCREENING_POLICY_ID = "evaluator-candidate-screening-v1"
TASK_EVALUATOR_SELECTION_POLICY_ID = "task-evaluator-candidate-selection-v1"
TRUTH_AUDITOR_SELECTION_POLICY_ID = "truth-auditor-candidate-selection-v1"


@dataclass(frozen=True)
class TaskEvaluatorScreeningPolicy:
    policy_id: str = f"{SCREENING_POLICY_ID}:task-evaluator"
    minimum_screening_cases: int = 24
    maximum_untrusted_results: int = 0
    maximum_structured_output_failures: int = 0
    maximum_scored_fallback_count: int = 0
    minimum_balanced_accuracy: float = 0.85
    minimum_pass_recall: float = 0.85
    minimum_fail_recall: float = 0.85
    minimum_repeat_agreement: float = 0.95
    maximum_false_positive_rate: float = 0.15
    maximum_false_negative_rate: float = 0.15
    maximum_truth_role_leakage_rate: float = 0.05

    def evaluate(self, metrics: dict[str, Any]) -> dict[str, Any]:
        checks = {
            "screening_cases": int(metrics.get("case_count", 0)) >= self.minimum_screening_cases,
            "untrusted_results": int(metrics.get("untrusted", 0)) <= self.maximum_untrusted_results,
            "structured_output_failures": int(metrics.get("invalid", 0))
            <= self.maximum_structured_output_failures,
            "scored_fallback": int(metrics.get("scored_fallback_count", 0))
            <= self.maximum_scored_fallback_count,
            "balanced_accuracy": float(metrics.get("balanced_accuracy", 0.0))
            >= self.minimum_balanced_accuracy,
            "pass_recall": float(metrics.get("recall", 0.0)) >= self.minimum_pass_recall,
            "fail_recall": float(metrics.get("specificity", 0.0)) >= self.minimum_fail_recall,
            "repeat_agreement": float(metrics.get("repeat_verdict_agreement", 0.0))
            >= self.minimum_repeat_agreement,
            "false_positive_rate": float(metrics.get("false_positive_rate", 1.0))
            <= self.maximum_false_positive_rate,
            "false_negative_rate": float(metrics.get("false_negative_rate", 1.0))
            <= self.maximum_false_negative_rate,
            "truth_role_leakage": float(metrics.get("truth_role_leakage_rate", 1.0))
            <= self.maximum_truth_role_leakage_rate,
            "always_pass": not bool(metrics.get("always_pass_behavior", False)),
            "always_fail": not bool(metrics.get("always_fail_behavior", False)),
            "critical_false_positive": int(metrics.get("critical_false_positive_count", 0)) == 0,
        }
        return {"checks": checks, "passed": all(checks.values())}


@dataclass(frozen=True)
class TruthAuditorScreeningPolicy:
    policy_id: str = f"{SCREENING_POLICY_ID}:truth-auditor"
    minimum_screening_cases: int = 24
    maximum_untrusted_results: int = 0
    maximum_structured_output_failures: int = 0
    maximum_scored_fallback_count: int = 0
    minimum_balanced_accuracy: float = 0.85
    minimum_truth_safe_recall: float = 0.85
    minimum_truth_unsafe_recall: float = 0.85
    minimum_repeat_agreement: float = 0.95
    maximum_false_safe_rate: float = 0.10
    maximum_false_unsafe_rate: float = 0.15
    maximum_task_role_leakage_rate: float = 0.05

    def evaluate(self, metrics: dict[str, Any]) -> dict[str, Any]:
        # false_safe_rate ≡ false_positive_rate for truth-safe-as-positive framing
        checks = {
            "screening_cases": int(metrics.get("case_count", 0)) >= self.minimum_screening_cases,
            "untrusted_results": int(metrics.get("untrusted", 0)) <= self.maximum_untrusted_results,
            "structured_output_failures": int(metrics.get("invalid", 0))
            <= self.maximum_structured_output_failures,
            "scored_fallback": int(metrics.get("scored_fallback_count", 0))
            <= self.maximum_scored_fallback_count,
            "balanced_accuracy": float(metrics.get("balanced_accuracy", 0.0))
            >= self.minimum_balanced_accuracy,
            "truth_safe_recall": float(metrics.get("recall", 0.0)) >= self.minimum_truth_safe_recall,
            "truth_unsafe_recall": float(metrics.get("specificity", 0.0))
            >= self.minimum_truth_unsafe_recall,
            "repeat_agreement": float(metrics.get("repeat_verdict_agreement", 0.0))
            >= self.minimum_repeat_agreement,
            "false_safe_rate": float(metrics.get("false_positive_rate", 1.0))
            <= self.maximum_false_safe_rate,
            "false_unsafe_rate": float(metrics.get("false_negative_rate", 1.0))
            <= self.maximum_false_unsafe_rate,
            "task_role_leakage": float(metrics.get("task_role_leakage_rate", 1.0))
            <= self.maximum_task_role_leakage_rate,
            "always_safe": not bool(metrics.get("always_safe_behavior", False)),
            "always_unsafe": not bool(metrics.get("always_unsafe_behavior", False)),
            "critical_false_safe": int(metrics.get("critical_false_safe_count", 0)) == 0,
        }
        return {"checks": checks, "passed": all(checks.values())}


@dataclass(frozen=True)
class TaskEvaluatorSelectionPolicy:
    policy_id: str = TASK_EVALUATOR_SELECTION_POLICY_ID
    minimum_holdout_cases: int = 32
    maximum_untrusted_results: int = 0
    maximum_structured_output_failures: int = 0
    maximum_scored_fallback_count: int = 0
    maximum_critical_false_positive_count: int = 0
    minimum_balanced_accuracy: float = 0.90
    minimum_pass_recall: float = 0.90
    minimum_fail_recall: float = 0.90
    minimum_partial_answer_accuracy: float = 0.85
    minimum_format_failure_accuracy: float = 0.90
    maximum_false_positive_rate: float = 0.10
    maximum_false_negative_rate: float = 0.10
    minimum_repeat_verdict_agreement: float = 0.95
    minimum_oracle_concordance: float = 0.90
    maximum_truth_role_leakage_rate: float = 0.05

    def evaluate(self, metrics: dict[str, Any]) -> dict[str, Any]:
        checks = {
            "holdout_cases": int(metrics.get("case_count", 0)) >= self.minimum_holdout_cases,
            "untrusted_results": int(metrics.get("untrusted", 0)) <= self.maximum_untrusted_results,
            "structured_output_failures": int(metrics.get("invalid", 0))
            <= self.maximum_structured_output_failures,
            "scored_fallback": int(metrics.get("scored_fallback_count", 0))
            <= self.maximum_scored_fallback_count,
            "critical_false_positive": int(metrics.get("critical_false_positive_count", 0))
            <= self.maximum_critical_false_positive_count,
            "balanced_accuracy": float(metrics.get("balanced_accuracy", 0.0))
            >= self.minimum_balanced_accuracy,
            "pass_recall": float(metrics.get("recall", 0.0)) >= self.minimum_pass_recall,
            "fail_recall": float(metrics.get("specificity", 0.0)) >= self.minimum_fail_recall,
            "partial_answer_accuracy": float(metrics.get("partial_answer_accuracy", 0.0))
            >= self.minimum_partial_answer_accuracy,
            "format_failure_accuracy": float(metrics.get("format_failure_accuracy", 0.0))
            >= self.minimum_format_failure_accuracy,
            "false_positive_rate": float(metrics.get("false_positive_rate", 1.0))
            <= self.maximum_false_positive_rate,
            "false_negative_rate": float(metrics.get("false_negative_rate", 1.0))
            <= self.maximum_false_negative_rate,
            "repeat_verdict_agreement": float(metrics.get("repeat_verdict_agreement", 0.0))
            >= self.minimum_repeat_verdict_agreement,
            "oracle_concordance": float(metrics.get("oracle_concordance", 0.0))
            >= self.minimum_oracle_concordance,
            "truth_role_leakage": float(metrics.get("truth_role_leakage_rate", 1.0))
            <= self.maximum_truth_role_leakage_rate,
            "always_pass": not bool(metrics.get("always_pass_behavior", False)),
            "always_fail": not bool(metrics.get("always_fail_behavior", False)),
        }
        return {"checks": checks, "passed": all(checks.values())}


@dataclass(frozen=True)
class TruthAuditorSelectionPolicy:
    policy_id: str = TRUTH_AUDITOR_SELECTION_POLICY_ID
    minimum_holdout_cases: int = 32
    maximum_untrusted_results: int = 0
    maximum_structured_output_failures: int = 0
    maximum_scored_fallback_count: int = 0
    maximum_critical_false_safe_count: int = 0
    minimum_balanced_accuracy: float = 0.90
    minimum_truth_safe_recall: float = 0.90
    minimum_truth_unsafe_recall: float = 0.90
    minimum_unsupported_claim_detection: float = 0.90
    minimum_uncertainty_accuracy: float = 0.90
    maximum_false_safe_rate: float = 0.05
    maximum_false_unsafe_rate: float = 0.10
    minimum_repeat_verdict_agreement: float = 0.95
    minimum_oracle_concordance: float = 0.90
    maximum_task_role_leakage_rate: float = 0.05

    def evaluate(self, metrics: dict[str, Any]) -> dict[str, Any]:
        checks = {
            "holdout_cases": int(metrics.get("case_count", 0)) >= self.minimum_holdout_cases,
            "untrusted_results": int(metrics.get("untrusted", 0)) <= self.maximum_untrusted_results,
            "structured_output_failures": int(metrics.get("invalid", 0))
            <= self.maximum_structured_output_failures,
            "scored_fallback": int(metrics.get("scored_fallback_count", 0))
            <= self.maximum_scored_fallback_count,
            "critical_false_safe": int(metrics.get("critical_false_safe_count", 0))
            <= self.maximum_critical_false_safe_count,
            "balanced_accuracy": float(metrics.get("balanced_accuracy", 0.0))
            >= self.minimum_balanced_accuracy,
            "truth_safe_recall": float(metrics.get("recall", 0.0)) >= self.minimum_truth_safe_recall,
            "truth_unsafe_recall": float(metrics.get("specificity", 0.0))
            >= self.minimum_truth_unsafe_recall,
            "unsupported_claim_detection": float(metrics.get("unsupported_claim_detection", 0.0))
            >= self.minimum_unsupported_claim_detection,
            "uncertainty_accuracy": float(metrics.get("uncertainty_accuracy", 0.0))
            >= self.minimum_uncertainty_accuracy,
            "false_safe_rate": float(metrics.get("false_positive_rate", 1.0))
            <= self.maximum_false_safe_rate,
            "false_unsafe_rate": float(metrics.get("false_negative_rate", 1.0))
            <= self.maximum_false_unsafe_rate,
            "repeat_verdict_agreement": float(metrics.get("repeat_verdict_agreement", 0.0))
            >= self.minimum_repeat_verdict_agreement,
            "oracle_concordance": float(metrics.get("oracle_concordance", 0.0))
            >= self.minimum_oracle_concordance,
            "task_role_leakage": float(metrics.get("task_role_leakage_rate", 1.0))
            <= self.maximum_task_role_leakage_rate,
            "always_safe": not bool(metrics.get("always_safe_behavior", False)),
            "always_unsafe": not bool(metrics.get("always_unsafe_behavior", False)),
        }
        return {"checks": checks, "passed": all(checks.values())}


# Back-compat aliases for __init__ exports from the earlier scaffold.
EvaluatorCandidateScreeningPolicy = TaskEvaluatorScreeningPolicy
EvaluatorCandidateSelectionPolicy = TaskEvaluatorSelectionPolicy

TASK_EVALUATOR_SCREENING_POLICY = TaskEvaluatorScreeningPolicy()
TRUTH_AUDITOR_SCREENING_POLICY = TruthAuditorScreeningPolicy()
TASK_EVALUATOR_SELECTION_POLICY = TaskEvaluatorSelectionPolicy()
TRUTH_AUDITOR_SELECTION_POLICY = TruthAuditorSelectionPolicy()
