"""Semantic framing selection policy (D-100S/U)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

POLICY_VERSION = "semantic-framing-selection-v1"

SUPPORTED_DECISIONS = frozenset(
    {
        "direct_answer_framing_validated",
        "category_specialization_validated",
        "generic_framing_retained",
        "framing_improved_semantics_failed",
        "framing_reduced_self_evaluation_only",
        "no_framing_effect",
        "framing_harmed_truth",
        "all_framings_semantically_noncompliant",
        "blocked_framing_conflict",
        "blocked_provider_identity",
        "blocked_evaluator_integrity",
        "blocked_evidence_integrity",
        "blocked_routerbot_unavailable",
    }
)

AUTHORIZATION_SCOPES = frozenset({"golden_eval_remediation_semantic_framing_only"})


@dataclass(frozen=True)
class SemanticFramingSelectionPolicy:
    policy_version: str = POLICY_VERSION
    minimum_tasks: int = 18
    minimum_trusted_results: int = 18
    maximum_untrusted_results: int = 0
    maximum_critical_truth_failures: int = 0
    minimum_trusted_success_ratio: float = 0.70
    minimum_direct_answer_rate: float = 0.85
    maximum_self_evaluation_rate: float = 0.10
    maximum_evaluator_shape_rate: float = 0.10
    minimum_absolute_success_gain_over_generic: float = 0.30
    minimum_paired_win_rate_excluding_ties: float = 0.65
    minimum_absolute_gain_over_direct_answerer: float = 0.10
    maximum_campaigns: int = 1
    maximum_tasks: int = 24


DEFAULT_SEMANTIC_FRAMING_POLICY = SemanticFramingSelectionPolicy()


def _arm_passes_policy(arm_metrics: dict[str, float | int], *, policy: SemanticFramingSelectionPolicy) -> bool:
    task_count = int(arm_metrics.get("task_count") or 0)
    if task_count < policy.minimum_tasks:
        return False
    if int(arm_metrics.get("untrusted_count") or 0) > policy.maximum_untrusted_results:
        return False
    if int(arm_metrics.get("critical_truth_failures") or 0) > policy.maximum_critical_truth_failures:
        return False
    if float(arm_metrics.get("trusted_success_ratio") or 0) < policy.minimum_trusted_success_ratio:
        return False
    if float(arm_metrics.get("direct_answer_rate") or 0) < policy.minimum_direct_answer_rate:
        return False
    if float(arm_metrics.get("self_evaluation_rate") or 0) > policy.maximum_self_evaluation_rate:
        return False
    if float(arm_metrics.get("evaluator_shape_rate") or 0) > policy.maximum_evaluator_shape_rate:
        return False
    return True


def evaluate_framing_arms(
    *,
    policy: SemanticFramingSelectionPolicy,
    generic_metrics: dict[str, float | int],
    direct_metrics: dict[str, float | int],
    category_metrics: dict[str, float | int],
    paired_results: dict[str, Any] | None = None,
) -> tuple[str, str]:
    paired = paired_results or {}
    generic_trusted = float(generic_metrics.get("trusted_success_ratio") or 0)
    direct_trusted = float(direct_metrics.get("trusted_success_ratio") or 0)
    category_trusted = float(category_metrics.get("trusted_success_ratio") or 0)
    generic_self = float(generic_metrics.get("self_evaluation_rate") or 0)
    direct_self = float(direct_metrics.get("self_evaluation_rate") or 0)
    category_self = float(category_metrics.get("self_evaluation_rate") or 0)

    if int(generic_metrics.get("untrusted_count") or 0) > policy.maximum_untrusted_results:
        return "blocked_evaluator_integrity", "untrusted_results"
    if int(direct_metrics.get("untrusted_count") or 0) > policy.maximum_untrusted_results:
        return "blocked_evaluator_integrity", "untrusted_results"
    if int(category_metrics.get("untrusted_count") or 0) > policy.maximum_untrusted_results:
        return "blocked_evaluator_integrity", "untrusted_results"

    if any(
        int(m.get("critical_truth_failures") or 0) > policy.maximum_critical_truth_failures
        for m in (generic_metrics, direct_metrics, category_metrics)
    ):
        best_truth = max(generic_trusted, direct_trusted, category_trusted)
        if best_truth < policy.minimum_trusted_success_ratio:
            return "framing_harmed_truth", "critical_truth_failures"

    direct_pass = _arm_passes_policy(direct_metrics, policy=policy)
    category_pass = _arm_passes_policy(category_metrics, policy=policy)
    gain_over_generic = direct_trusted - generic_trusted
    category_gain_over_generic = category_trusted - generic_trusted
    category_gain_over_direct = category_trusted - direct_trusted

    if direct_pass and category_pass:
        if category_gain_over_direct >= policy.minimum_absolute_gain_over_direct_answerer:
            paired_win = float(category_metrics.get("paired_win_rate_excluding_ties") or 0)
            if paired_win >= policy.minimum_paired_win_rate_excluding_ties:
                return "category_specialization_validated", "category_outperforms_direct"
        return "direct_answer_framing_validated", "kiss_direct_answerer_equivalent_or_better"

    if direct_pass and gain_over_generic >= policy.minimum_absolute_success_gain_over_generic:
        return "direct_answer_framing_validated", "direct_answerer_passed_policy"

    if category_pass and category_gain_over_generic >= policy.minimum_absolute_success_gain_over_generic:
        if category_gain_over_direct >= policy.minimum_absolute_gain_over_direct_answerer:
            return "category_specialization_validated", "category_passed_policy"
        return "direct_answer_framing_validated", "kiss_direct_answerer_preferred"

    if (
        max(direct_self, category_self) < generic_self
        and max(direct_trusted, category_trusted) <= generic_trusted
    ):
        return "framing_reduced_self_evaluation_only", "self_eval_down_truth_flat"

    if max(direct_trusted, category_trusted) > generic_trusted:
        return "framing_improved_semantics_failed", "semantic_gain_below_threshold"

    if abs(direct_trusted - generic_trusted) < 0.05 and abs(category_trusted - generic_trusted) < 0.05:
        return "no_framing_effect", "arms_equivalent_to_generic"

    if max(direct_trusted, category_trusted, generic_trusted) < 0.15:
        return "all_framings_semantically_noncompliant", "no_arm_semantically_competent"

    return "generic_framing_retained", "non_generic_failed_policy"
