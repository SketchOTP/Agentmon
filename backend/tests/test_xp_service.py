"""Unit and integration tests for XP level curve and evolution staging."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.services.xp_service import (
    compute_days_alive,
    compute_hallucination_rate,
    cumulative_xp_for_level,
    derive_evolution_stage,
    derive_level_stats_from_total_xp,
    recompute_agent_level_from_ledger,
    replay_agent_xp_from_ledger,
    xp_required_for_next_level,
)
from tests.conftest import complete_origin


# --- Level curve (unit) ---


def test_xp_required_for_next_level_formula() -> None:
    for level in range(1, 8):
        assert xp_required_for_next_level(level) == round(100 * (level**1.35))


def test_cumulative_xp_for_level_is_sum_of_prior_requirements() -> None:
    assert cumulative_xp_for_level(1) == 0
    assert cumulative_xp_for_level(2) == xp_required_for_next_level(1)
    assert cumulative_xp_for_level(4) == sum(
        xp_required_for_next_level(i) for i in range(1, 4)
    )


def test_current_level_xp_is_offset_from_cumulative_floor() -> None:
    total_xp = 250
    level, current_level_xp = derive_level_stats_from_total_xp(total_xp)
    floor = cumulative_xp_for_level(level)
    assert level == 2
    assert current_level_xp == total_xp - floor
    assert replay_agent_xp_from_ledger([250]) == (level, total_xp, current_level_xp)


def test_level_progression_crosses_multiple_levels() -> None:
    deltas = [100, 154, 500]
    level, total_xp, current_level_xp = replay_agent_xp_from_ledger(deltas)
    expected_total = sum(deltas)
    expected_level, expected_current = derive_level_stats_from_total_xp(expected_total)
    assert total_xp == expected_total
    assert level == expected_level
    assert current_level_xp == expected_total - cumulative_xp_for_level(expected_level)
    assert current_level_xp == expected_current


# --- Evolution stages (unit) ---


@pytest.mark.parametrize(
    "total_xp,passed_tasks,expected",
    [
        (999, 20, "Hatchling"),
        (1000, 19, "Hatchling"),
        (1000, 20, "Trained"),
    ],
)
def test_evolution_trained_gate(total_xp: int, passed_tasks: int, expected: str) -> None:
    assert (
        derive_evolution_stage(
            total_xp=total_xp,
            passed_tasks=passed_tasks,
            badge_count=99,
            mastered_skills=99,
            hallucination_rate=0.0,
            days_alive=99,
        )
        == expected
    )


@pytest.mark.parametrize(
    "total_xp,badge_count,expected",
    [
        (4999, 1, "Trained"),
        (5000, 0, "Trained"),
        (5000, 1, "Specialist"),
    ],
)
def test_evolution_specialist_gate(
    total_xp: int, badge_count: int, expected: str
) -> None:
    assert (
        derive_evolution_stage(
            total_xp=total_xp,
            passed_tasks=25,
            badge_count=badge_count,
            mastered_skills=99,
            hallucination_rate=0.0,
            days_alive=99,
        )
        == expected
    )


@pytest.mark.parametrize(
    "total_xp,mastered_skills,expected",
    [
        (19999, 10, "Specialist"),
        (20000, 9, "Specialist"),
        (20000, 10, "Veteran"),
    ],
)
def test_evolution_veteran_gate(
    total_xp: int, mastered_skills: int, expected: str
) -> None:
    assert (
        derive_evolution_stage(
            total_xp=total_xp,
            passed_tasks=25,
            badge_count=1,
            mastered_skills=mastered_skills,
            hallucination_rate=0.0,
            days_alive=99,
        )
        == expected
    )


@pytest.mark.parametrize(
    "total_xp,hallucination_rate,expected",
    [
        (49999, 0.0, "Veteran"),
        (50000, 0.05, "Veteran"),
        (50000, 0.049, "Elite"),
    ],
)
def test_evolution_elite_gate(
    total_xp: int, hallucination_rate: float, expected: str
) -> None:
    assert (
        derive_evolution_stage(
            total_xp=total_xp,
            passed_tasks=25,
            badge_count=1,
            mastered_skills=10,
            hallucination_rate=hallucination_rate,
            days_alive=99,
        )
        == expected
    )


@pytest.mark.parametrize(
    "total_xp,days_alive,hallucination_rate,expected",
    [
        (99999, 30, 0.01, "Elite"),
        (100000, 29, 0.01, "Elite"),
        (100000, 30, 0.02, "Elite"),
        (100000, 30, 0.019, "Legendary"),
    ],
)
def test_evolution_legendary_gate(
    total_xp: int,
    days_alive: int,
    hallucination_rate: float,
    expected: str,
) -> None:
    assert (
        derive_evolution_stage(
            total_xp=total_xp,
            passed_tasks=25,
            badge_count=1,
            mastered_skills=10,
            hallucination_rate=hallucination_rate,
            days_alive=days_alive,
        )
        == expected
    )


def test_evolution_default_is_hatchling() -> None:
    assert (
        derive_evolution_stage(
            total_xp=0,
            passed_tasks=0,
            badge_count=0,
            mastered_skills=0,
            hallucination_rate=0.0,
            days_alive=0,
        )
        == "Hatchling"
    )


def test_compute_days_alive_whole_utc_calendar_days() -> None:
    created = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
    now = datetime(2026, 2, 1, 11, 59, tzinfo=timezone.utc)
    assert compute_days_alive(created.isoformat(), now=now) == 30


# --- Hallucination rate (unit + integration) ---


def test_hallucination_rate_excludes_unaudited_attempts(client: TestClient) -> None:
    origin = complete_origin(client)
    agent_id = origin["agent_id"]
    sqlite = client.app.state.sqlite

    _insert_task_with_eval(
        sqlite,
        agent_id=agent_id,
        task_id="no-audit-task",
        attempt_id="no-audit-attempt",
        eval_id="no-audit-eval",
    )
    _insert_task_with_eval(
        sqlite,
        agent_id=agent_id,
        task_id="audit-task-1",
        attempt_id="audit-attempt-1",
        eval_id="audit-eval-1",
    )
    _insert_task_with_eval(
        sqlite,
        agent_id=agent_id,
        task_id="audit-task-2",
        attempt_id="audit-attempt-2",
        eval_id="audit-eval-2",
    )
    sqlite.execute(
        """
        INSERT INTO truth_audits (
            id, task_attempt_id, hallucination_detected, fake_source_detected,
            uncertainty_handled_correctly, penalty_xp, created_at
        ) VALUES ('truth-a1', 'audit-attempt-1', 1, 0, 1, 0, '2026-01-01T00:00:00Z')
        """
    )
    sqlite.execute(
        """
        INSERT INTO truth_audits (
            id, task_attempt_id, hallucination_detected, fake_source_detected,
            uncertainty_handled_correctly, penalty_xp, created_at
        ) VALUES ('truth-a2', 'audit-attempt-2', 0, 0, 1, 0, '2026-01-01T00:00:00Z')
        """
    )
    sqlite.commit()

    rate = compute_hallucination_rate(sqlite, agent_id)
    assert rate == 0.5


def test_hallucination_rate_zero_without_audited_attempts(client: TestClient) -> None:
    origin = complete_origin(client)
    sqlite = client.app.state.sqlite
    assert compute_hallucination_rate(sqlite, origin["agent_id"]) == 0.0


# --- Recompute integration ---


def test_recompute_uses_begin_immediate_write_lock(client: TestClient) -> None:
    origin = complete_origin(client)
    agent_id = origin["agent_id"]
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    traced: list[str] = []

    def trace(sql: str) -> None:
        traced.append(sql)

    sqlite.set_trace_callback(trace)
    try:
        result = recompute_agent_level_from_ledger(sqlite, kuzu, agent_id)
    finally:
        sqlite.set_trace_callback(None)

    assert any(stmt.strip().upper().startswith("BEGIN IMMEDIATE") for stmt in traced)
    assert result["agent_id"] == agent_id


def test_recompute_syncs_level_fields_to_sqlite_and_kuzu(client: TestClient) -> None:
    origin = complete_origin(client)
    agent_id = origin["agent_id"]
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu

    sqlite.execute(
        """
        INSERT INTO xp_ledger (
            id, agent_id, event_type, xp_delta, reason, created_at
        ) VALUES ('xp-sync-1', ?, 'task_reward', 83, 'test', '2026-01-02T00:00:00Z')
        """,
        (agent_id,),
    )
    sqlite.execute(
        """
        INSERT INTO xp_ledger (
            id, agent_id, event_type, xp_delta, reason, created_at
        ) VALUES ('xp-sync-2', ?, 'research_reward', 15, 'test', '2026-01-03T00:00:00Z')
        """,
        (agent_id,),
    )
    sqlite.execute(
        "UPDATE agents SET level = 99, total_xp = 1, current_level_xp = 1, evolution_stage = 'Elite' WHERE id = ?",
        (agent_id,),
    )
    sqlite.commit()

    result = recompute_agent_level_from_ledger(sqlite, kuzu, agent_id)
    expected_level, expected_total, expected_current = replay_agent_xp_from_ledger([83, 15])

    assert result["after"]["level"] == expected_level
    assert result["after"]["total_xp"] == expected_total
    assert result["after"]["current_level_xp"] == expected_current
    assert result["after"]["evolution_stage"] == "Hatchling"

    row = sqlite.execute("SELECT * FROM agents WHERE id = ?", (agent_id,)).fetchone()
    assert int(row["level"]) == expected_level
    assert int(row["total_xp"]) == expected_total
    assert int(row["current_level_xp"]) == expected_current
    assert row["evolution_stage"] == "Hatchling"

    krow = kuzu.execute(
        """
        MATCH (a:Agent {id: $id})
        RETURN a.level, a.total_xp, a.current_level_xp, a.evolution_stage
        """,
        {"id": agent_id},
    )
    assert krow.has_next()
    level, total_xp, current_level_xp, evolution_stage = krow.get_next()
    assert int(level) == expected_level
    assert int(total_xp) == expected_total
    assert int(current_level_xp) == expected_current
    assert str(evolution_stage) == "Hatchling"


def test_recompute_evolution_specialist_via_ledger_and_badge(client: TestClient) -> None:
    origin = complete_origin(client)
    agent_id = origin["agent_id"]
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu

    sqlite.execute(
        """
        INSERT INTO xp_ledger (
            id, agent_id, event_type, xp_delta, reason, created_at
        ) VALUES ('xp-spec', ?, 'task_reward', 5000, 'test', '2026-01-02T00:00:00Z')
        """,
        (agent_id,),
    )
    for i in range(20):
        _insert_task_with_eval(
            sqlite,
            agent_id=agent_id,
            task_id=f"spec-task-{i}",
            attempt_id=f"spec-attempt-{i}",
            eval_id=f"spec-eval-{i}",
            verdict="pass",
        )
    kuzu.execute(
        """
        CREATE (b:Badge {
            id: 'badge-spec', name: 'Spec Badge', domain: 'general',
            created_at: '2026-01-01T00:00:00Z'
        })
        """
    )
    kuzu.execute(
        """
        MATCH (a:Agent {id: $agent_id}), (b:Badge {id: 'badge-spec'})
        CREATE (a)-[:AGENT_EARNED_BADGE {earned_at: '2026-01-01T00:00:00Z'}]->(b)
        """,
        {"agent_id": agent_id},
    )
    sqlite.commit()

    result = recompute_agent_level_from_ledger(sqlite, kuzu, agent_id)
    assert result["evolution_stage"] == "Specialist"

    row = sqlite.execute(
        "SELECT evolution_stage FROM agents WHERE id = ?", (agent_id,)
    ).fetchone()
    assert row["evolution_stage"] == "Specialist"

    krow = kuzu.execute(
        "MATCH (a:Agent {id: $id}) RETURN a.evolution_stage",
        {"id": agent_id},
    )
    assert krow.has_next()
    assert str(krow.get_next()[0]) == "Specialist"


def test_recompute_evolution_legendary_all_gates(client: TestClient) -> None:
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
        ) VALUES ('xp-leg', ?, 'task_reward', 100000, 'test', '2026-01-02T00:00:00Z')
        """,
        (agent_id,),
    )
    for i in range(20):
        _insert_task_with_eval(
            sqlite,
            agent_id=agent_id,
            task_id=f"leg-task-{i}",
            attempt_id=f"leg-attempt-{i}",
            eval_id=f"leg-eval-{i}",
            verdict="excellent",
        )
    for i in range(10):
        sqlite.execute(
            """
            INSERT INTO skills (
                id, name, purpose, domain, status, created_at, updated_at
            ) VALUES (?, ?, 'purpose', 'general', 'mastered', '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')
            """,
            (f"leg-skill-{i}", f"Skill {i}"),
        )
    kuzu.execute(
        """
        CREATE (b:Badge {
            id: 'badge-leg', name: 'Legend Badge', domain: 'general',
            created_at: '2026-01-01T00:00:00Z'
        })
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

    with patch(
        "app.services.xp_service.compute_hallucination_rate", return_value=0.01
    ):
        result = recompute_agent_level_from_ledger(sqlite, kuzu, agent_id)

    assert result["evolution_stage"] == "Legendary"
    row = sqlite.execute(
        "SELECT evolution_stage FROM agents WHERE id = ?", (agent_id,)
    ).fetchone()
    assert row["evolution_stage"] == "Legendary"
    krow = kuzu.execute(
        "MATCH (a:Agent {id: $id}) RETURN a.evolution_stage",
        {"id": agent_id},
    )
    assert krow.has_next()
    assert str(krow.get_next()[0]) == "Legendary"


def test_recompute_rolls_back_on_kuzu_failure(client: TestClient) -> None:
    """Isolated Kuzu stub — does not patch the live shared Kuzu connection."""
    origin = complete_origin(client)
    agent_id = origin["agent_id"]
    sqlite = client.app.state.sqlite

    before = sqlite.execute("SELECT level, total_xp FROM agents WHERE id = ?", (agent_id,)).fetchone()
    sqlite.execute(
        """
        INSERT INTO xp_ledger (
            id, agent_id, event_type, xp_delta, reason, created_at
        ) VALUES ('xp-fail', ?, 'task_reward', 500, 'test', '2026-01-02T00:00:00Z')
        """,
        (agent_id,),
    )
    sqlite.commit()

    # Isolated stub: badge COUNT is swallowed by count_agent_badges; SET raises.
    kuzu_stub = MagicMock(name="isolated_kuzu_stub")
    kuzu_stub.execute.side_effect = RuntimeError("kuzu write failed")
    try:
        with pytest.raises(RuntimeError, match="kuzu write failed"):
            recompute_agent_level_from_ledger(sqlite, kuzu_stub, agent_id)
    finally:
        kuzu_stub.execute.side_effect = None
        kuzu_stub.reset_mock()

    after = sqlite.execute("SELECT level, total_xp FROM agents WHERE id = ?", (agent_id,)).fetchone()
    assert int(after["level"]) == int(before["level"])
    assert int(after["total_xp"]) == int(before["total_xp"])
    # live shared Kuzu must remain usable after stubbed failure
    live = client.app.state.kuzu.execute(
        "MATCH (a:Agent {id: $id}) RETURN a.id",
        {"id": agent_id},
    )
    assert live.has_next()


# --- Helpers ---


def _insert_task_with_eval(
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
