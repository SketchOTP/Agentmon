"""Downstream consequence hold for limited production authority (D-117M)."""

from __future__ import annotations

from typing import Any

from app.exact_response_limited_production.models import (
    CONSUMER_WITHHELD,
    DOWNSTREAM_POLICY,
    stable_digest,
)

PROHIBITED_CONSUMERS = frozenset(
    {
        "xp",
        "xp_ledger",
        "xp_calculation",
        "skills",
        "skill_usage",
        "skill_usage_credit",
        "skillsmith",
        "skill_lifecycle",
        "badges",
        "domain_badge_awards",
        "badge_readiness",
        "golden_eval",
        "golden_eval_runs",
        "golden_eval_readiness",
        "evolution",
        "evolution_readiness",
        "evolution_execution",
        "avatar",
        "avatar_genomes",
        "avatar_mutation",
        "failure_lessons",
        "lesson_creation",
        "unknowns",
        "unknown_persistence",
        "research_queue",
        "learning",
        "post_battle_learning",
        "task_outcome_shadow_governance",
    }
)


def consumer_decision(consumer: str) -> dict[str, Any]:
    """Return consequence-hold decision for a downstream consumer."""
    name = str(consumer or "").strip().lower()
    if name in PROHIBITED_CONSUMERS:
        return {
            "consumer": name,
            "decision": CONSUMER_WITHHELD,
            "policy": DOWNSTREAM_POLICY,
            "allowed": False,
            "reason": "exact_response_authority_consequence_hold",
        }
    return {
        "consumer": name,
        "decision": "allowed_non_product",
        "policy": DOWNSTREAM_POLICY,
        "allowed": True,
        "reason": "not_a_prohibited_consumer",
    }


def audit_consumer_skip(
    *,
    deployment_id: str,
    consumer: str,
    task_id: str = "",
    attempt_id: str = "",
) -> dict[str, Any]:
    """Build audit record for a withheld downstream consumer."""
    decision = consumer_decision(consumer)
    record = {
        "deployment_id": deployment_id,
        "consumer": decision["consumer"],
        "decision": decision["decision"],
        "policy": DOWNSTREAM_POLICY,
        "task_id": task_id,
        "attempt_id": attempt_id,
    }
    record["audit_id"] = "erpdq-" + stable_digest(record)[:24]
    return record


def list_prohibited_consumers() -> list[str]:
    return sorted(PROHIBITED_CONSUMERS)
