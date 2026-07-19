"""Mastery readiness read-only analysis tests (D-063)."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from app.services.move_mastery_readiness_service import evaluate_mastery_readiness
from tests.conftest import complete_origin
from tests.test_skillsmith_proposal import _xp_ledger_count


def _create_active_skill(client: TestClient, name: str = "Active Probe") -> str:
    complete_origin(client)
    create = client.post(
        "/api/moves",
        json={
            "name": name,
            "purpose": "Probe mastery readiness governance.",
            "domain": "coding",
            "procedure": "1. Apply move\n2. Verify outcome",
        },
    )
    assert create.status_code == 201, create.text
    skill_id = create.json()["id"]
    probation = client.patch(f"/api/moves/{skill_id}", json={"status": "probation"})
    assert probation.status_code == 200, probation.text
    promote = client.patch(f"/api/moves/{skill_id}", json={"status": "active"})
    assert promote.status_code == 200, promote.text
    return skill_id


def _seed_active_usage(
    sqlite: sqlite3.Connection,
    skill_id: str,
    *,
    usage_count: int,
    helped_count: int,
    hurt_count: int = 0,
    irrelevant_count: int = 0,
    selection_mode: str = "autonomous",
    difficulty: str = "normal",
    hallucination_on_index: int | None = None,
    created_offset_days: int = 0,
    index_offset: int = 0,
) -> None:
    base = datetime.now(UTC) - timedelta(days=created_offset_days)
    for index in range(usage_count):
        absolute_index = index_offset + index
        task_id = f"task-mastery-{skill_id}-{absolute_index}"
        created_at = (base + timedelta(hours=absolute_index)).isoformat()
        sqlite.execute(
            """
            INSERT OR IGNORE INTO tasks (
                id, user_prompt, status, domain, started_at, task_type, difficulty
            ) VALUES (?, 'probe', 'completed', 'coding', ?, 'battle', ?)
            """,
            (task_id, created_at, difficulty),
        )
        helped = 1 if index < helped_count else 0
        hurt = 0
        irrelevant = 0
        if index >= helped_count and index < helped_count + hurt_count:
            hurt = 1
        elif index >= helped_count + hurt_count:
            irrelevant = 1
        notes_payload: dict[str, str] = {
            "selection_mode": selection_mode,
            "outcome_notes": "Task passed (pass) with usefulness 8/8+.",
        }
        if hallucination_on_index is not None and index == hallucination_on_index:
            notes_payload["outcome_notes"] = (
                "Truth audit flagged hallucination after skill application."
            )
        sqlite.execute(
            """
            INSERT INTO skill_usage (
                id, skill_id, task_id, selected, applied, helped, hurt, irrelevant,
                score_after, evaluator_notes, created_at
            ) VALUES (?, ?, ?, 1, 1, ?, ?, ?, 85.0, ?, ?)
            """,
            (
                f"usage-mastery-{skill_id}-{absolute_index}",
                skill_id,
                task_id,
                helped,
                hurt,
                irrelevant,
                json.dumps(notes_payload, separators=(",", ":")),
                created_at,
            ),
        )
    sqlite.commit()


def _skill_row(sqlite: sqlite3.Connection, skill_id: str) -> sqlite3.Row:
    row = sqlite.execute("SELECT * FROM skills WHERE id = ?", (skill_id,)).fetchone()
    assert row is not None
    return row


def test_active_move_with_autonomous_helped_evidence_near_mastery(client: TestClient) -> None:
    skill_id = _create_active_skill(client)
    sqlite = client.app.state.sqlite
    _seed_active_usage(
        sqlite,
        skill_id,
        usage_count=8,
        helped_count=8,
        selection_mode="autonomous",
    )

    readiness = evaluate_mastery_readiness(sqlite, _skill_row(sqlite, skill_id))
    assert readiness is not None
    assert readiness.mastery_readiness_label == "near_mastery"
    assert readiness.mastery_readiness_score >= 0.7
    assert readiness.blocking_reasons == ()


def test_low_usage_returns_not_ready_or_developing(client: TestClient) -> None:
    skill_id = _create_active_skill(client, name="Low Usage Move")
    sqlite = client.app.state.sqlite
    _seed_active_usage(sqlite, skill_id, usage_count=1, helped_count=1)

    readiness = evaluate_mastery_readiness(sqlite, _skill_row(sqlite, skill_id))
    assert readiness is not None
    assert readiness.mastery_readiness_label in {"not_ready", "developing"}


def test_high_hurt_count_blocks_mastery_readiness(client: TestClient) -> None:
    skill_id = _create_active_skill(client, name="Hurt Move")
    sqlite = client.app.state.sqlite
    _seed_active_usage(
        sqlite,
        skill_id,
        usage_count=8,
        helped_count=4,
        hurt_count=4,
    )

    readiness = evaluate_mastery_readiness(sqlite, _skill_row(sqlite, skill_id))
    assert readiness is not None
    assert readiness.mastery_readiness_label == "blocked"
    assert any("hurt" in reason.lower() for reason in readiness.blocking_reasons)


def test_high_irrelevant_count_blocks_or_downgrades(client: TestClient) -> None:
    skill_id = _create_active_skill(client, name="Irrelevant Move")
    sqlite = client.app.state.sqlite
    _seed_active_usage(
        sqlite,
        skill_id,
        usage_count=6,
        helped_count=1,
        irrelevant_count=5,
    )

    readiness = evaluate_mastery_readiness(sqlite, _skill_row(sqlite, skill_id))
    assert readiness is not None
    assert readiness.mastery_readiness_label == "blocked"
    assert any("irrelevant" in reason.lower() for reason in readiness.blocking_reasons)


def test_hallucination_involvement_blocks_readiness(client: TestClient) -> None:
    skill_id = _create_active_skill(client, name="Hallucination Move")
    sqlite = client.app.state.sqlite
    _seed_active_usage(
        sqlite,
        skill_id,
        usage_count=8,
        helped_count=7,
        hallucination_on_index=0,
    )

    readiness = evaluate_mastery_readiness(sqlite, _skill_row(sqlite, skill_id))
    assert readiness is not None
    assert readiness.mastery_readiness_label == "blocked"
    assert any("hallucination" in reason.lower() for reason in readiness.blocking_reasons)


def test_operator_forced_usage_alone_cannot_reach_near_mastery(client: TestClient) -> None:
    skill_id = _create_active_skill(client, name="Operator Forced Move")
    sqlite = client.app.state.sqlite
    _seed_active_usage(
        sqlite,
        skill_id,
        usage_count=8,
        helped_count=8,
        selection_mode="operator_forced",
    )

    readiness = evaluate_mastery_readiness(sqlite, _skill_row(sqlite, skill_id))
    assert readiness is not None
    assert readiness.mastery_readiness_label == "blocked"
    assert any("operator-forced" in reason.lower() for reason in readiness.blocking_reasons)


def test_trivial_only_usage_blocks_strong_readiness(client: TestClient) -> None:
    skill_id = _create_active_skill(client, name="Trivial Farm Move")
    sqlite = client.app.state.sqlite
    _seed_active_usage(
        sqlite,
        skill_id,
        usage_count=8,
        helped_count=8,
        difficulty="trivial",
    )

    readiness = evaluate_mastery_readiness(sqlite, _skill_row(sqlite, skill_id))
    assert readiness is not None
    assert readiness.mastery_readiness_label == "blocked"
    assert any("trivial" in reason.lower() for reason in readiness.blocking_reasons)


def test_duplicate_overlap_creates_blocking_reason(client: TestClient) -> None:
    skill_id = _create_active_skill(client, name="Exact Duplicate Name")
    sqlite = client.app.state.sqlite
    sqlite.execute(
        """
        INSERT INTO skills (
            id, name, purpose, domain, version, status, trust_level, procedure,
            inputs_schema_json, outputs_schema_json, safety_notes, pinned,
            usage_count, success_count, failure_count, success_rate, avg_score_delta,
            created_at, updated_at
        ) VALUES (
            'skill-overlap-dup', 'Exact Duplicate Name', 'Overlap probe.', 'coding',
            1, 'active', 'untrusted', '1. Step', '{}', '{}', '', 0,
            0, 0, 0, 0, 0, ?, ?
        )
        """,
        (datetime.now(UTC).isoformat(), datetime.now(UTC).isoformat()),
    )
    sqlite.commit()
    _seed_active_usage(sqlite, skill_id, usage_count=8, helped_count=8)

    readiness = evaluate_mastery_readiness(sqlite, _skill_row(sqlite, skill_id))
    assert readiness is not None
    assert readiness.mastery_readiness_label == "blocked"
    assert any("overlapping" in reason.lower() for reason in readiness.blocking_reasons)


def test_readiness_service_writes_no_xp_ledger_rows(client: TestClient) -> None:
    skill_id = _create_active_skill(client)
    sqlite = client.app.state.sqlite
    _seed_active_usage(sqlite, skill_id, usage_count=8, helped_count=8)
    before = _xp_ledger_count(sqlite)

    evaluate_mastery_readiness(sqlite, _skill_row(sqlite, skill_id))
    response = client.get("/api/moves")
    assert response.status_code == 200

    assert _xp_ledger_count(sqlite) == before


def test_readiness_service_does_not_change_skill_status(client: TestClient) -> None:
    skill_id = _create_active_skill(client)
    sqlite = client.app.state.sqlite
    _seed_active_usage(sqlite, skill_id, usage_count=8, helped_count=8)
    before = sqlite.execute(
        "SELECT status FROM skills WHERE id = ?", (skill_id,)
    ).fetchone()["status"]

    evaluate_mastery_readiness(sqlite, _skill_row(sqlite, skill_id))
    client.get("/api/moves")

    after = sqlite.execute(
        "SELECT status FROM skills WHERE id = ?", (skill_id,)
    ).fetchone()["status"]
    assert after == before == "active"


def test_readiness_service_does_not_create_mastered(client: TestClient) -> None:
    skill_id = _create_active_skill(client)
    sqlite = client.app.state.sqlite
    _seed_active_usage(sqlite, skill_id, usage_count=8, helped_count=8)

    evaluate_mastery_readiness(sqlite, _skill_row(sqlite, skill_id))
    client.get("/api/moves")

    row = sqlite.execute("SELECT status FROM skills WHERE id = ?", (skill_id,)).fetchone()
    assert row["status"] != "mastered"
    mastered_count = sqlite.execute(
        "SELECT COUNT(*) AS n FROM skills WHERE status = 'mastered'"
    ).fetchone()["n"]
    assert mastered_count == 0


def test_readiness_service_does_not_change_evolution_or_avatar(client: TestClient) -> None:
    skill_id = _create_active_skill(client)
    sqlite = client.app.state.sqlite
    _seed_active_usage(sqlite, skill_id, usage_count=8, helped_count=8)
    before = sqlite.execute(
        "SELECT evolution_stage, current_avatar_genome_id FROM agents ORDER BY created_at ASC LIMIT 1"
    ).fetchone()

    evaluate_mastery_readiness(sqlite, _skill_row(sqlite, skill_id))
    client.get("/api/moves")

    after = sqlite.execute(
        "SELECT evolution_stage, current_avatar_genome_id FROM agents ORDER BY created_at ASC LIMIT 1"
    ).fetchone()
    assert str(after["evolution_stage"]) == str(before["evolution_stage"])
    assert after["current_avatar_genome_id"] == before["current_avatar_genome_id"]


def test_moves_api_includes_mastery_readiness_for_active_moves(client: TestClient) -> None:
    skill_id = _create_active_skill(client)
    sqlite = client.app.state.sqlite
    _seed_active_usage(sqlite, skill_id, usage_count=8, helped_count=8)

    response = client.get("/api/moves")
    assert response.status_code == 200
    skill = next(item for item in response.json()["skills"] if item["id"] == skill_id)
    assert skill["mastery_readiness_label"] == "near_mastery"
    assert skill["mastery_readiness_score"] > 0
    assert skill["mastery_readiness_reason"]
    assert isinstance(skill["mastery_blocking_reasons"], list)
    assert isinstance(skill["mastery_evidence_task_ids"], list)


def test_non_active_move_has_empty_mastery_fields(client: TestClient) -> None:
    complete_origin(client)
    create = client.post(
        "/api/moves",
        json={
            "name": "Probation Only",
            "purpose": "Probe non-active mastery fields.",
            "domain": "coding",
            "procedure": "noop",
        },
    )
    assert create.status_code == 201, create.text
    skill_id = create.json()["id"]
    client.patch(f"/api/moves/{skill_id}", json={"status": "probation"})

    response = client.get("/api/moves")
    assert response.status_code == 200
    skill = next(item for item in response.json()["skills"] if item["id"] == skill_id)
    assert skill["mastery_readiness_label"] == ""
    assert skill["mastery_readiness_score"] == 0.0


def test_usage_spike_blocks_near_mastery(client: TestClient) -> None:
    skill_id = _create_active_skill(client, name="Spike Move")
    sqlite = client.app.state.sqlite
    _seed_active_usage(
        sqlite,
        skill_id,
        usage_count=2,
        helped_count=2,
        created_offset_days=30,
        index_offset=0,
    )
    _seed_active_usage(
        sqlite,
        skill_id,
        usage_count=6,
        helped_count=4,
        created_offset_days=0,
        index_offset=2,
    )

    readiness = evaluate_mastery_readiness(sqlite, _skill_row(sqlite, skill_id))
    assert readiness is not None
    assert readiness.mastery_readiness_label == "blocked"
    assert any("spike" in reason.lower() for reason in readiness.blocking_reasons)
