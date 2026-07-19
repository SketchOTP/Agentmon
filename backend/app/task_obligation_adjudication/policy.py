"""Task-obligation adjudicator policies (D-111M/N/O/R)."""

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

AUTHORIZATION_SCOPE = "task_obligation_pair_holdout_only"
SELECTION_POLICY_VERSION = "task-obligation-adjudicator-selection-v1"
NOTICE = (
    "Task-obligation evaluation and transfer validation do not change the global evaluator configuration."
)
PROMOTION_STATUS = "promotion_not_authorized"

DECISION_SELECTED = "task_obligation_candidate_selected"
DECISION_D110_PIPELINE = "d110_failure_was_shared_pipeline_defect"
DECISION_COMPILER_FAILED = "obligation_compiler_failed_validation"
DECISION_ATOMIC_FAILED = "atomic_protocol_failed_validation"
DECISION_ALL_FAILED_SCREEN = "all_obligation_candidates_failed_screen"
DECISION_ALL_FAILED_CHALLENGE = "all_obligation_candidates_failed_challenge"
DECISION_INCONCLUSIVE = "obligation_selection_inconclusive"
DECISION_PIPELINE = "pipeline_integrity_failed"
DECISION_BLOCKED_IDENTITY = "blocked_identity_integrity"
DECISION_BLOCKED_EVIDENCE = "blocked_evidence_integrity"

TERMINAL_D110_PIPELINE = "d110_semantic_pipeline_defect"
TERMINAL_COMPILER_FAILED = "obligation_compiler_failed_validation"
TERMINAL_ATOMIC_FAILED = "atomic_protocol_failed_validation"
TERMINAL_SCREEN_FAILED = "task_obligation_screening_failed"
TERMINAL_CHALLENGE_FAILED = "task_obligation_challenge_failed"
TERMINAL_INCONCLUSIVE = "task_obligation_selection_inconclusive"
TERMINAL_TE_HOLDOUT_FAILED = "selected_task_obligation_evaluator_failed_holdout"
TERMINAL_TA_HOLDOUT_FAILED = "incumbent_truth_auditor_failed_holdout"
TERMINAL_BOTH_HOLDOUT_FAILED = "both_roles_failed_holdout"
TERMINAL_PAIR_VALIDATED = "pair_transfer_validated_pending_promotion"
TERMINAL_PIPELINE = "pipeline_integrity_failed"
TERMINAL_BLOCKED_EVIDENCE = "blocked_evidence_integrity"
TERMINAL_BLOCKED_IDENTITY = "blocked_identity_integrity"

SCREEN_POLICY = {
    "minimum_balanced_accuracy": 0.85,
    "minimum_positive_recall": 0.80,
    "minimum_negative_recall": 0.80,
    "minimum_atomic_protocol_compliance_rate": 1.0,
    "maximum_untrusted_results": 0,
    "require_critical_class_accuracy_one": True,
}

CHALLENGE_POLICY = {
    "minimum_balanced_accuracy": 0.90,
    "minimum_positive_recall": 0.85,
    "minimum_negative_recall": 0.85,
    "minimum_atomic_protocol_compliance_rate": 1.0,
    "maximum_untrusted_results": 0,
    "maximum_critical_error_class_failures": 0,
}

HOLDOUT_TE_POLICY = {
    "minimum_balanced_accuracy": 0.90,
    "minimum_positive_recall": 0.85,
    "minimum_negative_recall": 0.85,
    "minimum_atomic_protocol_compliance_rate": 1.0,
    "maximum_untrusted_results": 0,
    "maximum_critical_failures": 0,
}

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
    require_atomic: bool = True,
) -> bool:
    if int(metrics.get("untrusted_result_count") or 0) > int(
        policy.get("maximum_untrusted_results", 0)
    ):
        return False
    if require_atomic:
        if float(metrics.get("atomic_protocol_compliance_rate") or 0) < float(
            policy.get("minimum_atomic_protocol_compliance_rate", 1.0)
        ):
            return False
    else:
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
    if not _metrics_pass(metrics, policy=SCREEN_POLICY, require_atomic=True):
        return False
    crit_acc = metrics.get("critical_class_accuracy")
    if crit_acc is not None and float(crit_acc) < 1.0:
        return False
    if critical_blindness is None:
        return len(metrics.get("critical_blindness") or []) == 0
    return len(critical_blindness) == 0


