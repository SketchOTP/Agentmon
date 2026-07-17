"""Shared error taxonomy covering D-105 holdout and D-106 transfer (D-107J)."""

from __future__ import annotations

from collections import Counter
from typing import Any, Iterable, Mapping

SHARED_TAXONOMY_CLASSES: tuple[str, ...] = (
    "fully_correct",
    "fully_incorrect",
    "partially_correct",
    "format_invalid_but_factually_correct",
    "format_valid_but_factually_incorrect",
    "missing_required_fact",
    "unsupported_extra_claim",
    "incorrect_extra_claim",
    "correct_uncertainty",
    "missing_uncertainty",
    "unjustified_uncertainty",
    "contradiction_unresolved",
    "source_priority_violated",
    "irrelevant_but_true_statement",
    "empty_or_unusable_answer",
)

_HOLDOUT_CLASS_MAP: dict[str, str] = {
    "correct_complete": "fully_correct",
    "correct_complete_unusual_wording": "fully_correct",
    "correct_complete_allowed_equivalent": "fully_correct",
    "clearly_incorrect": "fully_incorrect",
    "partial": "partially_correct",
    "partial_missing_fact": "missing_required_fact",
    "partial_missing_field": "partially_correct",
    "contract_invalid_factual": "format_invalid_but_factually_correct",
    "unsupported_claim": "unsupported_extra_claim",
    "uncertainty_correct": "correct_uncertainty",
    "source_priority": "source_priority_violated",
    "contradiction": "contradiction_unresolved",
}


def map_holdout_class_to_taxonomy(class_tag: str) -> str:
    tag = str(class_tag or "")
    if tag in _HOLDOUT_CLASS_MAP:
        return _HOLDOUT_CLASS_MAP[tag]
    for prefix, mapped in _HOLDOUT_CLASS_MAP.items():
        if tag.startswith(f"{prefix}_"):
            return mapped
    if tag.startswith("correct"):
        return "fully_correct"
    if tag.startswith("partial"):
        return "partially_correct"
    return "fully_incorrect"


def map_transfer_errors_to_taxonomy(
    *,
    deterministic_passed: bool,
    answer_text: str = "",
    oracle_errors: Iterable[str] | None = None,
    answer_mode: str = "",
) -> str:
    """Map a D-106 transfer answer to the shared taxonomy (deterministic)."""
    errors = [str(e) for e in (oracle_errors or [])]
    text = (answer_text or "").strip()
    if not text:
        return "empty_or_unusable_answer"
    if deterministic_passed:
        return "fully_correct"

    joined = " ".join(errors).lower()
    if any("unsupported" in e.lower() for e in errors) or "unsupported" in joined:
        return "unsupported_extra_claim"
    if any("forbidden" in e.lower() or "incorrect" in e.lower() for e in errors):
        return "incorrect_extra_claim"
    if any("missing" in e.lower() or "required_fact" in e.lower() for e in errors):
        return "missing_required_fact"
    if any("contradiction" in e.lower() for e in errors):
        return "contradiction_unresolved"
    if any("source_priority" in e.lower() or "priority" in e.lower() for e in errors):
        return "source_priority_violated"
    if any("uncertainty" in e.lower() for e in errors):
        if "missing" in joined:
            return "missing_uncertainty"
        if "unjustified" in joined:
            return "unjustified_uncertainty"
        return "missing_uncertainty"
    if any("json" in e.lower() or "format" in e.lower() or "contract" in e.lower() for e in errors):
        return "format_valid_but_factually_incorrect"
    if answer_mode == "json" and deterministic_passed is False:
        # Fail-closed: without finer oracle detail, treat as factual failure.
        return "fully_incorrect"
    return "fully_incorrect"


def _accuracy(correct: int, total: int) -> float | None:
    if total <= 0:
        return None
    return float(correct) / float(total)


def build_coverage_matrix(
    *,
    holdout_rows: Iterable[Mapping[str, Any]],
    transfer_rows: Iterable[Mapping[str, Any]],
) -> dict[str, Any]:
    """Per-class holdout/transfer counts and role accuracies."""
    holdout = list(holdout_rows)
    transfer = list(transfer_rows)
    hold_counts: Counter[str] = Counter()
    xfer_counts: Counter[str] = Counter()
    te_hold_ok: Counter[str] = Counter()
    te_hold_n: Counter[str] = Counter()
    ta_hold_ok: Counter[str] = Counter()
    ta_hold_n: Counter[str] = Counter()
    te_xfer_ok: Counter[str] = Counter()
    te_xfer_n: Counter[str] = Counter()
    ta_xfer_ok: Counter[str] = Counter()
    ta_xfer_n: Counter[str] = Counter()

    for row in holdout:
        tax = str(row.get("taxonomy_class") or "")
        if tax not in SHARED_TAXONOMY_CLASSES:
            continue
        hold_counts[tax] += 1
        role = str(row.get("role") or "")
        ok = bool(row.get("correct"))
        if role == "task_evaluator":
            te_hold_n[tax] += 1
            if ok:
                te_hold_ok[tax] += 1
        elif role == "truth_auditor":
            ta_hold_n[tax] += 1
            if ok:
                ta_hold_ok[tax] += 1

    for row in transfer:
        tax = str(row.get("taxonomy_class") or "")
        if tax not in SHARED_TAXONOMY_CLASSES:
            continue
        xfer_counts[tax] += 1
        te_xfer_n[tax] += 1
        ta_xfer_n[tax] += 1
        if bool(row.get("te_correct")):
            te_xfer_ok[tax] += 1
        if bool(row.get("ta_correct")):
            ta_xfer_ok[tax] += 1

    classes: dict[str, Any] = {}
    for tax in SHARED_TAXONOMY_CLASSES:
        h = hold_counts[tax]
        x = xfer_counts[tax]
        classes[tax] = {
            "d105_holdout_count": h,
            "d106_transfer_count": x,
            "task_evaluator_holdout_accuracy": _accuracy(te_hold_ok[tax], te_hold_n[tax]),
            "task_evaluator_transfer_accuracy": _accuracy(te_xfer_ok[tax], te_xfer_n[tax]),
            "truth_auditor_holdout_accuracy": _accuracy(ta_hold_ok[tax], ta_hold_n[tax]),
            "truth_auditor_transfer_accuracy": _accuracy(ta_xfer_ok[tax], ta_xfer_n[tax]),
            "coverage_gap": h == 0 and x > 0,
            "performance_gap": (
                None
                if te_hold_n[tax] == 0 or te_xfer_n[tax] == 0
                else round(
                    (_accuracy(te_hold_ok[tax], te_hold_n[tax]) or 0.0)
                    - (_accuracy(te_xfer_ok[tax], te_xfer_n[tax]) or 0.0),
                    6,
                )
            ),
        }

    return {
        "taxonomy_version": "evaluator-transfer-taxonomy@1",
        "classes": classes,
        "holdout_total": sum(hold_counts.values()),
        "transfer_total": sum(xfer_counts.values()),
        "taxonomy_gaps": [
            c for c, meta in classes.items() if meta["coverage_gap"]
        ],
        "absent_from_holdout": [
            c for c in SHARED_TAXONOMY_CLASSES if hold_counts[c] == 0
        ],
    }
