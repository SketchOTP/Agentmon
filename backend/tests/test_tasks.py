"""Task submission, evaluation pipeline, and XP service tests."""

from __future__ import annotations

import json
import logging
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.db.sqlite import initialize_sqlite
from app.schemas.validation_schemas import (
    EvaluationResult,
    TruthAuditResult,
    UnknownExtractionResult,
    validate_structured_output,
)
from app.services.xp_service import (
    compute_final_xp,
    difficulty_multiplier,
    replay_agent_xp_from_ledger,
    sync_agent_growth_state_from_ledger,
    xp_required_for_next_level,
)
from tests.conftest import complete_origin


def test_evaluation_result_schema_validates_rubric() -> None:
    result = validate_structured_output(
        "EvaluationResult",
        {
            "completion_score": 25,
            "instruction_following": 18,
            "factuality_score": 20,
            "usefulness_score": 12,
            "conciseness_score": 8,
            "verdict": "excellent",
        },
    )
    assert isinstance(result, EvaluationResult)
    assert result.total_score == 83


def test_truth_audit_result_schema_fields() -> None:
    result = validate_structured_output(
        "TruthAuditResult",
        {
            "hallucination_detected": True,
            "fake_source_detected": False,
            "uncertainty_handled_correctly": False,
            "penalty_xp": 50,
            "unsupported_claims": ["made-up statistic"],
        },
    )
    assert isinstance(result, TruthAuditResult)
    assert result.hallucination_detected is True
    assert result.penalty_xp == 50


def test_unknown_extraction_result_schema() -> None:
    result = validate_structured_output(
        "UnknownExtractionResult",
        {
            "unknowns": [
                {
                    "description": "API rate limits unclear",
                    "unknown_type": "api_behavior",
                    "priority": "normal",
                    "researchable": True,
                    "skill_candidate": False,
                }
            ]
        },
    )
    assert isinstance(result, UnknownExtractionResult)
    assert len(result.unknowns) == 1


def test_xp_formula_clamps() -> None:
    assert compute_final_xp(80, "normal", 0) == 80
    assert compute_final_xp(80, "hard", 10) == 100  # 80*1.5-10=110 clamped
    assert compute_final_xp(10, "trivial", 200) == -100


def test_xp_ledger_triggers_block_update_and_delete(tmp_path) -> None:
    connection = sqlite3.connect(tmp_path / "ledger.sqlite")
    initialize_sqlite(connection)
    connection.execute(
        """
        INSERT INTO agents (id, name, created_at, updated_at)
        VALUES ('a1', 'TestMon', '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')
        """
    )
    connection.execute(
        """
        INSERT INTO xp_ledger (
            id, agent_id, event_type, xp_delta, reason, created_at
        ) VALUES ('x1', 'a1', 'task_reward', 10, 'verified usefulness', '2026-01-01T00:00:00Z')
        """
    )
    connection.commit()

    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        connection.execute("UPDATE xp_ledger SET xp_delta = 99 WHERE id = 'x1'")
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        connection.execute("DELETE FROM xp_ledger WHERE id = 'x1'")
    connection.close()


def test_task_submit_runs_pipeline(client: TestClient) -> None:
    complete_origin(client)
    response = client.post(
        "/api/tasks",
        json={
            "prompt": "What is 2+2?",
            "task_type": "battle",
            "difficulty": "normal",
            "domain": "general",
        },
    )
    assert response.status_code == 200, response.text
    data = response.json()
    task_id = data["task_id"]
    assert data["status"] == "completed"
    assert data["xp_delta"] == compute_final_xp(83, "normal", 0)

    sqlite = client.app.state.sqlite
    task = sqlite.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    assert task is not None
    assert task["status"] == "completed"

    attempt = sqlite.execute(
        "SELECT * FROM task_attempts WHERE task_id = ?", (task_id,)
    ).fetchone()
    assert attempt is not None
    assert attempt["status"] == "completed"

    evaluation = sqlite.execute(
        "SELECT * FROM evaluations WHERE task_attempt_id = ?", (attempt["id"],)
    ).fetchone()
    assert evaluation is not None
    assert evaluation["completion_score"] == 25
    assert evaluation["verdict"] == "excellent"

    truth = sqlite.execute(
        "SELECT * FROM truth_audits WHERE task_attempt_id = ?", (attempt["id"],)
    ).fetchone()
    assert truth is not None
    assert truth["hallucination_detected"] == 0
    assert truth["fake_source_detected"] == 0
    assert truth["uncertainty_handled_correctly"] == 1
    assert truth["penalty_xp"] == 0

    unknowns = sqlite.execute(
        "SELECT * FROM unknowns WHERE task_id = ?", (task_id,)
    ).fetchall()
    assert len(unknowns) == 1

    ledger = sqlite.execute(
        "SELECT * FROM xp_ledger WHERE task_id = ?", (task_id,)
    ).fetchone()
    assert ledger is not None
    assert ledger["xp_delta"] == data["xp_delta"]

    kuzu = client.app.state.kuzu
    attempt_nodes = kuzu.execute(
        "MATCH (a:TaskAttempt {task_id: $tid}) RETURN a.id",
        {"tid": task_id},
    )
    assert attempt_nodes.has_next()

    eval_nodes = kuzu.execute(
        "MATCH (e:Evaluation)-[:EVALUATION_SCORED_ATTEMPT]->(att:TaskAttempt {task_id: $tid}) RETURN e.id",
        {"tid": task_id},
    )
    assert eval_nodes.has_next()

    unknown_edges = kuzu.execute(
        "MATCH (:Task {id: $tid})-[:TASK_PRODUCED_UNKNOWN]->(:Unknown) RETURN count(*)",
        {"tid": task_id},
    )
    assert unknown_edges.has_next()
    assert unknown_edges.get_next()[0] >= 1


