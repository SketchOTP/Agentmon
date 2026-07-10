"""Schema completeness — Master Brief §10.2 SQLite and Phase 1 Kuzu (D-030/D-031/D-032/D-033)."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from app.db.kuzudb import (
    KUZU_PHASE_1_NEW_NODE_TABLES,
    KUZU_PHASE_1_NODE_TABLES,
    KUZU_PHASE_1_REL_ENDPOINTS,
    KUZU_PHASE_1_REL_TABLES,
    bootstrap_kuzu,
)
from app.db.sqlite import apply_sqlite_migrations, initialize_sqlite
from app.schemas.sqlite_ddl import SECTION_10_2_TABLE_SPECS
from tests.schema_foundation_helpers import (
    XP_LEDGER_TRIGGER_NAMES,
    assert_section_10_2_sqlite,
    assert_xp_ledger_append_only_rejected,
    seed_xp_ledger_row,
    sqlite_column_names,
    sqlite_indexes,
    xp_ledger_trigger_names,
)


def test_schema_verification_report_committed() -> None:
    """D-033: verification artifact must remain in repo."""
    report = Path(__file__).resolve().parents[1] / "docs" / "schema_verification_report.md"
    assert report.is_file(), "missing backend/docs/schema_verification_report.md"
    text = report.read_text(encoding="utf-8")
    assert "SECTION_10_2_TABLE_SPECS" in text
    assert "KUZU_PHASE_1_REL_TABLES" in text
    assert "prevent_xp_ledger_update" in text
    assert "prevent_xp_ledger_delete" in text


def test_section_10_2_table_specs_inventory_counts() -> None:
    """D-032: embedded Master Brief column counts match SECTION_10_2_TABLE_SPECS."""
    expected_counts = {
        "agents": 11,
        "tasks": 9,
        "task_attempts": 10,
        "evaluations": 11,
        "truth_audits": 10,
        "xp_ledger": 9,
        "unknowns": 11,
        "skills": 21,
        "skill_usage": 12,
        "skill_tombstones": 6,
        "provider_configs": 10,
        "provider_capability_tests": 8,
        "backups": 5,
    }
    assert set(SECTION_10_2_TABLE_SPECS) == set(expected_counts)
    for table, count in expected_counts.items():
        spec = SECTION_10_2_TABLE_SPECS[table]
        assert spec["column_count"] == count
        assert len(spec["columns"]) == count


def test_section_10_2_legacy_tables_marked_upgraded_via_forward_migration() -> None:
    legacy = {"skills", "skill_usage", "skill_tombstones", "backups"}
    for table in legacy:
        assert SECTION_10_2_TABLE_SPECS[table]["source"] == "upgraded_via_forward_migration"
    foundation = set(SECTION_10_2_TABLE_SPECS) - legacy
    for table in foundation:
        assert SECTION_10_2_TABLE_SPECS[table]["source"] == "d031_foundation"


def test_section_10_2_sqlite_has_no_custom_indexes_beyond_autoincrement(tmp_path: Path) -> None:
    """D-033: §10.2 DDL defines no explicit indexes; only sqlite_autoindex_* expected."""
    connection = sqlite3.connect(tmp_path / "indexes.sqlite")
    initialize_sqlite(connection)
    for table in SECTION_10_2_TABLE_SPECS:
        indexes = sqlite_indexes(connection, table)
        custom = [name for name in indexes if not name.startswith("sqlite_autoindex_")]
        assert custom == [], f"{table} has unexpected custom indexes: {custom}"
    connection.close()


def test_section_10_2_sqlite_tables_exist_with_required_columns(tmp_path: Path) -> None:
    connection = sqlite3.connect(tmp_path / "schema.sqlite")
    initialize_sqlite(connection)
    assert_section_10_2_sqlite(connection)
    connection.close()


def test_xp_ledger_immutability_triggers_registered(tmp_path: Path) -> None:
    connection = sqlite3.connect(tmp_path / "triggers.sqlite")
    initialize_sqlite(connection)
    triggers = xp_ledger_trigger_names(connection)
    for name in XP_LEDGER_TRIGGER_NAMES:
        assert name in triggers, f"missing xp_ledger trigger in sqlite_master: {name}"
        row = connection.execute(
            "SELECT sql FROM sqlite_master WHERE type='trigger' AND name=?",
            (name,),
        ).fetchone()
        assert row is not None
        sql = str(row[0]).upper()
        assert "BEFORE UPDATE" in sql or "BEFORE DELETE" in sql
    connection.close()


def test_sqlite_init_is_idempotent(tmp_path: Path) -> None:
    connection = sqlite3.connect(tmp_path / "idempotent.sqlite")
    initialize_sqlite(connection)
    initialize_sqlite(connection)
    assert_section_10_2_sqlite(connection)
    connection.close()


def test_sqlite_legacy_partial_tables_upgrade_to_section_10_2(tmp_path: Path) -> None:
    """D-031: partial legacy agents/tasks/xp_ledger must gain §10.2 columns via ADD COLUMN."""
    connection = sqlite3.connect(tmp_path / "legacy.sqlite")
    connection.executescript(
        """
        CREATE TABLE agents (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE tasks (
            id TEXT PRIMARY KEY,
            user_prompt TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending'
        );
        CREATE TABLE xp_ledger (
            id TEXT PRIMARY KEY,
            agent_id TEXT NOT NULL,
            event_type TEXT NOT NULL,
            xp_delta INTEGER NOT NULL,
            reason TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        """
    )
    initialize_sqlite(connection)
    assert_section_10_2_sqlite(connection)
    triggers = xp_ledger_trigger_names(connection)
    assert triggers == set(XP_LEDGER_TRIGGER_NAMES)
    connection.close()


def test_sqlite_forward_migrations_add_live_extensions_on_legacy_shape(tmp_path: Path) -> None:
    """Simulate pre-extension DB: core tables without live-only columns."""
    connection = sqlite3.connect(tmp_path / "legacy.sqlite")
    connection.executescript(
        """
        CREATE TABLE provider_configs (
            id TEXT PRIMARY KEY,
            provider_type TEXT NOT NULL,
            name TEXT NOT NULL,
            base_url TEXT NOT NULL,
            api_key_secret_ref TEXT NOT NULL DEFAULT '',
            default_model TEXT NOT NULL DEFAULT '',
            structured_output_mode TEXT NOT NULL DEFAULT 'json_prompt_validate_retry',
            is_active INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE task_attempts (
            id TEXT PRIMARY KEY,
            task_id TEXT NOT NULL,
            agent_id TEXT NOT NULL,
            output TEXT NOT NULL,
            used_skill_ids_json TEXT NOT NULL DEFAULT '[]',
            model_used TEXT NOT NULL DEFAULT '',
            provider_id TEXT,
            token_count INTEGER,
            latency_ms REAL,
            created_at TEXT NOT NULL
        );
        """
    )
    apply_sqlite_migrations(connection)
    provider_cols = sqlite_column_names(connection, "provider_configs")
    assert "provider_role" in provider_cols
    assert "timeout_seconds" in provider_cols
    assert "max_retries" in provider_cols
    attempt_cols = sqlite_column_names(connection, "task_attempts")
    assert "status" in attempt_cols
    connection.close()


def test_xp_ledger_triggers_reject_update_and_delete(tmp_path: Path) -> None:
    connection = sqlite3.connect(tmp_path / "ledger.sqlite")
    initialize_sqlite(connection)
    seed_xp_ledger_row(connection)
    assert_xp_ledger_append_only_rejected(
        connection, "UPDATE xp_ledger SET xp_delta = 99 WHERE id = 'x1'"
    )
    assert_xp_ledger_append_only_rejected(
        connection, "DELETE FROM xp_ledger WHERE id = 'x1'"
    )
    connection.close()


def test_kuzu_phase_1_node_and_rel_tables_exist(tmp_path: Path) -> None:
    _, connection, summary = bootstrap_kuzu(tmp_path / "kuzu_phase1")
    nodes = set(summary["nodes"])
    edges = set(summary["edges"])
    skipped = summary.get("skipped_phase1_rels", [])
    for name in KUZU_PHASE_1_NODE_TABLES:
        assert name in nodes, f"missing Phase 1 Kuzu node table: {name}"
    for name in KUZU_PHASE_1_REL_TABLES:
        if name in edges:
            continue
        skip = next((s for s in skipped if s.get("rel") == name), None)
        assert skip is not None, f"missing Phase 1 Kuzu rel table with no documented skip: {name}"
        from_node, to_node = KUZU_PHASE_1_REL_ENDPOINTS[name]
        assert from_node in nodes and to_node in nodes, (
            f"unexpected skip for {name}: endpoints exist but rel missing; skip={skip}"
        )


def test_kuzu_phase_1_rel_skip_reasons_document_endpoint_gaps(tmp_path: Path) -> None:
    """When an endpoint node is absent, rel creation is skipped with an explicit reason."""
    _, _, summary = bootstrap_kuzu(tmp_path / "kuzu_skip_doc")
    skipped = summary.get("skipped_phase1_rels", [])
    assert skipped == [], "fresh Brain init should create all Phase 1 rels; document if not"
    for rel_name, (from_node, to_node) in KUZU_PHASE_1_REL_ENDPOINTS.items():
        assert rel_name in summary["edges"], rel_name
        assert from_node in summary["nodes"] and to_node in summary["nodes"]


def test_kuzu_init_is_idempotent(tmp_path: Path) -> None:
    _, connection, _ = bootstrap_kuzu(tmp_path / "kuzu_idempotent")
    from app.db.kuzudb import initialize_kuzu

    summary_second = initialize_kuzu(connection)
    assert "Agent" in summary_second["nodes"]
    assert "MODEL_ASSIGNED_TO_ROLE" in summary_second["edges"]


def test_kuzu_new_node_tables_include_metadata_properties(tmp_path: Path) -> None:
    """D-030 new node tables carry §10.3 metadata fields on fresh install."""
    _, connection, _ = bootstrap_kuzu(tmp_path / "kuzu_meta")
    now = "2026-01-01T00:00:00Z"
    connection.execute(
        f"""
        CREATE (d:Domain {{
            id: 'dom-1',
            name: 'general',
            created_at: '{now}',
            source: 'system',
            confidence: 'high',
            updated_at: '{now}',
            last_verified_at: '{now}',
            expiry_policy: '',
            owner: 'system',
            status: 'active',
            embedding_model: 'test-embed',
            embedding_dim: 768
        }})
        """
    )
    row = connection.execute(
        """
        MATCH (d:Domain {id: 'dom-1'})
        RETURN d.source, d.confidence, d.embedding_model, d.embedding_dim, d.status
        """
    )
    assert row.has_next()
    source, confidence, embedding_model, embedding_dim, status = row.get_next()
    assert source == "system"
    assert confidence == "high"
    assert embedding_model == "test-embed"
    assert int(embedding_dim) == 768
    assert status == "active"
    assert "Domain" in KUZU_PHASE_1_NEW_NODE_TABLES
