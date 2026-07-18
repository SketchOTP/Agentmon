"""Downstream quarantine for canary authority (D-116)."""

from __future__ import annotations

from typing import Any

from app.exact_response_authority_canary.models import (
    CONSUMER_SKIPPED_CANARY,
    DOWNSTREAM_POLICY,
    stable_digest,
)

PROHIBITED_CONSUMERS = frozenset(
    {
        "xp_ledger",
        "skills",
        "skill_usage",
        "badges",
        "domain_badge_awards",
        "golden_eval",
        "golden_eval_runs",
        "evolution",
        "avatar",
        "avatar_genomes",
        "failure_lessons",
        "unknowns",
        "learning",
        "task_outcome_shadow_governance",
    }
)


def consumer_decision(consumer: str) -> dict[str, Any]:
    """Return quarantine decision for a downstream consumer."""
    name = str(consumer or "").strip().lower()
    if name in PROHIBITED_CONSUMERS:
        return {
            "consumer": name,
            "decision": CONSUMER_SKIPPED_CANARY,
            "policy": DOWNSTREAM_POLICY,
            "allowed": False,
            "reason": "canary_authority_no_downstream_consumption",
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
    canary_id: str,
    consumer: str,
    task_id: str = "",
    attempt_id: str = "",
) -> dict[str, Any]:
    """Build audit record for a skipped downstream consumer."""
    decision = consumer_decision(consumer)
    record = {
        "canary_id": canary_id,
        "consumer": decision["consumer"],
        "decision": decision["decision"],
        "policy": DOWNSTREAM_POLICY,
        "task_id": task_id,
        "attempt_id": attempt_id,
    }
    record["audit_id"] = "eracq-" + stable_digest(record)[:24]
    return record


def list_prohibited_consumers() -> list[str]:
    return sorted(PROHIBITED_CONSUMERS)