def challenge_qualifies(metrics: Mapping[str, Any]) -> bool:
    if not _metrics_pass(metrics, policy=CHALLENGE_POLICY, require_atomic=True):
        return False
    if int(metrics.get("critical_error_class_failures") or 0) > 0:
        return False
    return True


def holdout_te_qualifies(metrics: Mapping[str, Any], *, critical_failures: int = 0) -> bool:
    if critical_failures > int(HOLDOUT_TE_POLICY.get("maximum_critical_failures", 0)):
        return False
    return _metrics_pass(metrics, policy=HOLDOUT_TE_POLICY, require_atomic=True)


def holdout_ta_qualifies(metrics: Mapping[str, Any], *, critical_failures: int = 0) -> bool:
    if critical_failures > int(HOLDOUT_TA_POLICY.get("maximum_critical_failures", 0)):
        return False
    if not holdout_role_qualifies(metrics):
        return False
    return _metrics_pass(metrics, policy=HOLDOUT_TA_POLICY, require_atomic=False)


def _rank_key(row: Mapping[str, Any]) -> tuple[Any, ...]:
    """D-111N: neg recall → BA → partial → wrong-task → pos recall → atomic → latency."""
    metrics = row.get("metrics") or {}
    return (
        0 if row.get("qualified") else 1,
        -float(metrics.get("negative_recall") or 0.0),
        -float(metrics.get("balanced_accuracy") or 0.0),
        -float(metrics.get("partial_completion_detection") or 0.0),
        -float(metrics.get("wrong_task_detection") or 0.0),
        -float(metrics.get("positive_recall") or 0.0),
        -float(metrics.get("atomic_protocol_compliance_rate") or 0.0),
        float(metrics.get("median_latency_ms") or metrics.get("latency_ms") or 0.0),
        str(row.get("candidate_id") or ""),
    )


