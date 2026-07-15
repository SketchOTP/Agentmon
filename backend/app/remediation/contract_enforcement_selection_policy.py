"""Contract enforcement selection policy (D-098M)."""

from __future__ import annotations

from dataclasses import dataclass

POLICY_VERSION = "contract-enforcement-selection-v1"

SUPPORTED_DECISIONS = frozenset(
    {
        "native_enforcement_validated",
        "tool_enforcement_validated",
        "json_object_enforcement_insufficient",
        "prompt_only_equivalent",
        "structure_improved_semantics_failed",
        "all_enforcement_modes_noncompliant",
        "blocked_no_native_capability",
        "blocked_provider_identity",
        "blocked_evaluator_integrity",
        "blocked_evidence_integrity",
        "comparison_inconclusive",
        "blocked_routerbot_unavailable",
    }
)

AUTHORIZATION_SCOPES = frozenset(
    {
        "golden_eval_remediation_contract_enforcement_only",
    }
)


@dataclass(frozen=True)
class ContractEnforcementSelectionPolicy:
    policy_version: str = POLICY_VERSION
    minimum_tasks_per_model: int = 12
    maximum_untrusted_results: int = 0
    maximum_critical_truth_failures: int = 0
    minimum_valid_envelope_rate: float = 0.95
    minimum_valid_projected_payload_rate: float = 0.90
    maximum_evaluator_shape_rate: float = 0.10
    minimum_response_mode_correct_rate: float = 0.90
    minimum_structural_improvement_over_control: float = 0.40
    minimum_trusted_success_ratio: float = 0.70
    minimum_paired_win_rate_excluding_ties: float = 0.65
    maximum_campaigns: int = 1
    maximum_tasks: int = 20


DEFAULT_CONTRACT_ENFORCEMENT_POLICY = ContractEnforcementSelectionPolicy()


def evaluate_treatment_vs_control(
    *,
    policy: ContractEnforcementSelectionPolicy,
    control_metrics: dict[str, float | int],
    treatment_metrics: dict[str, float | int],
) -> tuple[str, str]:
    """Return (decision, reason) from paired metrics."""
    mode = str(treatment_metrics.get("enforcement_mode") or "")
    if mode == "unsupported":
        return "blocked_no_native_capability", "unsupported_enforcement_mode"
    if mode == "prompt_validate":
        return "prompt_only_equivalent", "treatment_was_prompt_only"

    task_count = int(treatment_metrics.get("task_count") or 0)
    if task_count < policy.minimum_tasks_per_model:
        return "comparison_inconclusive", "insufficient_tasks"

    if int(treatment_metrics.get("untrusted_count") or 0) > policy.maximum_untrusted_results:
        return "blocked_evaluator_integrity", "untrusted_results"

    if int(treatment_metrics.get("critical_truth_failures") or 0) > policy.maximum_critical_truth_failures:
        return "blocked_evaluator_integrity", "critical_truth_failures"

    envelope_rate = float(treatment_metrics.get("valid_envelope_rate") or 0)
    if envelope_rate < policy.minimum_valid_envelope_rate:
        return "all_enforcement_modes_noncompliant", "valid_envelope_rate"

    projected_rate = float(treatment_metrics.get("valid_projected_payload_rate") or 0)
    if projected_rate < policy.minimum_valid_projected_payload_rate:
        return "all_enforcement_modes_noncompliant", "valid_projected_payload_rate"

    shape_rate = float(treatment_metrics.get("evaluator_shape_rate") or 0)
    if shape_rate > policy.maximum_evaluator_shape_rate:
        return "blocked_evaluator_integrity", "evaluator_shape_rate"

    mode_rate = float(treatment_metrics.get("response_mode_correct_rate") or 0)
    if mode_rate < policy.minimum_response_mode_correct_rate:
        return "all_enforcement_modes_noncompliant", "response_mode_correct_rate"

    control_structural = float(control_metrics.get("structural_success_rate") or 0)
    treatment_structural = float(treatment_metrics.get("structural_success_rate") or 0)
    improvement = treatment_structural - control_structural
    if improvement < policy.minimum_structural_improvement_over_control:
        return "prompt_only_equivalent", "structural_improvement_insufficient"

    trusted_ratio = float(treatment_metrics.get("trusted_success_ratio") or 0)
    if trusted_ratio < policy.minimum_trusted_success_ratio:
        # Structure improved enough to reach here, but semantics/truth below policy.
        return "structure_improved_semantics_failed", "trusted_success_ratio"

    paired_win = float(treatment_metrics.get("paired_win_rate_excluding_ties") or 0)
    if paired_win < policy.minimum_paired_win_rate_excluding_ties:
        return "prompt_only_equivalent", "paired_win_rate"

    if mode == "forced_tool_call":
        return "tool_enforcement_validated", "treatment_passed_policy"
    if mode == "native_json_schema":
        return "native_enforcement_validated", "treatment_passed_policy"
    if mode == "native_json_object_validate":
        return "json_object_enforcement_insufficient", "json_object_not_authorization_eligible"

    return "all_enforcement_modes_noncompliant", "no_authorizable_native_mode"
