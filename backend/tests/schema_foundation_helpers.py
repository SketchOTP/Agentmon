"""D-033: Shared helpers for schema-foundation verification tests."""

from __future__ import annotations

import sqlite3

import pytest

from app.db.sqlite import initialize_sqlite
from app.schemas.sqlite_ddl import SECTION_10_2_TABLE_SPECS, SQLITE_LIVE_COLUMN_EXTENSIONS

XP_LEDGER_UPDATE_TRIGGER = "prevent_xp_ledger_update"
XP_LEDGER_DELETE_TRIGGER = "prevent_xp_ledger_delete"
XP_LEDGER_TRIGGER_NAMES = (XP_LEDGER_UPDATE_TRIGGER, XP_LEDGER_DELETE_TRIGGER)


def sqlite_master_tables(connection: sqlite3.Connection) -> set[str]:
    return {
        str(row[0])
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )
    }


def sqlite_column_names(connection: sqlite3.Connection, table: str) -> set[str]:
    rows = connection.execute(f"PRAGMA table_info({table})").fetchall()
    return {str(row[1]) for row in rows}


def sqlite_column_types(connection: sqlite3.Connection, table: str) -> dict[str, str]:
    rows = connection.execute(f"PRAGMA table_info({table})").fetchall()
    return {str(row[1]): str(row[2]).upper() for row in rows}


def sqlite_indexes(connection: sqlite3.Connection, table: str) -> list[str]:
    rows = connection.execute(f"PRAGMA index_list({table})").fetchall()
    return [str(row[1]) for row in rows]


def xp_ledger_trigger_names(connection: sqlite3.Connection) -> set[str]:
    return {
        str(row[0])
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='trigger' AND tbl_name='xp_ledger'"
        )
    }


def xp_ledger_trigger_sql(connection: sqlite3.Connection, name: str) -> str:
    row = connection.execute(
        "SELECT sql FROM sqlite_master WHERE type='trigger' AND name=?",
        (name,),
    ).fetchone()
    return str(row[0]) if row is not None else ""


def assert_section_10_2_sqlite(connection: sqlite3.Connection) -> None:
    tables = sqlite_master_tables(connection)
    for table, spec in SECTION_10_2_TABLE_SPECS.items():
        assert table in tables, f"missing §10.2 table: {table}"
        assert spec["status"] == "present", f"{table} must be present after D-031"
        live_types = sqlite_column_types(connection, table)
        cols = sqlite_column_names(connection, table)
        for column_name, column_spec in spec["columns"].items():
            assert column_name in cols, f"{table} missing §10.2 column {column_name}"
            expected_type = column_spec["sqlite_type"].upper()
            assert live_types[column_name] == expected_type, (
                f"{table}.{column_name}: live {live_types[column_name]!r} "
                f"!= spec {expected_type!r}"
            )
        for extra in SQLITE_LIVE_COLUMN_EXTENSIONS.get(table, ()):
            assert extra in cols, f"{table} missing documented live extension {extra}"


def assert_xp_ledger_append_only_rejected(connection: sqlite3.Connection, sql: str) -> None:
    with pytest.raises(
        (sqlite3.IntegrityError, sqlite3.OperationalError), match="append-only"
    ):
        connection.execute(sql)


def seed_xp_ledger_row(connection: sqlite3.Connection) -> None:
    connection.execute(
        """
        INSERT INTO agents (id, name, created_at, updated_at)
        VALUES ('a1', 'SchemaMon', '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')
        """
    )
    connection.execute(
        """
        INSERT INTO xp_ledger (
            id, agent_id, event_type, xp_delta, reason, created_at
        ) VALUES ('x1', 'a1', 'task_reward', 10, 'schema test', '2026-01-01T00:00:00Z')
        """
    )
    connection.commit()
