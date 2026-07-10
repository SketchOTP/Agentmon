"""Audit ledger API — merged XP ledger and system audit log."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from fastapi import APIRouter, Depends, Request

from app.schemas.audit_ledger import AuditLedgerItem, AuditLedgerResponse

router = APIRouter(prefix="/api/audit-ledger", tags=["audit-ledger"])


def _sqlite(request: Request) -> sqlite3.Connection:
    return request.app.state.sqlite


@router.get("", response_model=AuditLedgerResponse)
def list_audit_ledger(
    limit: int = 100,
    sqlite: sqlite3.Connection = Depends(_sqlite),
) -> AuditLedgerResponse:
    limit = max(1, min(limit, 500))
    items: list[AuditLedgerItem] = []

    xp_rows = sqlite.execute(
        """
        SELECT id, agent_id, task_id, event_type, xp_delta, reason, created_at
        FROM xp_ledger
        ORDER BY created_at DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()
    for row in xp_rows:
        items.append(
            AuditLedgerItem(
                event_kind="xp_ledger",
                timestamp=row["created_at"],
                xp_id=row["id"],
                agent_id=row["agent_id"],
                task_id=row["task_id"],
                event_type=row["event_type"],
                xp_delta=row["xp_delta"],
                reason=row["reason"],
            )
        )

    audit_rows = sqlite.execute(
        """
        SELECT id, actor, action, resource, details_json, outcome, created_at
        FROM audit_log
        ORDER BY created_at DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()
    for row in audit_rows:
        details: dict[str, Any] = {}
        try:
            parsed = json.loads(row["details_json"])
            if isinstance(parsed, dict):
                details = parsed
        except json.JSONDecodeError:
            details = {}
        items.append(
            AuditLedgerItem(
                event_kind="audit_log",
                timestamp=row["created_at"],
                audit_id=int(row["id"]),
                actor=row["actor"],
                action=row["action"],
                resource=row["resource"],
                outcome=row["outcome"],
                details=details,
            )
        )

    items.sort(key=lambda item: item.timestamp, reverse=True)
    items = items[:limit]
    return AuditLedgerResponse(items=items, total=len(items))
