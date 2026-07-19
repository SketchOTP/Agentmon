"""Mastery XP ledger integration tests (D-066)."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from app.config import AppConfig
from app.main import create_app
from app.services.xp_service import MASTERY_XP_REWARD, SKILL_MASTERED_EVENT_TYPE
from tests.conftest import complete_origin, mock_task_http
from tests.test_move_mastery_governance import _mastery_review
from tests.test_move_mastery_readiness import _create_active_skill, _seed_active_usage
from tests.test_post_battle_learning import _submit
from tests.test_skillsmith_proposal import (
    _agent_row,
    _seed_pytest_pattern_battles,
    _xp_ledger_count,
)
from tests.test_tasks import _evolution_event_count


def _skill_mastered_xp_rows(sqlite, skill_id: str) -> list:
    return sqlite.execute(
        """
        SELECT id, agent_id, task_id, related_skill_id, event_type, xp_delta, reason
        FROM xp_ledger
        WHERE event_type = ? AND related_skill_id = ?
        """,
        (SKILL_MASTERED_EVENT_TYPE, skill_id),
    ).fetchall()


def test_newly_mastered_move_receives_one_skill_mastered_xp_event(
    client: TestClient,
) -> None:
    skill_id = _create_active_skill(client, name="Focused Pytest Triage")
    sqlite = client.app.state.sqlite
    _seed_active_usage(sqlite, skill_id, usage_count=8, helped_count=8)

    _mastery_review(client)

    rows = _skill_mastered_xp_rows(sqlite, skill_id)
    assert len(rows) == 1
    assert rows[0]["event_type"] == SKILL_MASTERED_EVENT_TYPE
    assert int(rows[0]["xp_delta"]) == MASTERY_XP_REWARD
    assert rows[0]["related_skill_id"] == skill_id


def test_rerun_mastery_review_does_not_duplicate_xp(client: TestClient) -> None:
    skill_id = _create_active_skill(client)
    sqlite = client.app.state.sqlite
    _seed_active_usage(sqlite, skill_id, usage_count=8, helped_count=8)

    _mastery_review(client)
    _mastery_review(client)

    assert len(_skill_mastered_xp_rows(sqlite, skill_id)) == 1


def test_near_mastery_not_promoted_writes_no_mastery_xp(client: TestClient) -> None:
    skill_id = _create_active_skill(client, name="Low evidence")
    sqlite = client.app.state.sqlite
    _seed_active_usage(sqlite, skill_id, usage_count=2, helped_count=2)
    before = _xp_ledger_count(sqlite)

    _mastery_review(client)

    assert _xp_ledger_count(sqlite) == before
    assert len(_skill_mastered_xp_rows(sqlite, skill_id)) == 0


def test_blocked_mastery_writes_no_xp(client: TestClient) -> None:
    skill_id = _create_active_skill(client, name="Hurt blocked")
    sqlite = client.app.state.sqlite
    _seed_active_usage(
        sqlite, skill_id, usage_count=8, helped_count=4, hurt_count=4
    )

    payload = _mastery_review(client)
    decision = next(d for d in payload["decisions"] if d["skill_id"] == skill_id)
    assert decision["decision"] == "block_mastery"
    assert len(_skill_mastered_xp_rows(sqlite, skill_id)) == 0


def test_needs_more_evidence_writes_no_xp(client: TestClient) -> None:
    skill_id = _create_active_skill(client, name="Needs evidence")
    sqlite = client.app.state.sqlite
    _seed_active_usage(sqlite, skill_id, usage_count=2, helped_count=2)

    payload = _mastery_review(client)
    decision = next(d for d in payload["decisions"] if d["skill_id"] == skill_id)
    assert decision["decision"] == "needs_more_evidence"
    assert len(_skill_mastered_xp_rows(sqlite, skill_id)) == 0


def test_already_mastered_move_does_not_receive_duplicate_xp(client: TestClient) -> None:
    skill_id = _create_active_skill(client, name="Already mastered XP")
    sqlite = client.app.state.sqlite
    _seed_active_usage(sqlite, skill_id, usage_count=8, helped_count=8)
    _mastery_review(client)
    assert len(_skill_mastered_xp_rows(sqlite, skill_id)) == 1

    agent = _agent_row(sqlite)
    _seed_pytest_pattern_battles(sqlite, str(agent["id"]), count=2)
    _submit(client)

    assert len(_skill_mastered_xp_rows(sqlite, skill_id)) == 1


def test_mastery_xp_includes_related_skill_id_and_audit_reference(
    client: TestClient,
) -> None:
    skill_id = _create_active_skill(client)
    sqlite = client.app.state.sqlite
    _seed_active_usage(sqlite, skill_id, usage_count=8, helped_count=8)

    _mastery_review(client)

    row = _skill_mastered_xp_rows(sqlite, skill_id)[0]
    assert row["related_skill_id"] == skill_id
    assert "mastery audit" in str(row["reason"])


def test_agent_growth_syncs_after_mastery_xp(client: TestClient) -> None:
    skill_id = _create_active_skill(client)
    sqlite = client.app.state.sqlite
    agent = sqlite.execute(
        "SELECT total_xp, current_level_xp FROM agents ORDER BY created_at ASC LIMIT 1"
    ).fetchone()
    before_xp = int(agent["total_xp"])
    before_level_xp = int(agent["current_level_xp"])
    _seed_active_usage(sqlite, skill_id, usage_count=8, helped_count=8)

    _mastery_review(client)

    after = sqlite.execute(
        "SELECT total_xp, current_level_xp, level FROM agents ORDER BY created_at ASC LIMIT 1"
    ).fetchone()
    assert int(after["total_xp"]) == before_xp + MASTERY_XP_REWARD
    from app.services.xp_service import replay_agent_xp_from_ledger

    agent_id = sqlite.execute(
        "SELECT id FROM agents ORDER BY created_at ASC LIMIT 1"
    ).fetchone()["id"]
    deltas = [
        int(row["xp_delta"])
        for row in sqlite.execute(
            "SELECT xp_delta FROM xp_ledger WHERE agent_id = ? ORDER BY created_at ASC, id ASC",
            (agent_id,),
        ).fetchall()
    ]
    expected_level, expected_total, expected_current = replay_agent_xp_from_ledger(deltas)
    assert int(after["total_xp"]) == expected_total
    assert int(after["level"]) == expected_level
    assert int(after["current_level_xp"]) == expected_current


def test_kuzu_xp_event_created_for_mastery_xp(client: TestClient) -> None:
    skill_id = _create_active_skill(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    _seed_active_usage(sqlite, skill_id, usage_count=8, helped_count=8)

    _mastery_review(client)

    ledger_id = _skill_mastered_xp_rows(sqlite, skill_id)[0]["id"]
    result = kuzu.execute(
        """
        MATCH (x:XPEvent {id: $id})
        RETURN x.event_type, x.xp_delta
        """,
        {"id": ledger_id},
    )
    assert result.has_next()
    event_type, xp_delta = result.get_next()
    assert str(event_type) == SKILL_MASTERED_EVENT_TYPE
    assert int(xp_delta) == MASTERY_XP_REWARD


def test_mastery_xp_does_not_create_evolution_event(client: TestClient) -> None:
    skill_id = _create_active_skill(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    _seed_active_usage(sqlite, skill_id, usage_count=8, helped_count=8)
    before = _evolution_event_count(kuzu)

    _mastery_review(client)

    assert _evolution_event_count(kuzu) == before


def test_mastery_xp_does_not_mutate_avatar_tables(client: TestClient) -> None:
    skill_id = _create_active_skill(client)
    sqlite = client.app.state.sqlite
    _seed_active_usage(sqlite, skill_id, usage_count=8, helped_count=8)
    genomes_before = sqlite.execute(
        "SELECT COUNT(*) AS n FROM avatar_genomes"
    ).fetchone()["n"]
    images_before = sqlite.execute(
        "SELECT COUNT(*) AS n FROM avatar_images"
    ).fetchone()["n"]
    agent_before = sqlite.execute(
        "SELECT evolution_stage, current_avatar_genome_id FROM agents ORDER BY created_at ASC LIMIT 1"
    ).fetchone()

    _mastery_review(client)

    genomes_after = sqlite.execute(
        "SELECT COUNT(*) AS n FROM avatar_genomes"
    ).fetchone()["n"]
    images_after = sqlite.execute(
        "SELECT COUNT(*) AS n FROM avatar_images"
    ).fetchone()["n"]
    agent_after = sqlite.execute(
        "SELECT evolution_stage, current_avatar_genome_id FROM agents ORDER BY created_at ASC LIMIT 1"
    ).fetchone()
    assert genomes_after == genomes_before
    assert images_after == images_before
    assert agent_after["current_avatar_genome_id"] == agent_before["current_avatar_genome_id"]
    assert str(agent_after["evolution_stage"]) == str(agent_before["evolution_stage"])


def test_post_battle_cycle_awards_mastery_xp_separate_from_task_xp(
    client: TestClient,
) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite
    agent = _agent_row(sqlite)
    skill_id = _create_active_skill(client, name="Post-battle mastery XP")
    _seed_active_usage(sqlite, skill_id, usage_count=8, helped_count=8)
    _seed_pytest_pattern_battles(sqlite, str(agent["id"]), count=2)

    payload = _submit(client)
    task_id = payload["task_id"]

    task_rows = sqlite.execute(
        "SELECT event_type, xp_delta FROM xp_ledger WHERE task_id = ? ORDER BY created_at ASC",
        (task_id,),
    ).fetchall()
    assert any(r["event_type"] == "task_reward" for r in task_rows)
    mastery_rows = _skill_mastered_xp_rows(sqlite, skill_id)
    assert len(mastery_rows) == 1
    assert mastery_rows[0]["task_id"] == task_id

    learning = payload.get("post_battle_learning") or {}
    summary_lines = learning.get("summary_lines") or []
    assert any("Mastery XP:" in line and "Focused" not in line for line in summary_lines) or any(
        "Mastery XP:" in line for line in summary_lines
    )


def test_moves_api_exposes_mastery_xp_awarded(client: TestClient) -> None:
    skill_id = _create_active_skill(client, name="API mastery XP")
    sqlite = client.app.state.sqlite
    _seed_active_usage(sqlite, skill_id, usage_count=8, helped_count=8)
    _mastery_review(client)

    response = client.get("/api/moves")
    skill = next(item for item in response.json()["skills"] if item["id"] == skill_id)
    assert skill["mastery_xp_awarded"] is True
    assert skill["mastery_xp_delta"] == MASTERY_XP_REWARD


def test_configurable_mastery_xp_reward(client: TestClient, tmp_path) -> None:
    config = AppConfig(data_dir=tmp_path / "data", mastery_xp_reward=75)
    skill_id = None
    with TestClient(create_app(config, http_post=mock_task_http)) as custom_client:
        complete_origin(custom_client)
        skill_id = _create_active_skill(custom_client)
        sqlite = custom_client.app.state.sqlite
        _seed_active_usage(sqlite, skill_id, usage_count=8, helped_count=8)
        _mastery_review(custom_client)
        row = _skill_mastered_xp_rows(sqlite, skill_id)[0]
        assert int(row["xp_delta"]) == 75
