"""Battle skill usage telemetry tests (D-052)."""

from __future__ import annotations

import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.config import AppConfig
from app.main import create_app
from app.schemas.validation_schemas import EvaluationResult
from app.services.skill_usage_service import review_usage_outcome
from tests.conftest import complete_origin


def _create_active_skill(
    client: TestClient,
    *,
    name: str = "Checklist Move",
    procedure: str = "1. Read prompt\n2. Answer step by step",
) -> str:
    create = client.post(
        "/api/moves",
        json={
            "name": name,
            "purpose": "Structured checklist for battles.",
            "domain": "general",
            "procedure": procedure,
        },
    )
    assert create.status_code == 201, create.text
    skill_id = create.json()["id"]
    promote = client.patch(f"/api/moves/{skill_id}", json={"status": "probation"})
    assert promote.status_code == 200, promote.text
    return skill_id


def _agent_growth_row(sqlite: sqlite3.Connection, agent_id: str) -> sqlite3.Row:
    return sqlite.execute(
        """
        SELECT level, total_xp, current_level_xp, evolution_stage
        FROM agents WHERE id = ?
        """,
        (agent_id,),
    ).fetchone()


def test_review_usage_outcome_separates_selected_applied_and_helped() -> None:
    eval_result = EvaluationResult(
        completion_score=25,
        instruction_following=18,
        factuality_score=20,
        usefulness_score=12,
        conciseness_score=8,
        verdict="excellent",
    )
    helped = review_usage_outcome(
        selected=True,
        applied=True,
        evaluation_status="scored",
        eval_result=eval_result,
        truth_result=None,
    )
    assert helped.selected is True
    assert helped.applied is True
    assert helped.helped is True
    assert helped.hurt is False
    assert helped.irrelevant is False

    selected_only = review_usage_outcome(
        selected=True,
        applied=False,
        evaluation_status="scored",
        eval_result=eval_result,
        truth_result=None,
    )
    assert selected_only.applied is False
    assert selected_only.helped is False
    assert selected_only.hurt is False
    assert selected_only.irrelevant is True


def test_task_submit_with_selected_skill_writes_skill_usage_row(client: TestClient) -> None:
    complete_origin(client)
    skill_id = _create_active_skill(client)

    response = client.post(
        "/api/tasks",
        json={
            "prompt": "What is 2+2?",
            "task_type": "battle",
            "difficulty": "normal",
            "domain": "general",
            "skill_ids": [skill_id],
        },
    )
    assert response.status_code == 200, response.text
    task_id = response.json()["task_id"]

    sqlite = client.app.state.sqlite
    usage_rows = sqlite.execute(
        "SELECT * FROM skill_usage WHERE task_id = ?", (task_id,)
    ).fetchall()
    assert len(usage_rows) == 1
    row = usage_rows[0]
    assert row["skill_id"] == skill_id
    assert int(row["selected"]) == 1
    assert int(row["applied"]) == 1
    assert int(row["helped"]) == 1
    assert int(row["hurt"]) == 0
    assert int(row["irrelevant"]) == 0
    assert row["score_after"] is not None

    attempt = sqlite.execute(
        "SELECT used_skill_ids_json FROM task_attempts WHERE task_id = ?", (task_id,)
    ).fetchone()
    assert attempt is not None
    assert json.loads(attempt["used_skill_ids_json"]) == [skill_id]

    kuzu = client.app.state.kuzu
    edge = kuzu.execute(
        """
        MATCH (t:Task {id: $task_id})-[:TASK_USED_SKILL]->(s:Skill {id: $skill_id})
        RETURN count(*)
        """,
        {"task_id": task_id, "skill_id": skill_id},
    )
    assert edge.has_next()
    assert int(edge.get_next()[0]) >= 1


def test_task_submit_without_selected_skill_writes_no_usage_row(client: TestClient) -> None:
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
    task_id = response.json()["task_id"]

    sqlite = client.app.state.sqlite
    count = sqlite.execute(
        "SELECT COUNT(*) AS n FROM skill_usage WHERE task_id = ?", (task_id,)
    ).fetchone()
    assert int(count["n"]) == 0


def test_skill_usage_telemetry_does_not_add_non_task_reward_xp(client: TestClient) -> None:
    origin = complete_origin(client)
    agent_id = origin["agent_id"]
    skill_id = _create_active_skill(client)
    sqlite = client.app.state.sqlite

    response = client.post(
        "/api/tasks",
        json={
            "prompt": "Explain recursion briefly.",
            "task_type": "battle",
            "difficulty": "normal",
            "domain": "general",
            "skill_ids": [skill_id],
        },
    )
    assert response.status_code == 200, response.text
    task_id = response.json()["task_id"]

    rows = sqlite.execute(
        "SELECT event_type, xp_delta FROM xp_ledger WHERE task_id = ?", (task_id,)
    ).fetchall()
    assert len(rows) == 1
    assert rows[0]["event_type"] == "task_reward"
    assert int(rows[0]["xp_delta"]) > 0

    agent_rows = sqlite.execute(
        "SELECT COUNT(*) AS n FROM xp_ledger WHERE agent_id = ?", (agent_id,)
    ).fetchone()
    assert int(agent_rows["n"]) == 1


