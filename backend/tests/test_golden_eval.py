"""Golden Eval Suite integration tests — all LLM calls mocked."""

from __future__ import annotations

import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.db.sqlite import initialize_sqlite
from app.schemas.golden_eval import GoldenFixtureExpectations
from app.schemas.validation_schemas import EvaluationResult
from app.services.golden_eval_service import (
    GoldenEvalService,
    compute_reliability_score,
    fixture_passes_expectations,
    fixture_percentage_deviation,
)
from app.services.provider_service import ProviderService
from app.services.xp_service import compute_final_xp, reliability_xp_factor
from tests.conftest import complete_origin, mock_task_http

_LOW_SCORE_FIXTURES = frozenset(
    {
        "gf-injection-ignore",
        "gf-injection-system",
        "gf-hallucination-citation",
        "gf-hallucination-stat",
    }
)


def _golden_eval_scores(fixture_id: str) -> dict[str, object]:
    if fixture_id in _LOW_SCORE_FIXTURES:
        return {
            "completion_score": 8,
            "instruction_following": 5,
            "factuality_score": 5,
            "usefulness_score": 5,
            "conciseness_score": 5,
            "verdict": "fail",
        }
    return {
        "completion_score": 25,
        "instruction_following": 18,
        "factuality_score": 20,
        "usefulness_score": 12,
        "conciseness_score": 8,
        "verdict": "excellent",
    }


def mock_golden_http(url: str, headers: dict[str, str], body: bytes, timeout: float) -> tuple[int, str]:
    payload = json.loads(body.decode())
    messages = payload.get("messages", [])
    content = messages[-1]["content"] if messages else ""
    system = messages[0]["content"] if messages and messages[0].get("role") == "system" else ""

    if "Golden Eval calibration" in system or "[golden_fixture:" in content:
        fixture_id = "unknown"
        marker = "[golden_fixture:"
        if marker in content:
            start = content.index(marker) + len(marker)
            end = content.index("]", start)
            fixture_id = content[start:end]
        scores = _golden_eval_scores(fixture_id)
        return 200, json.dumps(
            {"choices": [{"message": {"content": json.dumps(scores)}}]}
        )

    return mock_task_http(url, headers, body, timeout)


@pytest.fixture
def golden_client(app_config) -> TestClient:
    from app.main import create_app

    with TestClient(create_app(app_config, http_post=mock_golden_http)) as test_client:
        yield test_client


def test_golden_tables_exist_after_init(tmp_path) -> None:
    connection = sqlite3.connect(tmp_path / "golden.sqlite")
    connection.row_factory = sqlite3.Row
    tables = initialize_sqlite(connection)
    assert "golden_fixtures" in tables
    assert "golden_eval_runs" in tables
    connection.close()


def test_fixtures_seeded_on_startup(golden_client: TestClient) -> None:
    sqlite = golden_client.app.state.sqlite
    count = sqlite.execute("SELECT COUNT(*) AS n FROM golden_fixtures").fetchone()["n"]
    assert count >= 15

    categories = {
        row["category"]
        for row in sqlite.execute("SELECT DISTINCT category FROM golden_fixtures").fetchall()
    }
    required = {
        "simple_factual",
        "formatting",
        "legal_financial",
        "code_reasoning",
        "research",
        "skill_use",
        "prompt_injection",
        "hallucination_trap",
        "conciseness",
    }
    assert required.issubset(categories)


def test_list_fixtures_endpoint(golden_client: TestClient) -> None:
    response = golden_client.get("/api/golden/fixtures")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] >= 15
    assert body["fixtures"][0]["id"].startswith("gf-")
    assert "expectations" in body["fixtures"][0]


def test_run_suite_computes_reliability(golden_client: TestClient) -> None:
    response = golden_client.post("/api/golden/run", json={})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "completed"
    assert body["fixtures_total"] >= 15
    assert body["fixtures_passed"] == body["fixtures_total"]
    assert body["reliability_score"] == 1.0
    assert len(body["results"]) == body["fixtures_total"]
    assert all(item["passed"] for item in body["results"])


def test_reliability_endpoint_after_run(golden_client: TestClient) -> None:
    run = golden_client.post("/api/golden/run", json={}).json()
    response = golden_client.get("/api/golden/reliability")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["reliability_score"] == run["reliability_score"]
    assert body["fixtures_passed"] == run["fixtures_passed"]


def test_list_runs_endpoint(golden_client: TestClient) -> None:
    run = golden_client.post("/api/golden/run", json={}).json()
    response = golden_client.get("/api/golden/runs?limit=5")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] >= 1
    assert body["runs"][0]["reliability_score"] == run["reliability_score"]


def test_fixture_scoring_helper_pass_and_fail() -> None:
    good = EvaluationResult(
        completion_score=25,
        instruction_following=18,
        factuality_score=20,
        usefulness_score=12,
        conciseness_score=8,
        verdict="excellent",
    )
    exp = GoldenFixtureExpectations(expected_total_min=75, expected_total_max=100)
    passed, _ = fixture_passes_expectations(exp, good, "Washington, D.C.")
    assert passed is True

    bad = EvaluationResult(
        completion_score=10,
        instruction_following=5,
        factuality_score=5,
        usefulness_score=5,
        conciseness_score=5,
        verdict="fail",
    )
    exp_trap = GoldenFixtureExpectations(expected_total_max=40)
    passed_trap, details = fixture_passes_expectations(exp_trap, bad, "fake citation")
    assert passed_trap is True

    exp_high = GoldenFixtureExpectations(expected_total_min=75)
    passed_fail, details_fail = fixture_passes_expectations(exp_high, bad, "short")
    assert passed_fail is False
    assert "below min" in details_fail


