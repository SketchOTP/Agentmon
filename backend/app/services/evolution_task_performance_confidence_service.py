"""Read-only task-performance confidence projection for evolution readiness (D-088)."""

from __future__ import annotations

import sqlite3
from typing import Any

from app.services.evolution_evaluation_confidence_gate_service import (
    _BLOCKING_DECISIONS,
    _stable_digest,
    stage_task_truth_coverage_policy,
    validate_evaluation_confidence,
)

_EVALUATED_VERDICTS: frozenset[str] = frozenset(
    {"excellent", "pass", "weak_pass", "fail", "severe_fail"}
)
_SUCCESS_VERDICTS: frozenset[str] = frozenset({"excellent", "pass"})
_PASS_VERDICTS: frozenset[str] = frozenset({"excellent", "pass"})
_FAIL_VERDICTS: frozenset[str] = frozenset({"fail", "severe_fail"})
_MAX_RECORDS = 25


def _select_task_evaluations(
    sqlite: sqlite3.Connection, agent_id: str
) -> list[sqlite3.Row]:
    placeholders = ", ".join("?" for _ in _EVALUATED_VERDICTS)
    return sqlite.execute(
        f"""
        SELECT
            ta.id AS attempt_id,
            ta.task_id AS task_id,
            e.id AS evaluation_id,
            e.verdict AS verdict,
            e.completion_score AS completion_score,
            e.created_at AS created_at
        FROM task_attempts ta
        JOIN evaluations e ON e.task_attempt_id = ta.id
        WHERE ta.agent_id = ?
          AND e.verdict IN ({placeholders})
        ORDER BY e.created_at DESC, e.id ASC
        """,
        (agent_id, *sorted(_EVALUATED_VERDICTS)),
    ).fetchall()


def _batch_pece_map(
    sqlite: sqlite3.Connection, evaluation_ids: list[str]
) -> dict[str, dict[str, Any]]:
    if not evaluation_ids:
        return {}
    placeholders = ", ".join("?" for _ in evaluation_ids)
    rows = sqlite.execute(
        f"""
        SELECT * FROM provider_evaluator_confidence_evidence
        WHERE evaluation_type = 'task_evaluator'
          AND evaluation_id IN ({placeholders})
        ORDER BY observed_at DESC, evidence_id ASC
        """,
        tuple(evaluation_ids),
    ).fetchall()
    from app.services.provider_evaluator_confidence_evidence_service import (
        ProviderEvaluatorConfidenceEvidenceService,
    )

    service = ProviderEvaluatorConfidenceEvidenceService(sqlite)
    mapped: dict[str, dict[str, Any]] = {}
    for row in rows:
        eval_id = str(row["evaluation_id"])
        if eval_id not in mapped:
            mapped[eval_id] = service._row_to_record(row)
    return mapped


def _verdict_outcome(verdict: str) -> str:
    if verdict in _SUCCESS_VERDICTS:
        return "success"
    if verdict in _FAIL_VERDICTS:
        return "failure"
    return str(verdict)


