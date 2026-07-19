from __future__ import annotations

import sqlite3
from pathlib import Path

from app.audit.logger import AuditLogger
from app.schemas.sqlite_ddl import CORE_DDL, SQLITE_ALL_FORWARD_MIGRATIONS

# Monotonic schema epoch for release migration safety (D-118W4-G).
# Increment only when opening older runtimes against newer DBs must fail closed.
SUPPORTED_SCHEMA_EPOCH = 1
SCHEMA_META_TABLE = "_agentmon_schema_meta"


class UnsupportedSchemaError(RuntimeError):
    """Raised when a database requires a newer AgentMon than this runtime."""


def connect_sqlite(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, check_same_thread=False)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def _sqlite_table_columns(connection: sqlite3.Connection, table: str) -> set[str]:
    rows = connection.execute(f"PRAGMA table_info({table})").fetchall()
    return {str(row[1]) for row in rows}


def ensure_schema_compatibility(connection: sqlite3.Connection) -> None:
    """Reject databases written by a newer unsupported schema epoch."""
    connection.execute(
        f"""
        CREATE TABLE IF NOT EXISTS {SCHEMA_META_TABLE} (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
        """
    )
    row = connection.execute(
        f"SELECT value FROM {SCHEMA_META_TABLE} WHERE key = 'schema_epoch'"
    ).fetchone()
    if row is not None:
        try:
            epoch = int(str(row[0]))
        except ValueError as exc:
            raise UnsupportedSchemaError(
                f"unsupported schema metadata: invalid schema_epoch={row[0]!r}"
            ) from exc
        if epoch > SUPPORTED_SCHEMA_EPOCH:
            raise UnsupportedSchemaError(
                f"unsupported schema version: database schema_epoch={epoch} "
                f"requires a newer AgentMon (runtime supports {SUPPORTED_SCHEMA_EPOCH})"
            )
    connection.execute(
        f"INSERT OR REPLACE INTO {SCHEMA_META_TABLE}(key, value) VALUES ('schema_epoch', ?)",
        (str(SUPPORTED_SCHEMA_EPOCH),),
    )


def apply_sqlite_migrations(connection: sqlite3.Connection) -> None:
    """Forward-compatible §10.2 migrations — ADD COLUMN only when missing."""
    ensure_schema_compatibility(connection)
    for table, column, decl in SQLITE_ALL_FORWARD_MIGRATIONS:
        exists = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
            (table,),
        ).fetchone()
        if not exists:
            continue
        if column not in _sqlite_table_columns(connection, table):
            connection.execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl}")
    # Indexes that depend on forwarded columns must run after ADD COLUMN.
    if "execution_request_id" in _sqlite_table_columns(connection, "golden_eval_runs"):
        connection.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS idx_golden_eval_runs_execution_request
            ON golden_eval_runs(execution_request_id)
            WHERE execution_request_id IS NOT NULL AND execution_request_id != ''
            """
        )


def initialize_sqlite(connection: sqlite3.Connection) -> list[str]:
    created: list[str] = []
    for ddl in CORE_DDL:
        connection.executescript(ddl)
    ensure_schema_compatibility(connection)
    apply_sqlite_migrations(connection)
    # Bootstrap seed only — never from readiness (D-092).
    from app.domain_badges.definitions import ensure_badge_definitions_seeded

    ensure_badge_definitions_seeded(connection)
    cursor = connection.execute(
        "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
    )
    created.extend(row[0] for row in cursor.fetchall())
    connection.commit()
    return created


def bootstrap_sqlite(path: Path) -> tuple[sqlite3.Connection, AuditLogger]:
    connection = connect_sqlite(path)
    tables = initialize_sqlite(connection)
    audit = AuditLogger(connection)
    audit.log(
        actor="system",
        action="sqlite_initialized",
        resource=str(path),
        details={"tables": tables},
    )
    return connection, audit