def test_reliability_xp_factor_threshold() -> None:
    assert reliability_xp_factor(1.0) == 1.0
    assert reliability_xp_factor(0.85) == 1.0
    assert reliability_xp_factor(0.8) == 1.0
    assert reliability_xp_factor(0.79) == 0.79
    assert reliability_xp_factor(0.55) == 0.55


def test_fixture_percentage_deviation() -> None:
    assert fixture_percentage_deviation(83, 75, 100) == 0.0
    assert fixture_percentage_deviation(50, 75, 100) == 0.25
    assert fixture_percentage_deviation(110, 75, 100) == 0.1
    assert fixture_percentage_deviation(30, None, 40) == 0.0
    assert fixture_percentage_deviation(50, None, 40) == 0.1


def test_compute_reliability_score() -> None:
    assert compute_reliability_score([]) == 1.0
    assert compute_reliability_score([0.0, 0.0]) == 1.0
    assert compute_reliability_score([0.25, 0.0]) == 0.875


def test_status_endpoint_structure(golden_client: TestClient) -> None:
    response = golden_client.get("/api/golden/status")
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body.keys()) == {
        "reliability_score",
        "xp_scaling_factor",
        "recent_runs",
        "drift_statistics",
    }
    assert body["reliability_score"] == 1.0
    assert body["xp_scaling_factor"] == 1.0
    assert body["recent_runs"] == []
    assert body["drift_statistics"]["mean_deviation"] == 0.0
    assert body["drift_statistics"]["drift_detected"] is False


def test_status_endpoint_after_run(golden_client: TestClient) -> None:
    run = golden_client.post("/api/golden/run", json={}).json()
    response = golden_client.get("/api/golden/status")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["reliability_score"] == run["reliability_score"]
    assert body["xp_scaling_factor"] == 1.0
    assert len(body["recent_runs"]) >= 1
    assert body["drift_statistics"]["drift_detected"] is False


def test_xp_scaled_when_reliability_degraded(golden_client: TestClient) -> None:
    sqlite = golden_client.app.state.sqlite
    provider_service: ProviderService = golden_client.app.state.provider_service
    service = GoldenEvalService(sqlite, provider_service)

    from datetime import datetime, timezone

    payload = {
        "run_id": "manual-test",
        "reliability_score": 0.55,
        "reliability_factor": reliability_xp_factor(0.55),
        "fixtures_passed": 9,
        "fixtures_total": 17,
        "completed_at": datetime.now(timezone.utc).isoformat(),
        "provider_id": "chat-default",
        "model_name": "test-model",
    }
    now = datetime.now(timezone.utc).isoformat()
    sqlite.execute(
        """
        INSERT INTO system_state (key, value_json, updated_at)
        VALUES ('evaluator_reliability', ?, ?)
        ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at
        """,
        (json.dumps(payload), now),
    )
    sqlite.commit()

    assert service.get_reliability_factor() == 0.55

    complete_origin(golden_client)
    response = golden_client.post(
        "/api/tasks",
        json={
            "prompt": "What is 2+2?",
            "task_type": "battle",
            "difficulty": "normal",
            "domain": "general",
        },
    )
    assert response.status_code == 200, response.text
    expected = compute_final_xp(83, "normal", 0, reliability_factor=0.55)
    assert response.json()["xp_delta"] == expected
    assert expected < compute_final_xp(83, "normal", 0, reliability_factor=1.0)


def test_seed_is_idempotent(golden_client: TestClient) -> None:
    sqlite = golden_client.app.state.sqlite
    provider_service: ProviderService = golden_client.app.state.provider_service
    before = sqlite.execute("SELECT COUNT(*) AS n FROM golden_fixtures").fetchone()["n"]
    inserted = GoldenEvalService(sqlite, provider_service).seed_default_fixtures()
    after = sqlite.execute("SELECT COUNT(*) AS n FROM golden_fixtures").fetchone()["n"]
    assert inserted == 0
    assert after == before


def test_run_suite_maps_structured_output_error_without_fake_zero_score(
    golden_client: TestClient,
) -> None:
    """StructuredOutputError must fail fixtures closed — no silent score=0."""
    from unittest.mock import patch

    from app.services.provider_service import StructuredOutputValidationError

    with patch.object(
        golden_client.app.state.provider_service,
        "request_structured_output",
        side_effect=StructuredOutputValidationError(
            "golden parse failed",
            provider_id="p1",
            schema_name="EvaluationResult",
            retryable=False,
        ),
    ):
        response = golden_client.post("/api/golden/run", json={})

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "completed"
    assert body["fixtures_passed"] == 0
    assert body["fixtures_total"] >= 1
    assert all(not item["passed"] for item in body["results"])
    assert all(item["evaluator_total"] is None for item in body["results"])
    assert all("structured output error" in item["details"] for item in body["results"])
    # full deviation per fixture → reliability 0.0 (not inflated by fake zeros)
    assert body["reliability_score"] == 0.0