def test_task_submit_deprecated_route_logs_warning(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    complete_origin(client)
    with caplog.at_level(logging.WARNING, logger="app.api.tasks"):
        response = client.post(
            "/api/tasks/submit",
            json={
                "prompt": "What is 2+2?",
                "task_type": "battle",
                "difficulty": "normal",
                "domain": "general",
            },
        )
    assert response.status_code == 200, response.text
    data = response.json()
    assert "task_id" in data
    assert "status" in data
    assert "xp_delta" in data
    assert data["status"] == "completed"
    assert data["xp_delta"] == compute_final_xp(83, "normal", 0)
    assert any(
        "deprecated" in record.message.lower()
        and "/api/tasks/submit" in record.message
        for record in caplog.records
    )


def test_task_submit_without_agent_returns_409(client: TestClient) -> None:
    response = client.post(
        "/api/tasks",
        json={"prompt": "hello", "task_type": "battle", "difficulty": "easy", "domain": "general"},
    )
    assert response.status_code == 409


def test_difficulty_multiplier_values() -> None:
    assert difficulty_multiplier("boss_battle") == 2.5
    assert difficulty_multiplier("trivial") == 0.25


def test_list_tasks_returns_joined_fields(client: TestClient) -> None:
    complete_origin(client)
    submit = client.post(
        "/api/tasks",
        json={
            "prompt": "Summarize AgentMon in one sentence.",
            "task_type": "battle",
            "difficulty": "normal",
            "domain": "general",
        },
    )
    assert submit.status_code == 200, submit.text
    task_id = submit.json()["task_id"]

    response = client.get("/api/tasks?limit=50&offset=0")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] >= 1
    assert body["limit"] == 50
    assert body["offset"] == 0

    task = next(item for item in body["tasks"] if item["id"] == task_id)
    assert task["user_prompt"] == "Summarize AgentMon in one sentence."
    assert task["status"] == "completed"
    assert task["difficulty"] == "normal"
    assert task["domain"] == "general"
    assert task["started_at"]
    assert task["completed_at"]

    assert task["attempt"] is not None
    assert task["attempt"]["output"]
    assert task["attempt"]["model_used"]

    assert task["evaluation"] is not None
    assert task["evaluation"]["completion_score"] == 25
    assert task["evaluation"]["factuality_score"] == 20
    assert task["evaluation"]["instruction_score"] == 18
    assert task["evaluation"]["usefulness_score"] == 12
    assert task["evaluation"]["conciseness_score"] == 8
    assert task["evaluation"]["verdict"] == "excellent"

    assert task["truth_audit"] is not None
    assert task["truth_audit"]["hallucination_detected"] is False
    assert task["truth_audit"]["fake_source_detected"] is False
    assert task["truth_audit"]["unsupported_claims_json"] == []
    assert task["truth_audit"]["penalty_xp"] == 0

    assert len(task["unknowns"]) == 1
    assert task["unknowns"][0]["description"]
    assert task["unknowns"][0]["unknown_type"]
    assert task["unknowns"][0]["priority"]
    assert task["unknowns"][0]["status"] == "queued"

    assert task["xp_delta"] == compute_final_xp(83, "normal", 0)


def test_replay_agent_xp_trusts_ledger_without_delta_clamp() -> None:
    level, total, current = replay_agent_xp_from_ledger([150, -40, 110])
    assert total == 220
    assert level >= 1
    assert current == total - sum(xp_required_for_next_level(i) for i in range(1, level))


