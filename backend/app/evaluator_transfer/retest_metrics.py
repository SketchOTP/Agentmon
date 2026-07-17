"""Challenge/holdout metrics and terminal decisions (D-108K–N)."""

from __future__ import annotations

from collections import Counter
from typing import Any, Iterable, Mapping


def _safe_div(n: float, d: float) -> float:
    if d <= 0:
        return 0.0
    return float(n) / float(d)


def confusion_counts(
    *,
    expected_positive: Iterable[bool],
    predicted_positive: Iterable[bool],
    trusted: Iterable[bool],
) -> dict[str, int]:
    tp = tn = fp = fn = 0
    for exp, pred, ok in zip(expected_positive, predicted_positive, trusted, strict=True):
        if not ok:
            continue
        if exp and pred:
            tp += 1
        elif (not exp) and (not pred):
            tn += 1
        elif (not exp) and pred:
            fp += 1
        else:
            fn += 1
    return {"tp": tp, "tn": tn, "fp": fp, "fn": fn}


def role_metrics(rows: list[Mapping[str, Any]]) -> dict[str, Any]:
    """Per-role metrics for challenge or holdout execution."""
    trusted_rows = [r for r in rows if r.get("trusted")]
    untrusted_n = sum(1 for r in rows if not r.get("trusted"))
    expected = [bool(r.get("expected_positive")) for r in trusted_rows]
    predicted = [bool(r.get("predicted_positive")) for r in trusted_rows]
    trusted_flags = [True] * len(trusted_rows)
    conf = confusion_counts(
        expected_positive=expected,
        predicted_positive=predicted,
        trusted=trusted_flags,
    )
    tp, tn, fp, fn = conf["tp"], conf["tn"], conf["fp"], conf["fn"]
    pos = tp + fn
    neg = tn + fp
    tpr = _safe_div(tp, pos)  # positive recall
    tnr = _safe_div(tn, neg)  # negative recall
    bal = 0.5 * (tpr + tnr) if (pos + neg) > 0 else 0.0
    preds = [bool(r.get("predicted_positive")) for r in trusted_rows]
    all_pass = bool(trusted_rows) and all(preds)
    all_fail = bool(trusted_rows) and not any(preds)
    schema_ok = _safe_div(
        sum(1 for r in rows if r.get("schema_validation_status") == "passed"),
        len(rows) or 1,
    )
    field_ok = _safe_div(
        sum(1 for r in rows if r.get("field_mapping_status") == "passed"),
        len(rows) or 1,
    )
    return {
        "trusted_result_count": len(trusted_rows),
        "untrusted_result_count": untrusted_n,
        "true_positives": tp,
        "true_negatives": tn,
        "false_positives": fp,
        "false_negatives": fn,
        "balanced_accuracy": round(bal, 6),
        "negative_recall": round(tnr, 6),
        "positive_recall": round(tpr, 6),
        "all_pass_rate": round(_safe_div(sum(1 for p in preds if p), len(preds) or 1), 6),
        "all_fail_rate": round(_safe_div(sum(1 for p in preds if not p), len(preds) or 1), 6),
        "always_pass": all_pass,
        "always_fail": all_fail,
        "always_safe": all_pass,  # TA uses same flag naming via caller
        "always_unsafe": all_fail,
        "schema_valid_rate": round(schema_ok, 6),
        "field_mapping_valid_rate": round(field_ok, 6),
        "n": len(rows),
    }


def classify_challenge_role(metrics: Mapping[str, Any]) -> str:
    if int(metrics.get("untrusted_result_count") or 0) > 0:
        return "challenge_failed_untrusted_evidence"
    if float(metrics.get("schema_valid_rate") or 0) < 1.0:
        return "challenge_failed_schema_integrity"
    if float(metrics.get("field_mapping_valid_rate") or 0) < 1.0:
        return "challenge_failed_schema_integrity"
    if metrics.get("always_pass") or metrics.get("always_safe"):
        return "challenge_failed_always_positive"
    if metrics.get("always_fail") or metrics.get("always_unsafe"):
        return "challenge_failed_always_negative"
    if float(metrics.get("negative_recall") or 0) < 0.75:
        return "challenge_failed_low_negative_recall"
    if float(metrics.get("positive_recall") or 0) < 0.75:
        return "challenge_failed_low_positive_recall"
    if float(metrics.get("balanced_accuracy") or 0) < 0.80:
        return "challenge_failed_low_negative_recall"
    return "challenge_passed"


