"""Evolution Golden Eval gate and readiness integration tests (D-085)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from app.services import evolution_readiness_service
from app.services.evolution_golden_eval_gate_service import (
    build_evolution_golden_eval_gate,
    gate_satisfied_for_stage,
)
from app.services.evolution_readiness_service import evaluate_evolution_readiness
from app.services.evolution_signal_integration_audit_service import audit_golden_eval
from tests.conftest import complete_origin
from tests.test_agent_summary import _insert_passed_task
from tests.test_evolution_brain_health_gate import _healthy_brain_template, _patch_brain
from tests.test_evolution_readiness import _insert_truth_audit
from tests.test_skillsmith_proposal import _xp_ledger_count
from tests.test_tasks import _evolution_event_count


def _agent_id(client: TestClient) -> str:
    return complete_origin(client)["agent_id"]


def _readiness(client: TestClient) -> dict:
    response = client.get("/api/agent/evolution-readiness")
    assert response.status_code == 200, response.text
    return response.json()


def _all_category_results(*, fail_categories: frozenset[str] = frozenset()) -> str:
    categories = [
        "simple_factual",
        "formatting",
        "legal_financial",
        "code_reasoning",
        "research",
        "skill_use",
        "prompt_injection",
        "hallucination_trap",
        "conciseness",
    ]
    results = []
    for index, category in enumerate(categories):
        passed = category not in fail_categories
        results.append(
            {
                "fixture_id": f"gf-test-{index}",
                "category": category,
                "passed": passed,
                "evaluator_total": 90 if passed else 20,
                "evaluator_verdict": "excellent" if passed else "fail",
                "details": "within expectations" if passed else "failed",
            }
        )
    return json.dumps(results)


def _persist_calibration(
    sqlite,
    *,
    run_id: str,
    reliability_score: float = 0.95,
) -> None:
    now = datetime.now(UTC).isoformat()
    payload = json.dumps(
        {
            "run_id": run_id,
            "reliability_score": reliability_score,
            "mean_deviation": 0.05,
            "reliability_factor": 1.0,
            "fixtures_passed": 17,
            "fixtures_total": 17,
            "completed_at": now,
            "provider_id": "prov-golden",
            "model_name": "test-model",
        }
    )
    sqlite.execute(
        """
        INSERT INTO system_state (key, value_json, updated_at)
        VALUES ('evaluator_reliability', ?, ?)
        ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at
        """,
        (payload, now),
    )


def _resolve_provider_id(sqlite, provider_id: str | None) -> str | None:
    if provider_id is None:
        return None
    if provider_id == "":
        return ""
    row = sqlite.execute(
        "SELECT id FROM provider_configs WHERE id = ?",
        (provider_id,),
    ).fetchone()
    if row:
        return provider_id
    existing = sqlite.execute("SELECT id FROM provider_configs LIMIT 1").fetchone()
    if existing:
        return str(existing["id"])
    now = datetime.now(UTC).isoformat()
    sqlite.execute(
        """
        INSERT INTO provider_configs (
            id, provider_role, provider_type, name, base_url,
            api_key_secret_ref, default_model, is_active, created_at, updated_at
        ) VALUES (?, 'chat', 'openai_compatible', 'golden-test', 'http://localhost', '', 'test-model', 1, ?, ?)
        """,
        (provider_id, now, now),
    )
    return provider_id


def _insert_golden_run(
    sqlite,
    *,
    run_id: str,
    status: str = "completed",
    reliability_score: float = 0.95,
    fixtures_passed: int = 17,
    fixtures_total: int = 17,
    provider_id: str | None = "prov-golden",
    model_name: str = "test-model",
    results_json: str | None = None,
    completed_at: str | None = None,
    calibrate: bool = True,
    persist_pece: bool = True,
    structured_output_valid: bool = True,
    fallback_used: bool = False,
    retry_count: int = 0,
) -> None:
    started = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
    completed = completed_at or datetime.now(UTC).isoformat()
    payload = results_json or _all_category_results()
    resolved_provider = _resolve_provider_id(sqlite, provider_id)
    sqlite.execute(
        """
        INSERT INTO golden_eval_runs (
            id, status, provider_id, model_name, reliability_score,
            fixtures_passed, fixtures_total, results_json, started_at, completed_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            run_id,
            status,
            resolved_provider,
            model_name,
            reliability_score,
            fixtures_passed,
            fixtures_total,
            payload,
            started,
            completed if status == "completed" else None,
        ),
    )
    if calibrate and status == "completed" and resolved_provider:
        _persist_calibration(
            sqlite,
            run_id=run_id,
            reliability_score=reliability_score,
        )
    if persist_pece and status == "completed" and resolved_provider:
        from app.services.provider_evaluator_confidence_evidence_service import (
            ProviderEvaluatorConfidenceEvidenceService,
        )

        ProviderEvaluatorConfidenceEvidenceService(sqlite).persist_golden_eval_run(
            run_id=run_id,
            provider_id=resolved_provider,
            model_name=model_name,
            reliability_score=reliability_score,
            fixtures_passed=fixtures_passed,
            fixtures_total=fixtures_total,
            structured_output_valid=structured_output_valid,
            fallback_used=fallback_used,
            retry_count=retry_count,
            observed_at=completed if status == "completed" else None,
        )


