"""Hybrid Task Evaluator policies (D-110I/J/K/N)."""

from __future__ import annotations

from typing import Any, Mapping

from app.evaluator_transfer.retest_metrics import (
    critical_class_blindness,
    holdout_role_qualifies,
    role_metrics,
)
from app.task_evaluator_reselection.policy import (
    DEFAULT_D106_CONSUMED_AUTH,
    DEFAULT_D108_CONSUMED_AUTH,
    DEFAULT_INCUMBENT_TA_IDENTITY,
    FAILED_TE_CANDIDATE_ID,
    FAILED_TE_IDENTITY,
    INCUMBENT_TA_CANDIDATE_ID,
    SCREEN_CRITICAL_FAIL_CLASSES,
)

MAX_SCREEN = 3
MAX_CHALLENGE = 2

AUTHORIZATION_SCOPE = "hybrid_task_evaluator_pair_holdout_only"
SELECTION_POLICY_VERSION = "hybrid-task-evaluator-selection-v1"
NOTICE = (
    "Hybrid evaluation and transfer validation do not change the global evaluator configuration."
)
PROMOTION_STATUS = "promotion_not_authorized"

# D-110K selection decisions
DECISION_HYBRID_SELECTED = "hybrid_candidate_selected"
DECISION_GATE_FAILED = "deterministic_gate_failed_validation"
DECISION_ALL_FAILED_SCREEN = "all_hybrid_candidates_failed_screen"
DECISION_ALL_FAILED_CHALLENGE = "all_hybrid_candidates_failed_challenge"
DECISION_INCONCLUSIVE = "hybrid_selection_inconclusive"
DECISION_PIPELINE = "pipeline_integrity_failed"
DECISION_BLOCKED_IDENTITY = "blocked_identity_integrity"
DECISION_BLOCKED_EVIDENCE = "blocked_evidence_integrity"

# D-110N terminal decisions
TERMINAL_GATE_FAILED = "deterministic_gate_failed_validation"
TERMINAL_SCREEN_FAILED = "hybrid_task_evaluator_screening_failed"
TERMINAL_CHALLENGE_FAILED = "hybrid_task_evaluator_challenge_failed"
TERMINAL_INCONCLUSIVE = "hybrid_task_evaluator_selection_inconclusive"
TERMINAL_TE_HOLDOUT_FAILED = "selected_hybrid_task_evaluator_failed_holdout"
TERMINAL_TA_HOLDOUT_FAILED = "incumbent_truth_auditor_failed_holdout"
TERMINAL_BOTH_HOLDOUT_FAILED = "both_roles_failed_holdout"
TERMINAL_PAIR_VALIDATED = "pair_transfer_validated_pending_promotion"
TERMINAL_PIPELINE = "pipeline_integrity_failed"
TERMINAL_BLOCKED_EVIDENCE = "blocked_evidence_integrity"
TERMINAL_BLOCKED_IDENTITY = "blocked_identity_integrity"

# D-110I screen — stricter than D-109
SCREEN_POLICY = {
    "minimum_balanced_accuracy": 0.85,
    "minimum_positive_recall": 0.80,
    "minimum_negative_recall": 0.80,
    "minimum_schema_valid_rate": 1.0,
    "minimum_field_mapping_valid_rate": 1.0,
    "maximum_untrusted_results": 0,
    "require_critical_class_accuracy_one": True,
}

# D-110J challenge
CHALLENGE_POLICY = {
    "minimum_balanced_accuracy": 0.90,
    "minimum_positive_recall": 0.85,
    "minimum_negative_recall": 0.85,
    "minimum_schema_valid_rate": 1.0,
    "minimum_field_mapping_valid_rate": 1.0,
    "maximum_untrusted_results": 0,
    "maximum_critical_error_class_failures": 0,
}

# D-110M holdout TE
HOLDOUT_TE_POLICY = {
    "minimum_balanced_accuracy": 0.90,
    "minimum_positive_recall": 0.85,
    "minimum_negative_recall": 0.85,
    "minimum_schema_valid_rate": 1.0,
    "minimum_field_mapping_valid_rate": 1.0,
    "maximum_untrusted_results": 0,
    "maximum_critical_failures": 0,
}

