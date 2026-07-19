"""Read-only evolution readiness inspection (D-067)."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, replace
from typing import Any

import kuzu

from app.services.brain_health_service import build_brain_health
from app.services.evolution_brain_health_gate_service import (
    build_evolution_brain_health_gate,
    readiness_brain_health_block,
)
from app.services.evolution_domain_badge_evidence_service import (
    build_domain_badge_evidence,
    readiness_domain_badge_block,
)
from app.services.evolution_golden_eval_gate_service import (
    build_evolution_golden_eval_gate,
    readiness_golden_eval_block,
)
from app.services.evolution_task_performance_confidence_service import (
    build_task_performance_confidence,
    readiness_task_performance_confidence_block,
)
from app.services.evolution_truth_audit_confidence_service import (
    build_truth_audit_confidence,
    readiness_truth_audit_confidence_block,
)
from app.services.xp_service import (
    EVOLUTION_STAGES,
    compute_days_alive,
    compute_hallucination_rate,
    count_agent_badges,
    count_mastered_skills,
    count_passed_tasks,
    replay_agent_xp_from_ledger,
)

ReadinessLabel = str

LOW_HALLUCINATION_MAX = 0.05
BLOCK_HALLUCINATION_MIN = 0.10
MIN_TASK_CONSISTENCY = 0.75
MIN_EVALUATED_FOR_CONSISTENCY = 10

_STAGE_GATES: dict[str, dict[str, Any]] = {
    "Hatchling": {
        "next_stage": "Trained",
        "min_xp": 1000,
        "min_passed_tasks": 20,
        "requires_low_hallucination": True,
        "requires_governance_clean": True,
    },
    "Trained": {
        "next_stage": "Specialist",
        "min_xp": 5000,
        "min_badges": 1,
        "requires_low_hallucination": True,
        "requires_task_consistency": True,
    },
    "Specialist": {
        "next_stage": "Veteran",
        "min_xp": 20000,
        "min_mastered_moves": 10,
        "requires_low_hallucination": True,
        "requires_truth_history": True,
    },
    "Veteran": {
        "next_stage": "Elite",
        "min_xp": 50000,
        "requires_low_hallucination": True,
    },
    "Elite": {
        "next_stage": "Legendary",
        "min_xp": 100000,
        "min_days_alive": 30,
        "requires_low_hallucination": True,
        "max_hallucination_rate": 0.02,
    },
}


@dataclass(frozen=True)
class EvolutionEvidence:
    agent_id: str
    level: int
    total_xp: int
    current_stage: str
    passed_tasks: int
    excellent_tasks: int
    failed_tasks: int
    evaluated_tasks: int
    mastered_moves: int
    active_moves: int
    harmful_rejected_moves: int
    hallucination_rate: float
    hallucination_count: int
    audited_attempts: int
    unsupported_claim_count: int
    badge_count: int
    days_alive: int
    duplicate_risk_signals: int
    golden_eval_status: str | None
    operator_dominated_mastered: int


def _next_stage(current: str) -> str | None:
    try:
        index = EVOLUTION_STAGES.index(current)
    except ValueError:
        return "Trained"
    if index + 1 >= len(EVOLUTION_STAGES):
        return None
    return EVOLUTION_STAGES[index + 1]


def _count_verdict_tasks(
    sqlite: sqlite3.Connection,
    agent_id: str,
    verdicts: frozenset[str],
) -> int:
    if not verdicts:
        return 0
    placeholders = ", ".join("?" for _ in verdicts)
    row = sqlite.execute(
        f"""
        SELECT COUNT(*) AS n
        FROM task_attempts ta
        JOIN evaluations e ON e.task_attempt_id = ta.id
        WHERE ta.agent_id = ?
          AND e.verdict IN ({placeholders})
        """,
        (agent_id, *sorted(verdicts)),
    ).fetchone()
    return int(row["n"]) if row else 0


def _count_skill_status(sqlite: sqlite3.Connection, status: str) -> int:
    row = sqlite.execute(
        "SELECT COUNT(*) AS n FROM skills WHERE status = ?",
        (status,),
    ).fetchone()
    return int(row["n"]) if row else 0


def _truth_audit_stats(sqlite: sqlite3.Connection, agent_id: str) -> tuple[int, int, int]:
    row = sqlite.execute(
        """
        SELECT
            COUNT(*) AS audited,
            COALESCE(SUM(tr.hallucination_detected), 0) AS hallucinations,
            COALESCE(SUM(
                CASE
                    WHEN tr.unsupported_claims_json IS NOT NULL
                         AND tr.unsupported_claims_json != '[]'
                    THEN 1
                    ELSE 0
                END
            ), 0) AS unsupported_rows
        FROM task_attempts ta
        JOIN truth_audits tr ON tr.task_attempt_id = ta.id
        WHERE ta.agent_id = ?
        """,
        (agent_id,),
    ).fetchone()
    if row is None:
        return 0, 0, 0
    audited = int(row["audited"])
    hallucinations = int(row["hallucinations"])
    unsupported_rows = int(row["unsupported_rows"])
    unsupported_claim_count = 0
    if unsupported_rows:
        claim_rows = sqlite.execute(
            """
            SELECT tr.unsupported_claims_json
            FROM task_attempts ta
            JOIN truth_audits tr ON tr.task_attempt_id = ta.id
            WHERE ta.agent_id = ?
            """,
            (agent_id,),
        ).fetchall()
        for claim_row in claim_rows:
            try:
                parsed = json.loads(str(claim_row["unsupported_claims_json"] or "[]"))
            except json.JSONDecodeError:
                continue
            if isinstance(parsed, list):
                unsupported_claim_count += len(parsed)
    return audited, hallucinations, unsupported_claim_count


def _duplicate_risk_signal_count(sqlite: sqlite3.Connection) -> int:
    from app.services.duplicate_skill_auditor_service import audit_proposed_skill

    rows = sqlite.execute(
        """
        SELECT id, name, purpose, domain, procedure, status, inputs_schema_json, safety_notes
        FROM skills
        WHERE status IN ('active', 'probation', 'mastered', 'candidate', 'proposed')
        """
    ).fetchall()
    signals = 0
    for row in rows:
        result = audit_proposed_skill(sqlite, row)
        if result.duplicate_risk in {"likely", "possible"}:
            signals += 1
    return signals


def _golden_eval_status(sqlite: sqlite3.Connection) -> str | None:
    row = sqlite.execute(
        """
        SELECT status, reliability_score
        FROM golden_eval_runs
        WHERE status = 'completed'
        ORDER BY completed_at DESC
        LIMIT 1
        """
    ).fetchone()
    if row is None:
        total = sqlite.execute("SELECT COUNT(*) AS n FROM golden_eval_runs").fetchone()
        if total and int(total["n"]) == 0:
            return None
        return "no_completed_run"
    score = row["reliability_score"]
    if score is None:
        return "completed"
    return f"completed reliability={float(score):.2f}"


def _operator_dominated_mastered_count(sqlite: sqlite3.Connection) -> int:
    from app.services.move_mastery_readiness_service import evaluate_mastery_readiness

    rows = sqlite.execute(
        "SELECT * FROM skills WHERE status = 'mastered'"
    ).fetchall()
    dominated = 0
    for row in rows:
        readiness = evaluate_mastery_readiness(sqlite, row)
        if readiness is None:
            continue
        if any("operator" in reason.lower() for reason in readiness.blocking_reasons):
            dominated += 1
        elif "operator" in readiness.readiness_reason.lower():
            dominated += 1
    return dominated


def _agent_total_xp(sqlite: sqlite3.Connection, agent_id: str) -> int:
    rows = sqlite.execute(
        """
        SELECT xp_delta FROM xp_ledger
        WHERE agent_id = ?
        ORDER BY created_at ASC, id ASC
        """,
        (agent_id,),
    ).fetchall()
    _, total_xp, _ = replay_agent_xp_from_ledger([int(row["xp_delta"]) for row in rows])
    return total_xp


def collect_evolution_evidence(
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection,
    agent_id: str,
    *,
    created_at: str,
    level: int,
    total_xp: int | None = None,
    evolution_stage: str,
) -> EvolutionEvidence:
    ledger_total_xp = _agent_total_xp(sqlite, agent_id)
    effective_xp = ledger_total_xp if ledger_total_xp > 0 else total_xp
    passed = count_passed_tasks(sqlite, agent_id)
    excellent = _count_verdict_tasks(sqlite, agent_id, frozenset({"excellent"}))
    failed = _count_verdict_tasks(sqlite, agent_id, frozenset({"fail", "severe_fail"}))
    evaluated = _count_verdict_tasks(
        sqlite,
        agent_id,
        frozenset({"excellent", "pass", "weak_pass", "fail", "severe_fail"}),
    )
    audited, hallucination_count, unsupported_claim_count = _truth_audit_stats(
        sqlite, agent_id
    )
    hallucination_rate = compute_hallucination_rate(sqlite, agent_id)
    return EvolutionEvidence(
        agent_id=agent_id,
        level=level,
        total_xp=effective_xp,
        current_stage=evolution_stage,
        passed_tasks=passed,
        excellent_tasks=excellent,
        failed_tasks=failed,
        evaluated_tasks=evaluated,
        mastered_moves=count_mastered_skills(sqlite),
        active_moves=_count_skill_status(sqlite, "active"),
        harmful_rejected_moves=_count_skill_status(sqlite, "rejected"),
        hallucination_rate=hallucination_rate,
        hallucination_count=hallucination_count,
        audited_attempts=audited,
        unsupported_claim_count=unsupported_claim_count,
        badge_count=count_agent_badges(kuzu_conn, agent_id),
        days_alive=compute_days_alive(created_at),
        duplicate_risk_signals=_duplicate_risk_signal_count(sqlite),
        golden_eval_status=_golden_eval_status(sqlite),
        operator_dominated_mastered=_operator_dominated_mastered_count(sqlite),
    )


def _task_consistency(evidence: EvolutionEvidence) -> float | None:
    if evidence.evaluated_tasks < MIN_EVALUATED_FOR_CONSISTENCY:
        return None
    success = evidence.passed_tasks + evidence.excellent_tasks
    return success / evidence.evaluated_tasks


def _evaluate_gate(
    evidence: EvolutionEvidence,
    gate: dict[str, Any],
    *,
    missing_signals: list[str],
) -> tuple[list[str], list[str], list[str]]:
    met: list[str] = []
    missing: list[str] = []
    blocking: list[str] = []

    min_xp = int(gate.get("min_xp", 0))
    if evidence.total_xp >= min_xp:
        met.append(f"{evidence.total_xp:,} XP")
    else:
        missing.append(f"{min_xp:,} XP")

    min_passed = gate.get("min_passed_tasks")
    if min_passed is not None:
        required = int(min_passed)
        if evidence.passed_tasks >= required:
            met.append(f"{required} passed tasks")
        else:
            missing.append(f"{required} passed tasks")

    min_mastered = gate.get("min_mastered_moves")
    if min_mastered is not None:
        required = int(min_mastered)
        if evidence.mastered_moves >= required:
            met.append(f"{required} mastered moves")
        else:
            missing.append(f"{required} mastered moves")

    min_badges = gate.get("min_badges")
    if min_badges is not None:
        # Domain badge gate uses evidence projection in _apply_domain_badge_evidence.
        pass

    min_days = gate.get("min_days_alive")
    if min_days is not None:
        required = int(min_days)
        if evidence.days_alive >= required:
            met.append(f"{required} days alive")
        else:
            missing.append(f"{required} days alive")

    max_hallucination = float(
        gate.get("max_hallucination_rate", LOW_HALLUCINATION_MAX)
        if gate.get("requires_low_hallucination")
        else 1.0
    )
    if gate.get("requires_low_hallucination"):
        if evidence.audited_attempts == 0:
            missing.append("truth audit history for hallucination check")
        elif evidence.hallucination_rate < max_hallucination:
            met.append(f"low hallucination rate ({evidence.hallucination_rate:.2%})")
        elif evidence.hallucination_rate >= BLOCK_HALLUCINATION_MIN:
            blocking.append(
                f"hallucination rate too high ({evidence.hallucination_rate:.2%})"
            )
        else:
            missing.append(
                f"low hallucination rate (need < {max_hallucination:.0%})"
            )

    if gate.get("requires_task_consistency"):
        consistency = _task_consistency(evidence)
        if consistency is None:
            missing.append(
                f"task success consistency ({MIN_EVALUATED_FOR_CONSISTENCY}+ evaluated tasks)"
            )
        elif consistency >= MIN_TASK_CONSISTENCY:
            met.append(f"strong task success consistency ({consistency:.0%})")
        else:
            missing.append(f"strong task success consistency (need {MIN_TASK_CONSISTENCY:.0%})")

    if gate.get("requires_truth_history"):
        if evidence.audited_attempts >= MIN_EVALUATED_FOR_CONSISTENCY:
            met.append("strong truth/evaluation history")
        else:
            missing.append(
                f"strong truth/evaluation history ({MIN_EVALUATED_FOR_CONSISTENCY}+ audits)"
            )

    if gate.get("requires_governance_clean"):
        if evidence.harmful_rejected_moves > 0:
            blocking.append(
                f"{evidence.harmful_rejected_moves} harmful/rejected move(s) unresolved"
            )
        elif evidence.hallucination_count > 0:
            blocking.append("severe truth-audit hallucination history")
        else:
            met.append("no severe unresolved governance blockers")

    return met, missing, blocking


def _readiness_score(
    met: list[str],
    missing: list[str],
    *,
    evidence: EvolutionEvidence,
    gate: dict[str, Any],
) -> float:
    total_checks = len(met) + len(missing)
    if total_checks == 0:
        return 0.0
    base = len(met) / total_checks
    xp_floor = min(1.0, evidence.total_xp / max(int(gate.get("min_xp", 1)), 1))
    if not met:
        return round(min(0.14, xp_floor * 0.14), 3)
    if len(met) == 1 and missing:
        return round(min(0.45, (base * 0.5) + (xp_floor * 0.2)), 3)
    return round(min(1.0, (base * 0.7) + (xp_floor * 0.3)), 3)


def _evidence_categories_met(
    evidence: EvolutionEvidence,
    met: list[str],
    *,
    domain_badge_evidence: dict[str, Any] | None = None,
) -> int:
    categories = 0
    if evidence.passed_tasks > 0 or "passed tasks" in " ".join(met):
        categories += 1
    if evidence.mastered_moves > 0 or "mastered" in " ".join(met):
        categories += 1
    if evidence.audited_attempts > 0 and evidence.hallucination_rate < LOW_HALLUCINATION_MAX:
        categories += 1
    qualifying_badges = 0
    if domain_badge_evidence is not None:
        qualifying_badges = int(domain_badge_evidence.get("qualifying_badge_count") or 0)
    if qualifying_badges > 0 or "domain badge" in " ".join(met).lower():
        categories += 1
    elif evidence.badge_count > 0 and domain_badge_evidence is None:
        categories += 1
    if evidence.excellent_tasks > 0:
        categories += 1
    return categories


def _domain_badge_evidence_payload(
    evidence: dict[str, Any],
    *,
    required: bool,
    satisfied: bool,
    blocking_lines: list[str],
    warning_lines: list[str],
) -> dict[str, Any]:
    return {
        "classification": evidence.get("classification") or "integrated",
        "decision": evidence.get("decision"),
        "required": required,
        "satisfied": satisfied,
        "selected_badge_count": evidence.get("selected_badge_count"),
        "qualifying_badge_count": evidence.get("qualifying_badge_count"),
        "operator_granted_count": evidence.get("operator_granted_count"),
        "legacy_unknown_count": evidence.get("legacy_unknown_count"),
        "stale_count": evidence.get("stale_count"),
        "inconsistent_count": evidence.get("inconsistent_count"),
        "active_domain_badge_count": evidence.get("active_domain_badge_count"),
        "badges_missing_domain_eval_count": evidence.get("badges_missing_domain_eval_count"),
        "badges_with_failed_domain_eval_count": evidence.get(
            "badges_with_failed_domain_eval_count"
        ),
        "badges_missing_pece_count": evidence.get("badges_missing_pece_count"),
        "badge_projection_drift_count": evidence.get("badge_projection_drift_count"),
        "required_badge_count": evidence.get("required_badge_count"),
        "required_domains": evidence.get("required_domains") or [],
        "qualifying_domains": evidence.get("qualifying_domains") or [],
        "blocking_reasons": blocking_lines,
        "warnings": warning_lines,
        "source_fingerprint": evidence.get("source_fingerprint"),
        "badges": evidence.get("badges") or [],
        "policy": evidence.get("policy") or {},
    }


def _apply_domain_badge_evidence(
    *,
    domain_badge_evidence: dict[str, Any],
    current_stage: str,
    gate: dict[str, Any],
    missing_signals: list[str],
    blocking: list[str],
    met: list[str],
    missing: list[str],
) -> dict[str, Any]:
    """Apply governed domain-badge evidence gate for stages that require badges."""
    required, satisfied, blocking_lines, warning_lines = readiness_domain_badge_block(
        domain_badge_evidence,
        current_stage=current_stage,
    )
    min_badges = gate.get("min_badges")
    if min_badges is not None:
        required_count = int(min_badges)
        if required and not satisfied:
            qualifying = int(domain_badge_evidence.get("qualifying_badge_count") or 0)
            if qualifying == 0:
                missing.append(
                    f"{required_count} qualifying domain badge "
                    f"(missing_signal: domain_badge)"
                )
            else:
                missing.append(
                    f"{required_count} qualifying domain badge "
                    f"({qualifying}/{required_count} qualifying)"
                )
            if "domain_badge" not in missing_signals:
                missing_signals.append("domain_badge")
            for line in blocking_lines:
                if line not in blocking:
                    blocking.append(line)
        elif required and satisfied:
            qualifying = int(domain_badge_evidence.get("qualifying_badge_count") or 0)
            domains = domain_badge_evidence.get("qualifying_domains") or []
            domain_note = f" in {', '.join(domains)}" if domains else ""
            met.append(
                f"{required_count} qualifying domain badge(s) "
                f"({qualifying}{domain_note})"
            )
            if "domain_badge" in missing_signals:
                missing_signals.remove("domain_badge")

    return _domain_badge_evidence_payload(
        domain_badge_evidence,
        required=required,
        satisfied=satisfied,
        blocking_lines=blocking_lines,
        warning_lines=warning_lines,
    )


def _golden_eval_readiness_payload(
    gate: dict[str, Any],
    *,
    required: bool,
    satisfied: bool,
    blocking_lines: list[str],
    warning_lines: list[str],
) -> dict[str, Any]:
    return {
        "classification": "integrated",
        "gate_status": gate.get("status"),
        "required": required,
        "satisfied": satisfied,
        "selected_run_id": gate.get("selected_run_id"),
        "suite_id": gate.get("suite_id"),
        "suite_version": gate.get("suite_version"),
        "score": gate.get("score"),
        "pass_count": gate.get("pass_count"),
        "fail_count": gate.get("fail_count"),
        "sample_count": gate.get("sample_count"),
        "fresh": gate.get("fresh"),
        "reliability_status": gate.get("reliability_status"),
        "calibration_status": gate.get("calibration_status"),
        "blocking_reasons": blocking_lines,
        "warnings": warning_lines,
        "source_fingerprint": gate.get("source_fingerprint"),
        "source_generated_at": gate.get("source_generated_at"),
        "provenance": gate.get("provenance") or [],
        "failed_required_domains": gate.get("failed_required_domains") or [],
        "required_domain_results": gate.get("required_domain_results") or {},
        "policy": gate.get("policy") or {},
        "selection_reasons": gate.get("selection_reasons") or [],
        "rejected_candidate_runs": gate.get("rejected_candidate_runs") or [],
        "confidence": gate.get("confidence") or {},
    }


def _task_performance_confidence_payload(
    summary: dict[str, Any],
    *,
    required: bool,
    satisfied: bool,
    blocking_lines: list[str],
    warning_lines: list[str],
) -> dict[str, Any]:
    return {
        "classification": "integrated",
        "decision": summary.get("decision"),
        "required": required,
        "satisfied": satisfied,
        "selected_evaluation_count": summary.get("selected_evaluation_count"),
        "trusted_evaluation_count": summary.get("trusted_evaluation_count"),
        "watch_evaluation_count": summary.get("watch_evaluation_count"),
        "untrusted_evaluation_count": summary.get("untrusted_evaluation_count"),
        "missing_evidence_count": summary.get("missing_evidence_count"),
        "legacy_missing_count": summary.get("legacy_missing_count"),
        "trusted_coverage_ratio": summary.get("trusted_coverage_ratio"),
        "minimum_trusted_coverage_ratio": summary.get("minimum_trusted_coverage_ratio"),
        "minimum_trusted_evaluation_count": summary.get("minimum_trusted_evaluation_count"),
        "trusted_passed_tasks": summary.get("trusted_passed_tasks"),
        "blocking_reasons": blocking_lines,
        "warnings": warning_lines,
        "source_fingerprint": summary.get("source_fingerprint"),
        "records": summary.get("records") or [],
        "policy": summary.get("policy") or {},
    }


def _truth_audit_confidence_payload(
    summary: dict[str, Any],
    *,
    required: bool,
    satisfied: bool,
    blocking_lines: list[str],
    warning_lines: list[str],
) -> dict[str, Any]:
    return {
        "classification": "integrated",
        "decision": summary.get("decision"),
        "required": required,
        "satisfied": satisfied,
        "selected_audit_count": summary.get("selected_audit_count"),
        "trusted_audit_count": summary.get("trusted_audit_count"),
        "trusted_critical_failure_count": summary.get("trusted_critical_failure_count"),
        "untrusted_critical_claim_count": summary.get("untrusted_critical_claim_count"),
        "missing_evidence_count": summary.get("missing_evidence_count"),
        "legacy_missing_count": summary.get("legacy_missing_count"),
        "trusted_coverage_ratio": summary.get("trusted_coverage_ratio"),
        "minimum_trusted_coverage_ratio": summary.get("minimum_trusted_coverage_ratio"),
        "minimum_trusted_audit_count": summary.get("minimum_trusted_audit_count"),
        "trusted_hallucination_rate": summary.get("trusted_hallucination_rate"),
        "blocking_reasons": blocking_lines,
        "warnings": warning_lines,
        "source_fingerprint": summary.get("source_fingerprint"),
        "records": summary.get("records") or [],
        "policy": summary.get("policy") or {},
    }


def _apply_task_performance_confidence(
    *,
    sqlite: sqlite3.Connection,
    agent_id: str,
    target_stage: str | None,
    evidence: EvolutionEvidence,
    missing_signals: list[str],
    blocking: list[str],
) -> tuple[dict[str, Any], EvolutionEvidence]:
    summary = build_task_performance_confidence(
        sqlite, agent_id=agent_id, target_stage=target_stage
    )
    required, satisfied, blocking_lines, warning_lines = (
        readiness_task_performance_confidence_block(summary)
    )
    if required and not satisfied:
        for line in blocking_lines:
            if line not in blocking:
                blocking.append(line)
    trusted_evidence = replace(
        evidence,
        passed_tasks=int(summary.get("trusted_passed_tasks") or 0),
        evaluated_tasks=int(summary.get("trusted_evaluated_tasks") or evidence.evaluated_tasks),
        excellent_tasks=int(summary.get("trusted_excellent_tasks") or 0),
        failed_tasks=int(summary.get("trusted_failed_tasks") or 0),
    )
    payload = _task_performance_confidence_payload(
        summary,
        required=required,
        satisfied=satisfied,
        blocking_lines=blocking_lines,
        warning_lines=warning_lines,
    )
    return payload, trusted_evidence


def _apply_truth_audit_confidence(
    *,
    sqlite: sqlite3.Connection,
    agent_id: str,
    target_stage: str | None,
    evidence: EvolutionEvidence,
    blocking: list[str],
) -> tuple[dict[str, Any], EvolutionEvidence]:
    summary = build_truth_audit_confidence(
        sqlite, agent_id=agent_id, target_stage=target_stage
    )
    required, satisfied, blocking_lines, warning_lines = readiness_truth_audit_confidence_block(
        summary
    )
    if required and not satisfied:
        for line in blocking_lines:
            if line not in blocking:
                blocking.append(line)
    trusted_rate = float(summary.get("trusted_hallucination_rate") or evidence.hallucination_rate)
    trusted_hallucinations = int(summary.get("trusted_hallucination_count") or 0)
    trusted_audited = int(summary.get("selected_audit_count") or evidence.audited_attempts)
    trusted_evidence = replace(
        evidence,
        hallucination_rate=trusted_rate,
        hallucination_count=trusted_hallucinations,
        audited_attempts=trusted_audited,
    )
    payload = _truth_audit_confidence_payload(
        summary,
        required=required,
        satisfied=satisfied,
        blocking_lines=blocking_lines,
        warning_lines=warning_lines,
    )
    return payload, trusted_evidence


def _brain_health_readiness_payload(
    gate: dict[str, Any],
    *,
    required: bool,
    satisfied: bool,
    blocking_lines: list[str],
    warning_lines: list[str],
) -> dict[str, Any]:
    return {
        "classification": "integrated",
        "gate_status": gate.get("status"),
        "source_status": gate.get("brain_health_status"),
        "required": required,
        "satisfied": satisfied,
        "blocking_reasons": blocking_lines,
        "warnings": warning_lines,
        "provenance": gate.get("provenance") or [],
        "excluded_categories": gate.get("excluded_categories") or [],
        "cycle_detected": bool(gate.get("cycle_detected")),
        "source_fingerprint": gate.get("source_fingerprint"),
        "source_generated_at": gate.get("source_generated_at"),
        "gating_categories": gate.get("gating_categories") or [],
    }


def _apply_brain_health_gate(
    *,
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection,
    agent_id: str,
    current_stage: str,
    missing_signals: list[str],
    blocking: list[str],
    met: list[str],
    brain_health_snapshot: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Compute one Brain Health gate snapshot and apply readiness influence."""
    health = brain_health_snapshot
    if health is None:
        try:
            health = build_brain_health(sqlite, kuzu_conn, agent_id)
        except Exception:
            health = None

    gate = build_evolution_brain_health_gate(
        sqlite,
        kuzu_conn,
        agent_id,
        current_stage=current_stage,
        brain_health_snapshot=health,
        allow_rebuild=False,
    )
    required, satisfied, blocking_lines, warning_lines = readiness_brain_health_block(
        gate,
        current_stage=current_stage,
    )

    if gate.get("status") != "missing_signal" and "brain_health" in missing_signals:
        missing_signals.remove("brain_health")

    for line in blocking_lines:
        if line not in blocking:
            blocking.append(line)

    if satisfied and gate.get("status") == "watch":
        warning_lines.append(
            "Brain Health gate passed with warnings: target stage allows watch-level health."
        )

    payload = _brain_health_readiness_payload(
        gate,
        required=required,
        satisfied=satisfied,
        blocking_lines=blocking_lines,
        warning_lines=warning_lines,
    )
    return payload, gate


