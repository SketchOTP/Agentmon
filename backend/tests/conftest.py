"""Shared pytest fixtures with strict Kuzu cleanup."""

from __future__ import annotations

import gc
import json
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import AppConfig
from app.db.sqlite import bootstrap_sqlite
from app.main import create_app
from app.services.origin_service import ORIGIN_STEPS
from app.services.post_battle_learning_service import reset_post_battle_cycle_depth


@pytest.fixture(autouse=True)
def _reset_post_battle_globals() -> None:
    reset_post_battle_cycle_depth()
    yield
    reset_post_battle_cycle_depth()


def mock_task_http(url: str, headers: dict[str, str], body: bytes, timeout: float) -> tuple[int, str]:
    payload = json.loads(body.decode())
    messages = payload.get("messages", [])
    content = messages[-1]["content"] if messages else ""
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
                                    "completion_score": 25,
                                    "instruction_following": 18,
                                    "factuality_score": 20,
                                    "usefulness_score": 12,
                                    "conciseness_score": 8,
                                    "verdict": "excellent",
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
            {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "unknowns": [
                                        {
                                            "description": "Exact release date unknown",
                                            "unknown_type": "fact",
                                            "priority": "low",
                                            "researchable": True,
                                            "skill_candidate": False,
                                        }
                                    ]
                                }
                            )
                        }
                    }
                ]
            }
        )

    if payload.get("response_format"):
        return 200, json.dumps({"choices": [{"message": {"content": json.dumps({"status": "ok"})}}]})

    return 200, json.dumps({"choices": [{"message": {"content": f"Answer to: {content[:80]}"}}]})


@pytest.fixture
def app_config(tmp_path: Path) -> AppConfig:
    return AppConfig(data_dir=tmp_path / "data")


@pytest.fixture
def client(app_config: AppConfig) -> TestClient:
    with TestClient(create_app(app_config, http_post=mock_task_http)) as test_client:
        yield test_client
        kuzu_conn = getattr(test_client.app.state, "kuzu", None)
        kuzu_db = getattr(test_client.app.state, "kuzu_db", None)
        test_client.app.state.kuzu = None
        test_client.app.state.kuzu_db = None
        del kuzu_conn, kuzu_db
        gc.collect()


@pytest.fixture
def sqlite_conn(tmp_path: Path) -> sqlite3.Connection:
    db_path = tmp_path / "test.sqlite"
    connection, _ = bootstrap_sqlite(db_path)
    yield connection
    connection.close()


def complete_origin(client: TestClient) -> dict:
    session_id = client.post("/api/origin/start").json()["session_id"]
    for step in ORIGIN_STEPS:
        if step.step_type == "text":
            value = "TestMon"
        else:
            value = step.options[0]
        response = client.post(
            f"/api/origin/step/{step.step_id}",
            json={"session_id": session_id, "value": value},
        )
        assert response.status_code == 200, response.text
    return response.json()["result"]
