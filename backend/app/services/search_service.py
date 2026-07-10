"""Search mode state — semantic vs keyword-only fallback."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from typing import Any

SEARCH_MODE_KEY = "search_mode"


def get_search_mode(connection: sqlite3.Connection) -> dict[str, Any]:
    row = connection.execute(
        "SELECT value_json FROM system_state WHERE key = ?", (SEARCH_MODE_KEY,)
    ).fetchone()
    if row is None:
        return {"mode": "semantic", "reason": None, "embedding_provider_id": None}
    return json.loads(row[0])


def set_search_mode(
    connection: sqlite3.Connection,
    *,
    mode: str,
    reason: str | None = None,
    embedding_provider_id: str | None = None,
) -> dict[str, Any]:
    payload = {
        "mode": mode,
        "reason": reason,
        "embedding_provider_id": embedding_provider_id,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    now = datetime.now(timezone.utc).isoformat()
    connection.execute(
        """
        INSERT INTO system_state (key, value_json, updated_at)
        VALUES (?, ?, ?)
        ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at
        """,
        (SEARCH_MODE_KEY, json.dumps(payload, separators=(",", ":")), now),
    )
    connection.commit()
    return payload


def apply_embedding_probe_result(
    connection: sqlite3.Connection,
    *,
    provider_id: str,
    embeddings_ok: bool,
    error: str | None = None,
) -> dict[str, Any]:
    if embeddings_ok:
        return set_search_mode(
            connection,
            mode="semantic",
            reason=None,
            embedding_provider_id=provider_id,
        )
    return set_search_mode(
        connection,
        mode="keyword_only",
        reason=error or "embedding_provider_offline",
        embedding_provider_id=provider_id,
    )
