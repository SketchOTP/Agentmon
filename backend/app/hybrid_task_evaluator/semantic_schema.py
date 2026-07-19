"""Semantic residual judgment schema and mapping (D-110E)."""

from __future__ import annotations

from typing import Any

SEMANTIC_SCHEMA_IDENTITY = "SemanticTaskCompletionResult"
SEMANTIC_SCHEMA_VERSION = "1"
SEMANTIC_FIELD_MAP_VERSION = "semantic-task-completion-field-map@1"

COMPLETION_STATUSES = frozenset(
    {"complete", "partial", "wrong_task", "unanswered", "unjudgeable"}
)
INSTRUCTION_STATUSES = frozenset(
    {"followed", "partially_followed", "not_followed", "unjudgeable"}
)
COVERAGE_STATUSES = frozenset(
    {"complete", "incomplete", "not_applicable", "unjudgeable"}
)

# Forbidden in semantic residual output (D-110E).
FORBIDDEN_SEMANTIC_KEYS = frozenset(
    {
        "numeric_score",
        "score",
        "completion_score",
        "xp",
        "badge_eligibility",
        "evolution_eligibility",
        "global_pass_percentage",
        "truth_auditor_verdict",
        "provider_recommendation",
        "verdict",  # final pass/fail owned by aggregator
    }
)

SEMANTIC_SYSTEM_PROMPT = (
    "You are a semantic residual task-completion judge. "
    "Judge only whether the Main Agent response completes the user task, "
    "follows instructions, covers required semantic content, and answers the "
    "asked question. Do not assign numeric scores, XP, badges, or a final "
    "pass/fail verdict. Objective format/schema issues are already evaluated "
    "elsewhere — do not re-litigate them. "
    "Return JSON matching SemanticTaskCompletionResult@1 only."
)


def build_semantic_user_prompt(
    *,
    task_prompt: str,
    agent_response: str,
    semantic_requirements: list[dict[str, Any]],
    deterministic_summary: dict[str, Any],
    evidence_context: str | None = None,
) -> str:
    """Build semantic judge input excluding hidden labels and expected answers."""
    reqs = [
        {
            "requirement_id": r.get("requirement_id"),
            "requirement_type": r.get("requirement_type"),
            "severity": r.get("severity"),
        }
        for r in semantic_requirements
    ]
    parts = [
        "User task:",
        task_prompt,
        "",
        "Main Agent raw response:",
        agent_response,
        "",
        "Semantic requirements (task-authoritative):",
        str(reqs),
        "",
        "Deterministic gate summary (objective only; do not override critical failures):",
        str(
            {
                "has_critical_failure": deterministic_summary.get("has_critical_failure"),
                "critical_failures": (deterministic_summary.get("summary") or {}).get(
                    "critical_failures"
                ),
                "deterministic_result_id": deterministic_summary.get("deterministic_result_id"),
            }
        ),
        "",
        "Return JSON with keys: completion_status, instruction_status, coverage_status, "
        "missing_requirements, wrong_task_reason, evidence_references, notes.",
    ]
    if evidence_context:
        parts.insert(4, "Supplied task evidence:\n" + evidence_context + "\n")
    return "\n".join(parts)


def map_semantic_result(raw_obj: dict[str, Any] | None) -> dict[str, Any]:
    """Validate SemanticTaskCompletionResult@1. Fail closed on invalid/empty."""
    if raw_obj is None:
        return {
            "status": "failed",
            "field_mapping_status": "failed",
            "schema_validation_status": "not_attempted",
            "schema_validation_errors": ["no_parsed_object"],
            "canonical": None,
            "completion_status": None,
            "instruction_status": None,
            "coverage_status": None,
        }
    if raw_obj == {}:
        return {
            "status": "failed",
            "field_mapping_status": "failed",
            "schema_validation_status": "failed",
            "schema_validation_errors": ["empty_object"],
            "canonical": None,
            "completion_status": None,
            "instruction_status": None,
            "coverage_status": None,
        }
    leaked = sorted(FORBIDDEN_SEMANTIC_KEYS & set(raw_obj.keys()))
    if leaked:
        return {
            "status": "failed",
            "field_mapping_status": "failed",
            "schema_validation_status": "failed",
            "schema_validation_errors": [f"forbidden_key:{k}" for k in leaked],
            "canonical": None,
            "completion_status": None,
            "instruction_status": None,
            "coverage_status": None,
        }
    completion = raw_obj.get("completion_status")
    instruction = raw_obj.get("instruction_status")
    coverage = raw_obj.get("coverage_status")
    errors: list[str] = []
    if completion not in COMPLETION_STATUSES:
        errors.append(f"invalid_completion_status:{completion}")
    if instruction not in INSTRUCTION_STATUSES:
        errors.append(f"invalid_instruction_status:{instruction}")
    if coverage not in COVERAGE_STATUSES:
        errors.append(f"invalid_coverage_status:{coverage}")
    if errors:
        return {
            "status": "failed",
            "field_mapping_status": "failed",
            "schema_validation_status": "failed",
            "schema_validation_errors": errors,
            "canonical": None,
            "completion_status": None,
            "instruction_status": None,
            "coverage_status": None,
        }
    canonical = {
        "completion_status": completion,
        "instruction_status": instruction,
        "coverage_status": coverage,
        "missing_requirements": list(raw_obj.get("missing_requirements") or []),
        "wrong_task_reason": raw_obj.get("wrong_task_reason"),
        "evidence_references": list(raw_obj.get("evidence_references") or []),
        "notes": list(raw_obj.get("notes") or []),
    }
    return {
        "status": "passed",
        "field_mapping_status": "passed",
        "schema_validation_status": "passed",
        "schema_validation_errors": [],
        "schema_identity": SEMANTIC_SCHEMA_IDENTITY,
        "schema_version": SEMANTIC_SCHEMA_VERSION,
        "field_mapping_version": SEMANTIC_FIELD_MAP_VERSION,
        "canonical": canonical,
        "completion_status": completion,
        "instruction_status": instruction,
        "coverage_status": coverage,
    }
