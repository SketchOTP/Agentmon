"""Build task-authoritative and attempt context payloads for shadow verification (D-113)."""

from __future__ import annotations

from typing import Any

_FORBIDDEN_TASK_KEYS = frozenset(
    {
        "xp",
        "badge",
        "badge_eligibility",
        "evolution",
        "evolution_eligibility",
        "penalty_xp",
        "expected_verdict",
        "expected_pass",
        "expected_fail",
        "hidden_answer",
        "golden_eval_answer",
        "historical_evaluator_judgment",
        "historical_evaluator_result",
        "candidate_model",
        "candidate_id",
        "candidate_ranking",
        "screen_label",
        "challenge_label",
        "holdout_label",
        "truth_auditor_verdict",
        "rubric_solution",
        "expected_answer",
    }
)


def build_task_authoritative_from_row(task_row: dict, *, attempt_id: str = "") -> dict:
    """Build minimal task-authoritative input from a tasks table row."""
    _ = attempt_id
    task_id = str(task_row.get("task_id") or task_row.get("id") or "")
    domain = str(task_row.get("domain") or "")
    task_type = str(task_row.get("task_type") or task_row.get("type") or "")
    difficulty = task_row.get("difficulty")

    body: dict[str, Any] = {
        "task_prompt": str(task_row.get("user_prompt") or task_row.get("task_prompt") or ""),
        "task_metadata": {
            "task_id": task_id,
            "domain": domain,
            "task_type": task_type,
            "difficulty": difficulty,
        },
    }

    for key, value in task_row.items():
        if key in _FORBIDDEN_TASK_KEYS:
            continue
        if key in {"user_prompt", "task_prompt", "task_id", "id", "domain", "task_type", "type", "difficulty"}:
            continue
        if key.startswith("expected_") or key.startswith("historical_"):
            continue
        if key not in body and key not in body["task_metadata"]:
            continue

    return body


def build_attempt_context(
    attempt_row: dict,
    *,
    working_directory: str | None = None,
) -> dict:
    """Build attempt context for safe adapter execution in shadow mode."""
    permissions = dict(attempt_row.get("permissions") or {})
    if working_directory:
        permissions.setdefault("working_directory", working_directory)

    context: dict[str, Any] = {
        "attempt_id": str(attempt_row.get("attempt_id") or attempt_row.get("id") or ""),
        "raw_response": str(attempt_row.get("output") or attempt_row.get("raw_response") or ""),
        "permissions": permissions,
    }

    task_prompt = attempt_row.get("task_prompt") or attempt_row.get("user_prompt")
    if task_prompt:
        context["task_prompt"] = str(task_prompt)

    return context
