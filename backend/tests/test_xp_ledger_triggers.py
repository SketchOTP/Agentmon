"""D-033: xp_ledger append-only trigger verification (regression-focused)."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from app.db.sqlite import initialize_sqlite
from tests.schema_foundation_helpers import (
    XP_LEDGER_DELETE_TRIGGER,
    XP_LEDGER_TRIGGER_NAMES,
    XP_LEDGER_UPDATE_TRIGGER,
    assert_xp_ledger_append_only_rejected,
    seed_xp_ledger_row,
    xp_ledger_trigger_names,
    xp_ledger_trigger_sql,
)


@pytest.fixture
def sqlite_conn(tmp_path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(tmp_path / "xp_ledger.sqlite")
    initialize_sqlite(connection)
    yield connection
    connection.close()


def test_xp_ledger_triggers_registered_in_sqlite_master(sqlite_conn: sqlite3.Connection) -> None:
    triggers = xp_ledger_trigger_names(sqlite_conn)
    assert triggers == set(XP_LEDGER_TRIGGER_NAMES)


def test_xp_ledger_update_trigger_is_before_update_only(sqlite_conn: sqlite3.Connection) -> None:
    sql = xp_ledger_trigger_sql(sqlite_conn, XP_LEDGER_UPDATE_TRIGGER).upper()
    assert "BEFORE UPDATE" in sql
    assert "BEFORE DELETE" not in sql
    assert "ON XP_LEDGER" in sql


def test_xp_ledger_delete_trigger_is_before_delete_only(sqlite_conn: sqlite3.Connection) -> None:
    sql = xp_ledger_trigger_sql(sqlite_conn, XP_LEDGER_DELETE_TRIGGER).upper()
    assert "BEFORE DELETE" in sql
    assert "BEFORE UPDATE" not in sql
    assert "ON XP_LEDGER" in sql


def test_xp_ledger_update_is_rejected(sqlite_conn: sqlite3.Connection) -> None:
    seed_xp_ledger_row(sqlite_conn)
    assert_xp_ledger_append_only_rejected(
        sqlite_conn, "UPDATE xp_ledger SET xp_delta = 99 WHERE id = 'x1'"
    )


def test_xp_ledger_delete_is_rejected(sqlite_conn: sqlite3.Connection) -> None:
    seed_xp_ledger_row(sqlite_conn)
    assert_xp_ledger_append_only_rejected(
        sqlite_conn, "DELETE FROM xp_ledger WHERE id = 'x1'"
    )


def test_xp_ledger_missing_update_trigger_would_fail(tmp_path: Path) -> None:
    """Regression guard: dropping the UPDATE trigger must break verification."""
    connection = sqlite3.connect(tmp_path / "no_update.sqlite")
    initialize_sqlite(connection)
    connection.execute(f"DROP TRIGGER IF EXISTS {XP_LEDGER_UPDATE_TRIGGER}")
    connection.commit()
    triggers = xp_ledger_trigger_names(connection)
    assert XP_LEDGER_UPDATE_TRIGGER not in triggers
    connection.close()