def test_skill_usage_telemetry_does_not_change_evolution_stage(client: TestClient) -> None:
    origin = complete_origin(client)
    agent_id = origin["agent_id"]
    skill_id = _create_active_skill(client)
    sqlite = client.app.state.sqlite

    before = _agent_growth_row(sqlite, agent_id)
    assert before["evolution_stage"] == "Hatchling"

    response = client.post(
        "/api/tasks",
        json={
            "prompt": "What is a hash map?",
            "task_type": "battle",
            "difficulty": "normal",
            "domain": "general",
            "skill_ids": [skill_id],
        },
    )
    assert response.status_code == 200, response.text

    after = _agent_growth_row(sqlite, agent_id)
    assert after["evolution_stage"] == "Hatchling"


def mock_fail_evaluator_http(
    url: str, headers: dict[str, str], body: bytes, timeout: float
) -> tuple[int, str]:
    payload = json.loads(body.decode())
    messages = payload.get("messages", [])
    system = messages[0]["content"] if messages and messages[0].get("role") == "system" else ""

    if "/embeddings" in url:
        return 200, json.dumps({"data": [{"embedding": [0.1] * 8}]})

    if "Task Evaluator" in system:
        return 200, json.dumps(
            {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "completion_score": 10,
                                    "instruction_following": 8,
                                    "factuality_score": 8,
                                    "usefulness_score": 4,
                                    "conciseness_score": 5,
                                    "verdict": "fail",
                                }
                            )
                        }
                    }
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
            {"choices": [{"message": {"content": json.dumps({"unknowns": []})}}]}
        )

    if payload.get("response_format"):
        return 200, json.dumps({"choices": [{"message": {"content": json.dumps({"status": "ok"})}}]})

    content = messages[-1]["content"] if messages else ""
    return 200, json.dumps({"choices": [{"message": {"content": f"Answer to: {content[:80]}"}}]})


def test_failed_battle_marks_skill_usage_hurt_not_helped(app_config) -> None:
    assert isinstance(app_config, AppConfig)
    with TestClient(create_app(app_config, http_post=mock_fail_evaluator_http)) as client:
        complete_origin(client)
        skill_id = _create_active_skill(client)
        response = client.post(
            "/api/tasks",
            json={
                "prompt": "Bad answer task",
                "task_type": "battle",
                "difficulty": "normal",
                "domain": "general",
                "skill_ids": [skill_id],
            },
        )
        assert response.status_code == 200, response.text
        task_id = response.json()["task_id"]

        row = client.app.state.sqlite.execute(
            "SELECT * FROM skill_usage WHERE task_id = ?", (task_id,)
        ).fetchone()
        assert row is not None
        assert int(row["applied"]) == 1
        assert int(row["helped"]) == 0
        assert int(row["hurt"]) == 1
        assert int(row["irrelevant"]) == 0


def test_moves_api_returns_usage_telemetry(client: TestClient) -> None:
    complete_origin(client)
    skill_id = _create_active_skill(client)

    submit = client.post(
        "/api/tasks",
        json={
            "prompt": "What is 2+2?",
            "task_type": "battle",
            "difficulty": "normal",
            "domain": "general",
            "skill_ids": [skill_id],
        },
    )
    assert submit.status_code == 200, submit.text
    task_id = submit.json()["task_id"]

    moves = client.get("/api/moves")
    assert moves.status_code == 200, moves.text
    skill = next(s for s in moves.json()["skills"] if s["id"] == skill_id)
    usage = skill["usage"]
    assert usage["usage_count"] == 1
    assert usage["helped_count"] == 1
    assert usage["hurt_count"] == 0
    assert usage["last_used_at"]
    assert usage["last_task_id"] == task_id


def test_moves_api_empty_usage_state(client: TestClient) -> None:
    complete_origin(client)
    skill_id = _create_active_skill(client, procedure="")
    moves = client.get("/api/moves")
    assert moves.status_code == 200, moves.text
    skill = next(s for s in moves.json()["skills"] if s["id"] == skill_id)
    assert skill["usage"]["usage_count"] == 0
    assert skill["usage"]["helped_count"] == 0
    assert skill["usage"]["last_used_at"] is None


def test_existing_task_submit_tests_still_compatible(client: TestClient) -> None:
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
    assert data["status"] == "completed"
    assert data["xp_delta"] is not None
