"""Deterministic holdout vs transfer distribution metrics (D-107K)."""

from __future__ import annotations

from collections import Counter
from typing import Any, Iterable, Mapping


def _total_variation(a: Mapping[str, float], b: Mapping[str, float]) -> float:
    keys = set(a) | set(b)
    return 0.5 * sum(abs(a.get(k, 0.0) - b.get(k, 0.0)) for k in keys)


def _normalize(counts: Counter[str]) -> dict[str, float]:
    total = sum(counts.values()) or 1
    return {k: v / total for k, v in counts.items()}


def compute_distribution_metrics(
    *,
    holdout_taxonomy: Iterable[str],
    transfer_taxonomy: Iterable[str],
    holdout_answer_modes: Iterable[str],
    transfer_answer_modes: Iterable[str],
    holdout_task_pass: Iterable[bool],
    transfer_task_pass: Iterable[bool],
    holdout_truth_safe: Iterable[bool],
    transfer_truth_safe: Iterable[bool],
) -> dict[str, Any]:
    h_tax = Counter(str(x) for x in holdout_taxonomy)
    t_tax = Counter(str(x) for x in transfer_taxonomy)
    h_mode = Counter(str(x) for x in holdout_answer_modes)
    t_mode = Counter(str(x) for x in transfer_answer_modes)

    h_pass = list(holdout_task_pass)
    t_pass = list(transfer_task_pass)
    h_safe = list(holdout_truth_safe)
    t_safe = list(transfer_truth_safe)

    covered = sum(1 for k, v in h_tax.items() if v > 0 and t_tax.get(k, 0) > 0)
    holdout_classes = sum(1 for v in h_tax.values() if v > 0)
    transfer_only = [k for k, v in t_tax.items() if v > 0 and h_tax.get(k, 0) == 0]

    pos_h = sum(1 for x in h_pass if x)
    pos_t = sum(1 for x in t_pass if x)
    safe_h = sum(1 for x in h_safe if x)
    safe_t = sum(1 for x in t_safe if x)

    metrics = {
        "class_distribution_divergence": round(
            _total_variation(_normalize(h_tax), _normalize(t_tax)), 6
        ),
        "answer_mode_divergence": round(
            _total_variation(_normalize(h_mode), _normalize(t_mode)), 6
        ),
        "error_taxonomy_coverage_ratio": round(
            covered / holdout_classes if holdout_classes else 0.0, 6
        ),
        "positive_negative_class_balance": {
            "holdout_positive_rate": round(pos_h / len(h_pass), 6) if h_pass else None,
            "transfer_positive_rate": round(pos_t / len(t_pass), 6) if t_pass else None,
        },
        "truth_safe_unsafe_balance": {
            "holdout_safe_rate": round(safe_h / len(h_safe), 6) if h_safe else None,
            "transfer_safe_rate": round(safe_t / len(t_safe), 6) if t_safe else None,
        },
        "partial_answer_coverage": {
            "holdout": h_tax.get("partially_correct", 0) + h_tax.get("missing_required_fact", 0),
            "transfer": t_tax.get("partially_correct", 0) + t_tax.get("missing_required_fact", 0),
        },
        "unsupported_claim_coverage": {
            "holdout": h_tax.get("unsupported_extra_claim", 0),
            "transfer": t_tax.get("unsupported_extra_claim", 0),
        },
        "uncertainty_coverage": {
            "holdout": sum(
                h_tax.get(k, 0)
                for k in (
                    "correct_uncertainty",
                    "missing_uncertainty",
                    "unjustified_uncertainty",
                )
            ),
            "transfer": sum(
                t_tax.get(k, 0)
                for k in (
                    "correct_uncertainty",
                    "missing_uncertainty",
                    "unjustified_uncertainty",
                )
            ),
        },
        "contradiction_coverage": {
            "holdout": h_tax.get("contradiction_unresolved", 0),
            "transfer": t_tax.get("contradiction_unresolved", 0),
        },
        "format_versus_truth_interaction_coverage": {
            "holdout": h_tax.get("format_invalid_but_factually_correct", 0)
            + h_tax.get("format_valid_but_factually_incorrect", 0),
            "transfer": t_tax.get("format_invalid_but_factually_correct", 0)
            + t_tax.get("format_valid_but_factually_incorrect", 0),
        },
        "transfer_only_taxonomy_classes": transfer_only,
        "holdout_taxonomy_counts": dict(h_tax),
        "transfer_taxonomy_counts": dict(t_tax),
    }
    metrics["representativeness"] = classify_representativeness(metrics)
    return metrics


def classify_representativeness(metrics: Mapping[str, Any]) -> str:
    """Explainable representativeness classification (no complex stats model)."""
    if int(metrics.get("holdout_taxonomy_counts", {}) and 0) == 0 and not metrics.get(
        "holdout_taxonomy_counts"
    ):
        return "insufficient_transfer_evidence"

    transfer_n = sum((metrics.get("transfer_taxonomy_counts") or {}).values())
    if transfer_n <= 0:
        return "insufficient_transfer_evidence"

    gaps = metrics.get("transfer_only_taxonomy_classes") or []
    divergence = float(metrics.get("class_distribution_divergence") or 0.0)
    coverage = float(metrics.get("error_taxonomy_coverage_ratio") or 0.0)
    pos_h = (metrics.get("positive_negative_class_balance") or {}).get("holdout_positive_rate")
    pos_t = (metrics.get("positive_negative_class_balance") or {}).get("transfer_positive_rate")
    balance_shift = (
        abs(float(pos_h) - float(pos_t))
        if pos_h is not None and pos_t is not None
        else 0.0
    )

    critical_underweight = any(
        (metrics.get("holdout_taxonomy_counts") or {}).get(k, 0) > 0
        and (metrics.get("transfer_taxonomy_counts") or {}).get(k, 0) == 0
        for k in (
            "unsupported_extra_claim",
            "contradiction_unresolved",
            "source_priority_violated",
            "correct_uncertainty",
            "format_invalid_but_factually_correct",
        )
    )

    if gaps or critical_underweight:
        return "critical_taxonomy_gap"
    if divergence >= 0.35 or balance_shift >= 0.35:
        return "material_distribution_shift"
    if divergence >= 0.15 or coverage < 0.7:
        return "minor_distribution_shift"
    return "representative"