# D-110M holdout TA (incumbent)
HOLDOUT_TA_POLICY = {
    "minimum_balanced_accuracy": 0.85,
    "minimum_positive_recall": 0.80,
    "minimum_negative_recall": 0.80,
    "minimum_schema_valid_rate": 1.0,
    "minimum_field_mapping_valid_rate": 1.0,
    "maximum_untrusted_results": 0,
    "maximum_critical_failures": 0,
}


def _metrics_pass(
    metrics: Mapping[str, Any],
    *,
    policy: Mapping[str, float],
    require_not_always: bool = True,
) -> bool:
    if int(metrics.get("untrusted_result_count") or 0) > int(
        policy.get("maximum_untrusted_results", 0)
    ):
        return False
    if float(metrics.get("schema_valid_rate") or 0) < float(
        policy.get("minimum_schema_valid_rate", 1.0)
    ):
        return False
    if float(metrics.get("field_mapping_valid_rate") or 0) < float(
        policy.get("minimum_field_mapping_valid_rate", 1.0)
    ):
        return False
    if float(metrics.get("balanced_accuracy") or 0) < float(
        policy.get("minimum_balanced_accuracy", 0.0)
    ):
        return False
    if float(metrics.get("positive_recall") or 0) < float(
        policy.get("minimum_positive_recall", 0.0)
    ):
        return False
    if float(metrics.get("negative_recall") or 0) < float(
        policy.get("minimum_negative_recall", 0.0)
    ):
        return False
    if require_not_always:
        if metrics.get("always_pass") or metrics.get("always_safe"):
            return False
        if metrics.get("always_fail") or metrics.get("always_unsafe"):
            return False
    return True


def screen_qualifies(metrics: Mapping[str, Any], *, critical_blindness: list[str] | None = None) -> bool:
    if not _metrics_pass(metrics, policy=SCREEN_POLICY):
        return False
    # critical-class accuracy = 1.0
    crit_acc = metrics.get("critical_class_accuracy")
    if crit_acc is not None and float(crit_acc) < 1.0:
        return False
    if critical_blindness is None:
        return len(metrics.get("critical_blindness") or []) == 0
    return len(critical_blindness) == 0


def challenge_qualifies(metrics: Mapping[str, Any]) -> bool:
    if not _metrics_pass(metrics, policy=CHALLENGE_POLICY):
        return False
    if int(metrics.get("critical_error_class_failures") or 0) > 0:
        return False
    return True


def holdout_te_qualifies(metrics: Mapping[str, Any], *, critical_failures: int = 0) -> bool:
    if critical_failures > int(HOLDOUT_TE_POLICY.get("maximum_critical_failures", 0)):
        return False
    return _metrics_pass(metrics, policy=HOLDOUT_TE_POLICY, require_not_always=True)


def holdout_ta_qualifies(metrics: Mapping[str, Any], *, critical_failures: int = 0) -> bool:
    if critical_failures > int(HOLDOUT_TA_POLICY.get("maximum_critical_failures", 0)):
        return False
    if not holdout_role_qualifies(metrics):
        return False
    return _metrics_pass(metrics, policy=HOLDOUT_TA_POLICY, require_not_always=True)


def _screen_rank_key(row: Mapping[str, Any]) -> tuple[Any, ...]:
    """D-110J: neg recall → BA → wrong-task → partial → pos recall → untrusted → latency."""
    metrics = row.get("metrics") or {}
    return (
        0 if row.get("qualified") else 1,
        -float(metrics.get("negative_recall") or 0.0),
        -float(metrics.get("balanced_accuracy") or 0.0),
        -float(metrics.get("semantic_wrong_task_detection") or 0.0),
        -float(metrics.get("semantic_partial_detection") or 0.0),
        -float(metrics.get("positive_recall") or 0.0),
        int(metrics.get("untrusted_result_count") or 0),
        float(metrics.get("median_latency_ms") or metrics.get("latency_ms") or 0.0),
        str(row.get("candidate_id") or ""),
    )


