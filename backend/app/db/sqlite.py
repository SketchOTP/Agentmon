from __future__ import annotations

import sqlite3
from pathlib import Path

from app.audit.logger import AuditLogger
from app.schemas.sqlite_ddl import CORE_DDL, SQLITE_ALL_FORWARD_MIGRATIONS


def connect_sqlite(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, check_same_thread=False)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def _sqlite_table_columns(connection: sqlite3.Connection, table: str) -> set[str]:
    rows = connection.execute(f"PRAGMA table_info({table})").fetchall()
    return {str(row[1]) for row in rows}


def apply_sqlite_migrations(connection: sqlite3.Connection) -> None:
    """Forward-compatible §10.2 migrations — ADD COLUMN only when missing."""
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