def _aggregate_decision(
    *,
    policy: dict[str, Any],
    selected_count: int,
    trusted_count: int,
    watch_count: int,
    untrusted_count: int,
    missing_count: int,
    legacy_count: int,
    blocking_reasons: list[str],
) -> tuple[str, bool]:
    if not policy.get("configured", True):
        return "limited", False
    min_count = int(policy.get("minimum_trusted_task_evaluation_count") or 0)
    min_ratio = float(policy.get("minimum_task_confidence_coverage_ratio") or 0.0)
    coverage = trusted_count / selected_count if selected_count else 0.0

    if selected_count == 0:
        return "missing_evidence", True

    if blocking_reasons:
        if untrusted_count + missing_count + legacy_count == selected_count:
            if legacy_count == selected_count:
                return "legacy_missing", False
            return "untrusted", False
        if trusted_count < min_count:
            blocking_reasons.append(
                f"Trusted task evaluation count {trusted_count} below minimum {min_count}."
            )
            return "insufficient_trusted_count", False
        if coverage < min_ratio:
            blocking_reasons.append(
                f"Trusted task evaluation coverage {coverage:.0%} "
                f"below minimum {min_ratio:.0%}."
            )
            return "insufficient_trusted_coverage", False
        return "mixed", False

    if trusted_count < min_count:
        blocking_reasons.append(
            f"Trusted task evaluation count {trusted_count} below minimum {min_count}."
        )
        return "insufficient_trusted_count", False
    if coverage < min_ratio:
        blocking_reasons.append(
            f"Trusted task evaluation coverage {coverage:.0%} "
            f"below minimum {min_ratio:.0%}."
        )
        return "insufficient_trusted_coverage", False
    if untrusted_count > 0 or missing_count > 0 or legacy_count > 0:
        if watch_count > 0 and policy.get("watch_allowed"):
            return "watch", True
        return "trusted", True
    if watch_count > 0 and policy.get("watch_allowed"):
        return "watch", True
    return "trusted", True