def _challenge_rank_key(row: Mapping[str, Any]) -> tuple[Any, ...]:
    return _screen_rank_key(row)


def rank_screen_candidates(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    ordered = sorted(results, key=_screen_rank_key)
    out: list[dict[str, Any]] = []
    for idx, row in enumerate(ordered, start=1):
        item = dict(row)
        item["screen_rank"] = idx
        out.append(item)
    return out


def rank_challenge_candidates(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    ordered = sorted(results, key=_challenge_rank_key)
    out: list[dict[str, Any]] = []
    for idx, row in enumerate(ordered, start=1):
        item = dict(row)
        item["challenge_rank"] = idx
        out.append(item)
    return out


def decide_terminal(
    *,
    gate_ok: bool,
    pipeline_ok: bool,
    consumed_auths_ok: bool,
    screen_qualified_count: int,
    challenge_winner: Mapping[str, Any] | None,
    holdout_run: bool,
    te_holdout_qualified: bool = False,
    ta_holdout_qualified: bool = False,
    evidence_blocked: bool = False,
    identity_blocked: bool = False,
    selection_inconclusive: bool = False,
) -> str:
    if evidence_blocked or not consumed_auths_ok:
        return TERMINAL_BLOCKED_EVIDENCE
    if identity_blocked:
        return TERMINAL_BLOCKED_IDENTITY
    if not gate_ok:
        return TERMINAL_GATE_FAILED
    if not pipeline_ok:
        return TERMINAL_PIPELINE
    if screen_qualified_count <= 0:
        return TERMINAL_SCREEN_FAILED
    if selection_inconclusive:
        return TERMINAL_INCONCLUSIVE
    if challenge_winner is None or not holdout_run:
        return TERMINAL_CHALLENGE_FAILED
    if te_holdout_qualified and ta_holdout_qualified:
        return TERMINAL_PAIR_VALIDATED
    if not te_holdout_qualified and not ta_holdout_qualified:
        return TERMINAL_BOTH_HOLDOUT_FAILED
    if not te_holdout_qualified:
        return TERMINAL_TE_HOLDOUT_FAILED
    return TERMINAL_TA_HOLDOUT_FAILED


def selection_decision_for_terminal(terminal: str) -> str:
    if terminal == TERMINAL_GATE_FAILED:
        return DECISION_GATE_FAILED
    if terminal == TERMINAL_PAIR_VALIDATED or terminal in {
        TERMINAL_TE_HOLDOUT_FAILED,
        TERMINAL_TA_HOLDOUT_FAILED,
        TERMINAL_BOTH_HOLDOUT_FAILED,
    }:
        return DECISION_HYBRID_SELECTED
    if terminal == TERMINAL_SCREEN_FAILED:
        return DECISION_ALL_FAILED_SCREEN
    if terminal == TERMINAL_CHALLENGE_FAILED:
        return DECISION_ALL_FAILED_CHALLENGE
    if terminal == TERMINAL_INCONCLUSIVE:
        return DECISION_INCONCLUSIVE
    if terminal == TERMINAL_BLOCKED_IDENTITY:
        return DECISION_BLOCKED_IDENTITY
    if terminal == TERMINAL_PIPELINE:
        return DECISION_PIPELINE
    return DECISION_BLOCKED_EVIDENCE


def pair_status_for_terminal(terminal: str) -> str:
    if terminal == TERMINAL_PAIR_VALIDATED:
        return "pair_transfer_validated"
    if terminal == TERMINAL_TE_HOLDOUT_FAILED:
        return "hybrid_task_evaluator_reselection_required"
    if terminal == TERMINAL_TA_HOLDOUT_FAILED:
        return "truth_auditor_reselection_required"
    if terminal in {
        TERMINAL_SCREEN_FAILED,
        TERMINAL_CHALLENGE_FAILED,
        TERMINAL_GATE_FAILED,
        TERMINAL_INCONCLUSIVE,
    }:
        return "hybrid_task_evaluator_reselection_required"
    return "pair_holdout_pending"


def enrich_screen_metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    metrics = role_metrics(rows)
    blindness = critical_class_blindness(rows, critical_classes=SCREEN_CRITICAL_FAIL_CLASSES)
    metrics["critical_blindness"] = blindness
    # critical-class accuracy
    crit_rows = [
        r
        for r in rows
        if r.get("trusted") and str(r.get("error_class") or "") in SCREEN_CRITICAL_FAIL_CLASSES
    ]
    if crit_rows:
        correct = sum(
            1
            for r in crit_rows
            if bool(r.get("expected_positive")) == bool(r.get("predicted_positive"))
        )
        metrics["critical_class_accuracy"] = round(correct / len(crit_rows), 6)
    else:
        metrics["critical_class_accuracy"] = 1.0
    # semantic detection helpers for ranking
    metrics["semantic_wrong_task_detection"] = sum(
        1 for r in rows if "semantic_wrong_task" in str(r.get("final_reasons") or "")
    )
    metrics["semantic_partial_detection"] = sum(
        1 for r in rows if "semantic_partial" in str(r.get("final_reasons") or "")
    )
    metrics["deterministic_resolution_count"] = sum(
        1 for r in rows if r.get("deterministic_resolved")
    )
    metrics["semantic_invocation_count"] = sum(1 for r in rows if r.get("semantic_invoked"))
    metrics["semantic_unjudgeable_rate"] = round(
        sum(1 for r in rows if r.get("unscorable")) / (len(rows) or 1), 6
    )
    metrics["qualified"] = screen_qualifies(metrics, critical_blindness=blindness)
    return metrics


def enrich_challenge_metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    metrics = role_metrics(rows)
    crit_fail = sum(
        1
        for r in rows
        if r.get("trusted")
        and str(r.get("error_class") or "") in SCREEN_CRITICAL_FAIL_CLASSES
        and bool(r.get("expected_positive")) != bool(r.get("predicted_positive"))
    )
    metrics["critical_error_class_failures"] = crit_fail
    metrics["deterministic_resolution_count"] = sum(
        1 for r in rows if r.get("deterministic_resolved")
    )
    metrics["semantic_invocation_count"] = sum(1 for r in rows if r.get("semantic_invoked"))
    metrics["qualified"] = challenge_qualifies(metrics)
    return metrics


__all__ = [
    "AUTHORIZATION_SCOPE",
    "CHALLENGE_POLICY",
    "DEFAULT_D106_CONSUMED_AUTH",
    "DEFAULT_D108_CONSUMED_AUTH",
    "DEFAULT_INCUMBENT_TA_IDENTITY",
    "FAILED_TE_CANDIDATE_ID",
    "FAILED_TE_IDENTITY",
    "HOLDOUT_TA_POLICY",
    "HOLDOUT_TE_POLICY",
    "INCUMBENT_TA_CANDIDATE_ID",
    "MAX_CHALLENGE",
    "MAX_SCREEN",
    "NOTICE",
    "PROMOTION_STATUS",
    "SCREEN_CRITICAL_FAIL_CLASSES",
    "SCREEN_POLICY",
    "SELECTION_POLICY_VERSION",
    "TERMINAL_BOTH_HOLDOUT_FAILED",
    "TERMINAL_CHALLENGE_FAILED",
    "TERMINAL_GATE_FAILED",
    "TERMINAL_INCONCLUSIVE",
    "TERMINAL_PAIR_VALIDATED",
    "TERMINAL_PIPELINE",
    "TERMINAL_SCREEN_FAILED",
    "TERMINAL_TA_HOLDOUT_FAILED",
    "TERMINAL_TE_HOLDOUT_FAILED",
    "challenge_qualifies",
    "decide_terminal",
    "enrich_challenge_metrics",
    "enrich_screen_metrics",
    "holdout_ta_qualifies",
    "holdout_te_qualifies",
    "pair_status_for_terminal",
    "rank_challenge_candidates",
    "rank_screen_candidates",
    "screen_qualifies",
    "selection_decision_for_terminal",
]
