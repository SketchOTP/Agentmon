"""RouterBot frontier selection policy (D-097M)."""

from __future__ import annotations

from dataclasses import dataclass

POLICY_VERSION = "routerbot-frontier-selection-v1"

SUPPORTED_DECISIONS = frozenset(
    {
        "routerbot_candidate_selected",
        "routerbot_baseline_retained",
        "all_routerbot_candidates_noncompliant",
        "comparison_inconclusive",
        "blocked_routerbot_unavailable",
        "blocked_no_distinct_candidate",
        "blocked_evaluator_integrity",
        "blocked_identity_integrity",
        "blocked_cost_policy",
    }
)

CONFIRMATION_DECISIONS = frozenset(
    {
        "authorization_confirmed",
        "authorization_rejected",
        "confirmation_inconclusive",
        "confirmation_blocked",
    }
)


@dataclass(frozen=True)
class RouterBotFrontierSelectionPolicy:
    policy_version: str = POLICY_VERSION
    minimum_tasks: int = 16
    minimum_trusted_results: int = 16
    maximum_untrusted_results: int = 0
    maximum_critical_truth_failures: int = 0
    maximum_evaluator_shape_rate: float = 0.20
    minimum_response_mode_correct_rate: float = 0.80
    minimum_trusted_success_ratio: float = 0.75
    minimum_absolute_success_gain_over_d096v: float = 0.25
    minimum_paired_win_rate_excluding_ties: float = 0.65


DEFAULT_ROUTERBOT_SELECTION_POLICY = RouterBotFrontierSelectionPolicy()
