"""Mastery governance promotion gate tests (D-064)."""

from __future__ import annotations

import json
import sqlite3

from fastapi.testclient import TestClient

from tests.conftest import complete_origin
from tests.test_move_mastery_readiness import (
    _create_active_skill,
    _seed_active_usage,
    _skill_row,
)
from tests.test_skillsmith_proposal import _agent_row, _xp_ledger_count
from tests.test_tasks import _evolution_event_count


def _mastery_review(client: TestClient) -> dict:
    response = client.post("/api/moves/mastery/review")
    assert response.status_code == 200, response.text
    return response.json()


def test_active_near_mastery_with_strong_evidence_becomes_mastered(
    client: TestClient,
) -> None:
    skill_id = _create_active_skill(client)
    sqlite = client.app.state.sqlite
    _seed_active_usage(
        sqlite,
        skill_id,
        usage_count=8,
        helped_count=8,
        selection_mode="autonomous",
    )

    payload = _mastery_review(client)
    assert payload["promoted_to_mastered"] >= 1
    row = sqlite.execute("SELECT status FROM skills WHERE id = ?", (skill_id,)).fetchone()
    assert row["status"] == "mastered"
    decision = next(d for d in payload["decisions"] if d["skill_id"] == skill_id)
    assert decision["decision"] == "promote_to_mastered"
    assert decision["readiness_label"] == "near_mastery"


def test_active_move_with_low_evidence_remains_active(client: TestClient) -> None:
    skill_id = _create_active_skill(client, name="Low Evidence Active")
    sqlite = client.app.state.sqlite
    _seed_active_usage(sqlite, skill_id, usage_count=2, helped_count=2)

    payload = _mastery_review(client)
    row = sqlite.execute("SELECT status FROM skills WHERE id = ?", (skill_id,)).fetchone()
    assert row["status"] == "active"
    decision = next(d for d in payload["decisions"] if d["skill_id"] == skill_id)
    assert decision["decision"] == "needs_more_evidence"


def test_hurt_blockers_prevent_mastery(client: TestClient) -> None:
    skill_id = _create_active_skill(client, name="Hurt Blocked")
    sqlite = client.app.state.sqlite
    _seed_active_usage(
        sqlite,
        skill_id,
        usage_count=8,
        helped_count=4,
        hurt_count=4,
    )

    payload = _mastery_review(client)
    row = sqlite.execute("SELECT status FROM skills WHERE id = ?", (skill_id,)).fetchone()
    assert row["status"] == "active"
    decision = next(d for d in payload["decisions"] if d["skill_id"] == skill_id)
    assert decision["decision"] == "block_mastery"


def test_hallucination_involvement_blocks_mastery(client: TestClient) -> None:
    skill_id = _create_active_skill(client, name="Hallucination Blocked")
    sqlite = client.app.state.sqlite
    _seed_active_usage(
        sqlite,
        skill_id,
        usage_count=8,
        helped_count=8,
        hallucination_on_index=3,
    )

    payload = _mastery_review(client)
    row = sqlite.execute("SELECT status FROM skills WHERE id = ?", (skill_id,)).fetchone()
    assert row["status"] == "active"
    decision = next(d for d in payload["decisions"] if d["skill_id"] == skill_id)
    assert decision["decision"] == "block_mastery"
    assert decision["blocking_reasons"]


def test_operator_forced_evidence_alone_cannot_promote_mastery(
    client: TestClient,
) -> None:
    skill_id = _create_active_skill(client, name="Operator Forced")
    sqlite = client.app.state.sqlite
    _seed_active_usage(
        sqlite,
        skill_id,
        usage_count=8,
        helped_count=8,
        selection_mode="operator_forced",
    )

    payload = _mastery_review(client)
    row = sqlite.execute("SELECT status FROM skills WHERE id = ?", (skill_id,)).fetchone()
    assert row["status"] == "active"
    decision = next(d for d in payload["decisions"] if d["skill_id"] == skill_id)
    assert decision["decision"] == "block_mastery"


def test_probation_move_cannot_become_mastered(client: TestClient) -> None:
    complete_origin(client)
    create = client.post(
        "/api/moves",
        json={
            "name": "Probation Only",
            "purpose": "Must not master from probation.",
            "domain": "coding",
            "procedure": "noop",
        },
    )
    assert create.status_code == 201
    skill_id = create.json()["id"]
    client.patch(f"/api/moves/{skill_id}", json={"status": "probation"})
    sqlite = client.app.state.sqlite
    _seed_active_usage(sqlite, skill_id, usage_count=8, helped_count=8)

    payload = _mastery_review(client)
    row = sqlite.execute("SELECT status FROM skills WHERE id = ?", (skill_id,)).fetchone()
    assert row["status"] == "probation"
    assert not any(d["skill_id"] == skill_id for d in payload["decisions"])


def test_proposed_move_cannot_become_mastered(client: TestClient) -> None:
    complete_origin(client)
    create = client.post(
        "/api/moves",
        json={
            "name": "Proposed Only",
            "purpose": "Must not master from proposed.",
            "domain": "coding",
            "procedure": "noop",
        },
    )
    assert create.status_code == 201
    skill_id = create.json()["id"]
    sqlite = client.app.state.sqlite
    sqlite.execute("UPDATE skills SET status = 'proposed' WHERE id = ?", (skill_id,))
    sqlite.commit()
    _seed_active_usage(sqlite, skill_id, usage_count=8, helped_count=8)

    payload = _mastery_review(client)
    row = sqlite.execute("SELECT status FROM skills WHERE id = ?", (skill_id,)).fetchone()
    assert row["status"] == "proposed"
    assert not any(d["skill_id"] == skill_id for d in payload["decisions"])


