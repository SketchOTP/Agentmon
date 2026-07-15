"""Remediation campaign policy (D-093, D-096)."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class RemediationCampaignPolicy:
    minimum_tasks_per_gap: int = 4
    maximum_tasks_per_gap: int = 6
    maximum_total_campaign_tasks: int = 12
    minimum_trusted_success_count_per_gap: int = 4
    minimum_trusted_success_ratio: float = 0.80
    maximum_trusted_failure_count: int = 999
    maximum_untrusted_result_count: int = 0
    maximum_critical_truth_failures: int = 0
    minimum_distinct_variants: int = 4
    minimum_distinct_task_contexts: int = 4
    require_truth_audit_for_categories: tuple[str, ...] = ("formatting", "simple_factual")
    rerun_cooldown: int = 0
    policy_version: str = "ge-remediation-v1"


@dataclass(frozen=True)
class WavePolicy:
    minimum_tasks_per_category: int
    minimum_trusted_successes_per_category: int
    minimum_trusted_success_ratio: float


@dataclass(frozen=True)
class AdaptiveRemediationPolicy:
    policy_version: str = "adaptive-remediation-v1"
    foundation: WavePolicy = field(
        default_factory=lambda: WavePolicy(
            minimum_tasks_per_category=4,
            minimum_trusted_successes_per_category=3,
            minimum_trusted_success_ratio=0.75,
        )
    )
    transfer: WavePolicy = field(
        default_factory=lambda: WavePolicy(
            minimum_tasks_per_category=4,
            minimum_trusted_successes_per_category=3,
            minimum_trusted_success_ratio=0.75,
        )
    )
    target_holdout: WavePolicy = field(
        default_factory=lambda: WavePolicy(
            minimum_tasks_per_category=5,
            minimum_trusted_successes_per_category=4,
            minimum_trusted_success_ratio=0.80,
        )
    )
    maximum_total_tasks: int = 30
    maximum_wave_retries: int = 1
    maximum_untrusted_results: int = 0
    maximum_critical_truth_failures: int = 0
    fresh_lesson_retrieval_required: bool = True
    fresh_agent_context_required: bool = True
    response_contract_audit_required: bool = True

    # D-093-compatible accessors for shared campaign code paths.
    @property
    def minimum_tasks_per_gap(self) -> int:
        return self.foundation.minimum_tasks_per_category

    @property
    def maximum_tasks_per_gap(self) -> int:
        return self.target_holdout.minimum_tasks_per_category

    @property
    def maximum_total_campaign_tasks(self) -> int:
        return self.maximum_total_tasks

    @property
    def minimum_trusted_success_count_per_gap(self) -> int:
        return self.target_holdout.minimum_trusted_successes_per_category

    @property
    def minimum_trusted_success_ratio(self) -> float:
        return self.target_holdout.minimum_trusted_success_ratio

    @property
    def minimum_distinct_variants(self) -> int:
        return self.foundation.minimum_tasks_per_category

    @property
    def minimum_distinct_task_contexts(self) -> int:
        return self.foundation.minimum_tasks_per_category


DEFAULT_REMEDIATION_POLICY = RemediationCampaignPolicy()
ADAPTIVE_REMEDIATION_POLICY = AdaptiveRemediationPolicy()

WAVES: tuple[str, ...] = (
    "diagnostic",
    "foundation",
    "transfer",
    "target_holdout",
)

# Domains eligible for remediation from failed Golden Eval runs.
REMEDIATION_ELIGIBLE_DOMAINS: frozenset[str] = frozenset({"formatting", "simple_factual"})

SCHEMA_VERSION = "1"


def get_remediation_policy(version: str | None) -> RemediationCampaignPolicy | AdaptiveRemediationPolicy:
    if version == "adaptive-remediation-v1":
        return ADAPTIVE_REMEDIATION_POLICY
    if version in {None, "", "ge-remediation-v1"}:
        return DEFAULT_REMEDIATION_POLICY
    raise ValueError(f"unknown remediation policy version: {version}")
