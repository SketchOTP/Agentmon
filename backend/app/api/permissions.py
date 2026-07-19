"""Permissions effective-state API and audited mutations (D-118W2)."""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app.permissions.models import (
    PERMISSION_SCOPES,
    PermissionScope,
    check_permission,
)

router = APIRouter(prefix="/api/permissions", tags=["permissions"])

PERMISSIONS_DDL = """
CREATE TABLE IF NOT EXISTS permission_grants (
    actor TEXT NOT NULL,
    scope TEXT NOT NULL,
    granted INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT NOT NULL,
    updated_by TEXT NOT NULL,
    PRIMARY KEY (actor, scope)
);
CREATE TABLE IF NOT EXISTS permission_audit (
    audit_id TEXT PRIMARY KEY,
    actor TEXT NOT NULL,
    scope TEXT NOT NULL,
    action TEXT NOT NULL,
    granted INTEGER NOT NULL,
    reason TEXT NOT NULL DEFAULT '',
    changed_by TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


def ensure_permissions_schema(sqlite: sqlite3.Connection) -> None:
    sqlite.executescript(PERMISSIONS_DDL)
    sqlite.commit()


def _utc_now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


class PermissionStateItem(BaseModel):
    actor: str
    scope: str
    granted: bool
    source: str  # default | override


class PermissionsStateResponse(BaseModel):
    actors: list[str]
    scopes: list[str]
    effective: list[PermissionStateItem]
    audit: list[dict[str, Any]] = Field(default_factory=list)


class PermissionChangeRequest(BaseModel):
    actor: str
    scope: str
    granted: bool
    reason: str = ""
    changed_by: str = "operator"


def _service(request: Request) -> sqlite3.Connection:
    sqlite: sqlite3.Connection = request.app.state.sqlite
    ensure_permissions_schema(sqlite)
    return sqlite


def _default_granted(actor: str, scope: PermissionScope) -> bool:
    return check_permission(actor, scope)


def effective_permissions(sqlite: sqlite3.Connection) -> PermissionsStateResponse:
    ensure_permissions_schema(sqlite)
    actors = ["operator", "main_agent"]
    scopes = sorted(s.value for s in PERMISSION_SCOPES)
    overrides = {
        (row[0], row[1]): bool(row[2])
        for row in sqlite.execute(
            "SELECT actor, scope, granted FROM permission_grants"
        ).fetchall()
    }
    effective: list[PermissionStateItem] = []
    for actor in actors:
        for scope in scopes:
            key = (actor, scope)
            if key in overrides:
                effective.append(
                    PermissionStateItem(
                        actor=actor,
                        scope=scope,
                        granted=overrides[key],
                        source="override",
                    )
                )
            else:
                effective.append(
                    PermissionStateItem(
                        actor=actor,
                        scope=scope,
                        granted=_default_granted(actor, PermissionScope(scope)),
                        source="default",
                    )
                )
    audit_rows = sqlite.execute(
        """
        SELECT audit_id, actor, scope, action, granted, reason, changed_by, created_at
        FROM permission_audit
        ORDER BY created_at DESC
        LIMIT 50
        """
    ).fetchall()
    audit = [
        {
            "audit_id": r[0],
            "actor": r[1],
            "scope": r[2],
            "action": r[3],
            "granted": bool(r[4]),
            "reason": r[5],
            "changed_by": r[6],
            "created_at": r[7],
        }
        for r in audit_rows
    ]
    return PermissionsStateResponse(
        actors=actors,
        scopes=scopes,
        effective=effective,
        audit=audit,
    )


@router.get("/state", response_model=PermissionsStateResponse)
def get_permissions_state(sqlite: sqlite3.Connection = Depends(_service)) -> PermissionsStateResponse:
    return effective_permissions(sqlite)


@router.post("/state", response_model=PermissionsStateResponse)
def change_permission(
    body: PermissionChangeRequest,
    sqlite: sqlite3.Connection = Depends(_service),
) -> PermissionsStateResponse:
    if body.actor not in {"operator", "main_agent"}:
        raise HTTPException(status_code=400, detail="unknown actor")
    try:
        scope = PermissionScope(body.scope)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="unknown scope") from exc

    # Main agent cannot elevate itself.
    if body.changed_by == "main_agent":
        raise HTTPException(status_code=403, detail="main_agent cannot modify permissions")

    if body.actor == "main_agent" and body.granted and scope in {
        PermissionScope.RUN_SHELL_COMMAND,
        PermissionScope.MODIFY_PERMISSIONS,
        PermissionScope.RESTORE_BACKUP,
        PermissionScope.MODIFY_PROVIDER_SETTINGS,
    }:
        raise HTTPException(
            status_code=403,
            detail="refusing to grant high-privilege scope to main_agent",
        )

    now = _utc_now()
    sqlite.execute(
        """
        INSERT INTO permission_grants (actor, scope, granted, updated_at, updated_by)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(actor, scope) DO UPDATE SET
            granted=excluded.granted,
            updated_at=excluded.updated_at,
            updated_by=excluded.updated_by
        """,
        (body.actor, scope.value, 1 if body.granted else 0, now, body.changed_by),
    )
    audit_id = str(uuid.uuid4())
    sqlite.execute(
        """
        INSERT INTO permission_audit (
            audit_id, actor, scope, action, granted, reason, changed_by, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            audit_id,
            body.actor,
            scope.value,
            "grant" if body.granted else "revoke",
            1 if body.granted else 0,
            body.reason,
            body.changed_by,
            now,
        ),
    )
    # Also write to system audit_log when present.
    try:
        sqlite.execute(
            """
            INSERT INTO audit_log (id, actor, action, resource, details_json, outcome, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(uuid.uuid4()),
                body.changed_by,
                "permission_change",
                f"{body.actor}:{scope.value}",
                json.dumps(
                    {
                        "granted": body.granted,
                        "reason": body.reason,
                        "audit_id": audit_id,
                    }
                ),
                "success",
                now,
            ),
        )
    except sqlite3.Error:
        pass
    sqlite.commit()
    return effective_permissions(sqlite)
