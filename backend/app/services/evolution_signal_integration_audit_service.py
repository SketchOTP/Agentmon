"""Evolution Signal Integration Audit — read-only source-to-readiness inspection (D-083)."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any

import kuzu

from app.services.brain_health_service import build_brain_health
from app.services.evolution_readiness_service import (
    _STAGE_GATES,
    collect_evolution_evidence,
    evaluate_evolution_readiness,
)
from app.services.xp_service import replay_agent_xp_from_ledger

MAX_SIGNALS = 8
# ponytail: no official golden-eval freshness policy in repo; audit-only inspection window
GOLDEN_EVAL_FRESHNESS_DAYS = 30
RELIABILITY_TRUST_MIN = 0.8

SIGNAL_NAMES = (
    "brain_health",
    "golden_eval",
    "domain_badge",
    "hallucination_truth_audit",
    "task_performance",
    "skill_mastery",
    "xp_level",
    "provider_evaluator_confidence",
)

_INTENDED_ROLES: dict[str, str] = {
    "brain_health": "blocking_gate",
    "golden_eval": "required_gate",
    "domain_badge": "required_gate",
    "hallucination_truth_audit": "blocking_gate",
    "task_performance": "required_gate",
    "skill_mastery": "required_gate",
    "xp_level": "required_gate",
    "provider_evaluator_confidence": "supporting_signal",
}

_STAGE_REQUIRED_SIGNALS: dict[str, frozenset[str]] = {
    "Hatchling": frozenset(
        {"task_performance", "hallucination_truth_audit", "xp_level", "skill_mastery"}
    ),
    "Trained": frozenset(
        {
            "domain_badge",
            "task_performance",
            "hallucination_truth_audit",
            "xp_level",
        }
    ),
    "Specialist": frozenset(
        {
            "skill_mastery",
            "hallucination_truth_audit",
            "task_performance",
            "xp_level",
        }
    ),
    "Veteran": frozenset({"hallucination_truth_audit", "xp_level"}),
    "Elite": frozenset({"hallucination_truth_audit", "xp_level", "task_performance"}),
}


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _parse_ts(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        normalized = value.replace("Z", "+00:00")
        return datetime.fromisoformat(normalized)
    except ValueError:
        return None


def _stable_digest(payload: Any) -> str:
    encoded = json.dumps(payload, sort_keys=True, default=str)
    return hashlib.sha256(encoded.encode()).hexdigest()[:16]


def readiness_snapshot_id(readiness: dict[str, Any]) -> str:
    digest = _stable_digest(
        {
            "label": readiness.get("readiness_label"),
            "score": readiness.get("readiness_score"),
            "current_stage": readiness.get("current_stage"),
            "candidate_next_stage": readiness.get("candidate_next_stage"),
            "met": readiness.get("met_requirements"),
            "missing": readiness.get("missing_requirements"),
            "blocking": readiness.get("blocking_reasons"),
            "missing_signals": readiness.get("missing_signals"),
            "evidence_summary": readiness.get("evidence_summary"),
        }
    )
    return f"ers_{digest}"


def _readiness_references(
    readiness: dict[str, Any],
    *,
    tokens: tuple[str, ...],
) -> tuple[list[str], list[str]]:
    blockers = [
        text
        for text in readiness.get("blocking_reasons") or []
        if any(token in text.lower() for token in tokens)
    ]
    requirements: list[str] = []
    for bucket in ("met_requirements", "missing_requirements"):
        for text in readiness.get(bucket) or []:
            if any(token in text.lower() for token in tokens):
                requirements.append(text)
    return blockers, requirements


def _readiness_field_value(readiness: dict[str, Any], field: str) -> Any:
    evidence = readiness.get("evidence_summary") or {}
    if field in evidence:
        return evidence.get(field)
    if field in (readiness.get("missing_signals") or []):
        return "missing_signal"
    return None


def _collect_brain_health_source(
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection,
    agent_id: str,
) -> dict[str, Any]:
    try:
        health = build_brain_health(sqlite, kuzu_conn, agent_id)
    except Exception:
        return {
            "service": "brain_health_service",
            "available": False,
            "table_or_graph": "sqlite+kuzu aggregates",
            "record_ids": [],
            "aggregation_id": None,
            "value": None,
            "generated_at": _utc_now().isoformat(),
            "freshness_window_days": None,
            "authoritative": True,
            "identity": "unavailable",
        }
    identity = _stable_digest(
        {
            "overall": health.get("overall_status"),
            "risks": [r.get("kind") for r in health.get("key_risks") or []],
            "missing": health.get("missing_signals"),
        }
    )
    return {
        "service": "brain_health_service",
        "available": True,
        "table_or_graph": "sqlite+kuzu aggregates",
        "record_ids": [],
        "aggregation_id": f"brain_health_{identity}",
        "value": health.get("overall_status"),
        "generated_at": _utc_now().isoformat(),
        "freshness_window_days": None,
        "authoritative": True,
        "identity": identity,
        "raw": health,
    }


def _collect_golden_eval_source(sqlite: sqlite3.Connection) -> dict[str, Any]:
    row = sqlite.execute(
        """
        SELECT id, status, reliability_score, fixtures_passed, fixtures_total,
               provider_id, model_name, completed_at, started_at
        FROM golden_eval_runs
        WHERE status = 'completed'
        ORDER BY completed_at DESC
        LIMIT 1
        """
    ).fetchone()
    total_row = sqlite.execute("SELECT COUNT(*) AS n FROM golden_eval_runs").fetchone()
    total = int(total_row["n"]) if total_row else 0
    if row is None:
        return {
            "service": "golden_eval_service",
            "available": total > 0,
            "table_or_graph": "golden_eval_runs",
            "record_ids": [],
            "aggregation_id": "golden_eval_none" if total == 0 else "golden_eval_no_completed",
            "value": None,
            "generated_at": None,
            "freshness_window_days": GOLDEN_EVAL_FRESHNESS_DAYS,
            "authoritative": True,
            "identity": "none" if total == 0 else "no_completed",
            "reliability_score": None,
            "sample_size": 0,
            "provider_id": None,
        }
    record_id = str(row["id"])
    identity = _stable_digest(
        {
            "id": record_id,
            "status": row["status"],
            "reliability": row["reliability_score"],
            "completed_at": row["completed_at"],
        }
    )
    return {
        "service": "golden_eval_service",
        "available": True,
        "table_or_graph": "golden_eval_runs",
        "record_ids": [record_id],
        "aggregation_id": f"golden_eval_{identity}",
        "value": {
            "status": row["status"],
            "reliability_score": float(row["reliability_score"]),
            "fixtures_passed": int(row["fixtures_passed"]),
            "fixtures_total": int(row["fixtures_total"]),
            "provider_id": row["provider_id"],
            "model_name": row["model_name"],
        },
        "generated_at": row["completed_at"] or row["started_at"],
        "freshness_window_days": GOLDEN_EVAL_FRESHNESS_DAYS,
        "authoritative": True,
        "identity": identity,
        "reliability_score": float(row["reliability_score"]),
        "sample_size": int(row["fixtures_total"]),
        "provider_id": row["provider_id"],
    }


def _collect_badge_source(
    readiness: dict[str, Any],
) -> dict[str, Any]:
    evidence = readiness.get("domain_badge_evidence")
    if isinstance(evidence, dict) and evidence.get("classification") == "integrated":
        badges = evidence.get("badges") or []
        record_ids = [
            str(item.get("award_event_id") or item.get("badge_id"))
            for item in badges
            if item.get("award_event_id") or item.get("badge_id")
        ]
        identity = evidence.get("source_fingerprint") or _stable_digest(
            {"record_ids": sorted(record_ids), "decision": evidence.get("decision")}
        )
        return {
            "service": "evolution_domain_badge_evidence_service.build_domain_badge_evidence",
            "available": True,
            "table_or_graph": "sqlite:domain_badge_awards+domain_badge_definitions",
            "record_ids": record_ids,
            "aggregation_id": f"domain_badge_evidence_{identity}",
            "value": {
                "decision": evidence.get("decision"),
                "qualifying_badge_count": evidence.get("qualifying_badge_count"),
                "selected_badge_count": evidence.get("selected_badge_count"),
            },
            "generated_at": None,
            "freshness_window_days": None,
            "authoritative": bool(record_ids) or int(evidence.get("selected_badge_count") or 0) == 0,
            "identity": identity,
            "count": int(evidence.get("qualifying_badge_count") or 0),
        }
    return {
        "service": "evolution_domain_badge_evidence_service.build_domain_badge_evidence",
        "available": False,
        "table_or_graph": "sqlite:domain_badge_awards+domain_badge_definitions",
        "record_ids": [],
        "aggregation_id": "domain_badge_evidence_unavailable",
        "value": None,
        "generated_at": None,
        "freshness_window_days": None,
        "authoritative": False,
        "identity": "unavailable",
        "count": 0,
    }


def _collect_truth_audit_source(
    sqlite: sqlite3.Connection,
    agent_id: str,
) -> dict[str, Any]:
    row = sqlite.execute(
        """
        SELECT
            COUNT(*) AS audited,
            COALESCE(SUM(tr.hallucination_detected), 0) AS hallucinations,
            MAX(tr.created_at) AS latest_audit
        FROM task_attempts ta
        JOIN truth_audits tr ON tr.task_attempt_id = ta.id
        WHERE ta.agent_id = ?
        """,
        (agent_id,),
    ).fetchone()
    audited = int(row["audited"]) if row else 0
    hallucinations = int(row["hallucinations"]) if row else 0
    identity = _stable_digest(
        {"audited": audited, "hallucinations": hallucinations, "latest": row["latest_audit"] if row else None}
    )
    return {
        "service": "xp_service.compute_hallucination_rate",
        "available": audited > 0,
        "table_or_graph": "truth_audits",
        "record_ids": [],
        "aggregation_id": f"truth_audit_{identity}",
        "value": {
            "audited_attempts": audited,
            "hallucination_count": hallucinations,
            "hallucination_rate": (
                hallucinations / audited if audited else None
            ),
        },
        "generated_at": row["latest_audit"] if row else None,
        "freshness_window_days": None,
        "authoritative": audited > 0,
        "identity": identity,
        "audited": audited,
        "hallucinations": hallucinations,
    }


def _collect_task_performance_source(
    sqlite: sqlite3.Connection,
    agent_id: str,
    evidence: Any,
) -> dict[str, Any]:
    identity = _stable_digest(
        {
            "passed": evidence.passed_tasks,
            "evaluated": evidence.evaluated_tasks,
            "excellent": evidence.excellent_tasks,
            "failed": evidence.failed_tasks,
        }
    )
    eval_row = sqlite.execute(
        """
        SELECT COUNT(*) AS n, MAX(e.created_at) AS latest
        FROM task_attempts ta
        JOIN evaluations e ON e.task_attempt_id = ta.id
        WHERE ta.agent_id = ?
        """,
        (agent_id,),
    ).fetchone()
    return {
        "service": "evolution_readiness_service.collect_evolution_evidence",
        "available": int(eval_row["n"]) > 0 if eval_row else False,
        "table_or_graph": "evaluations+task_attempts",
        "record_ids": [],
        "aggregation_id": f"task_perf_{identity}",
        "value": {
            "passed_tasks": evidence.passed_tasks,
            "evaluated_tasks": evidence.evaluated_tasks,
            "excellent_tasks": evidence.excellent_tasks,
            "failed_tasks": evidence.failed_tasks,
        },
        "generated_at": eval_row["latest"] if eval_row else None,
        "freshness_window_days": None,
        "authoritative": int(eval_row["n"]) > 0 if eval_row else False,
        "identity": identity,
    }


def _collect_mastery_source(
    sqlite: sqlite3.Connection,
    evidence: Any,
) -> dict[str, Any]:
    rows = sqlite.execute(
        """
        SELECT id, status, usage_count, success_count, failure_count, updated_at
        FROM skills
        WHERE status IN ('probation', 'active', 'mastered', 'rejected')
        ORDER BY updated_at DESC
        LIMIT 25
        """
    ).fetchall()
    mastered_ids = [str(r["id"]) for r in rows if str(r["status"]) == "mastered"]
    identity = _stable_digest(
        {
            "mastered": evidence.mastered_moves,
            "active": evidence.active_moves,
            "rejected": evidence.harmful_rejected_moves,
            "operator_dominated": evidence.operator_dominated_mastered,
            "ids": mastered_ids[:10],
        }
    )
    return {
        "service": "evolution_readiness_service+move_mastery_readiness_service",
        "available": bool(rows),
        "table_or_graph": "skills",
        "record_ids": mastered_ids[:10],
        "aggregation_id": f"mastery_{identity}",
        "value": {
            "mastered_moves": evidence.mastered_moves,
            "active_moves": evidence.active_moves,
            "harmful_rejected_moves": evidence.harmful_rejected_moves,
            "operator_dominated_mastered": evidence.operator_dominated_mastered,
        },
        "generated_at": str(rows[0]["updated_at"]) if rows else None,
        "freshness_window_days": None,
        "authoritative": evidence.mastered_moves > 0 or evidence.active_moves > 0,
        "identity": identity,
    }


def _collect_xp_source(
    sqlite: sqlite3.Connection,
    agent_id: str,
    *,
    agent_row: sqlite3.Row,
    evidence: Any,
) -> dict[str, Any]:
    ledger_rows = sqlite.execute(
        """
        SELECT id, xp_delta, created_at FROM xp_ledger
        WHERE agent_id = ?
        ORDER BY created_at ASC, id ASC
        """,
        (agent_id,),
    ).fetchall()
    ledger_ids = [str(r["id"]) for r in ledger_rows[-5:]]
    level, total_xp, _ = replay_agent_xp_from_ledger(
        [int(r["xp_delta"]) for r in ledger_rows]
    )
    stored_xp = int(agent_row["total_xp"])
    stored_level = int(agent_row["level"])
    identity = _stable_digest(
        {
            "ledger_total": total_xp,
            "stored_total": stored_xp,
            "ledger_level": level,
            "stored_level": stored_level,
            "event_count": len(ledger_rows),
        }
    )
    return {
        "service": "xp_service.replay_agent_xp_from_ledger",
        "available": len(ledger_rows) > 0,
        "table_or_graph": "xp_ledger",
        "record_ids": ledger_ids,
        "aggregation_id": f"xp_{identity}",
        "value": {
            "ledger_total_xp": total_xp,
            "stored_total_xp": stored_xp,
            "ledger_level": level,
            "stored_level": stored_level,
            "ledger_derived": total_xp == evidence.total_xp or total_xp > 0,
        },
        "generated_at": str(ledger_rows[-1]["created_at"]) if ledger_rows else None,
        "freshness_window_days": None,
        "authoritative": len(ledger_rows) > 0,
        "identity": identity,
        "ledger_consistent": total_xp == evidence.total_xp or (total_xp > 0 and evidence.total_xp > 0),
    }


def _collect_evaluator_confidence_source(
    sqlite: sqlite3.Connection,
    agent_id: str,
) -> dict[str, Any]:
    from app.services.provider_evaluator_confidence_evidence_service import (
        ProviderEvaluatorConfidenceEvidenceService,
    )

    return ProviderEvaluatorConfidenceEvidenceService(sqlite).collect_audit_source(agent_id)


def _is_fresh(generated_at: str | None, window_days: int | None) -> bool | None:
    if window_days is None:
        return None
    ts = _parse_ts(generated_at)
    if ts is None:
        return False
    return ts >= _utc_now() - timedelta(days=window_days)


def audit_brain_health(
    readiness: dict[str, Any],
    source: dict[str, Any],
    *,
    current_stage: str,
) -> dict[str, Any]:
    intended = _INTENDED_ROLES["brain_health"]
    blockers, requirements = _readiness_references(
        readiness, tokens=("brain health", "brain_health")
    )
    field_value = _readiness_field_value(readiness, "brain_health")
    in_missing_signals = "brain_health" in (readiness.get("missing_signals") or [])
    brain_gate = readiness.get("brain_health") or {}
    gate_integrated = (
        isinstance(brain_gate, dict)
        and brain_gate.get("classification") == "integrated"
        and brain_gate.get("gate_status") not in (None, "missing_signal")
        and bool(brain_gate.get("provenance"))
        and brain_gate.get("source_fingerprint")
    )

    observed: str
    classification: str
    reasons: list[str] = []
    provenance = False

    if not source.get("available"):
        classification = "unavailable"
        observed = "unknown"
        reasons.append("Brain Health service could not be read for audit.")
    elif gate_integrated and (blockers or requirements or brain_gate.get("required")):
        classification = "integrated"
        gate_status = str(brain_gate.get("gate_status") or "")
        observed = "blocking_gate" if gate_status in {"block", "missing_signal", "limited"} or blockers else "blocking_gate"
        if brain_gate.get("satisfied") is False or blockers:
            observed = "blocking_gate"
        elif requirements:
            observed = "blocking_gate" if "Brain Health" in " ".join(requirements + blockers) else "supporting_signal"
        provenance = True
        reasons.append(
            "Evolution readiness consumes evolution-safe Brain Health gate with provenance."
        )
        if brain_gate.get("gate_status"):
            reasons.append(f"Brain Health gate_status={brain_gate['gate_status']}.")
    elif gate_integrated:
        classification = "partial"
        observed = "informational_only"
        provenance = True
        reasons.append(
            "Brain Health gate is connected but readiness does not reference it in requirements."
        )
    elif in_missing_signals and field_value == "missing_signal":
        classification = "missing"
        observed = "not_connected"
        reasons.append(
            "Brain Health result exists but evolution readiness marks brain_health as missing_signal."
        )
        reasons.append(
            "No readiness requirement or blocker references current Brain Health output."
        )
    elif blockers or requirements:
        classification = "integrated"
        observed = "blocking_gate" if blockers else "supporting_signal"
        provenance = True
        reasons.append("Readiness references Brain Health with traceable requirement text.")
    elif field_value not in (None, "missing_signal"):
        classification = "partial"
        observed = "informational_only"
        provenance = True
        reasons.append("Brain Health value appears in evidence_summary without gating influence.")
    else:
        classification = "missing"
        observed = "not_connected"
        reasons.append("Brain Health is not consumed by evolution readiness.")

    raw = source.get("raw") or {}
    if raw.get("dedupe_link_health") or raw.get("archive_outcome_health"):
        reasons.append(
            "Brain Health aggregates dedupe/archive signals via evolution-safe projection; "
            "readiness consumes the gate snapshot (one-way dependency)."
        )

    return _signal_item(
        signal="brain_health",
        classification=classification,
        intended_role=intended,
        observed_role=observed,
        source=source,
        readiness_field="brain_health.gate_status",
        readiness_value=brain_gate.get("gate_status") if gate_integrated else field_value,
        blockers=blockers,
        requirements=requirements,
        provenance_present=provenance,
        fresh=_is_fresh(source.get("generated_at"), source.get("freshness_window_days")),
        reasons=reasons,
    )


def audit_golden_eval(readiness: dict[str, Any], source: dict[str, Any]) -> dict[str, Any]:
    intended = _INTENDED_ROLES["golden_eval"]
    blockers, requirements = _readiness_references(
        readiness, tokens=("golden eval", "golden_eval")
    )
    field_value = _readiness_field_value(readiness, "golden_eval_status")
    in_missing = "golden_eval_status" in (readiness.get("missing_signals") or [])
    golden_gate = readiness.get("golden_eval") or {}
    gate_integrated = (
        isinstance(golden_gate, dict)
        and golden_gate.get("classification") == "integrated"
        and golden_gate.get("gate_status") not in (None, "missing_signal")
        and bool(golden_gate.get("provenance") or golden_gate.get("source_fingerprint"))
    )

    reasons: list[str] = []
    fresh = _is_fresh(source.get("generated_at"), source.get("freshness_window_days"))
    if gate_integrated and golden_gate.get("fresh") is False:
        fresh = False

    observed: str
    classification: str
    provenance = False

    if source.get("identity") == "none":
        classification = "missing"
        observed = "not_connected"
        reasons.append("No golden_eval_runs records exist.")
    elif source.get("identity") == "no_completed":
        classification = "missing"
        observed = "not_connected"
        reasons.append("Golden Eval runs exist but no completed accepted run.")
    elif gate_integrated:
        classification = "integrated"
        gate_status = str(golden_gate.get("gate_status") or "")
        if golden_gate.get("required") and (
            gate_status in {"block", "missing_signal", "stale", "untrusted", "insufficient_coverage", "limited"}
            or blockers
            or not golden_gate.get("satisfied")
        ):
            observed = "blocking_gate"
        elif golden_gate.get("required"):
            observed = "required_gate"
        elif blockers or requirements:
            observed = "supporting_signal"
        else:
            observed = "required_gate" if golden_gate.get("required") else "supporting_signal"
        provenance = True
        reasons.append(
            "Evolution readiness consumes governed Golden Eval gate with provenance."
        )
        if golden_gate.get("gate_status"):
            reasons.append(f"Golden Eval gate_status={golden_gate['gate_status']}.")
        if golden_gate.get("selected_run_id"):
            reasons.append(f"selected_run_id={golden_gate['selected_run_id']}.")
        golden_confidence = golden_gate.get("confidence") or {}
        if golden_confidence.get("decision"):
            reasons.append(
                f"Golden Eval confidence decision={golden_confidence['decision']} "
                f"(evidence_id={golden_confidence.get('evidence_id')})."
            )
    elif source.get("reliability_score") is not None and float(source["reliability_score"]) < RELIABILITY_TRUST_MIN:
        classification = "untrusted"
        observed = "informational_only" if not requirements else "supporting_signal"
        reasons.append(
            f"Latest Golden Eval reliability {float(source['reliability_score']):.2f} "
            f"is below trust threshold {RELIABILITY_TRUST_MIN:.2f}."
        )
    elif fresh is False:
        classification = "stale"
        observed = "not_connected"
        reasons.append(
            f"Golden Eval completed_at is outside audit freshness window "
            f"({GOLDEN_EVAL_FRESHNESS_DAYS} days; no official policy configured)."
        )
    elif in_missing or field_value == "missing_signal":
        classification = "partial" if source.get("available") else "missing"
        observed = "not_connected"
        reasons.append(
            "Golden Eval source data is collected in evidence but not used as an evolution gate."
        )
    elif field_value and field_value != "missing_signal":
        classification = "partial"
        observed = "informational_only"
        reasons.append("golden_eval_status appears in evidence_summary without gating role.")
    else:
        classification = "missing"
        observed = "not_connected"
        reasons.append("Golden Eval is not connected to evolution readiness.")

    if not provenance:
        provenance = bool(source.get("record_ids")) and source.get("available")

    return _signal_item(
        signal="golden_eval",
        classification=classification,
        intended_role=intended,
        observed_role=observed,
        source=source,
        readiness_field="golden_eval.gate_status" if gate_integrated else "evidence_summary.golden_eval_status",
        readiness_value=golden_gate.get("gate_status") if gate_integrated else field_value,
        blockers=blockers,
        requirements=requirements,
        provenance_present=provenance,
        fresh=fresh,
        reasons=reasons,
    )


def audit_domain_badge(readiness: dict[str, Any], source: dict[str, Any]) -> dict[str, Any]:
    intended = _INTENDED_ROLES["domain_badge"]
    blockers, requirements = _readiness_references(
        readiness, tokens=("badge", "domain badge")
    )
    evidence = readiness.get("domain_badge_evidence") or {}
    badge_count = _readiness_field_value(readiness, "domain_badge_count")
    in_missing = "domain_badge" in (readiness.get("missing_signals") or [])

    reasons: list[str] = []
    count = int(source.get("count") or 0)
    has_records = bool(source.get("record_ids"))
    evidence_decision = str(evidence.get("decision") or "unknown")
    evidence_integrated = (
        isinstance(evidence, dict)
        and evidence.get("classification") == "integrated"
    )
    has_provenance = bool(evidence.get("source_fingerprint")) and (
        bool(evidence.get("badges")) or int(evidence.get("selected_badge_count") or 0) == 0
    )

    if evidence_integrated and has_provenance:
        classification = "integrated"
        observed = "required_gate" if requirements or blockers or evidence.get("required") else "informational_only"
        reasons.append(
            f"Domain badge evidence projection connected (decision={evidence_decision})."
        )
        if requirements or blockers:
            reasons.append("Domain badge evidence influences readiness requirements.")
    elif not source.get("available"):
        classification = "unavailable"
        observed = "unknown"
        reasons.append("Domain badge evidence service unavailable on readiness payload.")
    elif count > 0 and not has_records:
        classification = "untrusted"
        observed = "required_gate" if requirements else "informational_only"
        reasons.append("Badge qualifying count reported without per-badge award provenance.")
        reasons.append(f"Evidence decision={evidence_decision}.")
    elif requirements or blockers:
        classification = "partial"
        observed = "required_gate"
        reasons.append("Domain badge referenced in readiness but evidence projection incomplete.")
        reasons.append(f"Evidence decision={evidence_decision}.")
    elif count == 0 and in_missing:
        classification = "missing"
        observed = "required_gate"
        reasons.append("Trained→Specialist gate requires domain badge; none qualifying.")
        reasons.append(f"Evidence decision={evidence_decision}.")
    elif count > 0:
        classification = "partial"
        observed = "required_gate"
        reasons.append("Badge evidence present but governed depth is limited.")
        reasons.append(f"Evidence decision={evidence_decision}.")
    else:
        classification = "missing"
        observed = "not_connected"
        reasons.append("No domain badge subsystem evidence.")
        reasons.append(f"Evidence decision={evidence_decision}.")

    provenance = evidence_integrated and has_provenance

    readiness_field = (
        "domain_badge_evidence.qualifying_badge_count"
        if evidence_integrated
        else "evidence_summary.domain_badge_count"
    )
    readiness_value = (
        evidence.get("qualifying_badge_count")
        if evidence_integrated
        else badge_count
    )

    return _signal_item(
        signal="domain_badge",
        classification=classification,
        intended_role=intended,
        observed_role=observed,
        source=source,
        readiness_field=readiness_field,
        readiness_value=readiness_value,
        blockers=blockers,
        requirements=requirements,
        provenance_present=provenance,
        fresh=None,
        reasons=reasons,
    )


def audit_hallucination_truth(
    readiness: dict[str, Any],
    source: dict[str, Any],
) -> dict[str, Any]:
    intended = _INTENDED_ROLES["hallucination_truth_audit"]
    blockers, requirements = _readiness_references(
        readiness, tokens=("hallucination", "truth audit", "truth/evaluation")
    )
    evidence = readiness.get("evidence_summary") or {}
    rate = evidence.get("hallucination_rate")
    truth_conf = readiness.get("truth_audit_confidence") or {}

    reasons: list[str] = []
    audited = int(source.get("audited") or 0)
    confidence_integrated = (
        isinstance(truth_conf, dict)
        and truth_conf.get("classification") == "integrated"
        and truth_conf.get("selected_audit_count") is not None
    )

    if audited == 0:
        classification = "missing"
        observed = "blocking_gate" if requirements else "not_connected"
        reasons.append("No truth_audits records; hallucination rate is not authoritative.")
    elif confidence_integrated and blockers:
        classification = "integrated"
        observed = "blocking_gate"
        if truth_conf.get("trusted_critical_failure_count"):
            reasons.append("Trusted critical hallucination/truth evidence blocks readiness.")
        elif truth_conf.get("untrusted_critical_claim_count"):
            reasons.append("Unresolved critical truth-audit evidence blocks readiness.")
        else:
            reasons.append("Critical hallucination/truth evidence blocks readiness.")
    elif confidence_integrated and requirements:
        classification = "integrated"
        observed = "required_gate" if not blockers else "blocking_gate"
        reasons.append("Truth-audit-derived hallucination rate gates evolution requirements.")
        reasons.append(
            f"Truth-audit confidence: trusted={truth_conf.get('trusted_audit_count')} "
            f"selected={truth_conf.get('selected_audit_count')}."
        )
    elif blockers:
        classification = "integrated"
        observed = "blocking_gate"
        reasons.append("Critical hallucination/truth evidence blocks readiness.")
    elif requirements:
        classification = "partial" if not confidence_integrated else "integrated"
        observed = "required_gate" if not blockers else "blocking_gate"
        reasons.append("Truth-audit-derived hallucination rate gates evolution requirements.")
        if not confidence_integrated:
            reasons.append("PECE trust validation not yet connected to truth-audit readiness.")
    elif rate is not None and audited > 0:
        classification = "partial"
        observed = "supporting_signal"
        reasons.append("Hallucination rate is computed but no explicit readiness reference matched.")
    else:
        classification = "missing"
        observed = "not_connected"
        reasons.append("Truth-audit evidence not connected to readiness.")

    provenance = audited > 0 and (
        confidence_integrated or bool(truth_conf.get("source_fingerprint"))
    )

    return _signal_item(
        signal="hallucination_truth_audit",
        classification=classification,
        intended_role=intended,
        observed_role=observed,
        source=source,
        readiness_field="evidence_summary.hallucination_rate",
        readiness_value=rate,
        blockers=blockers,
        requirements=requirements,
        provenance_present=provenance,
        fresh=None,
        reasons=reasons,
    )


def audit_task_performance(
    readiness: dict[str, Any],
    source: dict[str, Any],
) -> dict[str, Any]:
    intended = _INTENDED_ROLES["task_performance"]
    blockers, requirements = _readiness_references(
        readiness,
        tokens=("passed tasks", "task success", "consistency", "evaluated"),
    )
    evidence = readiness.get("evidence_summary") or {}
    task_conf = readiness.get("task_performance_confidence") or {}

    reasons: list[str] = []
    evaluated = int((source.get("value") or {}).get("evaluated_tasks") or 0)
    confidence_integrated = (
        isinstance(task_conf, dict)
        and task_conf.get("classification") == "integrated"
        and task_conf.get("selected_evaluation_count") is not None
    )

    if not source.get("authoritative"):
        classification = "missing"
        observed = "not_connected"
        reasons.append("No independently evaluated task performance records.")
    elif confidence_integrated and (requirements or blockers):
        classification = "integrated"
        observed = "required_gate" if not blockers else "blocking_gate"
        reasons.append("Evaluated task performance influences readiness gates with PECE trust.")
        reasons.append(
            f"Task confidence: trusted={task_conf.get('trusted_evaluation_count')} "
            f"selected={task_conf.get('selected_evaluation_count')}."
        )
    elif requirements or blockers:
        classification = "partial" if not confidence_integrated else "integrated"
        observed = "required_gate"
        reasons.append("Evaluated task performance influences readiness gates.")
        if not confidence_integrated:
            reasons.append("PECE trust validation not yet connected to task-performance readiness.")
    elif int(evidence.get("passed_tasks") or 0) > 0:
        classification = "partial"
        observed = "supporting_signal"
        reasons.append("Task counts present; evaluated-performance gating linkage is incomplete.")
    else:
        classification = "missing"
        observed = "not_connected"
        reasons.append("Task performance not connected to readiness.")

    if evaluated < 10 and requirements:
        reasons.append("Evaluated task count below consistency/history thresholds.")

    provenance = bool(source.get("authoritative")) and (
        confidence_integrated or bool(task_conf.get("source_fingerprint"))
    )

    return _signal_item(
        signal="task_performance",
        classification=classification,
        intended_role=intended,
        observed_role=observed if requirements or blockers else (
            "supporting_signal" if evaluated > 0 else "not_connected"
        ),
        source=source,
        readiness_field=(
            "task_performance_confidence.decision"
            if confidence_integrated
            else "evidence_summary.passed_tasks"
        ),
        readiness_value=(
            task_conf.get("decision")
            if confidence_integrated
            else evidence.get("passed_tasks")
        ),
        blockers=blockers,
        requirements=requirements,
        provenance_present=provenance,
        fresh=None,
        reasons=reasons,
    )


def audit_skill_mastery(
    readiness: dict[str, Any],
    source: dict[str, Any],
) -> dict[str, Any]:
    intended = _INTENDED_ROLES["skill_mastery"]
    blockers, requirements = _readiness_references(
        readiness,
        tokens=("mastered", "operator", "rejected move", "governance"),
    )
    evidence = readiness.get("evidence_summary") or {}
    mastered = int(evidence.get("mastered_moves") or 0)
    operator_dom = int((source.get("value") or {}).get("operator_dominated_mastered") or 0)

    reasons: list[str] = []
    has_skill_records = bool(source.get("record_ids")) or mastered > 0

    if blockers and operator_dom > 0:
        classification = "integrated"
        observed = "blocking_gate"
        reasons.append("Mastery governance blocks readiness via operator-dominated evidence.")
    elif requirements and has_skill_records and source.get("record_ids"):
        classification = "integrated"
        observed = "required_gate"
        reasons.append("Mastered move counts gate evolution with skill-table provenance.")
    elif requirements:
        classification = "partial"
        observed = "required_gate"
        reasons.append("Mastery requirement referenced but per-skill provenance is incomplete.")
    elif mastered > 0 and not source.get("record_ids"):
        classification = "partial"
        observed = "informational_only"
        reasons.append("Raw mastered-skill count without per-skill mastery evidence provenance.")
    elif mastered > 0:
        classification = "partial"
        observed = "supporting_signal"
        reasons.append("Mastery count present with limited readiness gating at current stage.")
    else:
        classification = "not_applicable"
        observed = "not_connected"
        reasons.append("No mastered skills required or present for current stage gate.")

    provenance = has_skill_records and source.get("authoritative")

    return _signal_item(
        signal="skill_mastery",
        classification=classification,
        intended_role=intended,
        observed_role=observed,
        source=source,
        readiness_field="evidence_summary.mastered_moves",
        readiness_value=mastered,
        blockers=blockers,
        requirements=requirements,
        provenance_present=provenance,
        fresh=None,
        reasons=reasons,
    )


def audit_xp_level(
    readiness: dict[str, Any],
    source: dict[str, Any],
) -> dict[str, Any]:
    intended = _INTENDED_ROLES["xp_level"]
    blockers, requirements = _readiness_references(readiness, tokens=("xp",))
    evidence = readiness.get("evidence_summary") or {}
    total_xp = int(evidence.get("total_xp") or 0)
    label = str(readiness.get("readiness_label"))

    reasons: list[str] = []
    ledger_derived = bool((source.get("value") or {}).get("ledger_derived"))

    if not ledger_derived and total_xp > 0:
        classification = "untrusted"
        observed = "required_gate"
        reasons.append("XP value is not ledger-replay authoritative.")
    elif label == "near_evolution" and len(readiness.get("met_requirements") or []) <= 1:
        classification = "inconsistent"
        observed = "required_gate"
        reasons.append("near_evolution with insufficient non-XP evidence categories.")
    elif requirements:
        classification = "integrated"
        observed = "required_gate"
        reasons.append("Ledger-derived XP is a required gate input (not sufficient alone).")
        reasons.append("high XP alone cannot produce evolution readiness without other evidence.")
    elif total_xp > 0:
        classification = "partial"
        observed = "supporting_signal"
        reasons.append("XP present but does not alone satisfy readiness.")
    else:
        classification = "missing"
        observed = "not_connected"
        reasons.append("No authoritative XP ledger evidence.")

    if label == "near_evolution":
        categories = sum(
            1
            for key in ("passed_tasks", "mastered_moves", "domain_badge_count")
            if int(evidence.get(key) or 0) > 0
        )
        if categories < 2:
            reasons.append("XP near-evolution guard requires multiple evidence categories.")

    provenance = ledger_derived

    return _signal_item(
        signal="xp_level",
        classification=classification,
        intended_role=intended,
        observed_role=observed,
        source=source,
        readiness_field="evidence_summary.total_xp",
        readiness_value=total_xp,
        blockers=blockers,
        requirements=requirements,
        provenance_present=provenance,
        fresh=None,
        reasons=reasons,
    )


def audit_provider_evaluator_confidence(
    readiness: dict[str, Any],
    source: dict[str, Any],
) -> dict[str, Any]:
    intended = _INTENDED_ROLES["provider_evaluator_confidence"]
    blockers, requirements = _readiness_references(
        readiness, tokens=("confidence", "evaluator", "provider")
    )
    value = source.get("value") or {}
    persisted = bool(value.get("evaluator_confidence_persisted"))
    evidence_count = int(value.get("evaluation_evidence_count") or 0)
    legacy_missing = int(value.get("legacy_evaluation_missing_evidence_count") or 0)
    golden_gate = readiness.get("golden_eval") or {}
    golden_confidence = golden_gate.get("confidence") or {}
    task_conf = readiness.get("task_performance_confidence") or {}
    truth_conf = readiness.get("truth_audit_confidence") or {}
    golden_consumes = bool(
        isinstance(golden_gate, dict)
        and golden_gate.get("classification") == "integrated"
        and golden_confidence.get("evidence_id")
    )
    task_consumes = bool(
        isinstance(task_conf, dict)
        and task_conf.get("classification") == "integrated"
    )
    truth_consumes = bool(
        isinstance(truth_conf, dict)
        and truth_conf.get("classification") == "integrated"
    )
    all_paths = golden_consumes and task_consumes and truth_consumes

    reasons: list[str] = []

    if not persisted:
        classification = "missing"
        observed = "not_connected"
        reasons.append("No provider/evaluator confidence evidence persisted yet.")
    elif all_paths:
        classification = "integrated"
        observed = "blocking_gate" if blockers else "required_gate"
        reasons.append("Golden Eval, Task Evaluator, and Truth Auditor readiness consume PECE.")
        if legacy_missing > 0:
            reasons.append(
                f"{legacy_missing} legacy evaluation record(s) still lack provenance."
            )
        if int(task_conf.get("untrusted_evaluation_count") or 0) > 0:
            reasons.append("Some selected task evaluations remain untrusted.")
        if int(truth_conf.get("untrusted_critical_claim_count") or 0) > 0:
            reasons.append("Unresolved critical truth-audit claims remain.")
    elif golden_consumes or task_consumes or truth_consumes:
        classification = "partial"
        observed = "blocking_gate" if blockers else "not_connected"
        connected = []
        if golden_consumes:
            connected.append("Golden Eval")
        if task_consumes:
            connected.append("Task Evaluator")
        if truth_consumes:
            connected.append("Truth Auditor")
        reasons.append(f"PECE consumed by: {', '.join(connected)}.")
        missing_paths = []
        if not golden_consumes:
            missing_paths.append("Golden Eval")
        if not task_consumes:
            missing_paths.append("Task Evaluator")
        if not truth_consumes:
            missing_paths.append("Truth Auditor")
        if missing_paths:
            reasons.append(f"Not yet connected: {', '.join(missing_paths)}.")
        if legacy_missing > 0:
            reasons.append(
                f"{legacy_missing} legacy evaluation record(s) still lack provenance."
            )
    elif evidence_count > 0:
        classification = "partial"
        observed = "not_connected"
        if legacy_missing > 0:
            reasons.append(
                f"Authoritative evidence exists for new evaluations; {legacy_missing} legacy record(s) lack provenance."
            )
        else:
            reasons.append(
                "Authoritative confidence evidence persisted; not yet wired into all readiness gates."
            )
    else:
        classification = "missing"
        observed = "not_connected"
        reasons.append("No structured evaluation confidence evidence.")

    return _signal_item(
        signal="provider_evaluator_confidence",
        classification=classification,
        intended_role=intended,
        observed_role=observed,
        source=source,
        readiness_field=(
            "provider_evaluator_confidence.all_paths"
            if all_paths
            else (
                "golden_eval.confidence.decision"
                if golden_consumes
                else None
            )
        ),
        readiness_value=(
            "integrated"
            if all_paths
            else (golden_confidence.get("decision") if golden_consumes else None)
        ),
        blockers=blockers,
        requirements=requirements,
        provenance_present=persisted,
        fresh=None,
        reasons=reasons,
    )


def _signal_item(
    *,
    signal: str,
    classification: str,
    intended_role: str,
    observed_role: str,
    source: dict[str, Any],
    readiness_field: str | None,
    readiness_value: Any,
    blockers: list[str],
    requirements: list[str],
    provenance_present: bool,
    fresh: bool | None,
    reasons: list[str],
) -> dict[str, Any]:
    return {
        "signal": signal,
        "classification": classification,
        "intended_role": intended_role,
        "observed_role": observed_role,
        "source": {
            "service": source.get("service"),
            "available": bool(source.get("available")),
            "table_or_graph": source.get("table_or_graph"),
            "record_ids": list(source.get("record_ids") or [])[:10],
            "aggregation_id": source.get("aggregation_id"),
            "value": source.get("value"),
            "generated_at": source.get("generated_at"),
            "freshness_window_days": source.get("freshness_window_days"),
            "authoritative": bool(source.get("authoritative", True)),
        },
        "readiness_input": {
            "field": readiness_field,
            "value": readiness_value,
            "blocker_references": blockers[:5],
            "requirement_references": requirements[:5],
        },
        "provenance_present": provenance_present,
        "fresh": fresh,
        "reasons": reasons[:6],
        "mutation_allowed": False,
    }


def _count_by_classification(signals: list[dict[str, Any]], label: str) -> int:
    return sum(1 for item in signals if item["classification"] == label)


def _required_signals_for_stage(stage: str) -> frozenset[str]:
    return _STAGE_REQUIRED_SIGNALS.get(stage, frozenset())


def _pick_recommended_integration(
    signals: list[dict[str, Any]],
    *,
    current_stage: str,
) -> tuple[str | None, str | None]:
    required = _required_signals_for_stage(current_stage)
    priority = (
        ("missing", "blocking_gate"),
        ("inconsistent", "required_gate"),
        ("untrusted", "required_gate"),
        ("stale", "required_gate"),
        ("partial", "supporting_signal"),
        ("missing", "required_gate"),
        ("partial", "required_gate"),
    )
    for classification, role in priority:
        for item in signals:
            if item["classification"] != classification:
                continue
            if item["signal"] not in required and classification in {"missing", "inconsistent", "untrusted", "stale"}:
                if item["signal"] not in {"brain_health", "golden_eval"}:
                    continue
            if item["intended_role"] == role or item["observed_role"] in {role, "not_connected"}:
                signal = item["signal"]
                reason = item["reasons"][0] if item["reasons"] else f"{signal} needs governed integration."
                return signal, reason
    for item in signals:
        if item["classification"] in {"missing", "partial"} and item["signal"] == "brain_health":
            return "brain_health", (
                "A current Brain Health result exists, but evolution readiness "
                "does not consume it or expose provenance."
            )
    return None, None


def _overall_audit_status(
    signals: list[dict[str, Any]],
    *,
    current_stage: str,
    readiness: dict[str, Any],
) -> str:
    required = _required_signals_for_stage(current_stage)
    if any(item["classification"] == "unavailable" for item in signals):
        if any(item["classification"] in {"missing", "inconsistent"} for item in signals if item["signal"] in required):
            return "limited"
    for item in signals:
        if item["signal"] in required and item["classification"] in {"missing", "inconsistent"}:
            if item["intended_role"] in {"required_gate", "blocking_gate"}:
                return "blocked"
    if any(item["classification"] == "missing" for item in signals if item["signal"] in required):
        return "missing_signal"
    if any(item["classification"] in {"partial", "stale", "untrusted"} for item in signals if item["signal"] in required):
        return "degraded"
    if any(item["classification"] in {"partial", "stale"} for item in signals):
        return "watch"
    if str(readiness.get("readiness_label")) == "blocked":
        return "degraded"
    integrated_required = [
        item for item in signals
        if item["signal"] in required and item["classification"] == "integrated"
    ]
    if required and len(integrated_required) == len(required):
        return "healthy"
    if not required:
        return "healthy"
    return "degraded"


def _critical_gaps(signals: list[dict[str, Any]], *, current_stage: str) -> list[str]:
    gaps: list[str] = []
    required = _required_signals_for_stage(current_stage)
    for item in signals:
        signal = item["signal"]
        if item["classification"] in {"missing", "not_applicable"} and signal in {"brain_health", "golden_eval"}:
            if item["observed_role"] == "not_connected":
                gaps.append(
                    f"Evolution readiness does not consume current {signal.replace('_', ' ')}."
                )
        if signal in required and item["classification"] in {"missing", "inconsistent", "untrusted"}:
            gaps.append(
                f"Required signal {signal} is {item['classification']} for stage {current_stage}."
            )
        if signal == "xp_level" and item["classification"] == "inconsistent":
            gaps.append("High XP may incorrectly bypass missing quality evidence.")
    return gaps[:8]


def _audit_id(
    *,
    current_stage: str,
    target_stage: str | None,
    readiness_id: str,
    signal_identities: dict[str, str],
) -> str:
    digest = _stable_digest(
        {
            "current_stage": current_stage,
            "target_stage": target_stage,
            "readiness_id": readiness_id,
            "signals": signal_identities,
        }
    )
    return f"esia_{digest}"


def build_evolution_signal_integration_audit(
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection,
    agent_id: str,
    *,
    target_stage: str | None = None,
    signal_filter: str | None = None,
    classification_filter: str | None = None,
) -> dict[str, Any]:
    """Read-only audit — never mutates readiness, XP, evolution, or avatar state."""
    agent = sqlite.execute(
        "SELECT id, level, total_xp, evolution_stage, created_at FROM agents WHERE id = ?",
        (agent_id,),
    ).fetchone()
    if agent is None:
        raise ValueError(f"agent not found: {agent_id}")

    readiness_before = evaluate_evolution_readiness(sqlite, kuzu_conn, agent_id)
    current_stage = str(readiness_before["current_stage"])
    effective_target = target_stage or readiness_before.get("candidate_next_stage")
    if isinstance(effective_target, str):
        effective_target = effective_target
    else:
        effective_target = None

    evidence = collect_evolution_evidence(
        sqlite,
        kuzu_conn,
        agent_id,
        created_at=str(agent["created_at"]),
        level=int(agent["level"]),
        total_xp=int(agent["total_xp"]),
        evolution_stage=current_stage,
    )

    sources = {
        "brain_health": _collect_brain_health_source(sqlite, kuzu_conn, agent_id),
        "golden_eval": _collect_golden_eval_source(sqlite),
        "domain_badge": _collect_badge_source(readiness_before),
        "hallucination_truth_audit": _collect_truth_audit_source(sqlite, agent_id),
        "task_performance": _collect_task_performance_source(sqlite, agent_id, evidence),
        "skill_mastery": _collect_mastery_source(sqlite, evidence),
        "xp_level": _collect_xp_source(
            sqlite, agent_id, agent_row=agent, evidence=evidence
        ),
        "provider_evaluator_confidence": _collect_evaluator_confidence_source(
            sqlite, agent_id
        ),
    }

    signal_items = [
        audit_brain_health(readiness_before, sources["brain_health"], current_stage=current_stage),
        audit_golden_eval(readiness_before, sources["golden_eval"]),
        audit_domain_badge(readiness_before, sources["domain_badge"]),
        audit_hallucination_truth(readiness_before, sources["hallucination_truth_audit"]),
        audit_task_performance(readiness_before, sources["task_performance"]),
        audit_skill_mastery(readiness_before, sources["skill_mastery"]),
        audit_xp_level(readiness_before, sources["xp_level"]),
        audit_provider_evaluator_confidence(
            readiness_before, sources["provider_evaluator_confidence"]
        ),
    ][:MAX_SIGNALS]

    if signal_filter:
        signal_items = [item for item in signal_items if item["signal"] == signal_filter]
    if classification_filter:
        signal_items = [
            item for item in signal_items if item["classification"] == classification_filter
        ]

    readiness_id = readiness_snapshot_id(readiness_before)
    signal_identities = {name: str(sources[name].get("identity") or "") for name in SIGNAL_NAMES}
    audit_id = _audit_id(
        current_stage=current_stage,
        target_stage=effective_target,
        readiness_id=readiness_id,
        signal_identities=signal_identities,
    )

    recommended, recommended_reason = _pick_recommended_integration(
        signal_items, current_stage=current_stage
    )
    critical_gaps = _critical_gaps(signal_items, current_stage=current_stage)
    overall = _overall_audit_status(
        signal_items, current_stage=current_stage, readiness=readiness_before
    )

    readiness_after = evaluate_evolution_readiness(sqlite, kuzu_conn, agent_id)
    if readiness_snapshot_id(readiness_after) != readiness_id:
        overall = "inconsistent"
        critical_gaps = critical_gaps + [
            "Audit execution changed evolution readiness output (forbidden)."
        ]

    gate = _STAGE_GATES.get(current_stage) or {}

    return {
        "audit_id": audit_id,
        "readiness_snapshot_id": readiness_id,
        "current_stage": current_stage,
        "target_stage": effective_target,
        "overall_status": overall,
        "readiness_decision": str(readiness_before.get("readiness_label")),
        "signals": signal_items,
        "integrated_count": _count_by_classification(signal_items, "integrated"),
        "partial_count": _count_by_classification(signal_items, "partial"),
        "missing_count": _count_by_classification(signal_items, "missing"),
        "stale_count": _count_by_classification(signal_items, "stale"),
        "inconsistent_count": _count_by_classification(signal_items, "inconsistent"),
        "critical_gaps": critical_gaps,
        "recommended_next_integration": recommended,
        "recommended_next_integration_reason": recommended_reason,
        "execution_supported": False,
        "bounds": {
            "max_signals": MAX_SIGNALS,
            "golden_eval_freshness_days": GOLDEN_EVAL_FRESHNESS_DAYS,
            "stage_gate_min_xp": int(gate.get("min_xp", 0)),
        },
        "inspection_note": (
            "Read-only Evolution Signal Integration audit. Compares authoritative "
            "subsystem evidence with evolution readiness inputs. No evolution, XP, "
            "badge, skill, avatar, or provider mutation."
        ),
    }
