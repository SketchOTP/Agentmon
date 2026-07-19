"""Provider/evaluator confidence evidence foundation tests (D-086)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from app.services.evolution_readiness_service import evaluate_evolution_readiness
from app.services.evolution_signal_integration_audit_service import (
    audit_provider_evaluator_confidence,
    build_evolution_signal_integration_audit,
)
from app.services.provider_evaluator_confidence_evidence_service import (
    ProviderEvaluatorConfidenceEvidenceService,
)
from app.services.provider_service import ProviderService, StructuredOutputTrace
from tests.conftest import complete_origin, mock_task_http
from tests.test_agent_summary import _insert_passed_task
from tests.test_evolution_golden_eval_gate import (
    _all_category_results,
    _persist_calibration,
    _resolve_provider_id,
)
from tests.test_evolution_brain_health_gate import _healthy_brain_template, _patch_brain
from tests.test_skillsmith_proposal import _xp_ledger_count
from tests.test_tasks import _evolution_event_count


def _agent_id(client: TestClient) -> str:
    return complete_origin(client)["agent_id"]


def _submit_task(client: TestClient, prompt: str = "What is 2+2?") -> dict:
    response = client.post(
        "/api/tasks",
        json={"prompt": prompt, "domain": "coding", "task_type": "battle"},
    )
    assert response.status_code == 200, response.text
    return response.json()


def _evidence_endpoint(client: TestClient, **params: str | int) -> dict:
    query = "&".join(f"{key}={value}" for key, value in params.items())
    path = "/api/agent/provider-evaluator-confidence-evidence"
    if query:
        path = f"{path}?{query}"
    response = client.get(path)
    assert response.status_code == 200, response.text
    return response.json()


def _golden_run(client: TestClient) -> str:
    response = client.post("/api/golden/run", json={})
    assert response.status_code == 200, response.text
    return response.json()["run_id"]


def test_table_exists_after_init(client: TestClient) -> None:
    sqlite = client.app.state.sqlite
    row = sqlite.execute(
        """
        SELECT name FROM sqlite_master
        WHERE type = 'table' AND name = 'provider_evaluator_confidence_evidence'
        """
    ).fetchone()
    assert row is not None


def test_task_evaluator_persists_confidence_evidence(client: TestClient) -> None:
    _agent_id(client)
    result = _submit_task(client)
    sqlite = client.app.state.sqlite
    eval_row = sqlite.execute(
        """
        SELECT e.id FROM evaluations e
        JOIN task_attempts ta ON ta.id = e.task_attempt_id
        WHERE ta.task_id = ?
        """,
        (result["task_id"],),
    ).fetchone()
    assert eval_row is not None
    evidence = sqlite.execute(
        """
        SELECT * FROM provider_evaluator_confidence_evidence
        WHERE evaluation_type = 'task_evaluator' AND evaluation_id = ?
        """,
        (eval_row["id"],),
    ).fetchone()
    assert evidence is not None
    assert evidence["provider_id"] is not None
    assert evidence["structured_output_valid"] == 1
    assert evidence["schema_validation_status"] == "valid"


def test_truth_auditor_persists_confidence_evidence(client: TestClient) -> None:
    _agent_id(client)
    result = _submit_task(client)
    sqlite = client.app.state.sqlite
    truth_row = sqlite.execute(
        """
        SELECT t.id FROM truth_audits t
        JOIN task_attempts ta ON ta.id = t.task_attempt_id
        WHERE ta.task_id = ?
        """,
        (result["task_id"],),
    ).fetchone()
    assert truth_row is not None
    evidence = sqlite.execute(
        """
        SELECT * FROM provider_evaluator_confidence_evidence
        WHERE evaluation_type = 'truth_auditor' AND evaluation_id = ?
        """,
        (truth_row["id"],),
    ).fetchone()
    assert evidence is not None
    assert evidence["evaluator_agent_id"] == "truth_auditor"


def test_golden_eval_persists_confidence_evidence(golden_client: TestClient) -> None:
    _agent_id(golden_client)
    run_id = _golden_run(golden_client)
    sqlite = golden_client.app.state.sqlite
    evidence = sqlite.execute(
        """
        SELECT * FROM provider_evaluator_confidence_evidence
        WHERE golden_eval_run_id = ?
        """,
        (run_id,),
    ).fetchone()
    assert evidence is not None
    run = sqlite.execute(
        "SELECT confidence_evidence_id FROM golden_eval_runs WHERE id = ?",
        (run_id,),
    ).fetchone()
    assert run["confidence_evidence_id"] == evidence["evidence_id"]


def test_evidence_id_deterministic_and_idempotent(client: TestClient) -> None:
    sqlite = client.app.state.sqlite
    service = ProviderEvaluatorConfidenceEvidenceService(sqlite)
    trace = StructuredOutputTrace(
        structured_output_valid=True,
        schema_validation_status="valid",
        provider_id="prov-1",
        model_name="model-a",
        model_id="model-a",
        output_fingerprint="abc123",
    )
    first = service.persist_from_structured_trace(
        evaluation_type="task_evaluator",
        evaluation_id="eval-1",
        task_id="task-1",
        evaluator_agent_id="task_evaluator",
        trace=trace,
        observed_at="2026-07-12T00:00:00+00:00",
    )
    second = service.persist_from_structured_trace(
        evaluation_type="task_evaluator",
        evaluation_id="eval-1",
        task_id="task-1",
        evaluator_agent_id="task_evaluator",
        trace=trace,
        observed_at="2026-07-12T00:00:00+00:00",
    )
    assert first == second
    count = sqlite.execute(
        "SELECT COUNT(*) AS n FROM provider_evaluator_confidence_evidence WHERE evidence_id = ?",
        (first,),
    ).fetchone()["n"]
    assert count == 1


def test_different_output_produces_distinct_evidence(client: TestClient) -> None:
    sqlite = client.app.state.sqlite
    service = ProviderEvaluatorConfidenceEvidenceService(sqlite)
    base_kwargs = dict(
        evaluation_type="task_evaluator",
        evaluation_id="eval-2",
        task_id="task-2",
        evaluator_agent_id="task_evaluator",
        observed_at="2026-07-12T00:00:00+00:00",
    )
    trace_a = StructuredOutputTrace(
        structured_output_valid=True,
        schema_validation_status="valid",
        provider_id="prov-1",
        model_name="model-a",
        output_fingerprint="fp-a",
    )
    trace_b = StructuredOutputTrace(
        structured_output_valid=True,
        schema_validation_status="valid",
        provider_id="prov-1",
        model_name="model-a",
        output_fingerprint="fp-b",
    )
    id_a = service.persist_from_structured_trace(trace=trace_a, **base_kwargs)
    id_b = service.persist_from_structured_trace(trace=trace_b, **base_kwargs)
    assert id_a != id_b


def test_historical_evidence_unchanged_when_reliability_updates(client: TestClient) -> None:
    sqlite = client.app.state.sqlite
    service = ProviderEvaluatorConfidenceEvidenceService(sqlite)
    trace = StructuredOutputTrace(
        structured_output_valid=True,
        schema_validation_status="valid",
        provider_id="prov-1",
        model_name="model-a",
        output_fingerprint="hist-fp",
    )
    evidence_id = service.persist_from_structured_trace(
        evaluation_type="task_evaluator",
        evaluation_id="eval-hist",
        task_id="task-hist",
        evaluator_agent_id="task_evaluator",
        trace=trace,
        observed_at="2026-07-12T00:00:00+00:00",
    )
    sqlite.commit()
    before = service.get_by_id(evidence_id)
    _persist_calibration(sqlite, run_id="run-new", reliability_score=0.99)
    sqlite.commit()
    after = service.get_by_id(evidence_id)
    assert before is not None and after is not None
    assert before["reliability_score"] == after["reliability_score"]
    assert before["reliability_status"] == after["reliability_status"]


def test_legacy_evaluations_reported_as_missing(client: TestClient) -> None:
    origin = complete_origin(client)
    sqlite = client.app.state.sqlite
    _insert_passed_task(
        sqlite,
        agent_id=origin["agent_id"],
        task_id="legacy-task",
        attempt_id="legacy-attempt",
        eval_id="legacy-eval",
    )
    sqlite.commit()
    payload = _evidence_endpoint(client, limit=50)
    legacy = [r for r in payload["records"] if r.get("legacy_status") == "legacy_missing"]
    assert legacy
    assert payload["summary"]["legacy_evaluation_missing_evidence_count"] >= 1


def test_readonly_endpoint_bounded_and_filtered(client: TestClient) -> None:
    _agent_id(client)
    _submit_task(client)
    before = sqlite_count(client)
    payload = _evidence_endpoint(
        client,
        evaluation_type="task_evaluator",
        schema_validation_status="valid",
        limit=5,
    )
    after = sqlite_count(client)
    assert after == before
    assert payload["total"] <= 5
    assert all(r["evaluation_type"] == "task_evaluator" for r in payload["records"] if not r.get("legacy_status"))


def sqlite_count(client: TestClient) -> int:
    sqlite = client.app.state.sqlite
    return int(
        sqlite.execute("SELECT COUNT(*) AS n FROM provider_evaluator_confidence_evidence").fetchone()[
            "n"
        ]
    )


def test_d083_audit_partial_not_connected(client: TestClient) -> None:
    _agent_id(client)
    _submit_task(client)
    audit = client.get("/api/agent/evolution-signal-integration-audit")
    assert audit.status_code == 200
    signal = next(
        item for item in audit.json()["signals"] if item["signal"] == "provider_evaluator_confidence"
    )
    assert signal["classification"] == "partial"
    assert signal["observed_role"] == "not_connected"


def test_brain_health_reports_confidence_visibility(client: TestClient) -> None:
    _agent_id(client)
    response = client.get("/api/agent/brain-health")
    assert response.status_code == 200
    payload = response.json()
    assert "evaluation_confidence_summary" in payload
    assert "evaluation_evidence_count" in payload["evaluation_confidence_summary"]


def test_golden_eval_gate_unchanged_after_evidence_inspection(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    now = datetime.now(UTC).isoformat()
    run_id = "ger-gate-stable"
    provider_id = _resolve_provider_id(sqlite, "prov-golden")
    sqlite.execute(
        """
        INSERT INTO golden_eval_runs (
            id, status, provider_id, model_name, reliability_score,
            fixtures_passed, fixtures_total, results_json, started_at, completed_at
        ) VALUES (?, 'completed', ?, 'test-model', 0.95, 17, 17, ?, ?, ?)
        """,
        (run_id, provider_id, _all_category_results(), now, now),
    )
    _persist_calibration(sqlite, run_id=run_id, reliability_score=0.95)
    from app.services.provider_evaluator_confidence_evidence_service import (
        ProviderEvaluatorConfidenceEvidenceService,
    )

    ProviderEvaluatorConfidenceEvidenceService(sqlite).persist_golden_eval_run(
        run_id=run_id,
        provider_id=provider_id,
        model_name="test-model",
        reliability_score=0.95,
        fixtures_passed=17,
        fixtures_total=17,
        structured_output_valid=True,
    )
    sqlite.commit()
    kuzu = client.app.state.kuzu
    before = evaluate_evolution_readiness(sqlite, kuzu, agent_id)
    _evidence_endpoint(client)
    after = evaluate_evolution_readiness(sqlite, kuzu, agent_id)
    stable_keys = (
        "gate_status",
        "satisfied",
        "required",
        "selected_run_id",
        "blocking_reasons",
        "warnings",
        "reliability_status",
        "calibration_status",
    )
    assert {k: before["golden_eval"].get(k) for k in stable_keys} == {
        k: after["golden_eval"].get(k) for k in stable_keys
    }


def test_no_evolution_side_effects_from_task(client: TestClient) -> None:
    _agent_id(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    xp_before = _xp_ledger_count(sqlite)
    evo_before = _evolution_event_count(kuzu)
    _submit_task(client)
    assert _xp_ledger_count(sqlite) >= xp_before
    assert _evolution_event_count(kuzu) == evo_before


def test_invalid_structured_output_not_marked_valid(client: TestClient) -> None:
    sqlite = client.app.state.sqlite
    service = ProviderEvaluatorConfidenceEvidenceService(sqlite)
    trace = StructuredOutputTrace(
        structured_output_valid=False,
        schema_validation_status="invalid",
        provider_id="prov-1",
        model_name="model-a",
        output_fingerprint="invalid-fp",
    )
    evidence_id = service.persist_from_structured_trace(
        evaluation_type="task_evaluator",
        evaluation_id="eval-invalid",
        task_id="task-invalid",
        evaluator_agent_id="task_evaluator",
        trace=trace,
    )
    row = service.get_by_id(evidence_id)
    assert row is not None
    assert row["structured_output_valid"] is False
    assert row["schema_validation_status"] == "invalid"


def test_runtime_confidence_missing_honest(client: TestClient) -> None:
    _agent_id(client)
    result = _submit_task(client)
    payload = _evidence_endpoint(client, task_id=result["task_id"])
    persisted = [
        r
        for r in payload["records"]
        if r["evaluation_type"] == "task_evaluator" and not r.get("legacy_status")
    ]
    assert persisted
    assert persisted[0]["runtime_confidence"] is None
    assert "runtime_confidence" in persisted[0]["missing_fields"]


@pytest.fixture
def golden_client(app_config) -> TestClient:
    from app.main import create_app
    from tests.test_golden_eval import mock_golden_http

    with TestClient(create_app(app_config, http_post=mock_golden_http)) as test_client:
        yield test_client
