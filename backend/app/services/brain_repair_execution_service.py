"""Brain Repair Execution — governed Kuzu projection repair from SQLite (D-075)."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from typing import Any, Callable

import kuzu

from app.audit.logger import AuditLogger
from app.db.kuzudb import sync_skill_to_kuzu, sync_task_to_kuzu, sync_xp_event_to_kuzu
from app.services.brain_health_service import build_brain_health
from app.services.brain_repair_proposal_service import build_brain_repair_proposals

EXECUTABLE_PROPOSAL_TYPE = "repair_sqlite_kuzu_sync_gap"
GOVERNANCE_ACTOR = "graph_curator_governance"
PROPOSAL_SOURCE_SERVICE = "brain_repair_proposal_service"

GovernanceDecision = str  # execute_repair | skip_noop | blocked | unsupported_for_execution

ProjectionSyncFn = Callable[[kuzu.Connection, Any], None]

PROJECTION_SYNC_HELPERS: dict[str, tuple[str, str, ProjectionSyncFn]] = {
    "task": ("Task", "tasks", sync_task_to_kuzu),
    "xp_event": ("XPEvent", "xp_ledger", sync_xp_event_to_kuzu),
    "skill": ("Skill", "skills", sync_skill_to_kuzu),
}

UNSUPPORTED_PROJECTION_TYPES = frozenset(
    {
        "task_attempt",
        "evaluation",
        "truth_audit",
        "unknown",
        "evolution_event",
        "avatar_genome",
        "avatar_image",
        "skill_usage",
        "agent",
    }
)


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _kuzu_node_exists(connection: kuzu.Connection, label: str, node_id: str) -> bool:
    result = connection.execute(
        f"MATCH (n:{label} {{id: $id}}) RETURN n.id",
        {"id": node_id},
    )
    return result.has_next()


def find_proposal_by_id(
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection,
    agent_id: str,
    proposal_id: str,
) -> dict[str, Any] | None:
    payload = build_brain_repair_proposals(sqlite, kuzu_conn, agent_id)
    for proposal in payload.get("proposals") or []:
        if str(proposal.get("proposal_id")) == proposal_id:
            return proposal
    return None


def is_proposal_executable(proposal_type: str) -> bool:
    return proposal_type == EXECUTABLE_PROPOSAL_TYPE


def evaluate_graph_curator_governance(
    proposal: dict[str, Any],
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection,
    agent_id: str,
) -> tuple[GovernanceDecision, str]:
    """Deterministic Graph Curator gate before repair execution."""
    proposal_type = str(proposal.get("proposal_type") or "")
    if proposal_type != EXECUTABLE_PROPOSAL_TYPE:
        return "unsupported_for_execution", "proposal_type_not_executable"

    if str(proposal.get("source_health_category") or "") != "sync_health":
        return "blocked", "proposal_source_not_brain_repair_sync_health"

    affected_refs = list(proposal.get("affected_refs") or [])
    if not affected_refs:
        return "blocked", "missing_affected_refs"

    for ref in affected_refs:
        ref_type = str(ref.get("type") or "")
        if ref_type in UNSUPPORTED_PROJECTION_TYPES:
            return "blocked", "affected_ref_not_sqlite_backed_projection_target"
        if ref_type not in {"graph", "task", "xp_event", "skill"}:
            return "blocked", "affected_ref_not_sqlite_backed_projection_target"

    agent_row = sqlite.execute("SELECT id FROM agents WHERE id = ?", (agent_id,)).fetchone()
    if agent_row is None:
        return "blocked", "sqlite_agent_missing"

    try:
        health = build_brain_health(sqlite, kuzu_conn, agent_id)
    except Exception:
        return "blocked", "brain_health_unavailable"

    kuzu_available = health.get("kuzu_health", {}).get("kuzu_available", {}).get("value")
    if kuzu_available is False:
        return "blocked", "kuzu_unavailable"

    sync_health = health.get("sync_health") or {}
    task_delta = sync_health.get("sqlite_kuzu_task_count_delta", {}).get("value")
    xp_delta = sync_health.get("sqlite_kuzu_xp_count_delta", {}).get("value")
    warnings = list(sync_health.get("known_sync_warnings") or [])
    has_gap = any(
        [
            isinstance(task_delta, int) and task_delta != 0,
            isinstance(xp_delta, int) and xp_delta != 0,
            bool(warnings),
        ]
    )
    if not has_gap:
        return "skip_noop", "sqlite_kuzu_already_in_sync"

    return "execute_repair", "governance_approved_sqlite_kuzu_sync_repair"


def _sqlite_rows_for_projection(
    sqlite: sqlite3.Connection,
    table: str,
) -> list[sqlite3.Row]:
    return sqlite.execute(f"SELECT * FROM {table}").fetchall()


def _discover_missing_projection_refs(
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection,
) -> tuple[list[dict[str, str]], list[dict[str, str]], list[dict[str, str]]]:
    """Return (repairable_missing, already_present, blocked_missing)."""
    repairable: list[dict[str, str]] = []
    already_present: list[dict[str, str]] = []
    blocked: list[dict[str, str]] = []

    for ref_type, (label, table, _sync_fn) in PROJECTION_SYNC_HELPERS.items():
        for row in _sqlite_rows_for_projection(sqlite, table):
            row_id = str(row["id"])
            ref = {"type": ref_type, "id": row_id}
            if _kuzu_node_exists(kuzu_conn, label, row_id):
                already_present.append(ref)
            else:
                repairable.append(ref)

    return repairable, already_present, blocked


def _repair_sqlite_kuzu_sync_gap(
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection,
) -> tuple[list[dict[str, str]], list[dict[str, str]], list[dict[str, str]], str | None]:
    repairable, already_present, blocked = _discover_missing_projection_refs(sqlite, kuzu_conn)

    if blocked:
        return [], already_present, blocked, "blocked_missing_projection_helper"

    repaired: list[dict[str, str]] = []
    for ref in repairable:
        ref_type = ref["type"]
        ref_id = ref["id"]
        helper = PROJECTION_SYNC_HELPERS.get(ref_type)
        if helper is None:
            blocked.append(
                {
                    "type": ref_type,
                    "id": ref_id,
                    "reason": "blocked_missing_projection_helper",
                }
            )
            continue
        _label, table, sync_fn = helper
        row = sqlite.execute(f"SELECT * FROM {table} WHERE id = ?", (ref_id,)).fetchone()
        if row is None:
            blocked.append(
                {"type": ref_type, "id": ref_id, "reason": "sqlite_source_missing"}
            )
            continue
        sync_fn(kuzu_conn, row)
        repaired.append({"type": ref_type, "id": ref_id})

    reason = "blocked_missing_projection_helper" if blocked else None
    if blocked and not repaired:
        return repaired, already_present, blocked, reason
    if blocked:
        reason = "partial_repair_with_blocked_refs"
    return repaired, already_present, blocked, reason


def _audit_repair_attempt(
    audit: AuditLogger,
    *,
    proposal: dict[str, Any],
    decision: GovernanceDecision,
    affected_refs: list[dict[str, str]],
    repaired_refs: list[dict[str, str]],
    skipped_refs: list[dict[str, str]],
    blocked_refs: list[dict[str, str]],
    reason: str | None,
    created_at: str,
) -> int:
    details = {
        "proposal_id": proposal.get("proposal_id"),
        "proposal_type": proposal.get("proposal_type"),
        "decision": decision,
        "actor": GOVERNANCE_ACTOR,
        "affected_refs": affected_refs,
        "repaired_refs": repaired_refs,
        "skipped_refs": skipped_refs,
        "blocked_refs": blocked_refs,
        "reason": reason,
        "created_at": created_at,
        "proposal_source": PROPOSAL_SOURCE_SERVICE,
    }
    outcome = "success" if decision in {"execute_repair", "skip_noop"} else "blocked"
    if decision == "unsupported_for_execution":
        outcome = "blocked"
    return audit.log(
        actor=GOVERNANCE_ACTOR,
        action="brain_repair_execute",
        resource=f"proposal:{proposal.get('proposal_id')}",
        details=details,
        outcome=outcome,
    )


def execute_brain_repair_proposal(
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection,
    audit: AuditLogger,
    agent_id: str,
    proposal_id: str,
) -> dict[str, Any]:
    """Execute one governed Brain repair proposal — only repair_sqlite_kuzu_sync_gap."""
    created_at = _utc_now()
    proposal = find_proposal_by_id(sqlite, kuzu_conn, agent_id, proposal_id)
    if proposal is None:
        try:
            health = build_brain_health(sqlite, kuzu_conn, agent_id)
            sync_health = health.get("sync_health") or {}
            task_delta = sync_health.get("sqlite_kuzu_task_count_delta", {}).get("value")
            xp_delta = sync_health.get("sqlite_kuzu_xp_count_delta", {}).get("value")
            warnings = list(sync_health.get("known_sync_warnings") or [])
            if (
                (task_delta in (0, None) or task_delta == 0)
                and (xp_delta in (0, None) or xp_delta == 0)
                and not warnings
            ):
                stub = {
                    "proposal_id": proposal_id,
                    "proposal_type": EXECUTABLE_PROPOSAL_TYPE,
                    "affected_refs": [{"type": "graph", "id": "sqlite_kuzu_sync"}],
                }
                _audit_repair_attempt(
                    audit,
                    proposal=stub,
                    decision="skip_noop",
                    affected_refs=stub["affected_refs"],
                    repaired_refs=[],
                    skipped_refs=[],
                    blocked_refs=[],
                    reason="proposal_no_longer_derived_sync_already_repaired",
                    created_at=created_at,
                )
                return {
                    "proposal_id": proposal_id,
                    "proposal_type": EXECUTABLE_PROPOSAL_TYPE,
                    "decision": "skip_noop",
                    "actor": GOVERNANCE_ACTOR,
                    "affected_refs": stub["affected_refs"],
                    "repaired_refs": [],
                    "skipped_refs": [],
                    "blocked_refs": [],
                    "reason": "proposal_no_longer_derived_sync_already_repaired",
                    "created_at": created_at,
                }
        except Exception:
            pass
        stub = {
            "proposal_id": proposal_id,
            "proposal_type": "unknown",
            "affected_refs": [],
        }
        _audit_repair_attempt(
            audit,
            proposal=stub,
            decision="blocked",
            affected_refs=[],
            repaired_refs=[],
            skipped_refs=[],
            blocked_refs=[],
            reason="proposal_not_found",
            created_at=created_at,
        )
        return {
            "proposal_id": proposal_id,
            "proposal_type": "unknown",
            "decision": "blocked",
            "actor": GOVERNANCE_ACTOR,
            "affected_refs": [],
            "repaired_refs": [],
            "skipped_refs": [],
            "blocked_refs": [],
            "reason": "proposal_not_found",
            "created_at": created_at,
        }

    proposal_type = str(proposal.get("proposal_type") or "")
    affected_refs = [
        {"type": str(ref.get("type") or ""), "id": str(ref.get("id") or "")}
        for ref in (proposal.get("affected_refs") or [])
    ]

    if not is_proposal_executable(proposal_type):
        _audit_repair_attempt(
            audit,
            proposal=proposal,
            decision="unsupported_for_execution",
            affected_refs=affected_refs,
            repaired_refs=[],
            skipped_refs=[],
            blocked_refs=[],
            reason="unsupported_proposal_type",
            created_at=created_at,
        )
        return {
            "proposal_id": proposal_id,
            "proposal_type": proposal_type,
            "decision": "unsupported_for_execution",
            "actor": GOVERNANCE_ACTOR,
            "affected_refs": affected_refs,
            "repaired_refs": [],
            "skipped_refs": [],
            "blocked_refs": [],
            "reason": "unsupported_proposal_type",
            "created_at": created_at,
        }

    decision, gov_reason = evaluate_graph_curator_governance(
        proposal, sqlite, kuzu_conn, agent_id
    )

    if decision != "execute_repair":
        _audit_repair_attempt(
            audit,
            proposal=proposal,
            decision=decision,
            affected_refs=affected_refs,
            repaired_refs=[],
            skipped_refs=[],
            blocked_refs=[],
            reason=gov_reason,
            created_at=created_at,
        )
        return {
            "proposal_id": proposal_id,
            "proposal_type": proposal_type,
            "decision": decision,
            "actor": GOVERNANCE_ACTOR,
            "affected_refs": affected_refs,
            "repaired_refs": [],
            "skipped_refs": [],
            "blocked_refs": [],
            "reason": gov_reason,
            "created_at": created_at,
        }

    repaired_refs, skipped_refs, blocked_refs, repair_reason = _repair_sqlite_kuzu_sync_gap(
        sqlite, kuzu_conn
    )
    if blocked_refs and not repaired_refs:
        decision = "blocked"
        reason = repair_reason or "blocked_missing_projection_helper"
    elif repaired_refs:
        decision = "execute_repair"
        reason = repair_reason
    else:
        decision = "skip_noop"
        reason = "no_missing_projections_found"

    _audit_repair_attempt(
        audit,
        proposal=proposal,
        decision=decision,
        affected_refs=affected_refs,
        repaired_refs=repaired_refs,
        skipped_refs=skipped_refs,
        blocked_refs=blocked_refs,
        reason=reason,
        created_at=created_at,
    )
    return {
        "proposal_id": proposal_id,
        "proposal_type": proposal_type,
        "decision": decision,
        "actor": GOVERNANCE_ACTOR,
        "affected_refs": affected_refs,
        "repaired_refs": repaired_refs,
        "skipped_refs": skipped_refs,
        "blocked_refs": blocked_refs,
        "reason": reason,
        "created_at": created_at,
    }


def latest_repair_status_for_proposal(
    sqlite: sqlite3.Connection,
    proposal_id: str,
) -> dict[str, Any] | None:
    """Read latest repair audit for UI inspection."""
    row = sqlite.execute(
        """
        SELECT details_json, created_at FROM audit_log
        WHERE action = 'brain_repair_execute'
          AND resource = ?
        ORDER BY created_at DESC, id DESC
        LIMIT 1
        """,
        (f"proposal:{proposal_id}",),
    ).fetchone()
    if row is None:
        return None
    try:
        details = json.loads(str(row["details_json"]))
    except json.JSONDecodeError:
        return None
    return {
        "last_decision": details.get("decision"),
        "repaired_refs_count": len(details.get("repaired_refs") or []),
        "blocked_refs_count": len(details.get("blocked_refs") or []),
        "reason": details.get("reason"),
        "created_at": str(row["created_at"]),
    }
