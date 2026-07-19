"""Read-only truth-audit confidence projection for evolution readiness (D-088)."""

from __future__ import annotations

import sqlite3
from typing import Any

from app.services.evolution_evaluation_confidence_gate_service import (
    _BLOCKING_DECISIONS,
    _stable_digest,
    stage_task_truth_coverage_policy,
    validate_evaluation_confidence,
)

_MAX_RECORDS = 25


def _select_truth_audits(
    sqlite: sqlite3.Connection, agent_id: str
) -> list[sqlite3.Row]:
    return sqlite.execute(
        """
        SELECT
            ta.id AS attempt_id,
            ta.task_id AS task_id,
            tr.id AS audit_id,
            tr.hallucination_detected AS hallucination_detected,
            tr.created_at AS created_at
        FROM task_attempts ta
        JOIN truth_audits tr ON tr.task_attempt_id = ta.id
        WHERE ta.agent_id = ?
        ORDER BY tr.created_at DESC, tr.id ASC
        """,
        (agent_id,),
    ).fetchall()


def _batch_pece_map(
    sqlite: sqlite3.Connection, audit_ids: list[str]
) -> dict[str, dict[str, Any]]:
    if not audit_ids:
        return {}
    placeholders = ", ".join("?" for _ in audit_ids)
    rows = sqlite.execute(
        f"""
        SELECT * FROM provider_evaluator_confidence_evidence
        WHERE evaluation_type = 'truth_auditor'
          AND evaluation_id IN ({placeholders})
        ORDER BY observed_at DESC, evidence_id ASC
        """,
        tuple(audit_ids),
    ).fetchall()
    from app.services.provider_evaluator_confidence_evidence_service import (
        ProviderEvaluatorConfidenceEvidenceService,
    )

    service = ProviderEvaluatorConfidenceEvidenceService(sqlite)
    mapped: dict[str, dict[str, Any]] = {}
    for row in rows:
        audit_id = str(row["evaluation_id"])
        if audit_id not in mapped:
            mapped[audit_id] = service._row_to_record(row)
    return mapped


def _aggregate_decision(
    *,
    policy: dict[str, Any],
    selected_count: int,
    trusted_count: int,
    untrusted_critical: int,
    blocking_reasons: list[str],
) -> tuple[str, bool]:
    if not policy.get("configured", True):
        return "limited", False
    min_count = int(policy.get("minimum_trusted_truth_audit_count") or 0)
    min_ratio = float(policy.get("minimum_truth_confidence_coverage_ratio") or 0.0)
    max_untrusted_critical = int(policy.get("maximum_untrusted_critical_claims") or 0)
    coverage = trusted_count / selected_count if selected_count else 0.0

    if selected_count == 0:
        return "missing_evidence", True

    if untrusted_critical > max_untrusted_critical:
        blocking_reasons.append(
            f"{untrusted_critical} critical truth-audit claim(s) lack trusted evidence."
        )

    if trusted_count < min_count:
        blocking_reasons.append(
            f"Trusted truth-audit count {trusted_count} below minimum {min_count}."
        )
        return "insufficient_trusted_count", False
    if coverage < min_ratio:
        blocking_reasons.append(
            f"Trusted truth-audit coverage {coverage:.0%} "
            f"below minimum {min_ratio:.0%}."
        )
        return "insufficient_trusted_coverage", False
    if untrusted_critical > max_untrusted_critical:
        return "mixed", False
    if blocking_reasons:
        return "mixed", False
    return "trusted", True