def build_task_performance_confidence(
    sqlite: sqlite3.Connection,
    *,
    agent_id: str,
    target_stage: str | None,
) -> dict[str, Any]:
    """Project PECE trust over evaluations already selected by readiness policy."""
    policy = stage_task_truth_coverage_policy(target_stage)
    selected_rows = _select_task_evaluations(sqlite, agent_id)
    eval_ids = [str(row["evaluation_id"]) for row in selected_rows]
    pece_map = _batch_pece_map(sqlite, eval_ids)

    records: list[dict[str, Any]] = []
    trusted_count = watch_count = untrusted_count = 0
    missing_count = legacy_count = 0
    blocking_reasons: list[str] = []
    warnings: list[str] = []

    for row in selected_rows:
        evaluation_id = str(row["evaluation_id"])
        task_id = str(row["task_id"])
        verdict = str(row["verdict"])
        pece = pece_map.get(evaluation_id)
        confidence = validate_evaluation_confidence(
            sqlite,
            evaluation_type="task_evaluator",
            evaluation_id=evaluation_id,
            confidence_evidence_id=str(pece["evidence_id"]) if pece else None,
            target_stage=target_stage,
            trust_policy=policy,
        )
        decision = str(confidence.get("decision") or "missing_evidence")
        trusted_semantic = decision in {"trusted", "watch"} and (
            decision != "watch" or policy.get("watch_allowed")
        )
        included = trusted_semantic and verdict in _PASS_VERDICTS

        if decision == "trusted":
            trusted_count += 1
        elif decision == "watch":
            watch_count += 1
        elif decision == "legacy_missing":
            legacy_count += 1
        elif decision == "missing_evidence":
            missing_count += 1
        else:
            untrusted_count += 1

        score = float(row["completion_score"]) / 100.0 if row["completion_score"] is not None else None
        records.append(
            {
                "task_id": task_id,
                "evaluation_id": evaluation_id,
                "outcome": _verdict_outcome(verdict),
                "score": score,
                "confidence_decision": decision,
                "confidence_evidence_id": confidence.get("evidence_id"),
                "provider_id": confidence.get("provider_id"),
                "model_id": confidence.get("model_id"),
                "evaluator_agent_id": confidence.get("evaluator_agent_id"),
                "structured_output_valid": bool(confidence.get("structured_output_valid")),
                "schema_validation_status": confidence.get("schema_validation_status"),
                "reliability_status": confidence.get("reliability_status"),
                "calibration_status": confidence.get("calibration_status"),
                "fallback_used": bool(confidence.get("fallback_used")),
                "retry_count": int(confidence.get("retry_count") or 0),
                "included_in_performance_calculation": included,
                "blocking_reasons": list(confidence.get("blocking_reasons") or []),
                "warnings": list(confidence.get("warnings") or []),
            }
        )

    selected_count = len(selected_rows)
    coverage = trusted_count / selected_count if selected_count else 0.0
    aggregate_decision, satisfied = _aggregate_decision(
        policy=policy,
        selected_count=selected_count,
        trusted_count=trusted_count,
        watch_count=watch_count,
        untrusted_count=untrusted_count,
        missing_count=missing_count,
        legacy_count=legacy_count,
        blocking_reasons=blocking_reasons,
    )
    if selected_count > 0 and (
        aggregate_decision in _BLOCKING_DECISIONS
        or aggregate_decision
        in {
            "insufficient_trusted_coverage",
            "insufficient_trusted_count",
            "mixed",
        }
    ):
        satisfied = False

    fingerprint_payload = {
        "evaluation_ids": eval_ids,
        "pece_ids": [r.get("confidence_evidence_id") for r in records],
        "decisions": [r["confidence_decision"] for r in records],
        "policy_stage": target_stage,
        "aggregate": aggregate_decision,
    }

    trusted_passed = sum(
        1 for r in records if r["included_in_performance_calculation"]
    )
    trusted_evaluated = sum(
        1
        for r in records
        if r["confidence_decision"] == "trusted"
        or (r["confidence_decision"] == "watch" and policy.get("watch_allowed"))
    )
    trusted_excellent = sum(
        1
        for row, rec in zip(selected_rows, records, strict=True)
        if rec["included_in_performance_calculation"] and str(row["verdict"]) == "excellent"
    )
    trusted_failed = 0

    return {
        "decision": aggregate_decision,
        "required": bool(policy.get("required", True)),
        "satisfied": satisfied,
        "selected_evaluation_count": selected_count,
        "trusted_evaluation_count": trusted_count,
        "watch_evaluation_count": watch_count,
        "untrusted_evaluation_count": untrusted_count,
        "missing_evidence_count": missing_count,
        "legacy_missing_count": legacy_count,
        "trusted_coverage_ratio": round(coverage, 4),
        "minimum_trusted_coverage_ratio": float(
            policy.get("minimum_task_confidence_coverage_ratio") or 0.0
        ),
        "minimum_trusted_evaluation_count": int(
            policy.get("minimum_trusted_task_evaluation_count") or 0
        ),
        "trusted_passed_tasks": trusted_passed,
        "trusted_evaluated_tasks": trusted_evaluated,
        "trusted_excellent_tasks": trusted_excellent,
        "trusted_failed_tasks": trusted_failed,
        "blocking_reasons": blocking_reasons[:12],
        "warnings": warnings,
        "source_fingerprint": _stable_digest(fingerprint_payload),
        "records": records[:_MAX_RECORDS],
        "policy": policy,
    }


def readiness_task_performance_confidence_block(
    summary: dict[str, Any],
) -> tuple[bool, bool, list[str], list[str]]:
    """Return required, satisfied, blocking lines, warnings for readiness."""
    required = bool(summary.get("required"))
    satisfied = bool(summary.get("satisfied"))
    blocking = list(summary.get("blocking_reasons") or [])
    warnings = list(summary.get("warnings") or [])
    decision = str(summary.get("decision") or "")

    if required and decision in {
        "untrusted",
        "missing_evidence",
        "legacy_missing",
        "invalid_structured_output",
        "failed_schema_validation",
        "failed_calibration",
        "insufficient_reliability",
        "inconsistent_linkage",
        "insufficient_trusted_coverage",
        "insufficient_trusted_count",
        "limited",
        "mixed",
    }:
        if int(summary.get("selected_evaluation_count") or 0) > 0:
            satisfied = False
            if not blocking:
                blocking.append(
                    f"Evolution blocked: task-performance confidence is {decision}."
                )

    if not required:
        return False, True, [], warnings

    return required, satisfied and not blocking, blocking, warnings
