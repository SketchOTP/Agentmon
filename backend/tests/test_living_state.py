"""Living State read-only dashboard tests (D-072)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.services.living_state_service import (
    RECENT_BATTLES_LIMIT,
    RECENT_XP_LIMIT,
    TIMELINE_LIMIT,
    build_living_state,
)
from tests.conftest import complete_origin
from tests.test_agent_summary import _insert_passed_task
from tests.test_skillsmith_proposal import _xp_ledger_count


def _agent_id(client: TestClient) -> str:
    origin = complete_origin(client)
    return origin["agent_id"]


def _living_state(client: TestClient) -> dict:
    response = client.get("/api/agent/living-state")
    assert response.status_code == 200, response.text
    return response.json()


def test_living_state_returns_level_xp_and_stage(client: TestClient) -> None:
    agent_id = _agent_id(client)
    payload = _living_state(client)
    assert payload["identity"]["agent_id"] == agent_id
    assert payload["growth"]["level"] == 1
    assert payload["growth"]["total_xp"] >= 0
    assert payload["current_form"]["evolution_stage"] == "Hatchling"


def test_living_state_includes_recent_battle_summary(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    _insert_passed_task(
        sqlite,
        agent_id=agent_id,
        task_id="living-battle-1",
        attempt_id="living-attempt-1",
        eval_id="living-eval-1",
    )
    sqlite.commit()

    payload = _living_state(client)
    assert len(payload["recent_battles"]) >= 1
    battle = payload["recent_battles"][0]
    assert battle["task_id"] == "living-battle-1"
    assert battle["verdict"] is not None


def test_living_state_includes_move_state_counts(client: TestClient) -> None:
    _agent_id(client)
    create = client.post(
        "/api/moves",
        json={"name": "Living Probe", "purpose": "test", "domain": "general"},
    )
    assert create.status_code == 201
    skill_id = create.json()["id"]
    promote = client.patch(f"/api/moves/{skill_id}", json={"status": "probation"})
    assert promote.status_code == 200

    payload = _living_state(client)
    counts = payload["move_growth"]["counts"]
    assert counts["probation"] >= 1
    assert counts["candidate"] >= 0


def test_living_state_includes_mastered_probation_proposed_rejected_counts(
    client: TestClient,
) -> None:
    _agent_id(client)
    payload = _living_state(client)
    counts = payload["move_growth"]["counts"]
    for key in ("proposed", "probation", "active", "mastered", "rejected", "candidate"):
        assert key in counts
        assert isinstance(counts[key], int)


def test_living_state_includes_evolution_and_avatar_state(client: TestClient) -> None:
    _agent_id(client)
    payload = _living_state(client)
    assert "evolution_trail" in payload
    assert "avatar_events" in payload
    assert payload["current_form"]["avatar_genome_id"] is not None
    assert payload["current_form"]["avatar_image_status"] in {
        "generated",
        "pending_manual_image",
        "missing",
    }


def test_living_state_includes_risk_signals_from_existing_data(client: TestClient) -> None:
    _agent_id(client)
    payload = _living_state(client)
    assert isinstance(payload["risks_blockers"], list)
    missing = [
        signal
        for signal in payload["risks_blockers"]
        if signal["kind"] == "missing_signal"
    ]
    assert any("brain_health" in signal["label"] or "golden" in signal["label"] for signal in missing)


def test_living_state_is_bounded(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    for index in range(RECENT_BATTLES_LIMIT + 5):
        _insert_passed_task(
            sqlite,
            agent_id=agent_id,
            task_id=f"living-bound-{index}",
            attempt_id=f"living-bound-a-{index}",
            eval_id=f"living-bound-e-{index}",
        )
    for index in range(RECENT_XP_LIMIT + 5):
        sqlite.execute(
            """
            INSERT INTO xp_ledger (
                id, agent_id, event_type, xp_delta, reason, created_at
            ) VALUES (?, ?, 'manual_adjustment', 1, 'test', ?)
            """,
            (f"living-xp-{index}", agent_id, f"2026-02-{index % 28 + 1:02d}T00:00:00Z"),
        )
    sqlite.commit()

    payload = _living_state(client)
    assert len(payload["recent_battles"]) <= RECENT_BATTLES_LIMIT
    assert len(payload["recent_xp_events"]) <= RECENT_XP_LIMIT
    assert len(payload["timeline"]) <= TIMELINE_LIMIT
    assert payload["bounds"]["recent_battles_limit"] == RECENT_BATTLES_LIMIT


def test_living_state_writes_no_xp_ledger_rows(client: TestClient) -> None:
    _agent_id(client)
    sqlite = client.app.state.sqlite
    before = _xp_ledger_count(sqlite)
    assert _living_state(client)
    assert _xp_ledger_count(sqlite) == before


def test_living_state_does_not_mutate_moves(client: TestClient) -> None:
    _agent_id(client)
    sqlite = client.app.state.sqlite
    before = sqlite.execute("SELECT id, status FROM skills ORDER BY id").fetchall()
    assert _living_state(client)
    after = sqlite.execute("SELECT id, status FROM skills ORDER BY id").fetchall()
    assert [(row["id"], row["status"]) for row in before] == [
        (row["id"], row["status"]) for row in after
    ]


def test_living_state_does_not_mutate_evolution_or_avatar(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    before_stage = sqlite.execute(
        "SELECT evolution_stage, current_avatar_genome_id FROM agents WHERE id = ?",
        (agent_id,),
    ).fetchone()
    events_before = kuzu.execute("MATCH (e:EvolutionEvent) RETURN COUNT(e) AS n").get_next()[0]
    genomes_before = sqlite.execute("SELECT COUNT(*) AS n FROM avatar_genomes").fetchone()[0]
    images_before = sqlite.execute("SELECT COUNT(*) AS n FROM avatar_images").fetchone()[0]

    assert _living_state(client)

    after_stage = sqlite.execute(
        "SELECT evolution_stage, current_avatar_genome_id FROM agents WHERE id = ?",
        (agent_id,),
    ).fetchone()
    events_after = kuzu.execute("MATCH (e:EvolutionEvent) RETURN COUNT(e) AS n").get_next()[0]
    genomes_after = sqlite.execute("SELECT COUNT(*) AS n FROM avatar_genomes").fetchone()[0]
    images_after = sqlite.execute("SELECT COUNT(*) AS n FROM avatar_images").fetchone()[0]

    assert after_stage["evolution_stage"] == before_stage["evolution_stage"]
    assert after_stage["current_avatar_genome_id"] == before_stage["current_avatar_genome_id"]
    assert events_after == events_before
    assert genomes_after == genomes_before
    assert images_after == images_before


def test_build_living_state_service_direct(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    payload = build_living_state(sqlite, kuzu, agent_id)
    assert payload["identity"]["agent_id"] == agent_id
    assert payload["timeline"] is not None


def test_rejected_move_surfaces_as_risk_signal(client: TestClient) -> None:
    _agent_id(client)
    sqlite = client.app.state.sqlite
    sqlite.execute(
        """
        INSERT INTO skills (
            id, name, purpose, domain, status, trust_level, procedure,
            inputs_schema_json, outputs_schema_json, safety_notes,
            pinned, usage_count, success_count, failure_count, success_rate,
            avg_score_delta, created_at, updated_at
        ) VALUES (
            'living-reject-1', 'Reject Me', 'test', 'general', 'rejected', 'untrusted', '',
            '{}', '{}', '', 0, 0, 0, 0, 0, 0, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z'
        )
        """
    )
    sqlite.commit()

    payload = _living_state(client)
    rejected_signals = [
        signal for signal in payload["risks_blockers"] if signal["kind"] == "rejected_move"
    ]
    assert any("Reject Me" in signal["label"] for signal in rejected_signals)


def test_timeline_includes_xp_event_with_timestamp(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    sqlite.execute(
        """
        INSERT INTO xp_ledger (
            id, agent_id, event_type, xp_delta, reason, created_at
        ) VALUES ('living-timeline-xp', ?, 'task_reward', 25, 'timeline test', '2026-03-01T12:00:00Z')
        """,
        (agent_id,),
    )
    sqlite.commit()

    payload = _living_state(client)
    xp_events = [event for event in payload["timeline"] if event["kind"] == "xp_gained"]
    assert any(event["timestamp"] == "2026-03-01T12:00:00Z" for event in xp_events)
