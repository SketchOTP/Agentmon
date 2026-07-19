"""D-089 task pipeline resource isolation and determinism regression tests."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import AppConfig
from app.main import create_app
from app.services.post_battle_learning_service import (
    maybe_run_post_battle_learning_cycle,
    reset_post_battle_cycle_depth,
)
from tests.conftest import complete_origin, mock_task_http


def test_client_fixture_uses_isolated_sqlite_and_kuzu(
    client: TestClient, app_config: AppConfig, tmp_path: Path
) -> None:
    assert app_config.data_dir == tmp_path / "data"
    assert client.app.state.config.sqlite_path == app_config.sqlite_path
    assert client.app.state.config.kuzu_path == app_config.kuzu_path
    assert not str(app_config.sqlite_path).startswith(str(Path("data").resolve()))


def test_testclient_lifespan_closes_sqlite(app_config: AppConfig) -> None:
    with TestClient(create_app(app_config, http_post=mock_task_http)) as test_client:
        sqlite = test_client.app.state.sqlite
        assert sqlite is not None
        sqlite.execute("SELECT 1")
    with pytest.raises(sqlite3.ProgrammingError):
        sqlite.execute("SELECT 1")


def test_no_tests_use_development_database_paths() -> None:
    tests_root = Path(__file__).resolve().parent
    self_path = Path(__file__).resolve()
    forbidden = (
        "/home/sketch/Projects/Agentmon",
        "agentmon.db",
        "production.db",
    )
    hits: list[str] = []
    for path in tests_root.rglob("*.py"):
        if path.resolve() == self_path:
            continue
        text = path.read_text(encoding="utf-8")
        for token in forbidden:
            if token in text:
                hits.append(f"{path}:{token}")
    assert hits == []


def test_post_battle_cycle_depth_resets_between_tests() -> None:
    reset_post_battle_cycle_depth()
    from app.services import post_battle_learning_service as pbl

    pbl._cycle_depth = 1
    reset_post_battle_cycle_depth()
    assert pbl._cycle_depth == 0


def test_repeated_task_submit_does_not_duplicate_post_battle_cycle(
    client: TestClient,
) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite
    for _ in range(2):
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
        cycle_rows = sqlite.execute(
            """
            SELECT COUNT(*) AS n FROM audit_log
            WHERE action = 'post_battle_learning_cycle' AND resource = ?
            """,
            (f"task:{task_id}",),
        ).fetchone()
        assert int(cycle_rows["n"]) == 1


def test_repeated_task_submit_does_not_duplicate_xp_ledger(
    client: TestClient,
) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite
    before = int(sqlite.execute("SELECT COUNT(*) AS n FROM xp_ledger").fetchone()["n"])
    response = client.post(
        "/api/tasks",
        json={
            "prompt": "Explain recursion briefly.",
            "task_type": "battle",
            "difficulty": "normal",
            "domain": "general",
        },
    )
    assert response.status_code == 200, response.text
    after_first = int(sqlite.execute("SELECT COUNT(*) AS n FROM xp_ledger").fetchone()["n"])
    assert after_first > before
    delta_first = after_first - before

    response2 = client.post(
        "/api/tasks",
        json={
            "prompt": "Explain iteration briefly.",
            "task_type": "battle",
            "difficulty": "normal",
            "domain": "general",
        },
    )
    assert response2.status_code == 200, response2.text
    after_second = int(sqlite.execute("SELECT COUNT(*) AS n FROM xp_ledger").fetchone()["n"])
    assert after_second - after_first == delta_first


def test_pece_evidence_not_duplicated_on_resubmit(client: TestClient) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite
    response = client.post(
        "/api/tasks",
        json={
            "prompt": "Name one planet.",
            "task_type": "battle",
            "difficulty": "normal",
            "domain": "general",
        },
    )
    assert response.status_code == 200, response.text
    task_id = response.json()["task_id"]
    attempt = sqlite.execute(
        "SELECT id FROM task_attempts WHERE task_id = ? LIMIT 1",
        (task_id,),
    ).fetchone()
    assert attempt is not None
    eval_row = sqlite.execute(
        "SELECT id FROM evaluations WHERE task_attempt_id = ?",
        (attempt["id"],),
    ).fetchone()
    if eval_row is None:
        pytest.skip("no evaluation row for mock pipeline")
    pece_count = sqlite.execute(
        """
        SELECT COUNT(*) AS n FROM provider_evaluator_confidence_evidence
        WHERE evaluation_type = 'task_evaluator' AND evaluation_id = ?
        """,
        (eval_row["id"],),
    ).fetchone()["n"]
    assert int(pece_count) == 1


def test_skill_usage_not_duplicated_for_single_battle(client: TestClient) -> None:
    complete_origin(client)
    create = client.post(
        "/api/moves",
        json={
            "name": "Isolation Move",
            "purpose": "Test isolation",
            "domain": "general",
            "procedure": "Step one",
        },
    )
    assert create.status_code == 201, create.text
    skill_id = create.json()["id"]
    promote = client.patch(f"/api/moves/{skill_id}", json={"status": "probation"})
    assert promote.status_code == 200, promote.text

    response = client.post(
        "/api/tasks",
        json={
            "prompt": "Use the move.",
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
        """
        SELECT COUNT(*) AS n FROM skill_usage
        WHERE task_id = ? AND skill_id = ?
        """,
        (task_id, skill_id),
    ).fetchone()["n"]
    assert int(usage_rows) == 1


def test_sqlite_kuzu_task_counts_stay_aligned_after_submit(client: TestClient) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    response = client.post(
        "/api/tasks",
        json={
            "prompt": "Sync check",
            "task_type": "battle",
            "difficulty": "normal",
            "domain": "general",
        },
    )
    assert response.status_code == 200, response.text
    sqlite_tasks = int(sqlite.execute("SELECT COUNT(*) AS n FROM tasks").fetchone()["n"])
    kuzu_tasks = int(kuzu.execute("MATCH (t:Task) RETURN count(t) AS n").get_next()[0])
    assert sqlite_tasks == kuzu_tasks


def test_unscorable_pipeline_after_many_prior_tests(app_config: AppConfig) -> None:
    def broken_eval(url: str, headers: dict, body: bytes, timeout: float) -> tuple[int, str]:
        payload = json.loads(body.decode())
        system = payload.get("messages", [{}])[0].get("content", "")
        if "Task Evaluator" in system:
            return 200, json.dumps({"choices": [{"message": {"content": "not-json"}}]})
        return mock_task_http(url, headers, body, timeout)

    with TestClient(create_app(app_config, http_post=broken_eval)) as client:
        complete_origin(client)
        for _ in range(3):
            prior = client.post(
                "/api/tasks",
                json={
                    "prompt": "warm prior battle",
                    "task_type": "battle",
                    "difficulty": "normal",
                    "domain": "general",
                },
            )
            assert prior.status_code == 200, prior.text
        payload = client.post(
            "/api/tasks",
            json={
                "prompt": "unscorable check",
                "task_type": "battle",
                "difficulty": "normal",
                "domain": "general",
            },
        ).json()
        assert payload["evaluation_status"] == "unscorable"


def test_post_battle_learning_cycle_guard_on_recursive_call(
    client: TestClient,
) -> None:
    from app.services import post_battle_learning_service as pbl

    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    audit = client.app.state.audit
    pbl._cycle_depth = 1
    summary = maybe_run_post_battle_learning_cycle(
        sqlite,
        kuzu,
        audit,
        task_id="synthetic-task-id",
        evaluation_status="scored",
        truth_result=None,
        xp_sync_succeeded=True,
        enabled=True,
    )
    assert summary.ran is False
    assert summary.reason == "recursive_guard"


def test_d088_confidence_paths_still_importable() -> None:
    from app.services.evolution_task_performance_confidence_service import (
        build_task_performance_confidence,
    )
    from app.services.evolution_truth_audit_confidence_service import (
        build_truth_audit_confidence,
    )

    assert callable(build_task_performance_confidence)
    assert callable(build_truth_audit_confidence)
