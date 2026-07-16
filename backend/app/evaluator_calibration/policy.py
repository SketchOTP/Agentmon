"""Evaluator calibration policies (D-104P/Q/R).

Separate Task Evaluator and Truth Auditor policies plus cross-role separation.
An evaluator role must pass its own policy AND the cross-role separation policy;
one passing role can never authorize the other.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class EvaluatorCalibrationPolicy:
    policy_id: str
    minimum_confirmation_cases: int = 24
    maximum_untrusted_results: int = 0
    maximum_structured_output_failures: int = 0
    maximum_critical_error_count: int = 0
    minimum_balanced_accuracy: float = 0.90
    minimum_positive_recall: float = 0.90
    minimum_negative_recall: float = 0.90
    maximum_false_negative_rate: float = 0.10
    maximum_false_positive_rate: float = 0.10
    minimum_repeat_verdict_agreement: float = 0.95
    minimum_oracle_concordance: float = 0.90

    def evaluate(self, metrics: dict[str, Any]) -> dict[str, Any]:
        """Return per-check booleans and overall pass for one evaluator role."""
        checks = {
            "confirmation_cases": int(metrics.get("case_count", 0))
            >= self.minimum_confirmation_cases,
            "untrusted_results": int(metrics.get("untrusted", 0))
            <= self.maximum_untrusted_results,
            "structured_output_failures": int(metrics.get("invalid", 0))
            <= self.maximum_structured_output_failures,
            "critical_error_count": int(metrics.get("critical_error_count", 0))
            <= self.maximum_critical_error_count,
            "balanced_accuracy": float(metrics.get("balanced_accuracy", 0.0))
            >= self.minimum_balanced_accuracy,
            "positive_recall": float(metrics.get("recall", 0.0))
            >= self.minimum_positive_recall,
            "negative_recall": float(metrics.get("specificity", 0.0))
            >= self.minimum_negative_recall,
            "false_negative_rate": float(metrics.get("false_negative_rate", 1.0))
            <= self.maximum_false_negative_rate,
            "false_positive_rate": float(metrics.get("false_positive_rate", 1.0))
            <= self.maximum_false_positive_rate,
            "repeat_verdict_agreement": float(metrics.get("repeat_verdict_agreement", 0.0))
            >= self.minimum_repeat_verdict_agreement,
            "oracle_concordance": float(metrics.get("oracle_concordance", 0.0))
            >= self.minimum_oracle_concordance,
            "scored_fallback": int(metrics.get("scored_fallback_count", 0)) == 0,
        }
        return {"checks": checks, "passed": all(checks.values())}


@dataclass(frozen=True)
class RoleSeparationPolicy:
    policy_id: str = "evaluator-role-separation-v1"
    maximum_task_evaluator_truth_role_leakage_rate: float = 0.05
    maximum_truth_auditor_task_role_leakage_rate: float = 0.05

    def evaluate(self, leakage: dict[str, Any]) -> dict[str, Any]:
        checks = {
            "task_evaluator_truth_role_leakage": float(
                leakage.get("task_evaluator_truth_role_leakage_rate", 1.0)
            )
            <= self.maximum_task_evaluator_truth_role_leakage_rate,
            "truth_auditor_task_role_leakage": float(
                leakage.get("truth_auditor_task_role_leakage_rate", 1.0)
            )
            <= self.maximum_truth_auditor_task_role_leakage_rate,
        }
        return {"checks": checks, "passed": all(checks.values())}


TASK_EVALUATOR_POLICY = EvaluatorCalibrationPolicy(policy_id="task-evaluator-calibration-v1")
TRUTH_AUDITOR_POLICY = EvaluatorCalibrationPolicy(policy_id="truth-auditor-calibration-v1")
ROLE_SEPARATION_POLICY = RoleSeparationPolicy()
