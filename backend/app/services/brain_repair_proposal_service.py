"""Read-only Brain Repair Proposals derived from Brain Health signals (D-074)."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import UTC, datetime
from typing import Any

import kuzu

from app.services.brain_health_service import (
    IRRELEVANT_MIN_USAGE,
    IRRELEVANT_RATIO_THRESHOLD,
    STALE_UNKNOWN_DAYS,
    _utc_cutoff_iso,
    build_brain_health,
)

MAX_PROPOSALS = 20
MAX_AFFECTED_REFS = 10

ProposalDict = dict[str, Any]


def _metric_int(metric: dict[str, Any] | None) -> int:
    if not isinstance(metric, dict):
        return 0
    value = metric.get("value")
    if value is None:
        return 0
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _metric_status(metric: dict[str, Any] | None) -> str:
    if not isinstance(metric, dict):
        return "healthy"
    return str(metric.get("status") or "healthy")


def _proposal_id(
    proposal_type: str,
    source_signal: str,
    affected_refs: list[dict[str, str]],
) -> str:
    payload = {
        "proposal_type": proposal_type,
        "source_signal": source_signal,
        "affected_refs": sorted(affected_refs, key=lambda ref: (ref["type"], ref["id"])),
    }
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()[:16]
    return f"brp_{digest}"


def _make_proposal(
    *,
    proposal_type: str,
    severity: str,
    source_health_category: str,
    source_signal: str,
    summary: str,
    recommended_action: str,
    affected_refs: list[dict[str, str]],
    requires_operator_review: bool = False,
    created_at: str,
) -> ProposalDict:
    refs = affected_refs[:MAX_AFFECTED_REFS]
    return {
        "proposal_id": _proposal_id(proposal_type, source_signal, refs),
        "proposal_type": proposal_type,
        "severity": severity,
        "status": "proposed",
        "source_health_category": source_health_category,
        "source_signal": source_signal,
        "summary": summary,
        "recommended_action": recommended_action,
        "affected_refs": refs,
        "requires_operator_review": requires_operator_review,
        "requires_governance_service": True,
        "created_from_health_report_at": created_at,
    }


def _harmful_skill_refs(sqlite: sqlite3.Connection) -> list[dict[str, str]]:
    rows = sqlite.execute(
        """
        SELECT id FROM skills
        WHERE status = 'rejected' AND failure_count > 0
        ORDER BY id
        LIMIT ?
        """,
        (MAX_AFFECTED_REFS,),
    ).fetchall()
    return [{"type": "skill", "id": str(row["id"])} for row in rows]


def _high_irrelevant_skill_refs(sqlite: sqlite3.Connection) -> list[dict[str, str]]:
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
        HAVING usage_count >= ?
        ORDER BY s.id
        LIMIT ?
        """,
        (IRRELEVANT_MIN_USAGE, MAX_AFFECTED_REFS * 3),
    ).fetchall()
    refs: list[dict[str, str]] = []
    for row in rows:
        usage_count = int(row["usage_count"])
        irrelevant_count = int(row["irrelevant_count"])
        if usage_count > 0 and irrelevant_count / usage_count >= IRRELEVANT_RATIO_THRESHOLD:
            refs.append({"type": "skill", "id": str(row["id"])})
        if len(refs) >= MAX_AFFECTED_REFS:
            break
    return refs


def _stale_unknown_refs(sqlite: sqlite3.Connection) -> list[dict[str, str]]:
    cutoff = _utc_cutoff_iso(STALE_UNKNOWN_DAYS)
    rows = sqlite.execute(
        """
        SELECT id FROM unknowns
        WHERE status IN ('queued', 'researching', 'failed')
          AND updated_at != ''
          AND updated_at < ?
        ORDER BY id
        LIMIT ?
        """,
        (cutoff, MAX_AFFECTED_REFS),
    ).fetchall()
    return [{"type": "unknown", "id": str(row["id"])} for row in rows]


def _orphan_attempt_refs(sqlite: sqlite3.Connection) -> list[dict[str, str]]:
    rows = sqlite.execute(
        """
        SELECT ta.id FROM task_attempts ta
        WHERE NOT EXISTS (SELECT 1 FROM tasks t WHERE t.id = ta.task_id)
        ORDER BY ta.id
        LIMIT ?
        """,
        (MAX_AFFECTED_REFS,),
    ).fetchall()
    return [{"type": "task_attempt", "id": str(row["id"])} for row in rows]


def _dedupe_proposals(proposals: list[ProposalDict]) -> list[ProposalDict]:
    seen: set[str] = set()
    unique: list[ProposalDict] = []
    for proposal in proposals:
        proposal_id = str(proposal["proposal_id"])
        if proposal_id in seen:
            continue
        seen.add(proposal_id)
        unique.append(proposal)
    return unique


