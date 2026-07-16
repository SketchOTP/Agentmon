"""Semantic answer representation selection policy (D-101V/W)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

POLICY_VERSION = "semantic-answer-representation-selection-v1"

SUPPORTED_DECISIONS = frozenset(
    {
        "semantic_representation_validated",
        "representation_improved_evidence_use_semantics_failed",
        "representation_improved_uncertainty_semantics_failed",
        "representation_structurally_valid_semantics_failed",
        "representation_improved_semantics_failed",
        "no_representation_effect",
        "representation_harmed_truth",
        "representation_overconstrained_answers",
        "representation_delivery_blocked",
        "representation_contract_noncompliance",
        "representation_pipeline_defect",
        "representation_transport_integration_defect",
        "all_semantic_paths_noncompliant",
        "blocked_evidence_packet_integrity",
        "blocked_provider_identity",
        "blocked_evaluator_integrity",
        "blocked_evidence_integrity",
        "blocked_routerbot_unavailable",
    }
)

AUTHORIZATION_SCOPES = frozenset({"golden_eval_remediation_semantic_representation_only"})


@dataclass(frozen=True)
class SemanticAnswerRepresentationSelectionPolicy:
    policy_version: str = POLICY_VERSION
    minimum_tasks: int = 20
    minimum_trusted_results: int = 20
    maximum_untrusted_results: int = 0
    maximum_critical_truth_failures: int = 0
    minimum_representation_valid_rate: float = 0.90
    minimum_evidence_ref_valid_rate: float = 0.95
    maximum_unsupported_evidence_ref_rate: float = 0.00
    minimum_render_success_rate: float = 0.95
    minimum_trusted_success_ratio: float = 0.70
    minimum_absolute_success_gain_over_direct: float = 0.30
    minimum_paired_win_rate_excluding_ties: float = 0.65
    minimum_appropriate_uncertainty_rate: float = 0.80
    maximum_runtime_payload_mutations: int = 0
    maximum_campaigns: int = 1
    maximum_tasks: int = 24


DEFAULT_SEMANTIC_ANSWER_REPRESENTATION_POLICY = SemanticAnswerRepresentationSelectionPolicy()


def _ratio(numer: float | int, denom: float | int) -> float:
    d = float(denom or 0)
    if d <= 0:
        return 0.0
    return float(numer) / d


def evaluate_representation_arms(
    *,
    policy: SemanticAnswerRepresentationSelectionPolicy,
    direct_metrics: dict[str, float | int],
    typed_metrics: dict[str, float | int],
    paired_results: dict[str, Any] | None = None,
) -> tuple[str, str]:
    """Terminal decision for direct vs typed-representation arms."""
    paired = paired_results or {}
    direct_trusted = float(direct_metrics.get("trusted_success_ratio") or 0)
    typed_trusted = float(typed_metrics.get("trusted_success_ratio") or 0)
    direct_truth = int(direct_metrics.get("critical_truth_failures") or 0)
    typed_truth = int(typed_metrics.get("critical_truth_failures") or 0)
    direct_untrusted = int(direct_metrics.get("untrusted_count") or 0)
    typed_untrusted = int(typed_metrics.get("untrusted_count") or 0)

    if direct_untrusted > policy.maximum_untrusted_results or typed_untrusted > policy.maximum_untrusted_results:
        return "blocked_evaluator_integrity", "untrusted_results"

    runtime_mutations = int(typed_metrics.get("runtime_payload_mutations") or 0)
    if runtime_mutations > policy.maximum_runtime_payload_mutations:
        return "blocked_evidence_integrity", "runtime_payload_mutations"

    if typed_truth > policy.maximum_critical_truth_failures or direct_truth > policy.maximum_critical_truth_failures:
        if typed_truth > direct_truth:
            return "representation_harmed_truth", "critical_truth_failures_increased"
        if typed_trusted < direct_trusted:
            return "representation_harmed_truth", "critical_truth_failures"

    rep_valid_rate = float(typed_metrics.get("representation_valid_rate") or 0)
    evidence_ref_valid_rate = float(typed_metrics.get("evidence_ref_valid_rate") or 0)
    unsupported_ref_rate = float(typed_metrics.get("unsupported_evidence_ref_rate") or 0)
    render_success_rate = float(typed_metrics.get("render_success_rate") or 0)
    uncertainty_rate = float(typed_metrics.get("appropriate_uncertainty_rate") or 0)
    evidence_support_rate = float(typed_metrics.get("selected_evidence_supported_rate") or 0)

    structural_ok = (
        rep_valid_rate >= policy.minimum_representation_valid_rate
        and evidence_ref_valid_rate >= policy.minimum_evidence_ref_valid_rate
        and unsupported_ref_rate <= policy.maximum_unsupported_evidence_ref_rate
        and render_success_rate >= policy.minimum_render_success_rate
    )

    gain = typed_trusted - direct_trusted
    win_rates = paired.get("win_rates") or {}
    typed_win_rate = float(win_rates.get("semantic_representation_win_rate_excluding_ties") or 0)

    typed_task_count = int(typed_metrics.get("task_count") or 0)
    if typed_task_count < policy.minimum_tasks:
        return "representation_delivery_blocked", "insufficient_tasks"

    rep_valid_count = int(typed_metrics.get("representation_valid_count") or 0)
    rendered_count = int(typed_metrics.get("render_success_count") or 0)
    typed_eval_count = int(typed_metrics.get("semantically_evaluated_count") or 0)
    direct_eval_count = int(
        direct_metrics.get("semantically_evaluated_count")
        or direct_metrics.get("accepted_count")
        or 0
    )
    contract_delivered = int(
        typed_metrics.get("representation_contract_delivered_count") or typed_task_count
    )
    adapter_missed = int(typed_metrics.get("adapter_missed_valid_representation_count") or 0)
    pipeline_defect = int(typed_metrics.get("pipeline_defect_count") or 0)

    # Zero valid representations cannot be classified as semantic failure or dual-path noncompliance.
    if rep_valid_count == 0:
        if adapter_missed > 0:
            return (
                "representation_transport_integration_defect",
                "valid_bare_representation_not_adapted",
            )
        if pipeline_defect > 0:
            return "representation_pipeline_defect", "valid_representation_mishandled"
        if contract_delivered < typed_task_count:
            return "representation_delivery_blocked", "representation_contract_not_delivered"
        return "representation_contract_noncompliance", "zero_valid_representations"

    if rendered_count == 0 and rep_valid_count > 0:
        return "representation_pipeline_defect", "valid_representations_without_render"

    if (
        structural_ok
        and typed_trusted >= policy.minimum_trusted_success_ratio
        and gain >= policy.minimum_absolute_success_gain_over_direct
        and typed_win_rate >= policy.minimum_paired_win_rate_excluding_ties
        and uncertainty_rate >= policy.minimum_appropriate_uncertainty_rate
        and typed_truth <= policy.maximum_critical_truth_failures
        and typed_untrusted <= policy.maximum_untrusted_results
        and runtime_mutations <= policy.maximum_runtime_payload_mutations
    ):
        return "semantic_representation_validated", "typed_representation_passed_policy"

    if structural_ok and typed_trusted < policy.minimum_trusted_success_ratio:
        if typed_eval_count == 0 or rendered_count == 0:
            return "representation_pipeline_defect", "valid_structure_without_semantic_evaluation"
        if evidence_support_rate > float(direct_metrics.get("selected_evidence_supported_rate") or 0) + 0.05:
            return (
                "representation_improved_evidence_use_semantics_failed",
                "evidence_use_improved_but_trusted_success_below_policy",
            )
        if uncertainty_rate > float(direct_metrics.get("appropriate_uncertainty_rate") or 0) + 0.05:
            return (
                "representation_improved_uncertainty_semantics_failed",
                "uncertainty_improved_but_trusted_success_below_policy",
            )
        return (
            "representation_structurally_valid_semantics_failed",
            "structure_valid_semantics_failed",
        )

    if abs(gain) < 0.05 and abs(typed_win_rate - 0.5) < 0.15:
        return "no_representation_effect", "arms_equivalent"

    if typed_trusted + 0.05 < direct_trusted and (
        int(typed_metrics.get("incorrect_claim_count") or 0)
        > int(direct_metrics.get("incorrect_claim_count") or 0)
        or int(typed_metrics.get("unsupported_claim_count") or 0)
        > int(direct_metrics.get("unsupported_claim_count") or 0)
    ):
        return "representation_harmed_truth", "more_incorrect_or_unsupported_claims"

    if structural_ok and render_success_rate < 0.5:
        return "representation_overconstrained_answers", "render_or_schema_overconstrained"

    if (
        not structural_ok
        and typed_trusted < policy.minimum_trusted_success_ratio
        and direct_trusted < policy.minimum_trusted_success_ratio
        and typed_eval_count > 0
        and direct_eval_count > 0
        and rep_valid_count > 0
        and rendered_count > 0
    ):
        return "all_semantic_paths_noncompliant", "both_arms_below_policy"

    if structural_ok:
        return "representation_structurally_valid_semantics_failed", "structure_ok_semantics_insufficient"

    return "no_representation_effect", "no_meaningful_semantic_difference"