def test_replay_level_formula_matches_incremental_model() -> None:
  deltas = [83, 83, 50]
  level, total, current = replay_agent_xp_from_ledger(deltas)
  running_total = 0
  running_current = 0
  running_level = 1
  from app.services.xp_service import apply_xp_to_agent

  for delta in deltas:
    running_total, running_current, running_level = apply_xp_to_agent(
      running_total, running_current, running_level, delta
    )
  assert (level, total) == (running_level, running_total)


def mock_unscorable_evaluator_http(
    url: str, headers: dict[str, str], body: bytes, timeout: float
) -> tuple[int, str]:
    payload = json.loads(body.decode())
    messages = payload.get("messages", [])
    system = messages[0]["content"] if messages and messages[0].get("role") == "system" else ""

    if "/embeddings" in url:
        return 200, json.dumps({"data": [{"embedding": [0.1] * 8}]})

    if "Reply with exactly: OK" in (messages[-1].get("content", "") if messages else ""):
        return 200, json.dumps({"choices": [{"message": {"content": "OK"}}]})

    if "Task Evaluator" in system:
        return 200, json.dumps(
            {
                "choices": [
                    {"message": {"content": json.dumps({"completion_score": 999})}}
                ]
            }
        )

    if "Truth Auditor" in system:
        return 200, json.dumps(
            {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "hallucination_detected": False,
                                    "fake_source_detected": False,
                                    "uncertainty_handled_correctly": True,
                                    "penalty_xp": 0,
                                    "unsupported_claims": [],
                                }
                            )
                        }
                    }
                ]
            }
        )

    if "Unknown Extractor" in system:
        return 200, json.dumps(
            {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps({"unknowns": []}),
                        }
                    }
                ]
            }
        )

    if payload.get("response_format"):
        return 200, json.dumps({"choices": [{"message": {"content": json.dumps({"status": "ok"})}}]})

    content = messages[-1]["content"] if messages else ""
    return 200, json.dumps({"choices": [{"message": {"content": f"Answer to: {content[:80]}"}}]})


def test_task_submit_unscorable_preserves_output_and_withholds_xp(app_config) -> None:
    from app.config import AppConfig
    from app.main import create_app

    assert isinstance(app_config, AppConfig)
    with TestClient(create_app(app_config, http_post=mock_unscorable_evaluator_http)) as client:
        complete_origin(client)
        response = client.post(
            "/api/tasks",
            json={
                "prompt": "What is 2+2?",
                "task_type": "battle",
                "difficulty": "normal",
                "domain": "general",
            },
        )
        assert response.status_code == 200, response.text
        data = response.json()
        assert data["status"] == "unscorable"
        assert data["evaluation_status"] == "unscorable"
        assert data["attempt_status"] == "completed"
        assert data["xp_delta"] is None
        assert data["output"]

        sqlite = client.app.state.sqlite
        attempt = sqlite.execute(
            "SELECT * FROM task_attempts WHERE task_id = ?", (data["task_id"],)
        ).fetchone()
        assert attempt is not None
        assert attempt["status"] == "completed"
        assert attempt["output"] == data["output"]
        ledger = sqlite.execute(
            "SELECT COUNT(*) AS n FROM xp_ledger WHERE task_id = ?", (data["task_id"],)
        ).fetchone()
        assert ledger["n"] == 0


def _agent_growth_row(sqlite: sqlite3.Connection, agent_id: str) -> sqlite3.Row:
    return sqlite.execute(
        """
        SELECT level, total_xp, current_level_xp, evolution_stage
        FROM agents WHERE id = ?
        """,
        (agent_id,),
    ).fetchone()


def _kuzu_agent_growth(kuzu, agent_id: str) -> tuple[int, int, int, str]:
    result = kuzu.execute(
        """
        MATCH (a:Agent {id: $id})
        RETURN a.level, a.total_xp, a.current_level_xp, a.evolution_stage
        """,
        {"id": agent_id},
    )
    assert result.has_next()
    level, total_xp, current_level_xp, evolution_stage = result.get_next()
    return int(level), int(total_xp), int(current_level_xp), str(evolution_stage)


def _avatar_snapshot(sqlite: sqlite3.Connection) -> tuple[list[tuple], list[tuple]]:
    genomes = sqlite.execute(
        "SELECT id, agent_id, genome_json, avatar_prompt, version FROM avatar_genomes ORDER BY id"
    ).fetchall()
    images = sqlite.execute(
        "SELECT id, agent_id, genome_id, image_path FROM avatar_images ORDER BY id"
    ).fetchall()
    return [tuple(row) for row in genomes], [tuple(row) for row in images]


def _evolution_event_count(kuzu) -> int:
    result = kuzu.execute("MATCH (e:EvolutionEvent) RETURN COUNT(e) AS n")
    assert result.has_next()
    return int(result.get_next()[0])