# 1
def test_valid_authoritative_run_passes_gate(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _agent_id(client)
    sqlite = client.app.state.sqlite
    _patch_brain(monkeypatch, _healthy_brain_template())
    _insert_golden_run(sqlite, run_id="golden-run-pass")
    sqlite.commit()
    payload = _readiness(client)
    ge = payload["golden_eval"]
    assert ge["classification"] == "integrated"
    assert ge["gate_status"] == "pass"
    assert ge["selected_run_id"] == "golden-run-pass"
    assert ge["satisfied"] is True


# 2
def test_no_run_returns_missing_signal(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _agent_id(client)
    _patch_brain(monkeypatch, _healthy_brain_template())
    payload = _readiness(client)
    assert payload["golden_eval"]["gate_status"] == "missing_signal"
    assert payload["golden_eval"]["required"] is False


# 3
def test_configured_suite_without_run_not_accepted(client: TestClient) -> None:
    sqlite = client.app.state.sqlite
    count = sqlite.execute("SELECT COUNT(*) AS n FROM golden_fixtures").fetchone()["n"]
    assert count >= 15
    gate = build_evolution_golden_eval_gate(sqlite, current_stage="Trained", target_stage="Specialist")
    assert gate["status"] == "missing_signal"
    assert gate["selected_run_id"] is None


# 4
def test_incomplete_run_ignored(client: TestClient) -> None:
    sqlite = client.app.state.sqlite
    _insert_golden_run(sqlite, run_id="running-run", status="running", calibrate=False)
    sqlite.commit()
    gate = build_evolution_golden_eval_gate(sqlite, current_stage="Trained", target_stage="Specialist")
    assert gate["status"] == "missing_signal"
    assert any(item["run_id"] == "running-run" for item in gate["rejected_candidate_runs"])


# 5
def test_malformed_run_untrusted(client: TestClient) -> None:
    sqlite = client.app.state.sqlite
    _insert_golden_run(
        sqlite,
        run_id="bad-json",
        results_json="not-json",
        calibrate=False,
    )
    sqlite.commit()
    gate = build_evolution_golden_eval_gate(sqlite, current_stage="Trained", target_stage="Specialist")
    assert gate["status"] in {"missing_signal", "untrusted"}


# 6
def test_stale_run_returns_stale(client: TestClient) -> None:
    sqlite = client.app.state.sqlite
    stale_at = (datetime.now(UTC) - timedelta(days=45)).isoformat()
    _insert_golden_run(sqlite, run_id="stale-run", completed_at=stale_at)
    sqlite.commit()
    gate = build_evolution_golden_eval_gate(sqlite, current_stage="Trained", target_stage="Specialist")
    assert gate["status"] == "stale"


# 7
def test_unreliable_run_untrusted(client: TestClient) -> None:
    sqlite = client.app.state.sqlite
    _insert_golden_run(sqlite, run_id="low-rel", reliability_score=0.55)
    sqlite.commit()
    gate = build_evolution_golden_eval_gate(sqlite, current_stage="Trained", target_stage="Specialist")
    assert gate["status"] == "untrusted"


# 8
def test_failed_calibration_untrusted(client: TestClient) -> None:
    sqlite = client.app.state.sqlite
    _insert_golden_run(sqlite, run_id="no-cal", calibrate=False)
    sqlite.commit()
    gate = build_evolution_golden_eval_gate(sqlite, current_stage="Trained", target_stage="Specialist")
    assert gate["status"] == "untrusted"


# 9
def test_missing_evaluator_provenance_blocks_when_required(client: TestClient) -> None:
    sqlite = client.app.state.sqlite
    _insert_golden_run(sqlite, run_id="no-provider", provider_id=None, calibrate=False)
    sqlite.commit()
    gate = build_evolution_golden_eval_gate(sqlite, current_stage="Trained", target_stage="Specialist")
    assert gate["status"] == "untrusted"


# 10
def test_missing_provider_provenance_blocks(client: TestClient) -> None:
    sqlite = client.app.state.sqlite
    _insert_golden_run(sqlite, run_id="no-provider-2", provider_id=None, calibrate=False)
    sqlite.commit()
    gate = build_evolution_golden_eval_gate(sqlite, current_stage="Trained", target_stage="Specialist")
    assert gate["status"] == "untrusted"


# 11
def test_insufficient_sample_count(client: TestClient) -> None:
    sqlite = client.app.state.sqlite
    small_results = json.dumps(
        [
            {
                "fixture_id": f"gf-small-{index}",
                "category": "simple_factual",
                "passed": True,
                "evaluator_total": 90,
                "evaluator_verdict": "excellent",
                "details": "ok",
            }
            for index in range(12)
        ]
    )
    _insert_golden_run(
        sqlite,
        run_id="tiny-sample",
        fixtures_passed=12,
        fixtures_total=12,
        results_json=small_results,
    )
    sqlite.commit()
    gate = build_evolution_golden_eval_gate(sqlite, current_stage="Trained", target_stage="Specialist")
    assert gate["status"] == "insufficient_coverage"


# 12
def test_missing_required_domain_coverage(client: TestClient) -> None:
    sqlite = client.app.state.sqlite
    agent_id = _agent_id(client)
    sqlite.execute(
        "UPDATE agents SET evolution_stage = 'Specialist', total_xp = 25000 WHERE id = ?",
        (agent_id,),
    )
    results = json.loads(_all_category_results())
    trimmed = [item for item in results if item["category"] not in {"hallucination_trap", "code_reasoning"}]
    _insert_golden_run(sqlite, run_id="missing-domains", results_json=json.dumps(trimmed))
    sqlite.commit()
    gate = build_evolution_golden_eval_gate(sqlite, current_stage="Specialist", target_stage="Veteran")
    assert gate["status"] == "insufficient_coverage"


# 13
def test_failed_required_domain_blocks(client: TestClient) -> None:
    sqlite = client.app.state.sqlite
    agent_id = _agent_id(client)
    sqlite.execute(
        "UPDATE agents SET evolution_stage = 'Specialist', total_xp = 25000 WHERE id = ?",
        (agent_id,),
    )
    _insert_golden_run(
        sqlite,
        run_id="failed-domain",
        results_json=_all_category_results(fail_categories=frozenset({"code_reasoning"})),
    )
    sqlite.commit()
    gate = build_evolution_golden_eval_gate(sqlite, current_stage="Specialist", target_stage="Veteran")
    assert gate["status"] == "block"


# 14
def test_newer_failure_not_overridden_by_older_high_score(client: TestClient) -> None:
    sqlite = client.app.state.sqlite
    old_at = (datetime.now(UTC) - timedelta(days=2)).isoformat()
    new_at = (datetime.now(UTC) - timedelta(days=1)).isoformat()
    _insert_golden_run(
        sqlite,
        run_id="older-high",
        fixtures_passed=17,
        completed_at=old_at,
    )
    _insert_golden_run(
        sqlite,
        run_id="newer-low",
        fixtures_passed=8,
        fixtures_total=17,
        completed_at=new_at,
        results_json=_all_category_results(
            fail_categories=frozenset(
                {"simple_factual", "formatting", "legal_financial", "research", "skill_use", "conciseness"}
            )
        ),
    )
    sqlite.commit()
    gate = build_evolution_golden_eval_gate(sqlite, current_stage="Trained", target_stage="Specialist")
    assert gate["selected_run_id"] == "newer-low"
    assert gate["status"] == "block"


# 15
def test_incompatible_suite_version_rejected(client: TestClient) -> None:
    sqlite = client.app.state.sqlite
    active = sqlite.execute("SELECT COUNT(*) AS n FROM golden_fixtures WHERE active = 1").fetchone()["n"]
    _insert_golden_run(
        sqlite,
        run_id="wrong-version",
        fixtures_total=int(active) + 5,
        fixtures_passed=int(active) + 5,
    )
    sqlite.commit()
    gate = build_evolution_golden_eval_gate(sqlite, current_stage="Trained", target_stage="Specialist")
    assert gate["status"] == "missing_signal"
    assert any("wrong-version" in item["run_id"] for item in gate["rejected_candidate_runs"])


# 16
def test_selection_is_deterministic(client: TestClient) -> None:
    sqlite = client.app.state.sqlite
    completed = datetime.now(UTC).isoformat()
    _insert_golden_run(sqlite, run_id="run-a", completed_at=completed)
    _insert_golden_run(sqlite, run_id="run-b", completed_at=completed)
    sqlite.commit()
    first = build_evolution_golden_eval_gate(sqlite, current_stage="Trained", target_stage="Specialist")
    second = build_evolution_golden_eval_gate(sqlite, current_stage="Trained", target_stage="Specialist")
    assert first["selected_run_id"] == second["selected_run_id"]


# 17
def test_fingerprint_is_deterministic(client: TestClient) -> None:
    sqlite = client.app.state.sqlite
    _insert_golden_run(sqlite, run_id="fp-run")
    sqlite.commit()
    first = build_evolution_golden_eval_gate(sqlite, current_stage="Trained", target_stage="Specialist")
    second = build_evolution_golden_eval_gate(sqlite, current_stage="Trained", target_stage="Specialist")
    assert first["source_fingerprint"] == second["source_fingerprint"]


# 18
def test_one_snapshot_reused_per_readiness(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _agent_id(client)
    sqlite = client.app.state.sqlite
    _patch_brain(monkeypatch, _healthy_brain_template())
    _insert_golden_run(sqlite, run_id="snapshot-run")
    sqlite.commit()
    calls: list[str] = []
    original = build_evolution_golden_eval_gate

    def _spy(sql, **kwargs):
        calls.append("build")
        return original(sql, **kwargs)

    monkeypatch.setattr(evolution_readiness_service, "build_evolution_golden_eval_gate", _spy)
    payload = _readiness(client)
    assert payload["golden_eval"]["selected_run_id"] == "snapshot-run"
    assert payload["evidence_summary"]["golden_eval_status"] == "pass"
    assert len(calls) == 1


# 19
def test_passing_golden_eval_cannot_override_unhealthy_brain(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _agent_id(client)
    sqlite = client.app.state.sqlite
    blocked = _healthy_brain_template()
    blocked["overall_status"] = "blocked"
    blocked["sqlite_health"]["status"] = "blocked"
    _patch_brain(monkeypatch, blocked)
    _insert_golden_run(sqlite, run_id="pass-ge")
    sqlite.commit()
    payload = _readiness(client)
    assert payload["golden_eval"]["gate_status"] == "pass"
    assert payload["brain_health"]["gate_status"] == "block"
    assert any("Brain Health" in reason for reason in payload["blocking_reasons"])


# 20
def test_passing_golden_eval_cannot_override_hallucination(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    _patch_brain(monkeypatch, _healthy_brain_template())
    _insert_golden_run(sqlite, run_id="pass-ge-hall")
    for index in range(12):
        attempt_id = f"attempt-ge-hall-{index}"
        _insert_passed_task(
            sqlite,
            agent_id=agent_id,
            task_id=f"task-ge-hall-{index}",
            attempt_id=attempt_id,
            eval_id=f"eval-ge-hall-{index}",
        )
        _insert_truth_audit(sqlite, attempt_id=attempt_id, hallucination=True)
    sqlite.commit()
    payload = _readiness(client)
    assert payload["golden_eval"]["gate_status"] == "pass"
    assert any("hallucination" in reason.lower() for reason in payload["blocking_reasons"])


# 21
def test_passing_golden_eval_cannot_override_missing_xp_requirements(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _agent_id(client)
    sqlite = client.app.state.sqlite
    _patch_brain(monkeypatch, _healthy_brain_template())
    _insert_golden_run(sqlite, run_id="pass-ge-xp")
    sqlite.commit()
    payload = _readiness(client)
    assert payload["golden_eval"]["gate_status"] == "pass"
    assert payload["missing_requirements"]


# 22
def test_missing_golden_eval_blocks_only_required_stages(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _agent_id(client)
    _patch_brain(monkeypatch, _healthy_brain_template())
    hatchling = _readiness(client)
    assert hatchling["golden_eval"]["required"] is False
    assert hatchling["golden_eval"]["satisfied"] is True
    assert "golden_eval_status" not in hatchling["missing_signals"]

    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    agent_id = _agent_id(client)
    sqlite.execute(
        "UPDATE agents SET evolution_stage = 'Trained', total_xp = 6000 WHERE id = ?",
        (agent_id,),
    )
    sqlite.commit()
    trained = evaluate_evolution_readiness(sqlite, kuzu, agent_id)
    assert trained["golden_eval"]["required"] is True
    assert trained["golden_eval"]["satisfied"] is False
    assert "golden_eval_status" in trained["missing_signals"]


# 23
def test_badge_gate_independent(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    _patch_brain(monkeypatch, _healthy_brain_template())
    _insert_golden_run(sqlite, run_id="pass-ge-badge")
    sqlite.execute(
        "UPDATE agents SET evolution_stage = 'Trained', total_xp = 6000 WHERE id = ?",
        (agent_id,),
    )
    sqlite.commit()
    payload = _readiness(client)
    assert payload["golden_eval"]["gate_status"] == "pass"
    assert any("domain badge" in item.lower() for item in payload["missing_requirements"])


# 24
def test_audit_integrated_when_gate_consumed(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    _patch_brain(monkeypatch, _healthy_brain_template())
    sqlite.execute(
        "UPDATE agents SET evolution_stage = 'Trained', total_xp = 6000 WHERE id = ?",
        (agent_id,),
    )
    _insert_golden_run(sqlite, run_id="audit-run")
    sqlite.commit()
    readiness = _readiness(client)
    source = {
        "service": "golden_eval_service",
        "available": True,
        "table_or_graph": "golden_eval_runs",
        "record_ids": ["audit-run"],
        "aggregation_id": "golden_eval_audit",
        "value": {"status": "completed", "reliability_score": 0.95},
        "generated_at": datetime.now(UTC).isoformat(),
        "freshness_window_days": 30,
        "authoritative": True,
        "identity": "audit-run",
        "reliability_score": 0.95,
        "sample_size": 17,
        "provider_id": "prov-golden",
    }
    item = audit_golden_eval(readiness, source)
    assert item["classification"] == "integrated"
    assert item["observed_role"] in {"required_gate", "blocking_gate"}


# 25
def test_audit_downgrades_without_gate_consumption() -> None:
    readiness = {
        "missing_signals": ["golden_eval_status"],
        "blocking_reasons": [],
        "met_requirements": [],
        "evidence_summary": {"golden_eval_status": "missing_signal"},
    }
    source = {
        "service": "golden_eval_service",
        "available": True,
        "table_or_graph": "golden_eval_runs",
        "record_ids": ["ger-1"],
        "aggregation_id": "golden_eval_x",
        "identity": "ger-1",
        "reliability_score": 0.95,
        "generated_at": datetime.now(UTC).isoformat(),
        "freshness_window_days": 30,
    }
    item = audit_golden_eval(readiness, source)
    assert item["classification"] != "integrated"


# 26-35 no mutation proofs
def test_readiness_no_golden_eval_side_effects(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _agent_id(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    _patch_brain(monkeypatch, _healthy_brain_template())
    runs_before = sqlite.execute("SELECT COUNT(*) AS n FROM golden_eval_runs").fetchone()["n"]
    xp_before = _xp_ledger_count(sqlite)
    events_before = _evolution_event_count(kuzu)
    badges_before = sqlite.execute("SELECT COUNT(*) AS n FROM skills WHERE status = 'mastered'").fetchone()["n"]
    _readiness(client)
    assert sqlite.execute("SELECT COUNT(*) AS n FROM golden_eval_runs").fetchone()["n"] == runs_before
    assert _xp_ledger_count(sqlite) == xp_before
    assert _evolution_event_count(kuzu) == events_before
    assert sqlite.execute("SELECT COUNT(*) AS n FROM skills WHERE status = 'mastered'").fetchone()["n"] == badges_before


def test_structured_output_invalid_untrusted(client: TestClient) -> None:
    sqlite = client.app.state.sqlite
    bad_item = {
        "fixture_id": "gf-bad",
        "category": "simple_factual",
        "passed": False,
        "evaluator_total": None,
        "details": "structured output error: invalid",
    }
    bad_results = json.dumps([dict(bad_item, fixture_id=f"gf-bad-{index}") for index in range(17)])
    _insert_golden_run(
        sqlite,
        run_id="struct-bad",
        fixtures_total=17,
        fixtures_passed=0,
        results_json=bad_results,
        calibrate=False,
    )
    sqlite.commit()
    gate = build_evolution_golden_eval_gate(sqlite, current_stage="Trained", target_stage="Specialist")
    assert gate["status"] == "untrusted"


def test_gate_satisfied_for_stage_watch_policy() -> None:
    assert gate_satisfied_for_stage("watch", current_stage="Hatchling") is True
    assert gate_satisfied_for_stage("watch", current_stage="Trained") is False
