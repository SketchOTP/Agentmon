from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from typing import Any


class AuditLogger:
    """Append-only audit log backed by SQLite."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def log(
        self,
        *,
        actor: str,
        action: str,
        resource: str,
        details: dict[str, Any] | None = None,
        outcome: str = "success",
    ) -> int:
        payload = json.dumps(details or {}, separators=(",", ":"), sort_keys=True)
        cursor = self._connection.execute(
            """
            INSERT INTO audit_log (actor, action, resource, details_json, outcome, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                actor,
                action,
                resource,
                payload,
                outcome,
                datetime.now(timezone.utc).isoformat(),
            ),
        )
        self._connection.commit()
        return int(cursor.lastrowid)
