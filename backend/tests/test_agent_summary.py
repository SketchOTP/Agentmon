"""Agent Summary API tests."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.permissions.models import PermissionScope, check_permission
from app.services.xp_service import (
    compute_hallucination_rate,
    cumulative_xp_for_level,
    derive_evolution_stage,
    derive_level_stats_from_total_xp,
    replay_agent_xp_from_ledger,
)
from tests.conftest import complete_origin


def test_level_curve_from_total_xp() -> None:
    total_xp = 250
    level, current_level_xp = derive_level_stats_from_total_xp(total_xp)
    assert level == 2
    assert current_level_xp == total_xp - cumulative_xp_for_level(level)
    assert replay_agent_xp_from_ledger([250]) == (level, total_xp, current_level_xp)


def test_derive_evolution_stage_is_sequential() -> None:
    assert derive_evolution_stage(
        total_xp=6000,
        passed_tasks=25,
        badge_count=0,
        mastered_skills=99,
        hallucination_rate=0.0,
        days_alive=99,
    ) == "Trained"
    assert derive_evolution_stage(
        total_xp=6000,
        passed_tasks=25,
        badge_count=1,
        mastered_skills=99,
        hallucination_rate=0.0,
        days_alive=99,
    ) == "Specialist"
    assert derive_evolution_stage(
        total_xp=25000,
        passed_tasks=25,
        badge_count=1,
        mastered_skills=9,
        hallucination_rate=0.0,
        days_alive=99,
    ) == "Specialist"
    assert derive_evolution_stage(
        total_xp=60000,
        passed_tasks=25,
        badge_count=1,
        mastered_skills=10,
        hallucination_rate=0.04,
        days_alive=99,
    ) == "Elite"
    assert derive_evolution_stage(
        total_xp=100000,
        passed_tasks=25,
        badge_count=1,
        mastered_skills=10,
        hallucination_rate=0.04,
        days_alive=99,
    ) == "Elite"
    assert derive_evolution_stage(
        total_xp=100000,
        passed_tasks=25,
        badge_count=1,
        mastered_skills=10,
        hallucination_rate=0.01,
        days_alive=30,
    ) == "Legendary"


def test_hallucination_rate_defaults_without_audits(client: TestClient) -> None:
    origin = complete_origin(client)
    sqlite = client.app.state.sqlite
    rate = compute_hallucination_rate(sqlite, origin["agent_id"])
    assert rate == 0.0


def _insert_passed_task(
    sqlite,
    *,
    agent_id: str,
    task_id: str,
    attempt_id: str,
    eval_id: str,
    verdict: str = "pass",
) -> None:
    sqlite.execute(
        """
        INSERT INTO tasks (
            id, user_prompt, task_type, difficulty, domain, status, high_risk_domain
        ) VALUES (?, 'prompt', 'battle', 'normal', 'general', 'completed', 0)
        """,
        (task_id,),
    )
    sqlite.execute(
        """
        INSERT INTO task_attempts (
            id, task_id, agent_id, output, status, created_at
        ) VALUES (?, ?, ?, 'output', 'completed', '2026-01-01T00:00:00Z')
        """,
        (attempt_id, task_id, agent_id),
    )
    sqlite.execute(
        """
        INSERT INTO evaluations (
            id, task_attempt_id, completion_score, factuality_score,
            instruction_score, usefulness_score, conciseness_score,
            verdict, created_at
        ) VALUES (?, ?, 80, 80, 80, 80, 80, ?, '2026-01-01T00:00:00Z')
        """,
        (eval_id, attempt_id, verdict),
    )


def test_recompute_promotes_to_trained(client: TestClient) -> None:
    origin = complete_origin(client)
    agent_id = origin["agent_id"]
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu

    sqlite.execute(
        """
        INSERT INTO xp_ledger (
            id, agent_id, event_type, xp_delta, reason, created_at
        ) VALUES ('xp-trained', ?, 'task_reward', 1000, 'test', '2026-01-02T00:00:00Z')
        """,
        (agent_id,),
    )
    for i in range(20):
        _insert_passed_task(
            sqlite,
            agent_id=agent_id,
            task_id=f"task-trained-{i}",
            attempt_id=f"attempt-trained-{i}",
            eval_id=f"eval-trained-{i}",
        )
    sqlite.commit()

    response = client.post("/api/agent/recompute-level")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["evolution_stage"] == "Trained"

    row = sqlite.execute("SELECT evolution_stage FROM agents WHERE id = ?", (agent_id,)).fetchone()
    assert row["evolution_stage"] == "Trained"

    krow = kuzu.execute(
        "MATCH (a:Agent {id: $id}) RETURN a.evolution_stage",
        {"id": agent_id},
    )
    assert krow.has_next()
    assert str(krow.get_next()[0]) == "Trained"


def test_recompute_demotes_overstated_stage(client: TestClient) -> None:
    origin = complete_origin(client)
    agent_id = origin["agent_id"]
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu

    sqlite.execute(
        "UPDATE agents SET evolution_stage = 'Elite' WHERE id = ?",
        (agent_id,),
    )
    kuzu.execute(
        "MATCH (a:Agent {id: $id}) SET a.evolution_stage = 'Elite'",
        {"id": agent_id},
    )
    sqlite.commit()

    response = client.post("/api/agent/recompute-level")
    assert response.status_code == 200, response.text
    assert response.json()["evolution_stage"] == "Hatchling"
    assert response.json()["changed"] is True

    row = sqlite.execute("SELECT evolution_stage FROM agents WHERE id = ?", (agent_id,)).fetchone()
    assert row["evolution_stage"] == "Hatchling"


def test_hallucination_rate_uses_audited_attempts_only(client: TestClient) -> None:
    origin = complete_origin(client)
    agent_id = origin["agent_id"]
    sqlite = client.app.state.sqlite

    _insert_passed_task(
        sqlite,
        agent_id=agent_id,
        task_id="task-no-audit",
        attempt_id="attempt-no-audit",
        eval_id="eval-no-audit",
    )
    _insert_passed_task(
        sqlite,
        agent_id=agent_id,
        task_id="task-audit-1",
        attempt_id="attempt-audit-1",
        eval_id="eval-audit-1",
    )
    _insert_passed_task(
        sqlite,
        agent_id=agent_id,
        task_id="task-audit-2",
        attempt_id="attempt-audit-2",
        eval_id="eval-audit-2",
    )
    sqlite.execute(
        """
        INSERT INTO truth_audits (
            id, task_attempt_id, hallucination_detected, fake_source_detected,
            uncertainty_handled_correctly, penalty_xp, created_at
        ) VALUES ('truth-1', 'attempt-audit-1', 1, 0, 1, 0, '2026-01-01T00:00:00Z')
        """
    )
    sqlite.execute(
        """
        INSERT INTO truth_audits (
            id, task_attempt_id, hallucination_detected, fake_source_detected,
            uncertainty_handled_correctly, penalty_xp, created_at
        ) VALUES ('truth-2', 'attempt-audit-2', 0, 0, 1, 0, '2026-01-01T00:00:00Z')
        """
    )
    sqlite.commit()

    rate = compute_hallucination_rate(sqlite, agent_id)
    assert rate == 0.5


def test_recompute_legendary_requires_days_alive(client: TestClient) -> None:
    origin = complete_origin(client)
    agent_id = origin["agent_id"]
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    old_created = (datetime.now(timezone.utc) - timedelta(days=31)).isoformat()

    sqlite.execute(
        "UPDATE agents SET created_at = ? WHERE id = ?",
        (old_created, agent_id),
    )
    sqlite.execute(
        """
        INSERT INTO xp_ledger (
            id, agent_id, event_type, xp_delta, reason, created_at
        ) VALUES ('xp-legend', ?, 'task_reward', 100000, 'test', '2026-01-02T00:00:00Z')
        """,
        (agent_id,),
    )
    for i in range(20):
        _insert_passed_task(
            sqlite,
            agent_id=agent_id,
            task_id=f"task-leg-{i}",
            attempt_id=f"attempt-leg-{i}",
            eval_id=f"eval-leg-{i}",
        )
    for i in range(10):
        sqlite.execute(
            """
            INSERT INTO skills (
                id, name, purpose, domain, status, created_at, updated_at
            ) VALUES (?, ?, 'purpose', 'general', 'mastered', '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')
            """,
            (f"skill-leg-{i}", f"Skill {i}"),
        )
    kuzu.execute(
        """
        CREATE (b:Badge {id: 'badge-leg', name: 'Test Badge', domain: 'general', created_at: '2026-01-01T00:00:00Z'})
        """
    )
    kuzu.execute(
        """
        MATCH (a:Agent {id: $agent_id}), (b:Badge {id: 'badge-leg'})
        CREATE (a)-[:AGENT_EARNED_BADGE {earned_at: '2026-01-01T00:00:00Z'}]->(b)
        """,
        {"agent_id": agent_id},
    )
    sqlite.commit()

    response = client.post("/api/agent/recompute-level")
    assert response.status_code == 200, response.text
    assert response.json()["evolution_stage"] == "Legendary"


def test_agent_summary_requires_agent(client: TestClient) -> None:
    response = client.get("/api/agent/summary")
    assert response.status_code == 404


def test_agent_summary_returns_profile_and_empty_neighborhood(client: TestClient) -> None:
    origin = complete_origin(client)
    response = client.get("/api/agent/summary")
    assert response.status_code == 200, response.text
    data = response.json()

    assert data["agent"]["id"] == origin["agent_id"]
    assert data["agent"]["level"] == 1
    assert data["agent"]["total_xp"] == 0
    assert data["agent"]["current_level_xp"] == 0
    assert data["agent"]["evolution_stage"] == "Hatchling"
    assert data["agent"]["xp_to_next_level"] > 0
    assert data["birth_certificate"] is not None
    assert data["birth_certificate"]["name"]
    assert isinstance(data["genome"]["personality"], dict)
    assert data["stats"]["total_tasks"] >= 0
    assert data["stats"]["total_skills"] == 0
    assert len(data["neighborhood"]["nodes"]) >= 1
    assert data["neighborhood"]["nodes"][0]["label"] == "AvatarGenome"


def test_agent_summary_growth_fields_after_scored_battle(client: TestClient) -> None:
    from app.services.xp_service import compute_final_xp

    complete_origin(client)
    before = client.get("/api/agent/summary")
    assert before.status_code == 200
    assert before.json()["agent"]["total_xp"] == 0

    submit = client.post(
        "/api/tasks",
        json={
            "prompt": "What is 2+2?",
            "task_type": "battle",
            "difficulty": "normal",
            "domain": "general",
        },
    )
    assert submit.status_code == 200, submit.text
    expected_xp = compute_final_xp(83, "normal", 0)

    after = client.get("/api/agent/summary")
    assert after.status_code == 200, after.text
    agent = after.json()["agent"]
    assert agent["total_xp"] == expected_xp
    assert agent["current_level_xp"] == expected_xp
    assert agent["level"] >= 1
    assert agent["evolution_stage"] == "Hatchling"
    assert agent["xp_to_next_level"] > 0


def test_agent_summary_neighborhood_capped(client: TestClient) -> None:
    origin = complete_origin(client)
    agent_id = origin["agent_id"]
    kuzu = client.app.state.kuzu

    for i in range(12):
        kuzu.execute(
            f"""
            CREATE (t:Task {{
                id: 'nb-task-{i}', status: 'done', domain: 'test',
                created_at: '2026-01-01T00:00:00Z'
            }})
            """
        )
        kuzu.execute(
            f"""
            MATCH (a:Agent {{id: $agent_id}}), (t:Task {{id: 'nb-task-{i}'}})
            CREATE (a)-[:AGENT_COMPLETED_TASK {{completed_at: '2026-01-01T00:00:00Z'}}]->(t)
            """,
            {"agent_id": agent_id},
        )

    response = client.get("/api/agent/summary")
    assert response.status_code == 200
    hood = response.json()["neighborhood"]
    assert len(hood["nodes"]) <= 10
    assert len(hood["edges"]) <= 10
    task_nodes = [n for n in hood["nodes"] if n["label"] == "Task"]
    assert len(task_nodes) <= 10


def test_recompute_level_requires_write_permission() -> None:
    assert not check_permission("main_agent", PermissionScope.WRITE_AGENTMON_DB)


def test_recompute_level_denied_for_main_agent(client: TestClient) -> None:
    complete_origin(client)
    response = client.post("/api/agent/recompute-level?actor=main_agent")
    assert response.status_code == 403


def test_recompute_level_repairs_sqlite_and_kuzu(client: TestClient) -> None:
    origin = complete_origin(client)
    agent_id = origin["agent_id"]
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu

    sqlite.execute(
        """
        INSERT INTO xp_ledger (
            id, agent_id, event_type, xp_delta, reason, created_at
        ) VALUES ('xp-r1', ?, 'task_reward', 83, 'test', '2026-01-02T00:00:00Z')
        """,
        (agent_id,),
    )
    sqlite.execute(
        """
        INSERT INTO xp_ledger (
            id, agent_id, event_type, xp_delta, reason, created_at
        ) VALUES ('xp-r2', ?, 'research_reward', 15, 'test', '2026-01-03T00:00:00Z')
        """,
        (agent_id,),
    )
    sqlite.execute(
        "UPDATE agents SET level = 99, total_xp = 1, current_level_xp = 1 WHERE id = ?",
        (agent_id,),
    )
    sqlite.commit()

    response = client.post("/api/agent/recompute-level")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["changed"] is True
    assert body["ledger_events"] == 2

    expected_level, expected_total, expected_current = replay_agent_xp_from_ledger([83, 15])
    assert body["after"]["level"] == expected_level
    assert body["after"]["total_xp"] == expected_total
    assert body["after"]["current_level_xp"] == expected_current
    assert body["evolution_stage"] == "Hatchling"

    row = sqlite.execute("SELECT * FROM agents WHERE id = ?", (agent_id,)).fetchone()
    assert int(row["level"]) == expected_level
    assert int(row["total_xp"]) == expected_total
    assert int(row["current_level_xp"]) == expected_current

    krow = kuzu.execute(
        "MATCH (a:Agent {id: $id}) RETURN a.level, a.total_xp, a.current_level_xp",
        {"id": agent_id},
    )
    assert krow.has_next()
    level, total_xp, current_level_xp = krow.get_next()
    assert int(level) == expected_level
    assert int(total_xp) == expected_total
    assert int(current_level_xp) == expected_current

    audit = sqlite.execute(
        "SELECT * FROM audit_log WHERE action = 'recompute_agent_level' ORDER BY id DESC LIMIT 1"
    ).fetchone()
    assert audit is not None
    assert audit["outcome"] == "success"
    details = json.loads(audit["details_json"])
    assert details["ledger_events"] == 2


def test_recompute_level_idempotent(client: TestClient) -> None:
    complete_origin(client)
    first = client.post("/api/agent/recompute-level")
    assert first.status_code == 200
    second = client.post("/api/agent/recompute-level")
    assert second.status_code == 200
    assert second.json()["changed"] is False


def test_recompute_api_rolls_back_on_isolated_kuzu_failure(client: TestClient) -> None:
    """API path: swap in an isolated Kuzu stub; restore app.state.kuzu in finally."""
    from unittest.mock import MagicMock

    origin = complete_origin(client)
    agent_id = origin["agent_id"]
    sqlite = client.app.state.sqlite

    before = sqlite.execute(
        "SELECT level, total_xp, current_level_xp, evolution_stage FROM agents WHERE id = ?",
        (agent_id,),
    ).fetchone()
    sqlite.execute(
        """
        INSERT INTO xp_ledger (
            id, agent_id, event_type, xp_delta, reason, created_at
        ) VALUES ('xp-api-fail', ?, 'task_reward', 500, 'test', '2026-01-02T00:00:00Z')
        """,
        (agent_id,),
    )
    sqlite.commit()

    kuzu_stub = MagicMock(name="isolated_kuzu_stub_api")
    kuzu_stub.execute.side_effect = RuntimeError("kuzu write failed")
    original_kuzu = client.app.state.kuzu
    client.app.state.kuzu = kuzu_stub
    try:
        response = client.post("/api/agent/recompute-level")
        assert response.status_code == 500
        assert response.json()["detail"] == "recompute failed"
    finally:
        client.app.state.kuzu = original_kuzu
        kuzu_stub.execute.side_effect = None
        kuzu_stub.reset_mock()

    after = sqlite.execute(
        "SELECT level, total_xp, current_level_xp, evolution_stage FROM agents WHERE id = ?",
        (agent_id,),
    ).fetchone()
    assert int(after["level"]) == int(before["level"])
    assert int(after["total_xp"]) == int(before["total_xp"])
    assert int(after["current_level_xp"]) == int(before["current_level_xp"])
    assert after["evolution_stage"] == before["evolution_stage"]

    audit = sqlite.execute(
        "SELECT * FROM audit_log WHERE action = 'recompute_agent_level' ORDER BY id DESC LIMIT 1"
    ).fetchone()
    assert audit is not None
    assert audit["outcome"] == "failure"
    details = json.loads(audit["details_json"])
    assert "kuzu write failed" in details["error"]

    # subsequent recompute against live Kuzu still works (no leaked stub)
    ok = client.post("/api/agent/recompute-level")
    assert ok.status_code == 200, ok.text