def test_rejected_move_cannot_become_mastered(client: TestClient) -> None:
    complete_origin(client)
    create = client.post(
        "/api/moves",
        json={
            "name": "Rejected Only",
            "purpose": "Must not master from rejected.",
            "domain": "coding",
            "procedure": "noop",
        },
    )
    assert create.status_code == 201
    skill_id = create.json()["id"]
    client.patch(f"/api/moves/{skill_id}", json={"status": "rejected"})
    sqlite = client.app.state.sqlite
    _seed_active_usage(sqlite, skill_id, usage_count=8, helped_count=8)

    payload = _mastery_review(client)
    row = sqlite.execute("SELECT status FROM skills WHERE id = ?", (skill_id,)).fetchone()
    assert row["status"] == "rejected"
    assert not any(d["skill_id"] == skill_id for d in payload["decisions"])


def test_archived_move_cannot_become_mastered(client: TestClient) -> None:
    skill_id = _create_active_skill(client, name="Archive Target")
    sqlite = client.app.state.sqlite
    _seed_active_usage(sqlite, skill_id, usage_count=8, helped_count=8)
    archive = client.post(
        f"/api/moves/{skill_id}/archive",
        json={"removal_reason": "test archive", "embedding_hash": "abc123"},
    )
    assert archive.status_code == 200, archive.text

    payload = _mastery_review(client)
    row = sqlite.execute("SELECT status FROM skills WHERE id = ?", (skill_id,)).fetchone()
    assert row["status"] == "archived"
    assert not any(d["skill_id"] == skill_id for d in payload["decisions"])


def test_mastery_review_writes_audit_log(client: TestClient) -> None:
    skill_id = _create_active_skill(client)
    sqlite = client.app.state.sqlite
    _seed_active_usage(sqlite, skill_id, usage_count=8, helped_count=8)
    before = sqlite.execute("SELECT COUNT(*) AS n FROM audit_log").fetchone()["n"]

    _mastery_review(client)

    after = sqlite.execute("SELECT COUNT(*) AS n FROM audit_log").fetchone()["n"]
    assert after > before
    row = sqlite.execute(
        """
        SELECT * FROM audit_log
        WHERE action = 'mastery_review_evaluate' AND resource = ?
        ORDER BY id DESC LIMIT 1
        """,
        (f"skill:{skill_id}",),
    ).fetchone()
    assert row is not None
    assert row["actor"] == "librarian_mastery_governance"
    details = json.loads(str(row["details_json"]))
    assert details["decision"] in {
        "promote_to_mastered",
        "continue_active",
        "block_mastery",
        "needs_more_evidence",
    }
    assert "readiness_label" in details
    assert "evidence_task_ids" in details


def test_mastery_review_writes_skill_mastered_xp(client: TestClient) -> None:
    skill_id = _create_active_skill(client)
    sqlite = client.app.state.sqlite
    _seed_active_usage(sqlite, skill_id, usage_count=8, helped_count=8)
    before = _xp_ledger_count(sqlite)

    _mastery_review(client)

    assert _xp_ledger_count(sqlite) == before + 1
    row = sqlite.execute(
        """
        SELECT event_type, related_skill_id, xp_delta
        FROM xp_ledger
        WHERE related_skill_id = ?
        """,
        (skill_id,),
    ).fetchone()
    assert row["event_type"] == "skill_mastered"
    assert int(row["xp_delta"]) == 100


def test_mastery_review_does_not_change_evolution_or_avatar(client: TestClient) -> None:
    skill_id = _create_active_skill(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    _seed_active_usage(sqlite, skill_id, usage_count=8, helped_count=8)
    agent_before = _agent_row(sqlite)
    genomes_before = sqlite.execute(
        "SELECT COUNT(*) AS n FROM avatar_genomes"
    ).fetchone()["n"]
    images_before = sqlite.execute(
        "SELECT COUNT(*) AS n FROM avatar_images"
    ).fetchone()["n"]
    events_before = _evolution_event_count(kuzu)

    _mastery_review(client)

    agent_after = _agent_row(sqlite)
    genomes_after = sqlite.execute(
        "SELECT COUNT(*) AS n FROM avatar_genomes"
    ).fetchone()["n"]
    images_after = sqlite.execute(
        "SELECT COUNT(*) AS n FROM avatar_images"
    ).fetchone()["n"]
    events_after = _evolution_event_count(kuzu)
    assert str(agent_after["evolution_stage"]) == str(agent_before["evolution_stage"])
    assert int(agent_after["total_xp"]) == int(agent_before["total_xp"]) + 100
    assert genomes_after == genomes_before
    assert images_after == images_before
    assert events_after == events_before


def test_moves_api_includes_mastery_governance_fields(client: TestClient) -> None:
    skill_id = _create_active_skill(client)
    sqlite = client.app.state.sqlite
    _seed_active_usage(sqlite, skill_id, usage_count=8, helped_count=8)
    _mastery_review(client)

    response = client.get("/api/moves")
    assert response.status_code == 200
    skill = next(item for item in response.json()["skills"] if item["id"] == skill_id)
    assert skill["status"] == "mastered"
    assert skill["mastery_governance"]["mastery_status"] == "Mastered"
    assert skill["mastery_governance"]["mastery_decision"] == "promote_to_mastered"
    assert skill["mastery_governance"]["evidence_count"] >= 6
