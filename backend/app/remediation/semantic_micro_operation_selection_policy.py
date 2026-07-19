"""Semantic micro-operation selection policy (D-102X/Y)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

POLICY_VERSION = "semantic-micro-operation-selection-v1"

SUPPORTED_DECISIONS = frozenset(
    {
        "semantic_micro_operations_validated",
        "evidence_selection_validated_downstream_failed",
        "answerability_validated_answer_generation_failed",
        "micro_operations_improved_semantics_failed",
        "micro_operations_structurally_failed",
        "micro_operations_overconstrained",
        "micro_operations_harmed_truth",
        "no_micro_operation_effect",
        "all_semantic_workflows_noncompliant",
        "blocked_stage_evaluator_integrity",
        "blocked_provider_identity",
        "blocked_evidence_packet_integrity",
        "blocked_evidence_integrity",
    }
)

AUTHORIZATION_SCOPES = frozenset({"golden_eval_remediation_semantic_micro_operations_only"})


@dataclass(frozen=True)
class SemanticMicroOperationSelectionPolicy:
    policy_version: str = POLICY_VERSION
    minimum_tasks: int = 24
    maximum_untrusted_final_results: int = 0
    maximum_critical_truth_failures: int = 0
    minimum_evidence_selection_valid_rate: float = 0.90
    minimum_trusted_selection_pass_rate: float = 0.80
    minimum_answerability_valid_rate: float = 0.90
    minimum_trusted_answerability_pass_rate: float = 0.80
    minimum_answer_payload_valid_rate: float = 0.90
    minimum_render_success_rate: float = 0.95
    minimum_end_to_end_completion_rate: float = 0.75
    minimum_end_to_end_trusted_success_rate: float = 0.70
    minimum_absolute_success_gain_over_direct: float = 0.30
    minimum_paired_win_rate_excluding_ties: float = 0.65
    minimum_uncertainty_accuracy: float = 0.80
    minimum_source_priority_accuracy: float = 0.80
    maximum_unsupported_claim_rate: float = 0.05
    maximum_campaigns: int = 1
    maximum_tasks: int = 24


DEFAULT_SEMANTIC_MICRO_OPERATION_POLICY = SemanticMicroOperationSelectionPolicy()


def _ratio(numer: float | int, denom: float | int) -> float:
    d = float(denom or 0)
    if d <= 0:
        return 0.0
    return float(numer) / d


def evaluate_micro_operation_arms(
    *,
    policy: SemanticMicroOperationSelectionPolicy,
    direct_metrics: dict[str, float | int],
    micro_metrics: dict[str, float | int],
    paired_results: dict[str, Any] | None = None,
) -> tuple[str, str]:
    """Terminal decision for direct vs micro-operation workflow arms."""
    paired = paired_results or {}

    direct_untrusted = int(direct_metrics.get("untrusted_count") or 0)
    micro_untrusted = int(micro_metrics.get("untrusted_count") or 0)
    if (
        direct_untrusted > policy.maximum_untrusted_final_results
        or micro_untrusted > policy.maximum_untrusted_final_results
    ):
        return "blocked_stage_evaluator_integrity", "untrusted_final_results"

    direct_truth = int(direct_metrics.get("critical_truth_failures") or 0)
    micro_truth = int(micro_metrics.get("critical_truth_failures") or 0)
    if (
        direct_truth > policy.maximum_critical_truth_failures
        or micro_truth > policy.maximum_critical_truth_failures
    ):
        if micro_truth > direct_truth:
            return "micro_operations_harmed_truth", "critical_truth_failures_increased"
        return "micro_operations_harmed_truth", "critical_truth_failures"

    micro_task_count = int(micro_metrics.get("task_count") or 0)
    if micro_task_count < policy.minimum_tasks:
        return "blocked_evidence_packet_integrity", "insufficient_tasks"

    selection_valid_rate = float(micro_metrics.get("evidence_selection_valid_rate") or 0)
    selection_pass_rate = float(micro_metrics.get("trusted_selection_pass_rate") or 0)
    answerability_valid_rate = float(micro_metrics.get("answerability_valid_rate") or 0)
    answerability_pass_rate = float(micro_metrics.get("trusted_answerability_pass_rate") or 0)
    payload_valid_rate = float(micro_metrics.get("answer_payload_valid_rate") or 0)
    render_success_rate = float(micro_metrics.get("render_success_rate") or 0)
    e2e_completion_rate = float(micro_metrics.get("end_to_end_completion_rate") or 0)
    e2e_trusted_rate = float(micro_metrics.get("end_to_end_trusted_success_rate") or 0)
    uncertainty_accuracy = float(micro_metrics.get("uncertainty_accuracy") or 0)
    source_priority_accuracy = float(micro_metrics.get("source_priority_accuracy") or 0)
    unsupported_claim_rate = float(micro_metrics.get("unsupported_claim_rate") or 0)

    direct_trusted = float(direct_metrics.get("trusted_success_ratio") or 0)
    micro_trusted = float(micro_metrics.get("trusted_success_ratio") or 0)
    gain = micro_trusted - direct_trusted

    win_rates = paired.get("win_rates") or {}
    micro_win_rate = float(win_rates.get("micro_operation_win_rate_excluding_ties") or 0)

    selection_valid_count = int(micro_metrics.get("evidence_selection_valid_count") or 0)
    selection_pass_count = int(micro_metrics.get("trusted_selection_pass_count") or 0)
    answerability_reached = int(micro_metrics.get("answerability_stage_reached_count") or 0)
    answerability_valid_count = int(micro_metrics.get("answerability_valid_count") or 0)
    answerability_pass_count = int(micro_metrics.get("trusted_answerability_pass_count") or 0)
    payload_reached = int(micro_metrics.get("answer_generation_stage_reached_count") or 0)
    payload_valid_count = int(micro_metrics.get("answer_payload_valid_count") or 0)
    render_count = int(micro_metrics.get("render_success_count") or 0)
    e2e_completed = int(micro_metrics.get("end_to_end_completed_count") or 0)

    structural_ok = (
        selection_valid_rate >= policy.minimum_evidence_selection_valid_rate
        and selection_pass_rate >= policy.minimum_trusted_selection_pass_rate
        and answerability_valid_rate >= policy.minimum_answerability_valid_rate
        and answerability_pass_rate >= policy.minimum_trusted_answerability_pass_rate
        and payload_valid_rate >= policy.minimum_answer_payload_valid_rate
        and render_success_rate >= policy.minimum_render_success_rate
        and unsupported_claim_rate <= policy.maximum_unsupported_claim_rate
    )

    final_ok = (
        e2e_completion_rate >= policy.minimum_end_to_end_completion_rate
        and e2e_trusted_rate >= policy.minimum_end_to_end_trusted_success_rate
        and gain >= policy.minimum_absolute_success_gain_over_direct
        and micro_win_rate >= policy.minimum_paired_win_rate_excluding_ties
        and uncertainty_accuracy >= policy.minimum_uncertainty_accuracy
        and source_priority_accuracy >= policy.minimum_source_priority_accuracy
        and micro_truth <= policy.maximum_critical_truth_failures
        and micro_untrusted <= policy.maximum_untrusted_final_results
    )

    if selection_valid_count == 0:
        return "micro_operations_structurally_failed", "zero_valid_evidence_selections"

    if structural_ok and final_ok:
        return "semantic_micro_operations_validated", "micro_operation_workflow_passed_policy"

    if (
        selection_valid_rate >= policy.minimum_evidence_selection_valid_rate
        and selection_pass_rate >= policy.minimum_trusted_selection_pass_rate
        and (
            answerability_valid_rate < policy.minimum_answerability_valid_rate
            or answerability_pass_rate < policy.minimum_trusted_answerability_pass_rate
            or payload_valid_rate < policy.minimum_answer_payload_valid_rate
            or render_success_rate < policy.minimum_render_success_rate
            or e2e_trusted_rate < policy.minimum_end_to_end_trusted_success_rate
        )
    ):
        if (
            answerability_valid_rate >= policy.minimum_answerability_valid_rate
            and answerability_pass_rate >= policy.minimum_trusted_answerability_pass_rate
            and (
                payload_valid_rate < policy.minimum_answer_payload_valid_rate
                or render_success_rate < policy.minimum_render_success_rate
                or e2e_trusted_rate < policy.minimum_end_to_end_trusted_success_rate
            )
        ):
            return (
                "answerability_validated_answer_generation_failed",
                "selection_and_answerability_passed_answer_generation_failed",
            )
        return (
            "evidence_selection_validated_downstream_failed",
            "selection_passed_downstream_failed",
        )

    if structural_ok and e2e_trusted_rate < policy.minimum_end_to_end_trusted_success_rate:
        if gain > 0.05:
            return (
                "micro_operations_improved_semantics_failed",
                "semantics_improved_but_below_policy",
            )
        return (
            "micro_operations_improved_semantics_failed",
            "structure_valid_semantics_insufficient",
        )

    if render_success_rate < 0.5 and payload_valid_count > 0:
        return "micro_operations_overconstrained", "render_or_schema_overconstrained"

    direct_eval_count = int(
        direct_metrics.get("semantically_evaluated_count")
        or direct_metrics.get("accepted_count")
        or 0
    )
    micro_eval_count = int(micro_metrics.get("semantically_evaluated_count") or 0)

    if (
        not structural_ok
        and micro_trusted < policy.minimum_end_to_end_trusted_success_rate
        and direct_trusted < policy.minimum_end_to_end_trusted_success_rate
        and micro_eval_count > 0
        and direct_eval_count > 0
        and selection_valid_count > 0
    ):
        return "all_semantic_workflows_noncompliant", "both_arms_below_policy"

    if abs(gain) < 0.05 and abs(micro_win_rate - 0.5) < 0.15:
        return "no_micro_operation_effect", "arms_equivalent"

    if not structural_ok:
        return "micro_operations_structurally_failed", "operation_contracts_not_satisfied"

    if micro_trusted + 0.05 < direct_trusted:
        return "micro_operations_harmed_truth", "micro_trusted_below_direct"

    return "no_micro_operation_effect", "no_meaningful_micro_operation_difference"
