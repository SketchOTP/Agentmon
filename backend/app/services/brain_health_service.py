"""Read-only Brain Health aggregation from SQLite, Kuzu, and existing services (D-073)."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta
from typing import Any

import kuzu

from app.schemas.moves import MoveSkillUsage
from app.services.dedupe_link_influence_service import (
    build_dedupe_link_health_from_readiness,
    load_readiness_for_influence,
)
from app.services.skill_archive_outcome_review_service import (
    build_archive_outcome_health_from_reviews,
    build_skill_archive_outcome_reviews,
)
from app.services.move_readiness_service import compute_move_readiness
from app.services.search_service import get_search_mode
from app.services.skill_usage_service import aggregate_usage_for_skills
from app.services.xp_service import replay_agent_xp_from_ledger

XP_LEDGER_APPEND_ONLY_TRIGGERS = ("prevent_xp_ledger_update", "prevent_xp_ledger_delete")

RECENT_DAYS = 7
STALE_UNKNOWN_DAYS = 30
DORMANT_SKILL_STATUSES = ("active", "probation", "mastered")
IRRELEVANT_MIN_USAGE = 3
IRRELEVANT_RATIO_THRESHOLD = 0.5
MAX_KUZU_COUNT = 10_000


def _metric(
    value: int | float | bool | str | None,
    *,
    status: str = "healthy",
    reason: str | None = None,
) -> dict[str, Any]:
    return {"value": value, "status": status, "reason": reason}


def _missing(name: str) -> dict[str, Any]:
    return {
        "value": None,
        "status": "missing_signal",
        "reason": f"{name} not implemented",
    }


def _limited(reason: str) -> dict[str, Any]:
    return {"value": None, "status": "limited", "reason": reason}


def _utc_cutoff_iso(days: int) -> str:
    return (datetime.now(UTC) - timedelta(days=days)).isoformat()


def _category_status(*statuses: str) -> str:
    priority = ("blocked", "degraded", "watch", "healthy", "missing_signal", "limited")
    for label in priority:
        if label in statuses:
            return label
    return "healthy"


def _kuzu_count(connection: kuzu.Connection, query: str, params: dict[str, Any] | None = None) -> int | None:
    try:
        result = connection.execute(query, params or {})
        if result.has_next():
            return int(result.get_next()[0])
    except Exception:
        return None
    return 0


def _xp_ledger_trigger_names(sqlite: sqlite3.Connection) -> set[str]:
    return {
        str(row[0])
        for row in sqlite.execute(
            "SELECT name FROM sqlite_master WHERE type='trigger' AND tbl_name='xp_ledger'"
        )
    }


def _append_only_trigger_present(sqlite: sqlite3.Connection) -> dict[str, Any]:
    triggers = _xp_ledger_trigger_names(sqlite)
    present = all(name in triggers for name in XP_LEDGER_APPEND_ONLY_TRIGGERS)
    return _metric(
        present,
        status="healthy" if present else "blocked",
        reason=None if present else "xp_ledger append-only triggers missing",
    )


def _build_sqlite_health(sqlite: sqlite3.Connection, agent_id: str) -> dict[str, Any]:
    total_xp = sqlite.execute("SELECT COUNT(*) AS n FROM xp_ledger").fetchone()
    xp_count = int(total_xp["n"]) if total_xp else 0

    cutoff = _utc_cutoff_iso(RECENT_DAYS)
    recent_row = sqlite.execute(
        "SELECT COUNT(*) AS n FROM xp_ledger WHERE created_at >= ?",
        (cutoff,),
    ).fetchone()
    recent_xp = int(recent_row["n"]) if recent_row else 0

    orphan_row = sqlite.execute(
        """
        SELECT COUNT(*) AS n FROM task_attempts ta
        WHERE NOT EXISTS (SELECT 1 FROM tasks t WHERE t.id = ta.task_id)
        """
    ).fetchone()
    orphan_attempts = int(orphan_row["n"]) if orphan_row else 0

    tasks_no_attempt_row = sqlite.execute(
        """
        SELECT COUNT(*) AS n FROM tasks t
        WHERE NOT EXISTS (SELECT 1 FROM task_attempts ta WHERE ta.task_id = t.id)
        """
    ).fetchone()
    tasks_no_attempts = int(tasks_no_attempt_row["n"]) if tasks_no_attempt_row else 0

    no_eval_row = sqlite.execute(
        """
        SELECT COUNT(*) AS n FROM task_attempts ta
        WHERE NOT EXISTS (
            SELECT 1 FROM evaluations e WHERE e.task_attempt_id = ta.id
        )
        """
    ).fetchone()
    no_eval = int(no_eval_row["n"]) if no_eval_row else 0

    no_truth_row = sqlite.execute(
        """
        SELECT COUNT(*) AS n FROM task_attempts ta
        WHERE NOT EXISTS (
            SELECT 1 FROM truth_audits tr WHERE tr.task_attempt_id = ta.id
        )
        """
    ).fetchone()
    no_truth = int(no_truth_row["n"]) if no_truth_row else 0

    projection_available = False
    try:
        rows = sqlite.execute(
            "SELECT xp_delta FROM xp_ledger WHERE agent_id = ? ORDER BY created_at ASC, id ASC",
            (agent_id,),
        ).fetchall()
        replay_agent_xp_from_ledger([int(row["xp_delta"]) for row in rows])
        projection_available = True
    except Exception:
        projection_available = False

    append_only = _append_only_trigger_present(sqlite)
    statuses = [append_only["status"]]
    if orphan_attempts > 0:
        statuses.append("watch")
    if no_eval > 0 or no_truth > 0:
        statuses.append("watch")

    return {
        "status": _category_status(*statuses),
        "xp_ledger_event_count": _metric(xp_count),
        "recent_xp_event_count": _metric(recent_xp),
        "append_only_trigger_present": append_only,
        "orphan_task_attempt_count": _metric(
            orphan_attempts,
            status="watch" if orphan_attempts > 0 else "healthy",
        ),
        "tasks_without_attempts_count": _metric(
            tasks_no_attempts,
            status="watch" if tasks_no_attempts > 0 else "healthy",
        ),
        "attempts_without_evaluation_count": _metric(
            no_eval,
            status="watch" if no_eval > 0 else "healthy",
        ),
        "attempts_without_truth_audit_count": _metric(
            no_truth,
            status="watch" if no_truth > 0 else "healthy",
        ),
        "agent_growth_projection_available": _metric(
            projection_available,
            status="healthy" if projection_available else "degraded",
        ),
    }


def _build_kuzu_health(
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection,
    agent_id: str,
) -> tuple[dict[str, Any], list[str]]:
    warnings: list[str] = []
    kuzu_available = False
    agent_present = False

    try:
        probe = _kuzu_count(kuzu_conn, "MATCH (a:Agent {id: $agent_id}) RETURN COUNT(a)", {"agent_id": agent_id})
        kuzu_available = probe is not None
        agent_present = bool(probe)
    except Exception:
        kuzu_available = False

    if not kuzu_available:
        limited = _limited("Kuzu unavailable or query failed")
        return {
            "status": "degraded",
            "kuzu_available": _metric(False, status="degraded", reason="Kuzu query failed"),
            "agent_node_present": limited,
            "recent_task_nodes_count": limited,
            "recent_xp_nodes_count": limited,
            "task_attempt_nodes_count": limited,
            "known_sync_warnings": ["Kuzu unavailable"],
            "sqlite_kuzu_task_count_delta": limited,
            "sqlite_kuzu_xp_count_delta": limited,
        }, warnings

    if not agent_present:
        warnings.append("Agent node missing in Kuzu")

    recent_cutoff = _utc_cutoff_iso(RECENT_DAYS)
    task_nodes = _kuzu_count(
        kuzu_conn,
        """
        MATCH (t:Task)
        WHERE t.created_at >= $cutoff
        RETURN COUNT(t)
        """,
        {"cutoff": recent_cutoff},
    )
    xp_nodes = _kuzu_count(
        kuzu_conn,
        """
        MATCH (x:XPEvent)
        WHERE x.created_at >= $cutoff
        RETURN COUNT(x)
        """,
        {"cutoff": recent_cutoff},
    )
    attempt_nodes = _kuzu_count(kuzu_conn, "MATCH (ta:TaskAttempt) RETURN COUNT(ta)")

    sqlite_tasks = int(
        sqlite.execute("SELECT COUNT(*) AS n FROM tasks").fetchone()["n"]
    )
    sqlite_xp = int(
        sqlite.execute("SELECT COUNT(*) AS n FROM xp_ledger").fetchone()["n"]
    )
    kuzu_tasks = _kuzu_count(kuzu_conn, "MATCH (t:Task) RETURN COUNT(t)")
    kuzu_xp = _kuzu_count(kuzu_conn, "MATCH (x:XPEvent) RETURN COUNT(x)")

    task_delta_metric: dict[str, Any]
    xp_delta_metric: dict[str, Any]
    if kuzu_tasks is None or kuzu_xp is None:
        task_delta_metric = _limited("task count parity not verified")
        xp_delta_metric = _limited("xp count parity not verified")
    else:
        task_delta = sqlite_tasks - kuzu_tasks
        xp_delta = sqlite_xp - kuzu_xp
        if task_delta != 0:
            warnings.append(f"SQLite/Kuzu task count delta: {task_delta}")
        if xp_delta != 0:
            warnings.append(f"SQLite/Kuzu XP count delta: {xp_delta}")
        task_delta_metric = _metric(
            task_delta,
            status="healthy" if task_delta == 0 else "watch",
        )
        xp_delta_metric = _metric(
            xp_delta,
            status="healthy" if xp_delta == 0 else "watch",
        )

    statuses = ["healthy"]
    if not agent_present:
        statuses.append("watch")
    if warnings:
        statuses.append("watch")

    return {
        "status": _category_status(*statuses),
        "kuzu_available": _metric(True),
        "agent_node_present": _metric(agent_present, status="healthy" if agent_present else "watch"),
        "recent_task_nodes_count": _metric(task_nodes if task_nodes is not None else None),
        "recent_xp_nodes_count": _metric(xp_nodes if xp_nodes is not None else None),
        "task_attempt_nodes_count": _metric(attempt_nodes if attempt_nodes is not None else None),
        "known_sync_warnings": warnings,
        "sqlite_kuzu_task_count_delta": task_delta_metric,
        "sqlite_kuzu_xp_count_delta": xp_delta_metric,
    }, warnings


def _build_sync_health(kuzu_health: dict[str, Any]) -> dict[str, Any]:
    return {
        "status": kuzu_health["status"],
        "known_sync_warnings": list(kuzu_health.get("known_sync_warnings") or []),
        "sqlite_kuzu_task_count_delta": kuzu_health["sqlite_kuzu_task_count_delta"],
        "sqlite_kuzu_xp_count_delta": kuzu_health["sqlite_kuzu_xp_count_delta"],
    }


def _high_irrelevant_count(sqlite: sqlite3.Connection) -> int:
    rows = sqlite.execute(
        """
        SELECT
            s.id,
            COUNT(*) AS usage_count,
            COALESCE(SUM(su.irrelevant), 0) AS irrelevant_count
        FROM skills s
        JOIN skill_usage su ON su.skill_id = s.id
        WHERE s.status IN ('active', 'probation', 'mastered')
        GROUP BY s.id
        HAVING COUNT(*) >= ?
        """,
        (IRRELEVANT_MIN_USAGE,),
    ).fetchall()
    count = 0
    for row in rows:
        usage_count = int(row["usage_count"])
        irrelevant_count = int(row["irrelevant_count"])
        if usage_count > 0 and irrelevant_count / usage_count >= IRRELEVANT_RATIO_THRESHOLD:
            count += 1
    return count


def _duplicate_risk_count(sqlite: sqlite3.Connection) -> int:
    from app.services.evolution_readiness_service import _duplicate_risk_signal_count

    return _duplicate_risk_signal_count(sqlite)


def _stale_or_dormant_count(sqlite: sqlite3.Connection) -> int:
    rows = sqlite.execute(
        f"""
        SELECT id FROM skills
        WHERE status IN ({",".join("?" for _ in DORMANT_SKILL_STATUSES)})
        """,
        DORMANT_SKILL_STATUSES,
    ).fetchall()
    if not rows:
        return 0
    skill_ids = [str(row["id"]) for row in rows]
    usage_stats = aggregate_usage_for_skills(sqlite, skill_ids)
    dormant = 0
    for skill_id in skill_ids:
        stats = usage_stats.get(skill_id, {})
        usage = MoveSkillUsage(
            usage_count=int(stats.get("usage_count", 0)),
            helped_count=int(stats.get("helped_count", 0)),
            hurt_count=int(stats.get("hurt_count", 0)),
            irrelevant_count=int(stats.get("irrelevant_count", 0)),
            last_used_at=stats.get("last_used_at"),
        )
        if compute_move_readiness(usage).label == "dormant":
            dormant += 1
    return dormant


def _build_skill_health(sqlite: sqlite3.Connection) -> dict[str, Any]:
    rows = sqlite.execute(
        """
        SELECT status, COUNT(*) AS n
        FROM skills
        GROUP BY status
        """
    ).fetchall()
    counts: dict[str, int] = {}
    for row in rows:
        counts[str(row["status"])] = int(row["n"])

    total = sum(counts.values())
    harmful_row = sqlite.execute(
        """
        SELECT COUNT(*) AS n FROM skills
        WHERE status = 'rejected' AND failure_count > 0
        """
    ).fetchone()
    harmful = int(harmful_row["n"]) if harmful_row else 0
    high_irrelevant = _high_irrelevant_count(sqlite)
    duplicate_risk = _duplicate_risk_count(sqlite)
    dormant = _stale_or_dormant_count(sqlite)

    statuses = ["healthy"]
    if harmful > 0:
        statuses.append("watch")
    if high_irrelevant > 0:
        statuses.append("watch")
    if duplicate_risk > 0:
        statuses.append("watch")

    return {
        "status": _category_status(*statuses),
        "total_moves": _metric(total),
        "proposed_count": _metric(counts.get("proposed", 0) + counts.get("candidate", 0)),
        "probation_count": _metric(counts.get("probation", 0)),
        "active_count": _metric(counts.get("active", 0)),
        "mastered_count": _metric(counts.get("mastered", 0)),
        "rejected_count": _metric(counts.get("rejected", 0)),
        "harmful_count": _metric(harmful, status="watch" if harmful > 0 else "healthy"),
        "high_irrelevant_usage_count": _metric(
            high_irrelevant,
            status="watch" if high_irrelevant > 0 else "healthy",
        ),
        "duplicate_risk_count": _metric(
            duplicate_risk,
            status="watch" if duplicate_risk > 0 else "healthy",
        ),
        "stale_or_dormant_count": _metric(
            dormant,
            status="watch" if dormant > 0 else "healthy",
        ),
    }


def _build_unknown_knowledge_health(
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection,
) -> dict[str, Any]:
    missing_signals: list[str] = []

    open_row = sqlite.execute(
        """
        SELECT COUNT(*) AS n FROM unknowns
        WHERE status IN ('queued', 'researching', 'failed')
        """
    ).fetchone()
    open_count = int(open_row["n"]) if open_row else 0

    resolved_row = sqlite.execute(
        "SELECT COUNT(*) AS n FROM unknowns WHERE status = 'resolved'"
    ).fetchone()
    resolved_count = int(resolved_row["n"]) if resolved_row else 0

    stale_cutoff = _utc_cutoff_iso(STALE_UNKNOWN_DAYS)
    stale_row = sqlite.execute(
        """
        SELECT COUNT(*) AS n FROM unknowns
        WHERE status IN ('queued', 'researching', 'failed')
          AND updated_at != ''
          AND updated_at < ?
        """,
        (stale_cutoff,),
    ).fetchone()
    stale_count = int(stale_row["n"]) if stale_row else 0

    pending_row = sqlite.execute(
        """
        SELECT COUNT(*) AS n FROM unknowns
        WHERE status IN ('queued', 'researching')
        """
    ).fetchone()
    pending_count = int(pending_row["n"]) if pending_row else 0

    claim_count = _kuzu_count(kuzu_conn, "MATCH (k:KnowledgeClaim) RETURN COUNT(k)")
    if claim_count is None:
        knowledge_metric = _limited("KnowledgeClaim count unavailable")
        missing_signals.append("knowledge_claim_count")
    else:
        knowledge_metric = _metric(claim_count)

    conflict_metric = _missing("conflict_count")
    missing_signals.append("conflict_count")

    statuses = ["healthy"]
    if stale_count > 0:
        statuses.append("watch")
    if open_count > 5:
        statuses.append("watch")

    return {
        "status": _category_status(*statuses),
        "open_unknown_count": _metric(open_count),
        "resolved_unknown_count": _metric(resolved_count),
        "stale_unknown_count": _metric(
            stale_count,
            status="watch" if stale_count > 0 else "healthy",
        ),
        "research_pending_count": _metric(pending_count),
        "knowledge_claim_count": knowledge_metric,
        "conflict_count": conflict_metric,
        "missing_signal": missing_signals,
    }


def _build_embedding_health(
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection,
) -> dict[str, Any]:
    missing_signals: list[str] = []

    provider_row = sqlite.execute(
        """
        SELECT id, is_active, default_model FROM provider_configs
        WHERE provider_role = 'embedding'
        ORDER BY created_at ASC
        LIMIT 1
        """
    ).fetchone()
    configured = provider_row is not None

    search_mode = get_search_mode(sqlite)
    provider_status = search_mode.get("mode")
    if search_mode.get("reason"):
        provider_status = f"{provider_status} ({search_mode['reason']})"

    embedded_count = 0
    mismatch = False
    models_seen: set[str] = set()
    for label in ("Skill", "KnowledgeClaim"):
        count = _kuzu_count(
            kuzu_conn,
            f"MATCH (n:{label}) WHERE n.embedding_dim > 0 RETURN COUNT(n)",
        )
        if count is not None:
            embedded_count += count
        try:
            model_rows = kuzu_conn.execute(
                f"""
                MATCH (n:{label})
                WHERE n.embedding_model IS NOT NULL AND n.embedding_model <> ''
                RETURN DISTINCT n.embedding_model
                LIMIT 20
                """
            )
            while model_rows.has_next():
                model = str(model_rows.get_next()[0])
                models_seen.add(model)
        except Exception:
            pass
    if len(models_seen) > 1:
        mismatch = True

    stale_metric = _missing("stale_embedding_count")
    failed_metric = _missing("failed_embedding_count")
    missing_signals.extend(["stale_embedding_count", "failed_embedding_count"])

    statuses = ["healthy"]
    if not configured:
        statuses.append("watch")
    if search_mode.get("mode") == "keyword_only":
        statuses.append("watch")
    if mismatch:
        statuses.append("watch")

    return {
        "status": _category_status(*statuses),
        "embedding_provider_configured": _metric(
            configured,
            status="healthy" if configured else "watch",
        ),
        "embedding_provider_status": _metric(str(provider_status or "unknown")),
        "embedded_node_count": _metric(embedded_count),
        "stale_embedding_count": stale_metric,
        "failed_embedding_count": failed_metric,
        "embedding_model_mismatch_detected": _metric(
            mismatch,
            status="watch" if mismatch else "healthy",
        ),
        "missing_signal": missing_signals,
    }


def _build_audit_health(sqlite: sqlite3.Connection) -> dict[str, Any]:
    total_row = sqlite.execute("SELECT COUNT(*) AS n FROM audit_log").fetchone()
    total = int(total_row["n"]) if total_row else 0

    cutoff = _utc_cutoff_iso(RECENT_DAYS)
    failure_row = sqlite.execute(
        """
        SELECT COUNT(*) AS n FROM audit_log
        WHERE outcome = 'failure' AND created_at >= ?
        """,
        (cutoff,),
    ).fetchone()
    failures = int(failure_row["n"]) if failure_row else 0

    attempts_row = sqlite.execute("SELECT COUNT(*) AS n FROM task_attempts").fetchone()
    attempts = int(attempts_row["n"]) if attempts_row else 0
    truth_row = sqlite.execute("SELECT COUNT(*) AS n FROM truth_audits").fetchone()
    truth_count = int(truth_row["n"]) if truth_row else 0
    coverage = round(truth_count / attempts, 4) if attempts > 0 else 0.0

    statuses = ["healthy"]
    if failures > 0:
        statuses.append("watch")
    if attempts > 0 and coverage < 0.5:
        statuses.append("watch")

    return {
        "status": _category_status(*statuses),
        "audit_log_event_count": _metric(total),
        "recent_audit_failure_count": _metric(
            failures,
            status="watch" if failures > 0 else "healthy",
        ),
        "truth_audit_coverage_rate": _metric(
            coverage,
            status="watch" if attempts > 0 and coverage < 0.5 else "healthy",
        ),
    }


def _build_learning_health(sqlite: sqlite3.Connection) -> dict[str, Any]:
    from app.services.post_battle_learning_service import _CYCLE_ACTION

    total_row = sqlite.execute(
        "SELECT COUNT(*) AS n FROM audit_log WHERE action = ?",
        (_CYCLE_ACTION,),
    ).fetchone()
    total = int(total_row["n"]) if total_row else 0

    failure_row = sqlite.execute(
        """
        SELECT COUNT(*) AS n FROM audit_log
        WHERE action = ? AND outcome = 'failure'
        """,
        (_CYCLE_ACTION,),
    ).fetchone()
    failures = int(failure_row["n"]) if failure_row else 0

    cutoff = _utc_cutoff_iso(RECENT_DAYS)
    recent_failure_row = sqlite.execute(
        """
        SELECT COUNT(*) AS n FROM audit_log
        WHERE action = ? AND outcome = 'failure' AND created_at >= ?
        """,
        (_CYCLE_ACTION, cutoff),
    ).fetchone()
    recent_failures = int(recent_failure_row["n"]) if recent_failure_row else 0

    statuses = ["healthy"]
    if failures > 0:
        statuses.append("watch")
    if recent_failures > 0:
        statuses.append("watch")

    return {
        "status": _category_status(*statuses),
        "learning_cycle_count": _metric(total),
        "learning_cycle_failure_count": _metric(
            failures,
            status="watch" if failures > 0 else "healthy",
        ),
        "recent_learning_failure_count": _metric(
            recent_failures,
            status="watch" if recent_failures > 0 else "healthy",
        ),
    }


def _build_evaluation_confidence_health(sqlite: sqlite3.Connection) -> dict[str, Any]:
    from app.services.provider_evaluator_confidence_evidence_service import (
        ProviderEvaluatorConfidenceEvidenceService,
    )

    summary = ProviderEvaluatorConfidenceEvidenceService(sqlite).build_summary()
    missing = int(summary.get("evaluations_missing_confidence_count") or 0)
    untrusted = int(summary.get("untrusted_evaluation_count") or 0)
    invalid = int(summary.get("invalid_structured_evaluation_count") or 0)
    legacy = int(summary.get("legacy_evaluation_missing_evidence_count") or 0)
    golden_missing = int(summary.get("golden_eval_runs_missing_confidence_count") or 0)

    status = "healthy"
    if untrusted > 0 or invalid > 0:
        status = "watch"
    if missing > 0 and legacy > 0:
        status = "watch"

    return {
        "status": status,
        "evaluation_evidence_count": _metric(summary.get("evaluation_evidence_count", 0)),
        "evaluations_missing_confidence_count": _metric(missing, status="watch" if missing else "healthy"),
        "untrusted_evaluation_count": _metric(untrusted, status="watch" if untrusted else "healthy"),
        "invalid_structured_evaluation_count": _metric(invalid, status="watch" if invalid else "healthy"),
        "legacy_evaluation_missing_evidence_count": _metric(legacy, status="watch" if legacy else "healthy"),
        "golden_eval_runs_missing_confidence_count": _metric(
            golden_missing, status="watch" if golden_missing else "healthy"
        ),
        "task_evaluations_selected": _metric(summary.get("task_evaluations_selected", 0)),
        "task_evaluations_with_confidence_evidence": _metric(
            summary.get("task_evaluations_with_confidence_evidence", 0)
        ),
        "trusted_task_evaluation_coverage_ratio": _metric(
            summary.get("trusted_task_evaluation_coverage_ratio", 0.0)
        ),
        "truth_audits_selected": _metric(summary.get("truth_audits_selected", 0)),
        "truth_audits_with_confidence_evidence": _metric(
            summary.get("truth_audits_with_confidence_evidence", 0)
        ),
        "trusted_truth_audit_coverage_ratio": _metric(
            summary.get("trusted_truth_audit_coverage_ratio", 0.0)
        ),
        "untrusted_critical_truth_claims": _metric(
            summary.get("untrusted_critical_truth_claims", 0),
            status="watch" if int(summary.get("untrusted_critical_truth_claims") or 0) > 0 else "healthy",
        ),
    }


def _derive_risks(
    *,
    sqlite_health: dict[str, Any],
    kuzu_health: dict[str, Any],
    skill_health: dict[str, Any],
    unknown_health: dict[str, Any],
    embedding_health: dict[str, Any],
    audit_health: dict[str, Any],
    learning_health: dict[str, Any],
    dedupe_link_health: dict[str, Any] | None = None,
    archive_outcome_health: dict[str, Any] | None = None,
    evaluation_confidence_health: dict[str, Any] | None = None,
    golden_eval_gate: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    risks: list[dict[str, Any]] = []

    if sqlite_health["append_only_trigger_present"]["value"] is False:
        risks.append(
            {
                "kind": "sqlite_append_only",
                "label": "XP ledger append-only triggers missing",
                "detail": "Ledger immutability may not be enforced.",
                "severity": "blocked",
            }
        )

    for warning in kuzu_health.get("known_sync_warnings") or []:
        risks.append(
            {
                "kind": "sync_warning",
                "label": "Graph sync warning",
                "detail": warning,
                "severity": "watch",
            }
        )

    if int(skill_health["harmful_count"]["value"] or 0) > 0:
        risks.append(
            {
                "kind": "harmful_moves",
                "label": "Harmful rejected moves present",
                "detail": f"{skill_health['harmful_count']['value']} rejected move(s) with failures.",
                "severity": "watch",
            }
        )

    if int(unknown_health["stale_unknown_count"]["value"] or 0) > 0:
        risks.append(
            {
                "kind": "stale_unknowns",
                "label": "Stale open unknowns",
                "detail": f"{unknown_health['stale_unknown_count']['value']} unknown(s) open beyond {STALE_UNKNOWN_DAYS} days.",
                "severity": "watch",
            }
        )

    provider_status_value = str(embedding_health["embedding_provider_status"]["value"] or "")
    if provider_status_value.startswith("keyword_only"):
        risks.append(
            {
                "kind": "embedding_degraded",
                "label": "Semantic search degraded",
                "detail": "Embedding provider offline; keyword-only search mode.",
                "severity": "degraded",
            }
        )

    if int(audit_health["recent_audit_failure_count"]["value"] or 0) > 0:
        risks.append(
            {
                "kind": "audit_failures",
                "label": "Recent audit failures",
                "detail": f"{audit_health['recent_audit_failure_count']['value']} audit failure(s) in last {RECENT_DAYS} days.",
                "severity": "watch",
            }
        )

    if int(learning_health["recent_learning_failure_count"]["value"] or 0) > 0:
        risks.append(
            {
                "kind": "learning_failures",
                "label": "Recent learning cycle failures",
                "detail": f"{learning_health['recent_learning_failure_count']['value']} failure(s) in last {RECENT_DAYS} days.",
                "severity": "watch",
            }
        )

    if dedupe_link_health:
        blocked_count = int(dedupe_link_health.get("blocked_duplicate_link_count", {}).get("value") or 0)
        if blocked_count > 0:
            risks.append(
                {
                    "kind": "duplicate_link_blocked",
                    "label": "Blocked duplicate evidence links",
                    "detail": (
                        f"{blocked_count} governed duplicate link(s) blocked from lifecycle influence. "
                        "Visibility-only readiness influence applied."
                    ),
                    "severity": "blocked",
                }
            )
        for summary in dedupe_link_health.get("duplicate_evidence_risk_summary") or []:
            label = str(summary.get("readiness_label") or "")
            if label not in {"watch", "ready_for_proposal_influence"}:
                continue
            severity = "watch" if label == "watch" else "watch"
            if label == "ready_for_proposal_influence":
                severity = "watch"
            risks.append(
                {
                    "kind": "duplicate_evidence_readiness",
                    "label": f"Duplicate evidence ({summary.get('link_type')})",
                    "detail": str(summary.get("summary") or ""),
                    "severity": severity,
                    "readiness_id": summary.get("readiness_id"),
                    "readiness_label": label,
                }
            )

    if archive_outcome_health:
        inconsistent_count = int(
            archive_outcome_health.get("inconsistent_archive_outcome_count", {}).get("value") or 0
        )
        if inconsistent_count > 0:
            risks.append(
                {
                    "kind": "archive_outcome_integrity",
                    "label": "Inconsistent archive outcomes",
                    "detail": (
                        f"{inconsistent_count} governed archive execution(s) fail integrity review. "
                        "Investigate archive outcome before treating duplicate bloat as reduced."
                    ),
                    "severity": "watch",
                }
            )
        selector_leak = int(
            archive_outcome_health.get("archived_skill_selector_leak_count", {}).get("value") or 0
        )
        if selector_leak > 0:
            risks.append(
                {
                    "kind": "archive_selector_leak",
                    "label": "Archived skills selector leak",
                    "detail": (
                        f"{selector_leak} archived candidate(s) remain selector-eligible "
                        "through existing lifecycle rules."
                    ),
                    "severity": "watch",
                }
            )

    if evaluation_confidence_health:
        missing = int(
            evaluation_confidence_health.get("evaluations_missing_confidence_count", {}).get("value")
            or 0
        )
        if missing > 0:
            risks.append(
                {
                    "kind": "evaluation_confidence_missing",
                    "label": "Evaluations missing confidence evidence",
                    "detail": f"{missing} governed evaluation(s) lack persisted confidence provenance.",
                    "severity": "watch",
                }
            )
        untrusted = int(
            evaluation_confidence_health.get("untrusted_evaluation_count", {}).get("value") or 0
        )
        if untrusted > 0:
            risks.append(
                {
                    "kind": "evaluation_confidence_untrusted",
                    "label": "Untrusted evaluation evidence",
                    "detail": f"{untrusted} evaluation evidence record(s) marked untrusted or missing reliability.",
                    "severity": "watch",
                }
            )

    if golden_eval_gate:
        confidence = golden_eval_gate.get("confidence") or {}
        decision = str(confidence.get("decision") or "")
        run_id = golden_eval_gate.get("selected_run_id")
        risk_map = {
            "missing_evidence": "selected_golden_eval_missing_confidence",
            "legacy_missing": "legacy_golden_eval_missing_confidence",
            "untrusted": "selected_golden_eval_untrusted",
            "invalid_structured_output": "selected_golden_eval_invalid_output",
            "failed_calibration": "selected_golden_eval_failed_calibration",
            "inconsistent_linkage": "selected_golden_eval_inconsistent_linkage",
        }
        if decision in risk_map:
            risks.append(
                {
                    "kind": risk_map[decision],
                    "label": f"Golden Eval confidence: {decision.replace('_', ' ')}",
                    "detail": "; ".join(confidence.get("blocking_reasons") or [])
                    or f"Selected run {run_id} confidence decision is {decision}.",
                    "severity": "watch",
                    "resource_id": run_id,
                }
            )

    return risks[:15]


def _overall_status(
    category_statuses: list[str],
    risks: list[dict[str, Any]],
) -> str:
    if any(status == "blocked" for status in category_statuses):
        return "blocked"
    if any(risk.get("severity") == "blocked" for risk in risks):
        return "blocked"
    if any(status == "degraded" for status in category_statuses):
        return "degraded"
    if any(risk.get("severity") == "degraded" for risk in risks):
        return "degraded"
    if any(status == "watch" for status in category_statuses):
        return "watch"
    if risks:
        return "watch"
    return "healthy"


def _domain_badge_evidence_health_status(evidence: dict[str, Any]) -> str:
    decision = str(evidence.get("decision") or "limited")
    if decision == "not_required":
        return "healthy"
    if evidence.get("satisfied"):
        return "healthy" if decision in {"satisfied", "watch"} else "watch"
    if decision == "blocked_inconsistent":
        return "blocked"
    if decision.startswith("blocked"):
        return "degraded"
    return "watch"


def _domain_badge_visibility_summary(evidence: dict[str, Any] | None) -> dict[str, Any] | None:
    if not evidence:
        return None
    return {
        "active_domain_badge_count": int(evidence.get("active_domain_badge_count") or 0),
        "qualifying_domain_badge_count": int(evidence.get("qualifying_badge_count") or 0),
        "operator_granted_badge_count": int(evidence.get("operator_granted_count") or 0),
        "legacy_badge_count": int(evidence.get("legacy_unknown_count") or 0),
        "stale_badge_count": int(evidence.get("stale_count") or 0),
        "inconsistent_badge_count": int(evidence.get("inconsistent_count") or 0),
        "badges_missing_domain_eval_count": int(
            evidence.get("badges_missing_domain_eval_count") or 0
        ),
        "badges_with_failed_domain_eval_count": int(
            evidence.get("badges_with_failed_domain_eval_count") or 0
        ),
        "badges_missing_pece_count": int(evidence.get("badges_missing_pece_count") or 0),
        "badge_projection_drift_count": int(evidence.get("badge_projection_drift_count") or 0),
        "domain_badge_evidence_health_status": _domain_badge_evidence_health_status(evidence),
    }


def build_brain_health(
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection,
    agent_id: str,
) -> dict[str, Any]:
    """Aggregate bounded Brain Health report — read-only, no mutations."""
    agent_row = sqlite.execute("SELECT id FROM agents WHERE id = ?", (agent_id,)).fetchone()
    if agent_row is None:
        raise ValueError(f"agent {agent_id} not found")

    sqlite_health = _build_sqlite_health(sqlite, agent_id)
    kuzu_health, _ = _build_kuzu_health(sqlite, kuzu_conn, agent_id)
    sync_health = _build_sync_health(kuzu_health)
    skill_health = _build_skill_health(sqlite)
    unknown_knowledge = _build_unknown_knowledge_health(sqlite, kuzu_conn)
    embedding_health = _build_embedding_health(sqlite, kuzu_conn)
    audit_health = _build_audit_health(sqlite)
    learning_health = _build_learning_health(sqlite)

    readiness = load_readiness_for_influence(sqlite, kuzu_conn, agent_id)
    agent_stage_row = sqlite.execute(
        "SELECT evolution_stage FROM agents WHERE id = ?", (agent_id,)
    ).fetchone()
    current_stage = str(agent_stage_row["evolution_stage"]) if agent_stage_row else "Hatchling"
    from app.services.evolution_domain_badge_evidence_service import build_domain_badge_evidence
    from app.services.evolution_golden_eval_gate_service import build_evolution_golden_eval_gate

    golden_eval_gate = build_evolution_golden_eval_gate(sqlite, current_stage=current_stage)
    domain_badge_evidence = build_domain_badge_evidence(
        sqlite,
        kuzu_conn,
        agent_id=agent_id,
        current_stage=current_stage,
    )
    domain_badge_evidence_summary = _domain_badge_visibility_summary(domain_badge_evidence)
    dedupe_link_health = build_dedupe_link_health_from_readiness(readiness)
    archive_reviews = build_skill_archive_outcome_reviews(sqlite, kuzu_conn, agent_id)
    archive_outcome_health = build_archive_outcome_health_from_reviews(archive_reviews)
    evaluation_confidence_health = _build_evaluation_confidence_health(sqlite)
    confidence_summary = {
        key: evaluation_confidence_health[key]["value"]
        for key in (
            "evaluation_evidence_count",
            "evaluations_missing_confidence_count",
            "untrusted_evaluation_count",
            "invalid_structured_evaluation_count",
            "legacy_evaluation_missing_evidence_count",
            "golden_eval_runs_missing_confidence_count",
        )
    }

    risks = _derive_risks(
        sqlite_health=sqlite_health,
        kuzu_health=kuzu_health,
        skill_health=skill_health,
        unknown_health=unknown_knowledge,
        embedding_health=embedding_health,
        audit_health=audit_health,
        learning_health=learning_health,
        dedupe_link_health=dedupe_link_health,
        archive_outcome_health=archive_outcome_health,
        evaluation_confidence_health=evaluation_confidence_health,
        golden_eval_gate=golden_eval_gate,
    )

    missing_signals: list[str] = []
    missing_signals.extend(unknown_knowledge.get("missing_signal") or [])
    missing_signals.extend(embedding_health.get("missing_signal") or [])
    for metric_name in (
        "conflict_count",
        "stale_embedding_count",
        "failed_embedding_count",
    ):
        for category in (unknown_knowledge, embedding_health):
            metric = category.get(metric_name)
            if isinstance(metric, dict) and metric.get("status") == "missing_signal":
                if metric_name not in missing_signals:
                    missing_signals.append(metric_name)

    categories = [
        sqlite_health["status"],
        kuzu_health["status"],
        sync_health["status"],
        skill_health["status"],
        unknown_knowledge["status"],
        embedding_health["status"],
        audit_health["status"],
        learning_health["status"],
        dedupe_link_health["status"],
        archive_outcome_health["status"],
    ]
    overall = _overall_status(categories, risks)

    return {
        "overall_status": overall,
        "key_risks": risks,
        "missing_signals": sorted(set(missing_signals)),
        "sqlite_health": sqlite_health,
        "kuzu_health": kuzu_health,
        "sync_health": sync_health,
        "skill_health": skill_health,
        "knowledge_health": unknown_knowledge,
        "unknown_health": unknown_knowledge,
        "embedding_health": embedding_health,
        "audit_health": audit_health,
        "learning_health": learning_health,
        "dedupe_link_health": dedupe_link_health,
        "archive_outcome_health": archive_outcome_health,
        "evaluation_confidence_summary": confidence_summary,
        "domain_badge_evidence_summary": domain_badge_evidence_summary,
        "bounds": {
            "recent_days": RECENT_DAYS,
            "stale_unknown_days": STALE_UNKNOWN_DAYS,
            "max_kuzu_count_cap": MAX_KUZU_COUNT,
        },
        "inspection_note": (
            "Read-only Brain Health inspection. Archive outcome integrity requires verified "
            "state before duplicate bloat is treated as reduced. No repair or mutation triggered."
        ),
    }
