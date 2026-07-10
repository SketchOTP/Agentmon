from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from app.db.kuzudb import (
    archive_skill_as_tombstone,
    bootstrap_kuzu,
    create_skill,
    record_skill_usage,
    sync_skill_has_tombstone_to_kuzu,
    sync_skill_tombstone_to_kuzu,
    sync_skill_to_kuzu,
    sync_task_to_kuzu,
    sync_task_used_skill_to_kuzu,
    update_skill,
)
from app.db.sqlite import initialize_sqlite


def test_kuzu_skills_and_tombstones_ddl(tmp_path: Path) -> None:
    db_path = tmp_path / "kuzu_test_db"
    _, connection, summary = bootstrap_kuzu(db_path)

    assert "Skill" in summary["nodes"]
    assert "SkillTombstone" in summary["nodes"]
    assert "TASK_USED_SKILL" in summary["edges"]
    assert "SKILL_HAS_TOMBSTONE" in summary["edges"]

    connection.execute(
        """
        CREATE (t:Task {
            id: 't-test-1', status: 'completed', domain: 'general', created_at: '2026-01-01T00:00:00Z'
        })
        """
    )

    connection.execute(
        """
        CREATE (s:Skill {
            id: 's-test-1', name: 'Test Skill', purpose: 'To test kuzu schema',
            domain: 'general', version: 1, status: 'active', trust_level: 'trusted',
            procedure: 'echo "hello"', inputs_schema_json: '{}', outputs_schema_json: '{}',
            safety_notes: '', pinned: true, usage_count: 5, success_count: 4,
            failure_count: 1, success_rate: 0.8, avg_score_delta: 1.5,
            token_cost_avg: 120.0, created_at: '2026-01-01T00:00:00Z',
            updated_at: '2026-01-01T00:00:00Z', last_used_at: '2026-01-01T00:05:00Z'
        })
        """
    )

    connection.execute(
        """
        CREATE (st:SkillTombstone {
            id: 'st-test-1', old_skill_name: 'Old Test Skill',
            old_skill_purpose: 'Old purpose', removal_reason: 'superseded',
            embedding_hash: 'abc123hash', archived_at: '2026-01-02T00:00:00Z'
        })
        """
    )

    connection.execute(
        """
        MATCH (t:Task {id: 't-test-1'}), (s:Skill {id: 's-test-1'})
        CREATE (t)-[:TASK_USED_SKILL {used_at: '2026-01-01T00:02:00Z'}]->(s)
        """
    )

    connection.execute(
        """
        MATCH (s:Skill {id: 's-test-1'}), (st:SkillTombstone {id: 'st-test-1'})
        CREATE (s)-[:SKILL_HAS_TOMBSTONE {linked_at: '2026-01-02T00:01:00Z'}]->(st)
        """
    )

    res = connection.execute(
        """
        MATCH (t:Task)-[u:TASK_USED_SKILL]->(s:Skill)-[h:SKILL_HAS_TOMBSTONE]->(st:SkillTombstone)
        RETURN t.id, s.name, st.old_skill_name, u.used_at, h.linked_at, s.pinned, s.success_rate
        """
    )
    assert res.has_next()
    row = res.get_next()
    assert row[0] == "t-test-1"
    assert row[1] == "Test Skill"
    assert row[2] == "Old Test Skill"
    assert row[3] == "2026-01-01T00:02:00Z"
    assert row[4] == "2026-01-02T00:01:00Z"
    assert row[5] is True
    assert abs(row[6] - 0.8) < 1e-5