def _proposals_from_health(
    health: dict[str, Any],
    sqlite: sqlite3.Connection,
    *,
    created_at: str,
) -> list[ProposalDict]:
    proposals: list[ProposalDict] = []
    sqlite_health = health["sqlite_health"]
    sync_health = health["sync_health"]
    kuzu_health = health["kuzu_health"]
    skill_health = health["skill_health"]
    unknown_health = health["unknown_health"]
    embedding_health = health["embedding_health"]
    learning_health = health["learning_health"]
    dedupe_link_health = health.get("dedupe_link_health") or {}
    missing_signals = set(health.get("missing_signals") or [])

    task_delta = _metric_int(sync_health.get("sqlite_kuzu_task_count_delta"))
    xp_delta = _metric_int(sync_health.get("sqlite_kuzu_xp_count_delta"))
    sync_warnings = list(sync_health.get("known_sync_warnings") or [])
    if task_delta != 0 or xp_delta != 0 or sync_warnings:
        signal = "sqlite_kuzu_sync_gap"
        if task_delta != 0:
            signal = "sqlite_kuzu_task_count_delta"
        elif xp_delta != 0:
            signal = "sqlite_kuzu_xp_count_delta"
        detail = "; ".join(sync_warnings) if sync_warnings else f"task delta {task_delta}, xp delta {xp_delta}"
        proposals.append(
            _make_proposal(
                proposal_type="repair_sqlite_kuzu_sync_gap",
                severity="high" if abs(task_delta) > 0 or abs(xp_delta) > 0 else "medium",
                source_health_category="sync_health",
                source_signal=signal,
                summary=f"SQLite/Kuzu sync gap detected: {detail}.",
                recommended_action=(
                    "Investigate SQLite/Kuzu parity through governed Graph Curator sync review; "
                    "do not auto-repair in this layer."
                ),
                affected_refs=[{"type": "graph", "id": "sqlite_kuzu_sync"}],
                requires_operator_review=True,
                created_at=created_at,
            )
        )

    orphan_count = _metric_int(sqlite_health.get("orphan_task_attempt_count"))
    if orphan_count > 0:
        proposals.append(
            _make_proposal(
                proposal_type="investigate_orphan_task_attempts",
                severity="medium",
                source_health_category="sqlite_health",
                source_signal="orphan_task_attempt_count",
                summary=f"{orphan_count} task attempt(s) reference missing tasks.",
                recommended_action=(
                    "Investigate orphan task attempts and reconcile through governed data audit; "
                    "no automatic deletion."
                ),
                affected_refs=_orphan_attempt_refs(sqlite),
                created_at=created_at,
            )
        )

    no_eval = _metric_int(sqlite_health.get("attempts_without_evaluation_count"))
    if no_eval > 0:
        proposals.append(
            _make_proposal(
                proposal_type="investigate_missing_evaluations",
                severity="medium",
                source_health_category="sqlite_health",
                source_signal="attempts_without_evaluation_count",
                summary=f"{no_eval} task attempt(s) lack evaluations.",
                recommended_action=(
                    "Investigate missing evaluations and schedule governed evaluation backfill if warranted."
                ),
                affected_refs=[{"type": "coverage", "id": "attempts_without_evaluation"}],
                created_at=created_at,
            )
        )

    no_truth = _metric_int(sqlite_health.get("attempts_without_truth_audit_count"))
    if no_truth > 0:
        proposals.append(
            _make_proposal(
                proposal_type="investigate_missing_truth_audits",
                severity="medium",
                source_health_category="sqlite_health",
                source_signal="attempts_without_truth_audit_count",
                summary=f"{no_truth} task attempt(s) lack truth audits.",
                recommended_action=(
                    "Investigate missing truth-audit coverage through governed audit workflow; "
                    "no automatic backfill here."
                ),
                affected_refs=[{"type": "coverage", "id": "attempts_without_truth_audit"}],
                created_at=created_at,
            )
        )

    harmful_count = _metric_int(skill_health.get("harmful_count"))
    if harmful_count > 0:
        proposals.append(
            _make_proposal(
                proposal_type="review_harmful_moves",
                severity="high" if harmful_count >= 3 else "medium",
                source_health_category="skill_health",
                source_signal="harmful_count",
                summary=f"{harmful_count} move(s) are marked harmful or rejected.",
                recommended_action=(
                    "Review harmful moves and consider quarantine/archive through governed lifecycle controls."
                ),
                affected_refs=_harmful_skill_refs(sqlite),
                created_at=created_at,
            )
        )

    high_irrelevant = _metric_int(skill_health.get("high_irrelevant_usage_count"))
    if high_irrelevant > 0:
        proposals.append(
            _make_proposal(
                proposal_type="review_high_irrelevant_moves",
                severity="medium",
                source_health_category="skill_health",
                source_signal="high_irrelevant_usage_count",
                summary=f"{high_irrelevant} active move(s) show high irrelevant usage.",
                recommended_action=(
                    "Review high-irrelevant moves for probation or archive through governed skill lifecycle."
                ),
                affected_refs=_high_irrelevant_skill_refs(sqlite),
                created_at=created_at,
            )
        )

    stale_unknowns = _metric_int(unknown_health.get("stale_unknown_count"))
    if stale_unknowns > 0:
        proposals.append(
            _make_proposal(
                proposal_type="review_stale_unknowns",
                severity="low",
                source_health_category="unknown_health",
                source_signal="stale_unknown_count",
                summary=f"{stale_unknowns} open unknown(s) are stale beyond {STALE_UNKNOWN_DAYS} days.",
                recommended_action=(
                    "Review stale unknowns for research, resolution, or archival through governed knowledge workflow."
                ),
                affected_refs=_stale_unknown_refs(sqlite),
                created_at=created_at,
            )
        )

    embedding_missing = [
        signal
        for signal in ("stale_embedding_count", "failed_embedding_count")
        if signal in missing_signals
        or _metric_status(embedding_health.get(signal)) == "missing_signal"
    ]
    if embedding_missing:
        for signal in embedding_missing:
            proposals.append(
                _make_proposal(
                    proposal_type="review_embedding_missing_signal",
                    severity="low",
                    source_health_category="embedding_health",
                    source_signal=signal,
                    summary=f"Embedding signal '{signal}' is not available; investigation recommended.",
                recommended_action=(
                    "Investigate embedding coverage when signal instrumentation exists; "
                    "governed embedding workflow must run before any embedding maintenance."
                ),
                    affected_refs=[{"type": "signal", "id": signal}],
                    created_at=created_at,
                )
            )

    kuzu_status = _metric_status(kuzu_health.get("kuzu_available"))
    if kuzu_status in {"limited", "degraded"} or kuzu_health.get("kuzu_available", {}).get("value") is False:
        proposals.append(
            _make_proposal(
                proposal_type="review_kuzu_limited_signal",
                severity="medium",
                source_health_category="kuzu_health",
                source_signal="kuzu_available",
                summary="Kuzu graph signal is limited or unavailable.",
                recommended_action=(
                    "Investigate Kuzu availability and graph materialization; "
                    "no graph repair or pruning from this proposal layer."
                ),
                affected_refs=[{"type": "graph", "id": "kuzu"}],
                created_at=created_at,
            )
        )

    learning_failures = _metric_int(learning_health.get("learning_cycle_failure_count"))
    recent_learning_failures = _metric_int(learning_health.get("recent_learning_failure_count"))
    if learning_failures > 0 or recent_learning_failures > 0:
        count = max(learning_failures, recent_learning_failures)
        proposals.append(
            _make_proposal(
                proposal_type="review_learning_cycle_failures",
                severity="medium" if recent_learning_failures > 0 else "low",
                source_health_category="learning_health",
                source_signal="recent_learning_failure_count"
                if recent_learning_failures > 0
                else "learning_cycle_failure_count",
                summary=f"{count} learning cycle failure(s) recorded.",
                recommended_action=(
                    "Review learning cycle failures through audit logs and governed post-battle learning controls."
                ),
                affected_refs=[{"type": "audit", "id": "learning_cycle"}],
                created_at=created_at,
            )
        )

    for summary in dedupe_link_health.get("duplicate_evidence_risk_summary") or []:
        label = str(summary.get("readiness_label") or "")
        if label not in {
            "watch",
            "blocked",
            "ready_for_proposal_influence",
            "ready_for_health_influence",
        }:
            continue
        readiness_id = str(summary.get("readiness_id") or "unknown")
        if label == "ready_for_proposal_influence":
            severity = "high"
        elif label == "blocked":
            severity = "blocked"
        else:
            severity = "medium"
        proposals.append(
            _make_proposal(
                proposal_type="review_duplicate_evidence",
                severity=severity,
                source_health_category="dedupe_link_health",
                source_signal=readiness_id,
                summary=str(summary.get("summary") or "Duplicate evidence readiness signal."),
                recommended_action=(
                    "Recommended governance review of candidate duplicate evidence; "
                    "readiness influences visibility only — no merge, archive, or lifecycle mutation."
                ),
                affected_refs=[{"type": "dedupe_link", "id": readiness_id}],
                requires_operator_review=True,
                created_at=created_at,
            )
        )

    severity_order = {"blocked": 0, "high": 1, "medium": 2, "low": 3}
    proposals.sort(key=lambda p: (severity_order.get(str(p["severity"]), 9), str(p["proposal_type"])))
    return _dedupe_proposals(proposals)[:MAX_PROPOSALS]


def build_brain_repair_proposals(
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection,
    agent_id: str,
) -> dict[str, Any]:
    """Derive bounded repair proposals from Brain Health — read-only, no mutations."""
    created_at = datetime.now(UTC).isoformat()
    health = build_brain_health(sqlite, kuzu_conn, agent_id)
    proposals = _proposals_from_health(health, sqlite, created_at=created_at)
    return {
        "overall_status": health["overall_status"],
        "proposals": proposals,
        "bounds": {
            "max_proposals": MAX_PROPOSALS,
            "max_affected_refs_per_proposal": MAX_AFFECTED_REFS,
        },
        "inspection_note": "Read-only Brain Repair Proposals. No repair or mutation triggered.",
    }
