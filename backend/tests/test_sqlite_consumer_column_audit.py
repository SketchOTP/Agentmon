"""D-035/D-036: §10.2 consumer SQL column audit — auto-discovery + must-include guard."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.schemas.sqlite_ddl import SECTION_10_2_SQLITE_TABLES, SECTION_10_2_TABLE_SPECS
from tests.sqlite_consumer_audit_helpers import (
    CORE_TABLE_SERVICE_MANIFEST,
    MUST_INCLUDE_CONSUMER_PATHS,
    audit_consumer_files,
    discover_raw_sql_consumers,
    enforced_consumer_inventory,
    grep_non_section_10_2_consumers,
    iter_consumer_py_files,
)

BACKEND_ROOT = Path(__file__).resolve().parents[1]


def test_section_10_2_consumer_audit_artifact_committed() -> None:
    """Audit artifact must remain in repo with coverage closure statement."""
    report = BACKEND_ROOT / "docs" / "SECTION_10_2_CONSUMER_AUDIT.md"
    assert report.is_file(), "missing backend/docs/SECTION_10_2_CONSUMER_AUDIT.md"
    text = report.read_text(encoding="utf-8")
    assert "SECTION_10_2_TABLE_SPECS" in text
    assert "Zero unresolved §10.2 column mismatches remain" in text
    assert "non-§10.2" in text.lower() or "Non-§10.2" in text
    for path in sorted(MUST_INCLUDE_CONSUMER_PATHS):
        assert path in text, f"audit artifact missing must-include consumer {path}"


def test_core_table_service_manifest_paths_are_discovered() -> None:
    """D-037: every manifest path must appear in discover ∪ MUST_INCLUDE."""
    inventory = discover_raw_sql_consumers() | MUST_INCLUDE_CONSUMER_PATHS
    path_tables: dict[str, list[str]] = {}
    for table, paths in CORE_TABLE_SERVICE_MANIFEST.items():
        for path in paths:
            if path not in inventory:
                path_tables.setdefault(path, []).append(table)
    if path_tables:
        lines = [
            f"  {path} (listed under: {', '.join(sorted(tables))})"
            for path, tables in sorted(path_tables.items())
        ]
        pytest.fail(
            "CORE_TABLE_SERVICE_MANIFEST paths absent from "
            "discover_raw_sql_consumers() ∪ MUST_INCLUDE_CONSUMER_PATHS:\n"
            + "\n".join(lines)
        )


def test_must_include_consumers_are_enforced() -> None:
    """D-036: four previously omitted consumers must stay in the enforced inventory."""
    inventory = enforced_consumer_inventory()
    missing = sorted(MUST_INCLUDE_CONSUMER_PATHS - inventory)
    assert not missing, f"must-include consumers absent from inventory: {missing}"
    scanned = {str(p.relative_to(BACKEND_ROOT)) for p in iter_consumer_py_files()}
    missing_on_disk = sorted(MUST_INCLUDE_CONSUMER_PATHS - scanned)
    assert not missing_on_disk, f"must-include paths missing on disk: {missing_on_disk}"


def test_auto_discovery_plus_must_include_defines_enforced_inventory() -> None:
    """Enforced inventory is discover ∪ MUST_INCLUDE (no silent manual drift list)."""
    discovered = discover_raw_sql_consumers()
    enforced = enforced_consumer_inventory()
    assert enforced == discovered | MUST_INCLUDE_CONSUMER_PATHS
    assert "app/api/golden.py" in enforced  # delegate: no inline SQL, must-include only


def test_enforced_inventory_is_documented_in_audit_artifact() -> None:
    """Fail when a discovered/enforced consumer is missing from the committed artifact.

    New raw-SQL consumers are auto-added to ``enforced_consumer_inventory``; this
    gate requires regenerating ``SECTION_10_2_CONSUMER_AUDIT.md`` so coverage stays
    documented. Without that refresh the new file is 'not represented' in the artifact.
    """
    report = BACKEND_ROOT / "docs" / "SECTION_10_2_CONSUMER_AUDIT.md"
    text = report.read_text(encoding="utf-8")
    missing = sorted(p for p in enforced_consumer_inventory() if p not in text)
    assert not missing, (
        "enforced consumers missing from SECTION_10_2_CONSUMER_AUDIT.md — "
        f"regenerate artifact: {missing}"
    )


def test_new_raw_sql_consumer_is_auto_discovered() -> None:
    """Probe: a new SQL file under scan roots must enter discovery + enforced set."""
    probe = BACKEND_ROOT / "tests" / "_d036_probe_consumer.py"
    try:
        probe.write_text(
            'SQL = "SELECT id FROM agents WHERE id = ?"\n',
            encoding="utf-8",
        )
        discovered = discover_raw_sql_consumers()
        assert "tests/_d036_probe_consumer.py" in discovered
        assert "tests/_d036_probe_consumer.py" in enforced_consumer_inventory()
        # Artifact gate would fail until docs regenerated (probe path not in md).
        artifact = (BACKEND_ROOT / "docs" / "SECTION_10_2_CONSUMER_AUDIT.md").read_text(
            encoding="utf-8"
        )
        assert "tests/_d036_probe_consumer.py" not in artifact
    finally:
        if probe.exists():
            probe.unlink()


def test_section_10_2_consumer_columns_match_spec() -> None:
    """Fail when any §10.2 column token in consumer SQL is absent from the spec."""
    _refs, mismatches, _table_files = audit_consumer_files()
    if mismatches:
        lines = [
            f"{m.file}:{m.line} {m.table}.{m.column} — {m.sql_snippet!r}"
            for m in mismatches
        ]
        pytest.fail("§10.2 consumer column drift detected:\n" + "\n".join(lines))


def test_section_10_2_tables_have_canonical_spec() -> None:
    assert set(SECTION_10_2_TABLE_SPECS) == set(SECTION_10_2_SQLITE_TABLES)


def test_non_section_10_2_tables_documented_separately() -> None:
    """Non-§10.2 inventory is populated for audit artifact cross-check."""
    non_10_2 = grep_non_section_10_2_consumers()
    assert "birth_certificates" in non_10_2
    assert "audit_log" in non_10_2
    assert "origin_sessions" in non_10_2


def test_must_include_files_have_documented_table_refs() -> None:
    """Each must-include path has table/column refs in inventory or is SQL-delegate."""
    refs, mismatches, table_files = audit_consumer_files()
    assert not mismatches
    # kuzudb / audit_ledger / test_agent_summary must appear in table maps
    assert "app/db/kuzudb.py" in table_files.get("skills", set())
    assert "app/api/audit_ledger.py" in table_files.get("xp_ledger", set())
    assert "tests/test_agent_summary.py" in table_files.get("agents", set())
    # golden.py is a route delegate with no inline SQL — still in enforced inventory
    assert "app/api/golden.py" in enforced_consumer_inventory()
    by_file = {r.file: True for r in refs}
    assert by_file.get("app/db/kuzudb.py")
    assert by_file.get("app/api/audit_ledger.py")
    assert by_file.get("tests/test_agent_summary.py")
