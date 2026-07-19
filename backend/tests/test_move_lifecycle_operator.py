"""Operator move lifecycle action tests (D-057)."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from tests.conftest import complete_origin


def _create_probation_skill(client: TestClient, name: str = "Lifecycle Probe") -> str:
    complete_origin(client)
    create = client.post(
        "/api/moves",
        json={
            "name": name,
            "purpose": "Probe operator lifecycle.",
            "domain": "general",
            "procedure": "step",
        },
    )
    assert create.status_code == 201, create.text
    skill_id = create.json()["id"]
    promote = client.patch(f"/api/moves/{skill_id}", json={"status": "probation"})
    assert promote.status_code == 200, promote.text
    return skill_id


def _seed_usage(
    sqlite: sqlite3.Connection,
    skill_id: str,
    *,
    usage_count: int,
    helped_count: int,
    hurt_count: int = 0,
    irrelevant_count: int = 0,
    last_used_at: str | None = None,
) -> None:
    task_id = "task-lifecycle-1"
    sqlite.execute(
        """
        INSERT OR IGNORE INTO tasks (id, user_prompt, status, domain, started_at)
        VALUES (?, 'probe', 'completed', 'general', ?)
        """,
        (task_id, datetime.now(UTC).isoformat()),
    )
    for index in range(usage_count):
        helped = 1 if index < helped_count else 0
        hurt = 1 if index < helped_count + hurt_count and not helped else 0
        irrelevant = 1 if index >= helped_count + hurt_count else 0
        if index < helped_count:
            hurt = 0
            irrelevant = 0
        elif index < helped_count + hurt_count:
            helped = 0
            irrelevant = 0
        else:
            helped = 0
            hurt = 0
        sqlite.execute(
            """
            INSERT INTO skill_usage (
                id, skill_id, task_id, helped, hurt, irrelevant, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                f"usage-{skill_id}-{index}",
                skill_id,
                task_id,
                helped,
                hurt,
                irrelevant,
                last_used_at or datetime.now(UTC).isoformat(),
            ),
        )
    sqlite.execute(
        """
        UPDATE skills SET last_used_at = ? WHERE id = ?
        """,
        (last_used_at or datetime.now(UTC).isoformat(), skill_id),
    )
    sqlite.commit()


def _latest_lifecycle_audit(sqlite: sqlite3.Connection) -> sqlite3.Row | None:
    return sqlite.execute(
        """
        SELECT * FROM audit_log
        WHERE action = 'move_lifecycle_action' AND outcome = 'success'
        ORDER BY id DESC LIMIT 1
        """
    ).fetchone()


def test_list_moves_does_not_mutate_status(client: TestClient) -> None:
    skill_id = _create_probation_skill(client)
    sqlite: sqlite3.Connection = client.app.state.sqlite  # type: ignore[attr-defined]
    before = sqlite.execute("SELECT status FROM skills WHERE id = ?", (skill_id,)).fetchone()
    assert before is not None

    response = client.get("/api/moves")
    assert response.status_code == 200

    after = sqlite.execute("SELECT status FROM skills WHERE id = ?", (skill_id,)).fetchone()
    assert after is not None
    assert after["status"] == before["status"]