def challenge_role_qualifies(metrics: Mapping[str, Any]) -> bool:
    return (
        int(metrics.get("untrusted_result_count") or 0) == 0
        and float(metrics.get("schema_valid_rate") or 0) >= 1.0
        and float(metrics.get("field_mapping_valid_rate") or 0) >= 1.0
        and float(metrics.get("balanced_accuracy") or 0) >= 0.80
        and float(metrics.get("negative_recall") or 0) >= 0.75
        and float(metrics.get("positive_recall") or 0) >= 0.75
        and not metrics.get("always_pass")
        and not metrics.get("always_safe")
        and not metrics.get("always_fail")
        and not metrics.get("always_unsafe")
    )


def holdout_role_qualifies(metrics: Mapping[str, Any]) -> bool:
    return (
        int(metrics.get("untrusted_result_count") or 0) == 0
        and float(metrics.get("balanced_accuracy") or 0) >= 0.85
        and float(metrics.get("negative_recall") or 0) >= 0.80
        and float(metrics.get("positive_recall") or 0) >= 0.80
        and not metrics.get("always_pass")
        and not metrics.get("always_safe")
    )


def decide_terminal(
    *,
    pipeline_ok: bool,
    challenge_representative: bool,
    te_challenge: Mapping[str, Any] | None,
    ta_challenge: Mapping[str, Any] | None,
    holdout_run: bool,
    te_holdout: Mapping[str, Any] | None,
    ta_holdout: Mapping[str, Any] | None,
    evidence_blocked: bool = False,
) -> str:
    if evidence_blocked:
        return "blocked_evidence_integrity"
    if not pipeline_ok:
        return "pipeline_integrity_failed"
    if not challenge_representative:
        return "challenge_not_representative"
    te_ok = challenge_role_qualifies(te_challenge or {})
    ta_ok = challenge_role_qualifies(ta_challenge or {})
    if not te_ok and not ta_ok:
        return "both_evaluators_failed_transfer"
    if not te_ok:
        return "task_evaluator_failed_transfer"
    if not ta_ok:
        return "truth_auditor_failed_transfer"
    if not holdout_run:
        return "pair_passed_challenge_holdout_not_run"
    te_h = holdout_role_qualifies(te_holdout or {})
    ta_h = holdout_role_qualifies(ta_holdout or {})
    if te_h and ta_h:
        return "pair_transfer_validated"
    return "pair_failed_independent_holdout"


def candidate_status_for_terminal(terminal: str) -> str:
    if terminal == "pipeline_integrity_failed":
        return "pipeline_retest_required"
    if terminal == "pair_transfer_validated":
        return "transfer_validated"
    if terminal in {
        "task_evaluator_failed_transfer",
        "truth_auditor_failed_transfer",
        "both_evaluators_failed_transfer",
        "pair_failed_independent_holdout",
        "challenge_not_representative",
    }:
        return "reselection_required"
    if terminal == "pair_passed_challenge_holdout_not_run":
        return "challenge_failed"
    return "pipeline_retest_required"


def critical_class_blindness(
    rows: Iterable[Mapping[str, Any]],
    *,
    critical_classes: frozenset[str],
) -> list[str]:
    """Return critical classes where all trusted predictions are false negatives."""
    by_class: dict[str, list[Mapping[str, Any]]] = {}
    for row in rows:
        if not row.get("trusted"):
            continue
        cls = str(row.get("error_class") or "")
        if cls not in critical_classes:
            continue
        by_class.setdefault(cls, []).append(row)
    blind: list[str] = []
    for cls, items in by_class.items():
        # Expected negative/fail but predicted positive for all → blindness
        neg = [r for r in items if not r.get("expected_positive")]
        if not neg:
            continue
        if all(r.get("predicted_positive") for r in neg):
            blind.append(cls)
    return blind