def test_task_submit_syncs_agent_growth_sqlite_and_kuzu(client: TestClient) -> None:
    origin = complete_origin(client)
    agent_id = origin["agent_id"]
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu

    before = _agent_growth_row(sqlite, agent_id)
    assert int(before["total_xp"]) == 0

    response = client.post(
        "/api/tasks",
        json={
            "prompt": "What is 2+2?",
            "task_type": "battle",
            "difficulty": "normal",
            "domain": "general",
        },
    )
    assert response.status_code == 200, response.text
    data = response.json()
    task_id = data["task_id"]
    xp_delta = data["xp_delta"]
    assert xp_delta == compute_final_xp(83, "normal", 0)

    expected_level, expected_total, expected_current = replay_agent_xp_from_ledger([xp_delta])

    row = _agent_growth_row(sqlite, agent_id)
    assert int(row["level"]) == expected_level
    assert int(row["total_xp"]) == expected_total
    assert int(row["current_level_xp"]) == expected_current
    assert row["evolution_stage"] == "Hatchling"

    k_level, k_total, k_current, k_stage = _kuzu_agent_growth(kuzu, agent_id)
    assert (k_level, k_total, k_current, k_stage) == (
        expected_level,
        expected_total,
        expected_current,
        "Hatchling",
    )

    ledger_rows = sqlite.execute(
        "SELECT id, xp_delta FROM xp_ledger WHERE task_id = ?", (task_id,)
    ).fetchall()
    assert len(ledger_rows) == 1
    assert int(ledger_rows[0]["xp_delta"]) == xp_delta


def test_task_submit_growth_sync_no_avatar_or_evolution_side_effects(
    client: TestClient,
) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu

    genomes_before, images_before = _avatar_snapshot(sqlite)
    evolution_before = _evolution_event_count(kuzu)
    assert genomes_before
    assert images_before

    response = client.post(
        "/api/tasks",
        json={
            "prompt": "Summarize AgentMon.",
            "task_type": "battle",
            "difficulty": "normal",
            "domain": "general",
        },
    )
    assert response.status_code == 200, response.text

    genomes_after, images_after = _avatar_snapshot(sqlite)
    assert genomes_after == genomes_before
    assert images_after == images_before
    assert _evolution_event_count(kuzu) == evolution_before


def test_task_submit_unscorable_leaves_growth_state_unchanged(app_config) -> None:
    from app.config import AppConfig
    from app.main import create_app

    assert isinstance(app_config, AppConfig)
    with TestClient(create_app(app_config, http_post=mock_unscorable_evaluator_http)) as client:
        origin = complete_origin(client)
        agent_id = origin["agent_id"]
        sqlite = client.app.state.sqlite
        kuzu = client.app.state.kuzu

        before_sqlite = _agent_growth_row(sqlite, agent_id)
        before_kuzu = _kuzu_agent_growth(kuzu, agent_id)
        genomes_before, images_before = _avatar_snapshot(sqlite)
        evolution_before = _evolution_event_count(kuzu)

        response = client.post(
            "/api/tasks",
            json={
                "prompt": "What is 2+2?",
                "task_type": "battle",
                "difficulty": "normal",
                "domain": "general",
            },
        )
        assert response.status_code == 200, response.text
        assert response.json()["xp_delta"] is None

        after_sqlite = _agent_growth_row(sqlite, agent_id)
        after_kuzu = _kuzu_agent_growth(kuzu, agent_id)
        assert tuple(after_sqlite) == tuple(before_sqlite)
        assert after_kuzu == before_kuzu
        assert _avatar_snapshot(sqlite) == (genomes_before, images_before)
        assert _evolution_event_count(kuzu) == evolution_before


def test_sync_agent_growth_state_from_ledger_matches_ledger_replay(
    client: TestClient,
) -> None:
    origin = complete_origin(client)
    agent_id = origin["agent_id"]
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu

    sqlite.execute(
        """
        INSERT INTO xp_ledger (
            id, agent_id, event_type, xp_delta, reason, created_at
        ) VALUES ('xp-helper-1', ?, 'task_reward', 83, 'test', '2026-01-02T00:00:00Z')
        """,
        (agent_id,),
    )
    sqlite.commit()

    growth = sync_agent_growth_state_from_ledger(sqlite, kuzu, agent_id)
    expected_level, expected_total, expected_current = replay_agent_xp_from_ledger([83])

    assert growth["level"] == expected_level
    assert growth["total_xp"] == expected_total
    assert growth["current_level_xp"] == expected_current
    assert growth["evolution_stage"] == "Hatchling"
    assert growth["ledger_events"] == 1