def test_sqlite_kuzu_skill_sync_on_create_update_and_archive(tmp_path: Path) -> None:
    sqlite = sqlite3.connect(tmp_path / "agentmon.sqlite")
    sqlite.row_factory = sqlite3.Row
    sqlite.execute("PRAGMA foreign_keys = ON")
    initialize_sqlite(sqlite)
    sqlite.execute(
        """
        INSERT INTO agents (id, name, created_at, updated_at)
        VALUES ('agent-1', 'SyncMon', '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')
        """
    )
    sqlite.execute(
        """
        INSERT INTO tasks (id, user_prompt, status, domain, started_at)
        VALUES ('task-1', 'sync probe', 'running', 'general', '2026-01-01T00:00:00Z')
        """
    )
    sqlite.commit()

    _, kuzu_conn, _ = bootstrap_kuzu(tmp_path / "kuzu_brain")

    task_row = sqlite.execute("SELECT * FROM tasks WHERE id = 'task-1'").fetchone()
    assert task_row is not None
    sync_task_to_kuzu(kuzu_conn, task_row)

    skill_id = create_skill(
        sqlite,
        kuzu_conn,
        skill_id="skill-1",
        name="Probe Move",
        purpose="Exercise sync",
        domain="general",
        pinned=1,
        usage_count=2,
        success_count=1,
        failure_count=1,
        success_rate=0.5,
        avg_score_delta=1.25,
        token_cost_avg=99.5,
    )
    sqlite.commit()

    skill_result = kuzu_conn.execute(
        """
        MATCH (s:Skill {id: $id})
        RETURN s.pinned, s.usage_count, s.success_rate, s.avg_score_delta, s.token_cost_avg
        """,
        {"id": skill_id},
    )
    assert skill_result.has_next()
    skill_row = skill_result.get_next()
    assert skill_row[0] is True
    assert int(skill_row[1]) == 2
    assert abs(float(skill_row[2]) - 0.5) < 1e-5
    assert abs(float(skill_row[3]) - 1.25) < 1e-5
    assert abs(float(skill_row[4]) - 99.5) < 1e-5

    usage_id = record_skill_usage(
        sqlite,
        kuzu_conn,
        skill_id=skill_id,
        task_id="task-1",
        usage_id="usage-1",
        created_at="2026-01-01T00:03:00Z",
        selected=1,
        applied=1,
    )
    sqlite.commit()
    assert usage_id == "usage-1"

    edge_result = kuzu_conn.execute(
        """
        MATCH (t:Task {id: 'task-1'})-[u:TASK_USED_SKILL]->(s:Skill {id: 'skill-1'})
        RETURN u.used_at
        """
    )
    assert edge_result.has_next()
    assert edge_result.get_next()[0] == "2026-01-01T00:03:00Z"

    update_skill(
        sqlite,
        kuzu_conn,
        skill_id,
        success_rate=0.75,
        usage_count=3,
        pinned=0,
    )
    sqlite.commit()

    updated = kuzu_conn.execute(
        "MATCH (s:Skill {id: $id}) RETURN s.pinned, s.usage_count, s.success_rate",
        {"id": skill_id},
    )
    assert updated.has_next()
    updated_row = updated.get_next()
    assert updated_row[0] is False
    assert int(updated_row[1]) == 3
    assert abs(float(updated_row[2]) - 0.75) < 1e-5

    tombstone_id = archive_skill_as_tombstone(
        sqlite,
        kuzu_conn,
        skill_id,
        removal_reason="superseded",
        embedding_hash="hash-abc",
        tombstone_id="tomb-1",
        archived_at="2026-01-02T00:00:00Z",
    )
    sqlite.commit()
    assert tombstone_id == "tomb-1"

    chain = kuzu_conn.execute(
        """
        MATCH (s:Skill {id: $skill_id})-[h:SKILL_HAS_TOMBSTONE]->(st:SkillTombstone {id: $tombstone_id})
        RETURN s.status, st.old_skill_name, st.removal_reason, h.linked_at
        """,
        {"skill_id": skill_id, "tombstone_id": tombstone_id},
    )
    assert chain.has_next()
    chain_row = chain.get_next()
    assert chain_row[0] == "archived"
    assert chain_row[1] == "Probe Move"
    assert chain_row[2] == "superseded"
    assert chain_row[3] == "2026-01-02T00:00:00Z"

    sqlite.close()


