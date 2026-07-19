"""Answerability-generation isolation selection policy (D-103T/U)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

POLICY_VERSION = "answerability-generation-isolation-v1"

SUPPORTED_DECISIONS = frozenset(
    {
        "answerability_and_generation_validated",
        "answerability_bottleneck_confirmed",
        "answer_generation_bottleneck_confirmed",
        "answerability_and_generation_both_failed",
        "oracle_conditioning_improved_semantics_failed",
        "model_conditioning_harmed_generation",
        "answerability_state_not_useful",
        "evaluator_false_negative_pattern_detected",
        "blocked_evaluator_integrity",
        "blocked_provider_identity",
        "blocked_evidence_integrity",
    }
)

AUTHORIZATION_SCOPES = frozenset({"golden_eval_remediation_answerability_generation_only"})


@dataclass(frozen=True)
class AnswerabilityGenerationSelectionPolicy:
    policy_version: str = POLICY_VERSION
    minimum_tasks: int = 24
    maximum_critical_truth_failures: int = 0
    maximum_untrusted_final_results: int = 0
    minimum_answerability_payload_valid_rate: float = 0.90
    minimum_complete_answerability_accuracy: float = 0.80
    minimum_answerability_evaluator_concordance: float = 0.90
    minimum_oracle_conditioned_payload_valid_rate: float = 0.90
    minimum_oracle_conditioned_render_rate: float = 0.95
    minimum_oracle_conditioned_deterministic_success_rate: float = 0.75
    minimum_oracle_conditioned_trusted_success_rate: float = 0.70
    minimum_model_conditioned_trusted_success_rate: float = 0.70
    minimum_model_conditioned_absolute_gain_over_direct: float = 0.20
    minimum_task_evaluator_oracle_concordance: float = 0.90
    minimum_truth_auditor_oracle_concordance: float = 0.90
    maximum_runtime_payload_mutations: int = 0
    minimum_deterministically_scorable_answers: int = 12
    maximum_false_negative_candidate_rate: float = 0.10
    maximum_campaigns: int = 1
    maximum_tasks: int = 24


DEFAULT_ANSWERABILITY_GENERATION_POLICY = AnswerabilityGenerationSelectionPolicy()


def _ratio(numer: float | int, denom: float | int) -> float:
    d = float(denom or 0)
    if d <= 0:
        return 0.0
    return float(numer) / d


def evaluate_answerability_generation_arms(
    *,
    policy: AnswerabilityGenerationSelectionPolicy,
    direct_metrics: dict[str, float | int],
    model_metrics: dict[str, float | int],
    oracle_metrics: dict[str, float | int],
    answerability_metrics: dict[str, float | int],
    concordance_metrics: dict[str, float | int],
    paired_results: dict[str, Any] | None = None,
) -> tuple[str, str]:
    """Terminal decision for three-arm answerability-generation isolation."""
    _ = paired_results

    if int(direct_metrics.get("untrusted_count") or 0) > policy.maximum_untrusted_final_results:
        return "blocked_evaluator_integrity", "untrusted_final_results"
    if int(model_metrics.get("untrusted_count") or 0) > policy.maximum_untrusted_final_results:
        return "blocked_evaluator_integrity", "untrusted_final_results"
    if int(oracle_metrics.get("untrusted_count") or 0) > policy.maximum_untrusted_final_results:
        return "blocked_evaluator_integrity", "untrusted_final_results"

    direct_truth = int(direct_metrics.get("critical_truth_failures") or 0)
    model_truth = int(model_metrics.get("critical_truth_failures") or 0)
    oracle_truth = int(oracle_metrics.get("critical_truth_failures") or 0)
    if (
        direct_truth > policy.maximum_critical_truth_failures
        or model_truth > policy.maximum_critical_truth_failures
        or oracle_truth > policy.maximum_critical_truth_failures
    ):
        return "blocked_evaluator_integrity", "critical_truth_failures"

    task_count = int(answerability_metrics.get("task_count") or direct_metrics.get("task_count") or 0)
    if task_count < policy.minimum_tasks:
        return "blocked_evidence_integrity", "insufficient_tasks"

    scorable = int(concordance_metrics.get("deterministically_scorable_count") or 0)
    fn_candidates = int(concordance_metrics.get("false_negative_candidate_count") or 0)
    fn_rate = _ratio(fn_candidates, scorable)
    task_concordance = float(concordance_metrics.get("task_evaluator_concordance_rate") or 0)
    truth_concordance = float(concordance_metrics.get("truth_auditor_concordance_rate") or 0)

    if scorable >= policy.minimum_deterministically_scorable_answers:
        if fn_rate > policy.maximum_false_negative_candidate_rate:
            return "evaluator_false_negative_pattern_detected", "false_negative_rate_exceeded"
        if task_concordance < policy.minimum_task_evaluator_oracle_concordance:
            return "blocked_evaluator_integrity", "task_evaluator_concordance_failed"
        if truth_concordance < policy.minimum_truth_auditor_oracle_concordance:
            return "blocked_evaluator_integrity", "truth_auditor_concordance_failed"

    ans_valid_rate = float(answerability_metrics.get("payload_valid_rate") or 0)
    complete_accuracy = float(answerability_metrics.get("complete_state_accuracy") or 0)
    ans_concordance = float(answerability_metrics.get("evaluator_oracle_concordance") or 0)

    oracle_payload_rate = float(oracle_metrics.get("payload_valid_rate") or 0)
    oracle_render_rate = float(oracle_metrics.get("render_success_rate") or 0)
    oracle_det_rate = float(oracle_metrics.get("deterministic_success_rate") or 0)
    oracle_trusted_rate = float(oracle_metrics.get("trusted_success_rate") or 0)

    model_trusted_rate = float(model_metrics.get("trusted_success_rate") or 0)
    direct_trusted_rate = float(direct_metrics.get("trusted_success_rate") or 0)
    model_gain = model_trusted_rate - direct_trusted_rate

    model_ok = (
        ans_valid_rate >= policy.minimum_answerability_payload_valid_rate
        and complete_accuracy >= policy.minimum_complete_answerability_accuracy
        and ans_concordance >= policy.minimum_answerability_evaluator_concordance
        and model_trusted_rate >= policy.minimum_model_conditioned_trusted_success_rate
        and model_gain >= policy.minimum_model_conditioned_absolute_gain_over_direct
        and model_truth <= policy.maximum_critical_truth_failures
    )

    oracle_ok = (
        oracle_payload_rate >= policy.minimum_oracle_conditioned_payload_valid_rate
        and oracle_render_rate >= policy.minimum_oracle_conditioned_render_rate
        and oracle_det_rate >= policy.minimum_oracle_conditioned_deterministic_success_rate
        and oracle_trusted_rate >= policy.minimum_oracle_conditioned_trusted_success_rate
    )

    if model_ok and oracle_ok:
        return "answerability_and_generation_validated", "model_conditioned_end_to_end_passed"

    if oracle_ok and not model_ok and complete_accuracy < policy.minimum_complete_answerability_accuracy:
        return "answerability_bottleneck_confirmed", "oracle_ok_model_answerability_failed"

    if not oracle_ok and complete_accuracy >= policy.minimum_complete_answerability_accuracy:
        return "answer_generation_bottleneck_confirmed", "oracle_generation_also_failed"

    if not oracle_ok and complete_accuracy < policy.minimum_complete_answerability_accuracy:
        return "answerability_and_generation_both_failed", "both_stages_below_policy"

    if oracle_ok and model_trusted_rate < policy.minimum_model_conditioned_trusted_success_rate:
        if oracle_trusted_rate > model_trusted_rate + 0.1:
            return "oracle_conditioning_improved_semantics_failed", "oracle_better_than_model"
        return "answerability_bottleneck_confirmed", "model_conditioning_failed"

    if model_trusted_rate + 0.05 < direct_trusted_rate:
        return "model_conditioning_harmed_generation", "model_conditioning_below_direct"

    if abs(model_gain) < 0.05 and abs(oracle_trusted_rate - direct_trusted_rate) < 0.05:
        return "answerability_state_not_useful", "arms_equivalent"

    if oracle_ok:
        return "oracle_conditioning_improved_semantics_failed", "oracle_ok_model_failed"

    return "answerability_and_generation_both_failed", "policy_not_satisfied"