def rank_screen_candidates(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    ordered = sorted(results, key=_rank_key)
    out: list[dict[str, Any]] = []
    for idx, row in enumerate(ordered, start=1):
        item = dict(row)
        item["screen_rank"] = idx
        out.append(item)
    return out


def rank_challenge_candidates(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    ordered = sorted(results, key=_rank_key)
    out: list[dict[str, Any]] = []
    for idx, row in enumerate(ordered, start=1):
        item = dict(row)
        item["challenge_rank"] = idx
        out.append(item)
    return out


def decide_terminal(
    *,
    d110_shared_pipeline_defect: bool,
    compiler_ok: bool,
    atomic_ok: bool,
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
    if d110_shared_pipeline_defect:
        return TERMINAL_D110_PIPELINE
    if evidence_blocked or not consumed_auths_ok:
        return TERMINAL_BLOCKED_EVIDENCE
    if identity_blocked:
        return TERMINAL_BLOCKED_IDENTITY
    if not compiler_ok:
        return TERMINAL_COMPILER_FAILED
    if not atomic_ok:
        return TERMINAL_ATOMIC_FAILED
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
    mapping = {
        TERMINAL_D110_PIPELINE: DECISION_D110_PIPELINE,
        TERMINAL_COMPILER_FAILED: DECISION_COMPILER_FAILED,
        TERMINAL_ATOMIC_FAILED: DECISION_ATOMIC_FAILED,
        TERMINAL_SCREEN_FAILED: DECISION_ALL_FAILED_SCREEN,
        TERMINAL_CHALLENGE_FAILED: DECISION_ALL_FAILED_CHALLENGE,
        TERMINAL_INCONCLUSIVE: DECISION_INCONCLUSIVE,
        TERMINAL_PIPELINE: DECISION_PIPELINE,
        TERMINAL_BLOCKED_IDENTITY: DECISION_BLOCKED_IDENTITY,
        TERMINAL_BLOCKED_EVIDENCE: DECISION_BLOCKED_EVIDENCE,
        TERMINAL_PAIR_VALIDATED: DECISION_SELECTED,
        TERMINAL_TE_HOLDOUT_FAILED: DECISION_SELECTED,
        TERMINAL_TA_HOLDOUT_FAILED: DECISION_SELECTED,
        TERMINAL_BOTH_HOLDOUT_FAILED: DECISION_SELECTED,
    }
    return mapping.get(terminal, DECISION_BLOCKED_EVIDENCE)


def pair_status_for_terminal(terminal: str) -> str:
    if terminal == TERMINAL_PAIR_VALIDATED:
        return "pair_transfer_validated"
    if terminal == TERMINAL_TE_HOLDOUT_FAILED:
        return "task_obligation_evaluator_reselection_required"
    if terminal == TERMINAL_TA_HOLDOUT_FAILED:
        return "truth_auditor_reselection_required"
    if terminal in {
        TERMINAL_SCREEN_FAILED,
        TERMINAL_CHALLENGE_FAILED,
        TERMINAL_COMPILER_FAILED,
        TERMINAL_ATOMIC_FAILED,
        TERMINAL_INCONCLUSIVE,
        TERMINAL_D110_PIPELINE,
    }:
        return "task_obligation_evaluator_reselection_required"
    return "pair_holdout_pending"


def _atomic_counts(rows: list[dict[str, Any]]) -> dict[str, Any]:
    atomic_calls = sum(int(r.get("atomic_call_count") or 0) for r in rows)
    trusted_atomic = sum(int(r.get("trusted_atomic_count") or 0) for r in rows)
    untrusted_atomic = sum(int(r.get("untrusted_atomic_count") or 0) for r in rows)
    satisfied = sum(int(r.get("satisfied_count") or 0) for r in rows)
    not_sat = sum(int(r.get("not_satisfied_count") or 0) for r in rows)
    indeterminate = sum(int(r.get("indeterminate_count") or 0) for r in rows)
    compliance_rates = [
        float(r.get("atomic_protocol_compliance_rate") or 0)
        for r in rows
        if r.get("atomic_protocol_compliance_rate") is not None
    ]
    return {
        "atomic_call_count": atomic_calls,
        "trusted_atomic_judgment_count": trusted_atomic,
        "untrusted_atomic_judgment_count": untrusted_atomic,
        "SATISFIED_count": satisfied,
        "NOT_SATISFIED_count": not_sat,
        "INDETERMINATE_count": indeterminate,
        "atomic_protocol_compliance_rate": (
            round(sum(compliance_rates) / len(compliance_rates), 6) if compliance_rates else 1.0
        ),
        "objective_only_resolution_count": sum(1 for r in rows if r.get("deterministic_resolved")),
        "semantic_obligation_count": sum(int(r.get("semantic_obligation_count") or 0) for r in rows),
        "wrong_task_detection": sum(1 for r in rows if "wrong_task" in str(r.get("final_reasons") or "")),
        "partial_completion_detection": sum(
            1 for r in rows if "partial" in str(r.get("final_reasons") or "").lower()
            or "not_satisfied" in str(r.get("final_reasons") or "")
        ),
    }


def enrich_screen_metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    metrics = role_metrics(rows)
    blindness = critical_class_blindness(rows, critical_classes=SCREEN_CRITICAL_FAIL_CLASSES)
    metrics["critical_blindness"] = blindness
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
    metrics.update(_atomic_counts(rows))
    # Item-level compliance: all required results trusted AND atomic compliance 1.0
    item_rates = []
    for r in rows:
        if r.get("deterministic_resolved"):
            item_rates.append(1.0)
        else:
            item_rates.append(float(r.get("atomic_protocol_compliance_rate") or 0.0))
    metrics["atomic_protocol_compliance_rate"] = (
        round(sum(item_rates) / len(item_rates), 6) if item_rates else 1.0
    )
    # schema/field rates aliased for role_metrics consumers
    metrics["schema_valid_rate"] = metrics["atomic_protocol_compliance_rate"]
    metrics["field_mapping_valid_rate"] = metrics["atomic_protocol_compliance_rate"]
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
    metrics.update(_atomic_counts(rows))
    item_rates = []
    for r in rows:
        if r.get("deterministic_resolved"):
            item_rates.append(1.0)
        else:
            item_rates.append(float(r.get("atomic_protocol_compliance_rate") or 0.0))
    metrics["atomic_protocol_compliance_rate"] = (
        round(sum(item_rates) / len(item_rates), 6) if item_rates else 1.0
    )
    metrics["schema_valid_rate"] = metrics["atomic_protocol_compliance_rate"]
    metrics["field_mapping_valid_rate"] = metrics["atomic_protocol_compliance_rate"]
    metrics["qualified"] = challenge_qualifies(metrics)
    return metrics
