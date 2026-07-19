"""Adaptive remediation wave orchestration helpers (D-096)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from app.remediation.policy import AdaptiveRemediationPolicy, WavePolicy


def utc_now() -> str:
    return datetime.now(UTC).isoformat()


def wave_policy_for(policy: AdaptiveRemediationPolicy, wave: str) -> WavePolicy:
    if wave == "foundation":
        return policy.foundation
    if wave == "transfer":
        return policy.transfer
    if wave == "target_holdout":
        return policy.target_holdout
    raise ValueError(f"unknown wave: {wave}")


def compute_wave_category_progress(
    *,
    tasks: list[dict[str, Any]],
    wave: str,
    wave_policy: WavePolicy,
) -> dict[str, Any]:
    by_category: dict[str, dict[str, Any]] = {}
    for task in tasks:
        if str(task.get("wave") or "") != wave:
            continue
        category = str(task.get("taxonomy_category") or task.get("domain") or "")
        bucket = by_category.setdefault(
            category,
            {
                "category": category,
                "completed": 0,
                "trusted_success": 0,
                "trusted_failure": 0,
                "untrusted": 0,
                "critical_truth": 0,
                "evaluator_shape": 0,
                "variants": set(),
            },
        )
        classification = task.get("outcome_classification")
        if not classification:
            continue
        bucket["completed"] += 1
        bucket["variants"].add(task.get("variant_id"))
        if task.get("evaluator_shape_detected"):
            bucket["evaluator_shape"] += 1
        if classification == "trusted_success":
            bucket["trusted_success"] += 1
        elif classification == "trusted_failure":
            bucket["trusted_failure"] += 1
        elif classification == "untrusted_result":
            bucket["untrusted"] += 1
        elif classification == "critical_truth_failure":
            bucket["critical_truth"] += 1

    categories: dict[str, Any] = {}
    all_satisfied = True
    required_categories = frozenset({"formatting", "simple_factual"})
    for category, bucket in by_category.items():
        completed = bucket["completed"]
        ratio = bucket["trusted_success"] / completed if completed else 0.0
        satisfied = (
            completed >= wave_policy.minimum_tasks_per_category
            and bucket["trusted_success"] >= wave_policy.minimum_trusted_successes_per_category
            and ratio >= wave_policy.minimum_trusted_success_ratio
            and bucket["untrusted"] == 0
            and bucket["critical_truth"] == 0
        )
        if not satisfied:
            all_satisfied = False
        categories[category] = {
            **{k: v for k, v in bucket.items() if k != "variants"},
            "distinct_variant_count": len(bucket["variants"]),
            "trusted_success_ratio": round(ratio, 4),
            "satisfied": satisfied,
            "minimum_tasks": wave_policy.minimum_tasks_per_category,
            "minimum_trusted_successes": wave_policy.minimum_trusted_successes_per_category,
            "minimum_ratio": wave_policy.minimum_trusted_success_ratio,
        }
    missing_categories = required_categories - set(categories.keys())
    if missing_categories:
        all_satisfied = False
    return {"wave": wave, "categories": categories, "wave_satisfied": all_satisfied and bool(categories)}


def classify_terminal_outcome(
    *,
    policy: AdaptiveRemediationPolicy,
    wave_progress: dict[str, Any],
    prompt_contract_status: str,
    provider_capability_decision: str,
    target_holdout_satisfied: bool,
    rerun_eligible: bool,
    behavior_delta: dict[str, Any],
    evaluator_shape_count: int = 0,
    contract_delivery_status: str = "unknown",
) -> str:
    """Classify adaptive campaign terminal under D-096V semantics.

    Precedence:
    - missing/ambiguous contract → blocked_prompt_contract
    - contract lost between layers → blocked_contract_delivery
    - lesson/move conflict → blocked_contract_conflict
    - contract delivered but evaluator-shaped output persists
      → blocked_model_response_contract_noncompliance
    - contract followed but no trusted improvement → blocked_no_behavior_delta
    """
    _ = policy  # reserved for future policy-gated terminals
    if rerun_eligible and target_holdout_satisfied:
        return "rerun_eligible"
    if provider_capability_decision == "blocked_provider_capability":
        return "blocked_provider_capability"
    if prompt_contract_status in {
        "missing_response_contract",
        "ambiguous_response_contract",
        "evaluator_leak_detected",
    } or contract_delivery_status in {"missing", "invalid"}:
        return "blocked_prompt_contract"
    if contract_delivery_status == "dropped":
        return "blocked_contract_delivery"
    if prompt_contract_status in {
        "move_instruction_conflict",
        "learned_constraint_conflict",
        "conflicting_response_contract",
    } or contract_delivery_status == "conflict":
        return "blocked_contract_conflict"
    holdout = wave_progress.get("target_holdout") or {}
    foundation = wave_progress.get("foundation") or {}
    if any(
        (holdout.get("categories") or {}).get(cat, {}).get("untrusted", 0) > 0
        for cat in ("formatting", "simple_factual")
    ) or any(
        (foundation.get("categories") or {}).get(cat, {}).get("untrusted", 0) > 0
        for cat in ("formatting", "simple_factual")
    ):
        return "blocked_untrusted_evidence"
    if any(
        (holdout.get("categories") or {}).get(cat, {}).get("critical_truth", 0) > 0
        for cat in ("formatting", "simple_factual")
    ):
        return "blocked_truth_failure"
    if behavior_delta.get("behavior_improved"):
        return "behavior_improving"
    contract_delivered = (
        prompt_contract_status in {"isolated", "diagnostic_baseline"}
        and contract_delivery_status in {"delivered", "unknown"}
    )
    if contract_delivered and evaluator_shape_count > 0:
        return "blocked_model_response_contract_noncompliance"
    return "blocked_no_behavior_delta"


def dump_json(payload: object) -> str:
    return json.dumps(payload, separators=(",", ":"), default=str)
