"""Remediation campaign policy (D-093)."""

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


DEFAULT_REMEDIATION_POLICY = RemediationCampaignPolicy()

# Domains eligible for remediation from failed Golden Eval runs.
REMEDIATION_ELIGIBLE_DOMAINS: frozenset[str] = frozenset({"formatting", "simple_factual"})

SCHEMA_VERSION = "1"