def test_sync_helpers_update_existing_nodes_and_edges(tmp_path: Path) -> None:
    _, kuzu_conn, _ = bootstrap_kuzu(tmp_path / "kuzu_sync")

    sync_task_to_kuzu(
        kuzu_conn,
        {
            "id": "task-x",
            "status": "running",
            "domain": "code",
            "started_at": "2026-01-01T00:00:00Z",
        },
    )
    sync_task_to_kuzu(
        kuzu_conn,
        {
            "id": "task-x",
            "status": "completed",
            "domain": "code",
            "started_at": "2026-01-01T00:00:00Z",
        },
    )

    sync_skill_to_kuzu(
        kuzu_conn,
        {
            "id": "skill-x",
            "name": "Draft",
            "purpose": "p",
            "domain": "general",
            "version": 1,
            "status": "draft",
            "trust_level": "untrusted",
            "procedure": "",
            "inputs_schema_json": "{}",
            "outputs_schema_json": "{}",
            "safety_notes": "",
            "pinned": 0,
            "usage_count": 0,
            "success_count": 0,
            "failure_count": 0,
            "success_rate": 0.0,
            "avg_score_delta": 0.0,
            "token_cost_avg": None,
            "created_at": "2026-01-01T00:00:00Z",
            "updated_at": "2026-01-01T00:00:00Z",
            "last_used_at": None,
        },
    )
    sync_skill_to_kuzu(
        kuzu_conn,
        {
            "id": "skill-x",
            "name": "Active",
            "purpose": "p",
            "domain": "general",
            "version": 2,
            "status": "active",
            "trust_level": "trusted",
            "procedure": "",
            "inputs_schema_json": "{}",
            "outputs_schema_json": "{}",
            "safety_notes": "",
            "pinned": 1,
            "usage_count": 1,
            "success_count": 1,
            "failure_count": 0,
            "success_rate": 1.0,
            "avg_score_delta": 2.0,
            "token_cost_avg": 10.0,
            "created_at": "2026-01-01T00:00:00Z",
            "updated_at": "2026-01-02T00:00:00Z",
            "last_used_at": "2026-01-02T00:00:00Z",
        },
    )

    sync_skill_tombstone_to_kuzu(
        kuzu_conn,
        {
            "id": "tomb-x",
            "old_skill_name": "Active",
            "old_skill_purpose": "p",
            "removal_reason": "retired",
            "embedding_hash": "h1",
            "archived_at": "2026-01-03T00:00:00Z",
        },
    )
    sync_task_used_skill_to_kuzu(
        kuzu_conn,
        task_id="task-x",
        skill_id="skill-x",
        used_at="2026-01-01T00:01:00Z",
    )
    sync_task_used_skill_to_kuzu(
        kuzu_conn,
        task_id="task-x",
        skill_id="skill-x",
        used_at="2026-01-01T00:02:00Z",
    )
    sync_skill_has_tombstone_to_kuzu(
        kuzu_conn,
        skill_id="skill-x",
        tombstone_id="tomb-x",
        linked_at="2026-01-03T00:00:00Z",
    )
    sync_skill_has_tombstone_to_kuzu(
        kuzu_conn,
        skill_id="skill-x",
        tombstone_id="tomb-x",
        linked_at="2026-01-03T00:01:00Z",
    )

    task_status = kuzu_conn.execute(
        "MATCH (t:Task {id: 'task-x'}) RETURN t.status"
    )
    assert task_status.has_next()
    assert task_status.get_next()[0] == "completed"

    skill_props = kuzu_conn.execute(
        "MATCH (s:Skill {id: 'skill-x'}) RETURN s.name, s.version, s.pinned, s.success_rate"
    )
    assert skill_props.has_next()
    props = skill_props.get_next()
    assert props[0] == "Active"
    assert int(props[1]) == 2
    assert props[2] is True
    assert abs(float(props[3]) - 1.0) < 1e-5

    used_at = kuzu_conn.execute(
        """
        MATCH (:Task {id: 'task-x'})-[u:TASK_USED_SKILL]->(:Skill {id: 'skill-x'})
        RETURN u.used_at
        """
    )
    assert used_at.has_next()
    assert used_at.get_next()[0] == "2026-01-01T00:02:00Z"

    linked_at = kuzu_conn.execute(
        """
        MATCH (:Skill {id: 'skill-x'})-[h:SKILL_HAS_TOMBSTONE]->(:SkillTombstone {id: 'tomb-x'})
        RETURN h.linked_at
        """
    )
    assert linked_at.has_next()
    assert linked_at.get_next()[0] == "2026-01-03T00:01:00Z"