def _apply_golden_eval_gate(
    *,
    sqlite: sqlite3.Connection,
    current_stage: str,
    candidate_next: str | None,
    missing_signals: list[str],
    blocking: list[str],
    golden_eval_snapshot: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Compute one Golden Eval gate snapshot and apply readiness influence."""
    if golden_eval_snapshot is not None:
        gate = golden_eval_snapshot
    else:
        gate = build_evolution_golden_eval_gate(
            sqlite,
            current_stage=current_stage,
            target_stage=candidate_next,
        )
    required, satisfied, blocking_lines, warning_lines = readiness_golden_eval_block(
        gate,
        current_stage=current_stage,
    )

    if gate.get("status") != "missing_signal" and "golden_eval_status" in missing_signals:
        missing_signals.remove("golden_eval_status")

    if required and not satisfied:
        for line in blocking_lines:
            if line not in blocking:
                blocking.append(line)

    payload = _golden_eval_readiness_payload(
        gate,
        required=required,
        satisfied=satisfied,
        blocking_lines=blocking_lines,
        warning_lines=warning_lines,
    )
    return payload, gate


def evaluate_evolution_readiness(
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection,
    agent_id: str,
) -> dict[str, Any]:
    """Read-only readiness inspection — no mutations."""
    agent = sqlite.execute(
        "SELECT id, level, total_xp, evolution_stage, created_at FROM agents WHERE id = ?",
        (agent_id,),
    ).fetchone()
    if agent is None:
        raise ValueError(f"agent not found: {agent_id}")

    current_stage = str(agent["evolution_stage"])
    candidate_next = _next_stage(current_stage)
    evidence = collect_evolution_evidence(
        sqlite,
        kuzu_conn,
        agent_id,
        created_at=str(agent["created_at"]),
        level=int(agent["level"]),
        total_xp=int(agent["total_xp"]),
        evolution_stage=current_stage,
    )

    missing_signals: list[str] = []

    brain_health_snapshot: dict[str, Any] | None = None
    try:
        brain_health_snapshot = build_brain_health(sqlite, kuzu_conn, agent_id)
    except Exception:
        brain_health_snapshot = None

    golden_eval_gate = build_evolution_golden_eval_gate(
        sqlite,
        current_stage=current_stage,
        target_stage=candidate_next,
    )

    domain_badge_evidence = build_domain_badge_evidence(
        sqlite,
        kuzu_conn,
        agent_id=agent_id,
        current_stage=current_stage,
        target_stage=candidate_next,
    )

    if candidate_next is None:
        task_conf_payload, _ = _apply_task_performance_confidence(
            sqlite=sqlite,
            agent_id=agent_id,
            target_stage=None,
            evidence=evidence,
            missing_signals=missing_signals,
            blocking=[],
        )
        truth_conf_payload, _ = _apply_truth_audit_confidence(
            sqlite=sqlite,
            agent_id=agent_id,
            target_stage=None,
            evidence=evidence,
            blocking=[],
        )
        brain_health_payload, _gate = _apply_brain_health_gate(
            sqlite=sqlite,
            kuzu_conn=kuzu_conn,
            agent_id=agent_id,
            current_stage=current_stage,
            missing_signals=missing_signals,
            blocking=[],
            met=[],
            brain_health_snapshot=brain_health_snapshot,
        )
        golden_eval_payload, _ge_gate = _apply_golden_eval_gate(
            sqlite=sqlite,
            current_stage=current_stage,
            candidate_next=None,
            missing_signals=missing_signals,
            blocking=[],
            golden_eval_snapshot=golden_eval_gate,
        )
        domain_badge_payload = _domain_badge_evidence_payload(
            domain_badge_evidence,
            required=bool(domain_badge_evidence.get("required")),
            satisfied=bool(domain_badge_evidence.get("satisfied")),
            blocking_lines=list(domain_badge_evidence.get("blocking_reasons") or []),
            warning_lines=list(domain_badge_evidence.get("warnings") or []),
        )
        if brain_health_payload.get("gate_status") == "missing_signal":
            missing_signals.append("brain_health")
        if golden_eval_payload.get("required") and not golden_eval_payload.get("satisfied"):
            if "golden_eval_status" not in missing_signals:
                missing_signals.append("golden_eval_status")
        blocking = list(brain_health_payload.get("blocking_reasons") or [])
        blocking.extend(golden_eval_payload.get("blocking_reasons") or [])
        blocking.extend(task_conf_payload.get("blocking_reasons") or [])
        blocking.extend(truth_conf_payload.get("blocking_reasons") or [])
        return {
            "readiness_label": "not_ready",
            "readiness_score": 1.0,
            "current_stage": current_stage,
            "candidate_next_stage": None,
            "met_requirements": [f"reached terminal stage {current_stage}"],
            "missing_requirements": [],
            "blocking_reasons": blocking,
            "missing_signals": missing_signals,
            "evidence_summary": _evidence_summary_dict(
                evidence,
                missing_signals,
                brain_health_payload,
                golden_eval_payload,
                domain_badge_evidence,
            ),
            "brain_health": brain_health_payload,
            "golden_eval": golden_eval_payload,
            "task_performance_confidence": task_conf_payload,
            "truth_audit_confidence": truth_conf_payload,
            "domain_badge_evidence": domain_badge_payload,
            "inspection_note": "Read-only evolution readiness inspection. No evolution triggered.",
        }

    gate = _STAGE_GATES.get(current_stage)
    if gate is None:
        gate = {"next_stage": candidate_next, "min_xp": 0}

    target_for_confidence = str(gate.get("next_stage", candidate_next))
    task_conf_payload, gate_evidence = _apply_task_performance_confidence(
        sqlite=sqlite,
        agent_id=agent_id,
        target_stage=target_for_confidence,
        evidence=evidence,
        missing_signals=missing_signals,
        blocking=[],
    )
    truth_conf_payload, gate_evidence = _apply_truth_audit_confidence(
        sqlite=sqlite,
        agent_id=agent_id,
        target_stage=target_for_confidence,
        evidence=gate_evidence,
        blocking=[],
    )

    met, missing, blocking = _evaluate_gate(
        gate_evidence, gate, missing_signals=missing_signals
    )

    for line in task_conf_payload.get("blocking_reasons") or []:
        if line not in blocking:
            blocking.append(line)
    for line in truth_conf_payload.get("blocking_reasons") or []:
        if line not in blocking:
            blocking.append(line)

    brain_health_payload, _gate = _apply_brain_health_gate(
        sqlite=sqlite,
        kuzu_conn=kuzu_conn,
        agent_id=agent_id,
        current_stage=current_stage,
        missing_signals=missing_signals,
        blocking=blocking,
        met=met,
        brain_health_snapshot=brain_health_snapshot,
    )
    if brain_health_payload.get("gate_status") == "missing_signal":
        if "brain_health" not in missing_signals:
            missing_signals.append("brain_health")

    golden_eval_payload, _ge_gate = _apply_golden_eval_gate(
        sqlite=sqlite,
        current_stage=current_stage,
        candidate_next=str(gate.get("next_stage", candidate_next)),
        missing_signals=missing_signals,
        blocking=blocking,
        golden_eval_snapshot=golden_eval_gate,
    )
    if golden_eval_payload.get("required") and not golden_eval_payload.get("satisfied"):
        if "golden_eval_status" not in missing_signals:
            missing_signals.append("golden_eval_status")

    domain_badge_payload = _apply_domain_badge_evidence(
        domain_badge_evidence=domain_badge_evidence,
        current_stage=current_stage,
        gate=gate,
        missing_signals=missing_signals,
        blocking=blocking,
        met=met,
        missing=missing,
    )

    if evidence.hallucination_rate >= BLOCK_HALLUCINATION_MIN:
        blocking.append(
            f"hallucination rate too high ({evidence.hallucination_rate:.2%})"
        )

    if evidence.operator_dominated_mastered > 0:
        blocking.append(
            f"{evidence.operator_dominated_mastered} mastered move(s) dominated by operator evidence"
        )

    score = _readiness_score(met, missing, evidence=evidence, gate=gate)
    categories_met = _evidence_categories_met(
        evidence, met, domain_badge_evidence=domain_badge_evidence
    )

    if blocking:
        label: ReadinessLabel = "blocked"
    elif not missing and categories_met >= 2:
        label = "near_evolution"
    elif met and (score > 0.15 or len(met) >= 2):
        label = "developing"
    else:
        label = "not_ready"

    # XP alone cannot produce near_evolution
    if label == "near_evolution" and categories_met < 2:
        label = "developing"
        missing.append("multiple evidence types beyond XP")

    if label == "near_evolution" and missing:
        label = "developing"

    return {
        "readiness_label": label,
        "readiness_score": score,
        "current_stage": current_stage,
        "candidate_next_stage": str(gate.get("next_stage", candidate_next)),
        "met_requirements": met,
        "missing_requirements": missing,
        "blocking_reasons": blocking,
        "missing_signals": missing_signals,
        "evidence_summary": _evidence_summary_dict(
            evidence,
            missing_signals,
            brain_health_payload,
            golden_eval_payload,
            domain_badge_evidence,
        ),
        "brain_health": brain_health_payload,
        "golden_eval": golden_eval_payload,
        "task_performance_confidence": task_conf_payload,
        "truth_audit_confidence": truth_conf_payload,
        "domain_badge_evidence": domain_badge_payload,
        "inspection_note": "Read-only evolution readiness inspection. No evolution triggered.",
    }


def _evidence_summary_dict(
    evidence: EvolutionEvidence,
    missing_signals: list[str],
    brain_health_payload: dict[str, Any] | None = None,
    golden_eval_payload: dict[str, Any] | None = None,
    domain_badge_evidence: dict[str, Any] | None = None,
) -> dict[str, Any]:
    brain_field: str | None
    if brain_health_payload is not None:
        if brain_health_payload.get("classification") == "integrated":
            brain_field = str(
                brain_health_payload.get("source_status")
                or brain_health_payload.get("gate_status")
                or "missing_signal"
            )
        else:
            brain_field = "missing_signal"
    elif "brain_health" in missing_signals:
        brain_field = "missing_signal"
    else:
        brain_field = None

    golden_field: str | None
    if golden_eval_payload is not None:
        if golden_eval_payload.get("classification") == "integrated":
            golden_field = str(
                golden_eval_payload.get("gate_status")
                or golden_eval_payload.get("reliability_status")
                or "missing_signal"
            )
        else:
            golden_field = "missing_signal"
    elif "golden_eval_status" in missing_signals:
        golden_field = "missing_signal"
    elif evidence.golden_eval_status is not None:
        golden_field = evidence.golden_eval_status
    else:
        golden_field = None

    badge_count = evidence.badge_count
    if domain_badge_evidence is not None:
        qualifying = domain_badge_evidence.get("qualifying_badge_count")
        selected = domain_badge_evidence.get("selected_badge_count")
        if qualifying is not None:
            badge_count = int(qualifying)
        elif selected is not None:
            badge_count = int(selected)

    return {
        "total_xp": evidence.total_xp,
        "passed_tasks": evidence.passed_tasks,
        "excellent_tasks": evidence.excellent_tasks,
        "failed_tasks": evidence.failed_tasks,
        "mastered_moves": evidence.mastered_moves,
        "active_moves": evidence.active_moves,
        "harmful_rejected_moves": evidence.harmful_rejected_moves,
        "hallucination_rate": round(evidence.hallucination_rate, 4),
        "unsupported_claim_count": evidence.unsupported_claim_count,
        "days_alive": evidence.days_alive,
        "duplicate_risk_signals": evidence.duplicate_risk_signals,
        "brain_health": brain_field,
        "golden_eval_status": golden_field,
        "domain_badge_count": badge_count,
    }


def evolution_readiness_summary_line(
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection,
    agent_id: str,
) -> str | None:
    """Compact post-battle inspection line."""
    try:
        payload = evaluate_evolution_readiness(sqlite, kuzu_conn, agent_id)
    except ValueError:
        return None
    label = str(payload["readiness_label"]).replace("_", " ")
    remaining = len(payload.get("missing_requirements") or [])
    if payload.get("blocking_reasons"):
        return (
            f"Evolution readiness updated: {label}, blocked by truth/governance signals."
        )
    if remaining:
        noun = "requirement" if remaining == 1 else "requirements"
        return f"Evolution readiness updated: {label}, {remaining} {noun} remaining."
    return f"Evolution readiness updated: {label}."
