"""SkillLifecycleService unit and integration tests."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest
import sqlite3

from app.db.kuzudb import bootstrap_kuzu
from app.db.sqlite import initialize_sqlite
from app.services.skill_lifecycle_service import SkillLifecycleService


@pytest.fixture
def lifecycle_db(tmp_path: Path) -> tuple[sqlite3.Connection, object, SkillLifecycleService]:
    sqlite = sqlite3.connect(tmp_path / "skills.sqlite")
    sqlite.row_factory = sqlite3.Row
    sqlite.execute("PRAGMA foreign_keys = ON")
    initialize_sqlite(sqlite)
    sqlite.execute(
        """
        INSERT INTO agents (id, name, created_at, updated_at)
        VALUES ('agent-1', 'TestMon', '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')
        """
    )
    sqlite.execute(
        """
        INSERT INTO tasks (id, user_prompt, status, domain, started_at)
        VALUES ('task-1', 'probe', 'running', 'general', '2026-01-01T00:00:00Z')
        """
    )
    sqlite.commit()
    _, kuzu_conn, _ = bootstrap_kuzu(tmp_path / "kuzu_brain")
    service = SkillLifecycleService(sqlite, kuzu_conn)
    return sqlite, kuzu_conn, service


def test_create_skill_syncs_kuzu_node(lifecycle_db) -> None:
    sqlite, kuzu_conn, service = lifecycle_db
    skill_id = service.create_skill(
        name="Probe Move",
        purpose="Exercise sync",
        domain="code",
    )

    row = sqlite.execute("SELECT * FROM skills WHERE id = ?", (skill_id,)).fetchone()
    assert row is not None
    assert row["status"] == "candidate"
    assert row["trust_level"] == "untrusted"
    assert int(row["version"]) == 1

    result = kuzu_conn.execute(
        "MATCH (s:Skill {id: $id}) RETURN s.name, s.status, s.trust_level",
        {"id": skill_id},
    )
    assert result.has_next()
    krow = result.get_next()
    assert krow[0] == "Probe Move"
    assert krow[1] == "candidate"
    assert krow[2] == "untrusted"


@pytest.mark.parametrize(
    "current,new_status,allowed",
    [
        ("candidate", "probation", True),
        ("candidate", "rejected", True),
        ("probation", "active", True),
        ("active", "mastered", True),
        ("candidate", "active", False),
        ("probation", "mastered", False),
        ("active", "probation", False),
        ("mastered", "active", False),
    ],
)
def test_transition_status_allowed_and_forbidden(
    lifecycle_db, current: str, new_status: str, allowed: bool
) -> None:
    _, _, service = lifecycle_db
    skill_id = service.create_skill(name="T", purpose="p")
    if current != "candidate":
        service.transition_status(skill_id, "probation")
    if current in ("active", "mastered"):
        service.transition_status(skill_id, "active")
    if current == "mastered":
        service.transition_status(skill_id, "mastered")

    if allowed:
        service.transition_status(skill_id, new_status)
        row = service.get_skill(skill_id)
        assert row is not None
        assert row["status"] == new_status
    else:
        with pytest.raises(ValueError, match="invalid status transition"):
            service.transition_status(skill_id, new_status)


def test_archive_creates_tombstone_chain(lifecycle_db) -> None:
    sqlite, kuzu_conn, service = lifecycle_db
    skill_id = service.create_skill(name="Retire Me", purpose="old move")
    tombstone_id = service.archive_skill(
        skill_id,
        removal_reason="superseded",
        embedding_hash="hash-abc",
    )

    skill_row = sqlite.execute("SELECT status FROM skills WHERE id = ?", (skill_id,)).fetchone()
    assert skill_row is not None
    assert skill_row["status"] == "archived"

    tomb = sqlite.execute(
        "SELECT * FROM skill_tombstones WHERE id = ?", (tombstone_id,)
    ).fetchone()
    assert tomb is not None
    assert tomb["old_skill_name"] == "Retire Me"
    assert tomb["removal_reason"] == "superseded"

    chain = kuzu_conn.execute(
        """
        MATCH (s:Skill {id: $skill_id})-[h:SKILL_HAS_TOMBSTONE]->(st:SkillTombstone {id: $tombstone_id})
        RETURN s.status, st.old_skill_name, h.linked_at
        """,
        {"skill_id": skill_id, "tombstone_id": tombstone_id},
    )
    assert chain.has_next()
    chain_row = chain.get_next()
    assert chain_row[0] == "archived"
    assert chain_row[1] == "Retire Me"
    assert chain_row[2]


def test_create_rolls_back_on_kuzu_failure(lifecycle_db) -> None:
    sqlite, kuzu_conn, service = lifecycle_db
    kuzu_stub = MagicMock(name="kuzu_stub")
    kuzu_stub.execute.side_effect = RuntimeError("kuzu write failed")
    failing = SkillLifecycleService(sqlite, kuzu_stub)

    with pytest.raises(RuntimeError, match="kuzu write failed"):
        failing.create_skill(name="Ghost", purpose="should not persist")

    count = sqlite.execute("SELECT COUNT(*) AS n FROM skills").fetchone()
    assert int(count["n"]) == 0

    # live kuzu still works
    skill_id = service.create_skill(name="Real", purpose="ok")
    assert service.get_skill(skill_id) is not None


def test_list_equipped_moves_slot_ordering(lifecycle_db) -> None:
    sqlite, _, service = lifecycle_db
    now = "2026-01-01T00:00:00Z"
    later = "2026-01-02T00:00:00Z"

    specs = [
        ("s1", "active", 0, now),
        ("s2", "active", 1, now),
        ("s3", "probation", 0, later),
        ("s4", "mastered", 0, now),
        ("s5", "draft", 1, later),
        ("s6", "archived", 1, later),
        ("s7", "rejected", 1, later),
        ("s8", "candidate", 0, later),
    ]
    for sid, status, pinned, used_at in specs:
        sqlite.execute(
            """
            INSERT INTO skills (
                id, name, purpose, domain, status, trust_level, pinned,
                created_at, updated_at, last_used_at
            ) VALUES (?, ?, 'p', 'general', ?, 'untrusted', ?, ?, ?, ?)
            """,
            (sid, f"Skill {sid}", status, pinned, now, now, used_at),
        )
    sqlite.commit()

    equipped = service.list_equipped_moves(1, slot_capacity=4)
    ids = [row["id"] for row in equipped]
    assert len(ids) == 4
    assert ids[0] == "s5"
    assert ids[1] == "s2"
    assert set(ids) == {"s5", "s2", "s3", "s1"} or set(ids) == {"s5", "s2", "s3", "s4"}
    assert "s6" not in ids
    assert "s7" not in ids
    assert "s8" not in ids