def test_promote_action_changes_status_only(client: TestClient) -> None:
    skill_id = _create_probation_skill(client, "Promote Me")
    sqlite: sqlite3.Connection = client.app.state.sqlite  # type: ignore[attr-defined]
    _seed_usage(sqlite, skill_id, usage_count=7, helped_count=6)

    response = client.post(
        f"/api/moves/{skill_id}/lifecycle-action",
        json={"action": "promote_to_active"},
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["previous_status"] == "probation"
    assert payload["new_status"] == "active"
    assert payload["action"] == "promote_to_active"

    row = sqlite.execute(
        "SELECT status, trust_level FROM skills WHERE id = ?", (skill_id,)
    ).fetchone()
    assert row is not None
    assert row["status"] == "active"
    assert row["trust_level"] == "untrusted"


def test_archive_action_preserves_row_and_history(client: TestClient) -> None:
    skill_id = _create_probation_skill(client, "Archive Me")
    sqlite: sqlite3.Connection = client.app.state.sqlite  # type: ignore[attr-defined]
    old = (datetime.now(UTC) - timedelta(days=45)).isoformat()
    _seed_usage(sqlite, skill_id, usage_count=3, helped_count=2, last_used_at=old)

    response = client.post(
        f"/api/moves/{skill_id}/lifecycle-action",
        json={"action": "archive_move"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["new_status"] == "archived"

    skill_row = sqlite.execute("SELECT * FROM skills WHERE id = ?", (skill_id,)).fetchone()
    assert skill_row is not None
    assert skill_row["status"] == "archived"
    assert skill_row["name"] == "Archive Me"

    tombstones = sqlite.execute(
        "SELECT COUNT(*) AS n FROM skill_tombstones WHERE old_skill_name = ?",
        ("Archive Me",),
    ).fetchone()
    assert int(tombstones["n"]) == 1


def test_quarantine_action_preserves_row(client: TestClient) -> None:
    skill_id = _create_probation_skill(client, "Quarantine Me")
    sqlite: sqlite3.Connection = client.app.state.sqlite  # type: ignore[attr-defined]
    _seed_usage(sqlite, skill_id, usage_count=3, helped_count=0, hurt_count=2)

    response = client.post(
        f"/api/moves/{skill_id}/lifecycle-action",
        json={"action": "quarantine_move"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["new_status"] == "rejected"

    row = sqlite.execute("SELECT * FROM skills WHERE id = ?", (skill_id,)).fetchone()
    assert row is not None
    assert row["status"] == "rejected"
    assert row["name"] == "Quarantine Me"


def test_restore_action_uses_probation_status(client: TestClient) -> None:
    skill_id = _create_probation_skill(client, "Restore Me")
    sqlite: sqlite3.Connection = client.app.state.sqlite  # type: ignore[attr-defined]
    _seed_usage(
        sqlite,
        skill_id,
        usage_count=4,
        helped_count=1,
        irrelevant_count=3,
    )
    client.patch(f"/api/moves/{skill_id}", json={"status": "active"})

    response = client.post(
        f"/api/moves/{skill_id}/lifecycle-action",
        json={"action": "restore_to_testing"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["new_status"] == "probation"

    row = sqlite.execute("SELECT status FROM skills WHERE id = ?", (skill_id,)).fetchone()
    assert row is not None
    assert row["status"] == "probation"


def test_invalid_transition_rejected(client: TestClient) -> None:
    skill_id = _create_probation_skill(client, "Invalid Promote")
    sqlite: sqlite3.Connection = client.app.state.sqlite  # type: ignore[attr-defined]
    _seed_usage(sqlite, skill_id, usage_count=2, helped_count=1)

    response = client.post(
        f"/api/moves/{skill_id}/lifecycle-action",
        json={"action": "promote_to_active"},
    )
    assert response.status_code == 400
    assert "not allowed" in response.json()["detail"]


def test_lifecycle_action_writes_audit_record(client: TestClient) -> None:
    skill_id = _create_probation_skill(client, "Audit Me")
    sqlite: sqlite3.Connection = client.app.state.sqlite  # type: ignore[attr-defined]
    _seed_usage(sqlite, skill_id, usage_count=7, helped_count=6)

    response = client.post(
        f"/api/moves/{skill_id}/lifecycle-action",
        json={"action": "promote_to_active"},
    )
    assert response.status_code == 200, response.text

    audit_row = _latest_lifecycle_audit(sqlite)
    assert audit_row is not None
    details = json.loads(audit_row["details_json"])
    assert details["skill_id"] == skill_id
    assert details["previous_status"] == "probation"
    assert details["new_status"] == "active"
    assert details["action"] == "promote_to_active"
    assert details["proposal_at_time"] == "candidate_for_promotion"
    assert details["reason"]
    assert details["operator_initiated"] is True
    assert details["created_at"]


def test_lifecycle_action_does_not_write_xp_ledger(client: TestClient) -> None:
    skill_id = _create_probation_skill(client, "XP Safe Action")
    sqlite: sqlite3.Connection = client.app.state.sqlite  # type: ignore[attr-defined]
    _seed_usage(sqlite, skill_id, usage_count=7, helped_count=6)
    xp_before = sqlite.execute("SELECT COUNT(*) AS n FROM xp_ledger").fetchone()["n"]

    response = client.post(
        f"/api/moves/{skill_id}/lifecycle-action",
        json={"action": "promote_to_active"},
    )
    assert response.status_code == 200, response.text

    xp_after = sqlite.execute("SELECT COUNT(*) AS n FROM xp_ledger").fetchone()["n"]
    assert xp_after == xp_before


def test_lifecycle_action_does_not_change_evolution_stage(client: TestClient) -> None:
    skill_id = _create_probation_skill(client, "Evolution Safe Action")
    sqlite: sqlite3.Connection = client.app.state.sqlite  # type: ignore[attr-defined]
    _seed_usage(sqlite, skill_id, usage_count=7, helped_count=6)
    agent_id = sqlite.execute(
        "SELECT id FROM agents ORDER BY created_at ASC LIMIT 1"
    ).fetchone()["id"]
    before = sqlite.execute(
        "SELECT evolution_stage FROM agents WHERE id = ?", (agent_id,)
    ).fetchone()
    assert before is not None

    response = client.post(
        f"/api/moves/{skill_id}/lifecycle-action",
        json={"action": "promote_to_active"},
    )
    assert response.status_code == 200, response.text

    after = sqlite.execute(
        "SELECT evolution_stage FROM agents WHERE id = ?", (agent_id,)
    ).fetchone()
    assert after is not None
    assert after["evolution_stage"] == before["evolution_stage"]


def test_lifecycle_action_does_not_touch_avatar_tables(client: TestClient) -> None:
    skill_id = _create_probation_skill(client, "Avatar Safe Action")
    sqlite: sqlite3.Connection = client.app.state.sqlite  # type: ignore[attr-defined]
    _seed_usage(sqlite, skill_id, usage_count=7, helped_count=6)
    genomes_before = sqlite.execute("SELECT COUNT(*) AS n FROM avatar_genomes").fetchone()["n"]
    images_before = sqlite.execute("SELECT COUNT(*) AS n FROM avatar_images").fetchone()["n"]

    response = client.post(
        f"/api/moves/{skill_id}/lifecycle-action",
        json={"action": "promote_to_active"},
    )
    assert response.status_code == 200, response.text

    genomes_after = sqlite.execute("SELECT COUNT(*) AS n FROM avatar_genomes").fetchone()["n"]
    images_after = sqlite.execute("SELECT COUNT(*) AS n FROM avatar_images").fetchone()["n"]
    assert genomes_after == genomes_before
    assert images_after == images_before


def test_moves_response_includes_allowed_actions(client: TestClient) -> None:
    skill_id = _create_probation_skill(client, "Allowed Actions")
    sqlite: sqlite3.Connection = client.app.state.sqlite  # type: ignore[attr-defined]
    _seed_usage(sqlite, skill_id, usage_count=7, helped_count=6)

    response = client.get("/api/moves")
    assert response.status_code == 200
    skill = next(item for item in response.json()["skills"] if item["id"] == skill_id)
    assert skill["allowed_lifecycle_actions"] == ["promote_to_active"]
