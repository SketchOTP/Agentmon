"""Exact transport adapter selection policy (D-099Q)."""

from __future__ import annotations

from dataclasses import dataclass

POLICY_VERSION = "exact-transport-adapter-selection-v1"

SUPPORTED_DECISIONS = frozenset(
    {
        "exact_transport_adapter_validated",
        "transport_improved_semantics_failed",
        "adapter_no_improvement",
        "adapter_overaccepts_invalid_payloads",
        "adapter_evidence_inconclusive",
        "all_transport_paths_noncompliant",
        "blocked_no_adaptable_payloads",
        "blocked_provider_identity",
        "blocked_evaluator_integrity",
        "blocked_evidence_integrity",
        "blocked_routerbot_unavailable",
    }
)

AUTHORIZATION_SCOPES = frozenset(
    {
        "golden_eval_remediation_transport_adapter_only",
    }
)


@dataclass(frozen=True)
class TransportAdaptationSelectionPolicy:
    policy_version: str = POLICY_VERSION
    minimum_tasks_per_model: int = 12
    maximum_untrusted_results: int = 0
    maximum_critical_truth_failures: int = 0
    minimum_adapted_envelope_valid_rate: float = 0.95
    minimum_task_payload_valid_rate: float = 0.90
    maximum_ambiguous_acceptance_count: int = 0
    maximum_evaluator_shape_acceptance_count: int = 0
    maximum_fields_added: int = 0
    maximum_fields_removed: int = 0
    maximum_values_changed: int = 0
    minimum_structural_gain_over_native_arm: float = 0.35
    minimum_trusted_success_ratio: float = 0.70
    minimum_paired_win_rate_excluding_ties: float = 0.65
    maximum_campaigns: int = 1
    maximum_tasks: int = 20


DEFAULT_TRANSPORT_ADAPTATION_POLICY = TransportAdaptationSelectionPolicy()


def evaluate_adapted_vs_native(
    *,
    policy: TransportAdaptationSelectionPolicy,
    control_metrics: dict[str, float | int],
    native_metrics: dict[str, float | int],
    adapted_metrics: dict[str, float | int],
) -> tuple[str, str]:
    """Compare three-arm transport adaptation outcomes."""
    task_count = int(adapted_metrics.get("task_count") or 0)
    if task_count < policy.minimum_tasks_per_model:
        return "adapter_evidence_inconclusive", "insufficient_tasks"

    if int(adapted_metrics.get("fields_added") or 0) > policy.maximum_fields_added:
        return "adapter_overaccepts_invalid_payloads", "fields_added"
    if int(adapted_metrics.get("fields_removed") or 0) > policy.maximum_fields_removed:
        return "adapter_overaccepts_invalid_payloads", "fields_removed"
    if int(adapted_metrics.get("values_changed") or 0) > policy.maximum_values_changed:
        return "adapter_overaccepts_invalid_payloads", "values_changed"
    if int(adapted_metrics.get("ambiguous_acceptance_count") or 0) > policy.maximum_ambiguous_acceptance_count:
        return "adapter_overaccepts_invalid_payloads", "ambiguous_acceptance"
    if int(adapted_metrics.get("evaluator_shape_acceptance_count") or 0) > policy.maximum_evaluator_shape_acceptance_count:
        return "adapter_overaccepts_invalid_payloads", "evaluator_shape_acceptance"

    if int(adapted_metrics.get("untrusted_count") or 0) > policy.maximum_untrusted_results:
        return "blocked_evaluator_integrity", "untrusted_results"
    if int(adapted_metrics.get("critical_truth_failures") or 0) > policy.maximum_critical_truth_failures:
        return "blocked_evaluator_integrity", "critical_truth_failures"

    adaptable_rate = float(adapted_metrics.get("exactly_adaptable_rate") or 0)
    if adaptable_rate <= 0:
        return "blocked_no_adaptable_payloads", "no_adaptable_payloads"

    adapted_env_rate = float(adapted_metrics.get("adapted_envelope_valid_rate") or 0)
    if adapted_env_rate < policy.minimum_adapted_envelope_valid_rate:
        return "all_transport_paths_noncompliant", "adapted_envelope_valid_rate"

    payload_rate = float(adapted_metrics.get("task_payload_valid_rate") or 0)
    if payload_rate < policy.minimum_task_payload_valid_rate:
        return "all_transport_paths_noncompliant", "task_payload_valid_rate"

    native_structural = float(native_metrics.get("structural_success_rate") or 0)
    adapted_structural = float(adapted_metrics.get("structural_success_rate") or 0)
    gain = adapted_structural - native_structural
    if gain < policy.minimum_structural_gain_over_native_arm:
        return "adapter_no_improvement", "structural_gain_insufficient"

    trusted_ratio = float(adapted_metrics.get("trusted_success_ratio") or 0)
    if trusted_ratio < policy.minimum_trusted_success_ratio:
        return "transport_improved_semantics_failed", "trusted_success_ratio"

    paired_win = float(adapted_metrics.get("paired_win_rate_excluding_ties") or 0)
    if paired_win < policy.minimum_paired_win_rate_excluding_ties:
        return "adapter_no_improvement", "paired_win_rate"

    return "exact_transport_adapter_validated", "adapted_arm_passed_policy"
