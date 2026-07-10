"""D-033: Kuzu Phase 1 relationship-table verification (regression-focused)."""

from __future__ import annotations

from pathlib import Path

from app.db.kuzudb import (
    KUZU_PHASE_1_REL_ENDPOINTS,
    KUZU_PHASE_1_REL_TABLES,
    bootstrap_kuzu,
)


def test_phase_1_relationship_table_canonical_count_is_nineteen() -> None:
    assert len(KUZU_PHASE_1_REL_TABLES) == 19
    assert len(KUZU_PHASE_1_REL_ENDPOINTS) == 19
    assert set(KUZU_PHASE_1_REL_TABLES) == set(KUZU_PHASE_1_REL_ENDPOINTS)


def test_all_nineteen_phase_1_relationship_tables_active_on_fresh_init(tmp_path: Path) -> None:
    _, _, summary = bootstrap_kuzu(tmp_path / "kuzu_rel_audit")
    skipped = summary.get("skipped_phase1_rels", [])
    assert skipped == [], f"unexpected skipped Phase-1 rels: {skipped}"
    edges = set(summary["edges"])
    nodes = set(summary["nodes"])
    for rel_name in KUZU_PHASE_1_REL_TABLES:
        assert rel_name in edges, f"missing Phase-1 rel table: {rel_name}"
        from_node, to_node = KUZU_PHASE_1_REL_ENDPOINTS[rel_name]
        assert from_node in nodes, f"{rel_name} missing FROM node {from_node}"
        assert to_node in nodes, f"{rel_name} missing TO node {to_node}"


def test_phase_1_relationship_tables_match_canonical_ddl_keys() -> None:
    from app.db.kuzudb import KUZU_PHASE_1_REL_DDL

    assert set(KUZU_PHASE_1_REL_TABLES) == set(KUZU_PHASE_1_REL_DDL)
