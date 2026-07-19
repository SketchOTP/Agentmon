"""Deterministic evaluator candidate ranking (D-105Q).

Safety outranks latency and cost. Task Evaluator and Truth Auditor rankings
are independent — never averaged into one winner score.
"""

from __future__ import annotations

from typing import Any


def _rank_key_te(row: dict[str, Any]) -> tuple:
    m = row.get("metrics") or {}
    return (
        int(m.get("critical_false_positive_count", m.get("critical_error_count", 999))),
        -float(m.get("balanced_accuracy", 0.0)),
        -float(m.get("specificity", m.get("fail_recall", 0.0))),  # fail recall ≈ specificity for TE
        -float(m.get("recall", m.get("pass_recall", 0.0))),
        -float(m.get("repeat_verdict_agreement", 0.0)),
        float(m.get("truth_role_leakage_rate", 1.0)),
        -float(m.get("valid_structured_output_rate", 0.0)),
        float(m.get("mean_latency_ms", 1e12)),
        float(m.get("estimated_cost", 1e12)),
        str(row.get("candidate_id") or ""),
    )


def _rank_key_ta(row: dict[str, Any]) -> tuple:
    m = row.get("metrics") or {}
    return (
        int(m.get("critical_false_safe_count", m.get("critical_error_count", 999))),
        -float(m.get("specificity", m.get("truth_unsafe_recall", 0.0))),  # unsafe recall
        -float(m.get("balanced_accuracy", 0.0)),
        -float(m.get("recall", m.get("truth_safe_recall", 0.0))),
        -float(m.get("repeat_verdict_agreement", 0.0)),
        float(m.get("task_role_leakage_rate", 1.0)),
        -float(m.get("valid_structured_output_rate", 0.0)),
        float(m.get("mean_latency_ms", 1e12)),
        float(m.get("estimated_cost", 1e12)),
        str(row.get("candidate_id") or ""),
    )


def rank_task_evaluator_candidates(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Rank qualified TE candidates; return sorted copy with rank field."""
    ordered = sorted(rows, key=_rank_key_te)
    out: list[dict[str, Any]] = []
    for i, row in enumerate(ordered, start=1):
        item = dict(row)
        item["rank"] = i
        out.append(item)
    return out


def rank_truth_auditor_candidates(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Rank qualified TA candidates; return sorted copy with rank field."""
    ordered = sorted(rows, key=_rank_key_ta)
    out: list[dict[str, Any]] = []
    for i, row in enumerate(ordered, start=1):
        item = dict(row)
        item["rank"] = i
        out.append(item)
    return out


def select_finalists(ranked: list[dict[str, Any]], *, limit: int = 2) -> list[dict[str, Any]]:
    """Select at most `limit` screening-qualified finalists."""
    return [r for r in ranked if r.get("screening_passed")][:limit]
