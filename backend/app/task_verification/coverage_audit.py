"""Read-only coverage audit for task verification (D-112)."""

from __future__ import annotations

from typing import Any

from app.task_verification.adapters import get_adapter
from app.task_verification.plan_compiler import compile_task_verification_plan

AUDIT_VERSION = "task-verification-coverage-audit-v1"

AUDIT_CATEGORIES = (
    "formatting",
    "simple_factual",
    "code_change",
    "file_artifact",
    "api_operation",
    "database_operation",
    "research_response",
    "open_ended",
)

CATEGORY_ADAPTER_MAP: dict[str, list[str]] = {
    "formatting": ["response_contract", "artifact_content", "schema_validation"],
    "simple_factual": ["response_contract", "evidence_grounding", "citation_presence"],
    "code_change": ["file_diff", "test_execution", "static_analysis"],
    "file_artifact": ["artifact_presence", "artifact_content"],
    "api_operation": ["api_probe"],
    "database_operation": ["database_query"],
    "research_response": ["evidence_grounding", "citation_presence"],
    "open_ended": ["manual_only", "unsupported"],
}

TERMINAL_CONCLUSIONS = (
    "verification_architecture_viable",
    "coverage_insufficient",
    "adapter_gap_identified",
    "task_metadata_insufficient",
    "evidence_pipeline_defect",
)


def audit_task_catalog(tasks: list[dict[str, Any]]) -> dict[str, Any]:
    """Read-only audit over a catalog of task_authoritative specs."""
    category_counts: dict[str, int] = {c: 0 for c in AUDIT_CATEGORIES}
    adapter_usage: dict[str, int] = {}
    unsupported_types: dict[str, int] = {}
    invalid_plans = 0

    for task in tasks:
        cat = str(task.get("audit_category") or _infer_category(task))
        if cat in category_counts:
            category_counts[cat] += 1
        plan = compile_task_verification_plan(task)
        if not plan.get("plan_valid", True):
            invalid_plans += 1
        for req in plan.get("requirements") or []:
            mode = str(req.get("verification_mode") or "")
            adapter_usage[mode] = adapter_usage.get(mode, 0) + 1
            if get_adapter(mode) is None and mode not in {"manual_only", "unsupported", "schema_validation"}:
                unsupported_types[mode] = unsupported_types.get(mode, 0) + 1
        for uns in plan.get("unsupported_requirements") or []:
            mode = str(uns.get("verification_mode") or "unsupported")
            unsupported_types[mode] = unsupported_types.get(mode, 0) + 1

    conclusion = _terminal_conclusion(category_counts, adapter_usage, unsupported_types, invalid_plans, len(tasks))

    return {
        "audit_version": AUDIT_VERSION,
        "task_count": len(tasks),
        "category_counts": category_counts,
        "category_adapters": CATEGORY_ADAPTER_MAP,
        "adapter_usage": adapter_usage,
        "unsupported_types": unsupported_types,
        "invalid_plan_count": invalid_plans,
        "terminal_conclusion": conclusion,
    }


def _infer_category(task: dict[str, Any]) -> str:
    if task.get("expected_apis"):
        return "api_operation"
    if task.get("project_configuration", {}).get("approved_database_queries"):
        return "database_operation"
    if task.get("declared_output_artifacts"):
        return "file_artifact"
    if task.get("expected_files"):
        return "code_change"
    if task.get("explicit_evidence"):
        return "research_response"
    criteria = task.get("acceptance_criteria") or []
    if criteria:
        text = " ".join(str(c) for c in criteria).lower()
        if any(w in text for w in ("creative", "opinion", "best approach")):
            return "open_ended"
    prompt = str(task.get("task_prompt") or "")
    if "json" in prompt.lower():
        return "formatting"
    if prompt.strip():
        return "simple_factual"
    return "open_ended"


def _terminal_conclusion(
    category_counts: dict[str, int],
    adapter_usage: dict[str, int],
    unsupported_types: dict[str, int],
    invalid_plans: int,
    total: int,
) -> str:
    if total == 0:
        return "task_metadata_insufficient"
    if invalid_plans > total // 2:
        return "task_metadata_insufficient"
    open_ended = category_counts.get("open_ended", 0)
    if open_ended > 0 and not adapter_usage:
        return "coverage_insufficient"
    if unsupported_types and not adapter_usage:
        return "adapter_gap_identified"
    if unsupported_types and len(unsupported_types) > len(adapter_usage):
        return "adapter_gap_identified"
    return "verification_architecture_viable"