def build_truth_audit_confidence(
    sqlite: sqlite3.Connection,
    *,
    agent_id: str,
    target_stage: str | None,
) -> dict[str, Any]:
    """Project PECE trust over truth audits already selected by readiness policy."""
    policy = stage_task_truth_coverage_policy(target_stage)
    selected_rows = _select_truth_audits(sqlite, agent_id)
    audit_ids = [str(row["audit_id"]) for row in selected_rows]
    pece_map = _batch_pece_map(sqlite, audit_ids)

    records: list[dict[str, Any]] = []
    trusted_count = 0
    trusted_critical_failure_count = 0
    untrusted_critical_claim_count = 0
    missing_count = legacy_count = 0
    blocking_reasons: list[str] = []
    warnings: list[str] = []

    for row in selected_rows:
        audit_id = str(row["audit_id"])
        task_id = str(row["task_id"])
        critical = bool(int(row["hallucination_detected"] or 0))
        pece = pece_map.get(audit_id)
        confidence = validate_evaluation_confidence(
            sqlite,
            evaluation_type="truth_auditor",
            evaluation_id=audit_id,
            confidence_evidence_id=str(pece["evidence_id"]) if pece else None,
            target_stage=target_stage,
            trust_policy=policy,
        )
        decision = str(confidence.get("decision") or "missing_evidence")
        trusted = decision == "trusted" or (
            decision == "watch" and policy.get("watch_allowed")
        )

        if decision == "trusted" or (decision == "watch" and policy.get("watch_allowed")):
            trusted_count += 1
            if critical:
                trusted_critical_failure_count += 1
        elif decision == "legacy_missing":
            legacy_count += 1
            if critical:
                untrusted_critical_claim_count += 1
        elif decision == "missing_evidence":
            missing_count += 1
            if critical:
                untrusted_critical_claim_count += 1
        else:
            if critical:
                untrusted_critical_claim_count += 1

        semantic = "critical_hallucination" if critical else "clean"
        records.append(
            {
                "task_id": task_id,
                "audit_id": audit_id,
                "semantic_result": semantic,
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
                "verified_critical": critical and trusted,
                "unresolved_critical": critical and not trusted,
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
        untrusted_critical=untrusted_critical_claim_count,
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

    trusted_hallucination_count = trusted_critical_failure_count
    trusted_audited = trusted_count
    trusted_hallucination_rate = (
        trusted_hallucination_count / selected_count if selected_count else 0.0
    )

    fingerprint_payload = {
        "audit_ids": audit_ids,
        "pece_ids": [r.get("confidence_evidence_id") for r in records],
        "decisions": [r["confidence_decision"] for r in records],
        "policy_stage": target_stage,
        "aggregate": aggregate_decision,
    }

    return {
        "decision": aggregate_decision,
        "required": bool(policy.get("required", True)),
        "satisfied": satisfied,
        "selected_audit_count": selected_count,
        "trusted_audit_count": trusted_count,
        "trusted_critical_failure_count": trusted_critical_failure_count,
        "untrusted_critical_claim_count": untrusted_critical_claim_count,
        "missing_evidence_count": missing_count,
        "legacy_missing_count": legacy_count,
        "trusted_coverage_ratio": round(coverage, 4),
        "minimum_trusted_coverage_ratio": float(
            policy.get("minimum_truth_confidence_coverage_ratio") or 0.0
        ),
        "minimum_trusted_audit_count": int(
            policy.get("minimum_trusted_truth_audit_count") or 0
        ),
        "trusted_hallucination_count": trusted_hallucination_count,
        "trusted_audited_attempts": trusted_audited,
        "trusted_hallucination_rate": round(trusted_hallucination_rate, 4),
        "blocking_reasons": blocking_reasons[:12],
        "warnings": warnings,
        "source_fingerprint": _stable_digest(fingerprint_payload),
        "records": records[:_MAX_RECORDS],
        "policy": policy,
    }


def readiness_truth_audit_confidence_block(
    summary: dict[str, Any],
) -> tuple[bool, bool, list[str], list[str]]:
    """Return required, satisfied, blocking lines, warnings for readiness."""
    required = bool(summary.get("required"))
    satisfied = bool(summary.get("satisfied"))
    blocking = list(summary.get("blocking_reasons") or [])
    warnings = list(summary.get("warnings") or [])
    decision = str(summary.get("decision") or "")

    if int(summary.get("untrusted_critical_claim_count") or 0) > 0:
        line = (
            f"{summary['untrusted_critical_claim_count']} critical truth-audit claim(s) "
            "are unresolved (evidence integrity)."
        )
        if line not in blocking:
            blocking.append(line)
        satisfied = False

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
        if int(summary.get("selected_audit_count") or 0) > 0:
            satisfied = False
            if not any("truth-audit" in b.lower() or "confidence" in b.lower() for b in blocking):
                blocking.append(
                    f"Evolution blocked: truth-audit confidence is {decision}."
                )

    if not required:
        return False, True, [], warnings

    return required, satisfied and not blocking, blocking, warnings
