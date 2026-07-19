"""Task and truth audit PECE confidence integration tests (D-088)."""

from __future__ import annotations

import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.services.evolution_governance_service import decide_evolution_governance
from app.services.evolution_readiness_service import evaluate_evolution_readiness
from app.services.evolution_signal_integration_audit_service import (
    build_evolution_signal_integration_audit,
)
from app.services.evolution_task_performance_confidence_service import (
    build_task_performance_confidence,
)
from app.services.evolution_truth_audit_confidence_service import (
    build_truth_audit_confidence,
)
from tests.conftest import complete_origin
from tests.evolution_pece_helpers import (
    persist_trusted_task_pece,
    persist_trusted_truth_pece,
    persist_untrusted_task_pece,
)
from tests.test_agent_summary import _insert_passed_task
from tests.test_evolution_brain_health_gate import _healthy_brain_template, _patch_brain
from tests.test_evolution_readiness import _insert_truth_audit, _patch_healthy_brain as _patch_brain_readiness
from tests.test_skillsmith_proposal import _xp_ledger_count
from tests.test_tasks import _evolution_event_count


def _agent_id(client: TestClient) -> str:
    return complete_origin(client)["agent_id"]


def _readiness(client: TestClient) -> dict:
    response = client.get("/api/agent/evolution-readiness")
    assert response.status_code == 200, response.text
    return response.json()


def _seed_tasks_with_pece(
    sqlite: sqlite3.Connection,
    agent_id: str,
    count: int,
    *,
    prefix: str = "task",
    trusted: bool = True,
    verdict: str = "pass",
) -> None:
    for index in range(count):
        task_id = f"{prefix}-{index}"
        attempt_id = f"attempt-{prefix}-{index}"
        eval_id = f"eval-{prefix}-{index}"
        audit_id = f"truth-{attempt_id}"
        _insert_passed_task(
            sqlite,
            agent_id=agent_id,
            task_id=task_id,
            attempt_id=attempt_id,
            eval_id=eval_id,
            verdict=verdict,
        )
        _insert_truth_audit(sqlite, attempt_id=attempt_id)
        if trusted:
            persist_trusted_task_pece(sqlite, evaluation_id=eval_id, task_id=task_id)
            persist_trusted_truth_pece(sqlite, audit_id=audit_id, task_id=task_id)
        else:
            persist_untrusted_task_pece(sqlite, evaluation_id=eval_id, task_id=task_id)


def test_trusted_task_evidence_contributes(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_brain(monkeypatch, _healthy_brain_template())
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    _seed_tasks_with_pece(sqlite, agent_id, 20, prefix="trusted")
    sqlite.commit()
    payload = _readiness(client)
    tp = payload["task_performance_confidence"]
    assert tp["trusted_evaluation_count"] == 20
    assert tp["trusted_passed_tasks"] == 20
    assert tp["satisfied"] is True


def test_untrusted_positive_does_not_count_as_success(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    _seed_tasks_with_pece(sqlite, agent_id, 15, prefix="good", trusted=True)
    for index in range(5):
        task_id = f"bad-{index}"
        eval_id = f"eval-bad-{index}"
        _insert_passed_task(
            sqlite, agent_id=agent_id, task_id=task_id,
            attempt_id=f"attempt-bad-{index}", eval_id=eval_id, verdict="excellent",
        )
        persist_untrusted_task_pece(sqlite, evaluation_id=eval_id, task_id=task_id)
    sqlite.commit()
    summary = build_task_performance_confidence(sqlite, agent_id=agent_id, target_stage="Trained")
    assert summary["trusted_passed_tasks"] == 15
    assert summary["untrusted_evaluation_count"] == 5


def test_untrusted_negative_not_verified_failure(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    task_id = "fail-task"
    eval_id = "eval-fail"
    _insert_passed_task(
        sqlite, agent_id=agent_id, task_id=task_id,
        attempt_id="attempt-fail", eval_id=eval_id, verdict="fail",
    )
    persist_untrusted_task_pece(sqlite, evaluation_id=eval_id, task_id=task_id)
    sqlite.commit()
    summary = build_task_performance_confidence(sqlite, agent_id=agent_id, target_stage="Trained")
    assert summary["trusted_failed_tasks"] == 0


def test_legacy_task_returns_legacy_missing(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    _insert_passed_task(
        sqlite, agent_id=agent_id, task_id="legacy-task",
        attempt_id="attempt-legacy", eval_id="eval-legacy",
    )
    sqlite.commit()
    summary = build_task_performance_confidence(sqlite, agent_id=agent_id, target_stage="Trained")
    record = next(r for r in summary["records"] if r["evaluation_id"] == "eval-legacy")
    assert record["confidence_decision"] == "legacy_missing"


def test_task_coverage_denominator_is_all_selected(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    _seed_tasks_with_pece(sqlite, agent_id, 10, prefix="sel", trusted=True)
    _insert_passed_task(
        sqlite, agent_id=agent_id, task_id="missing-pece",
        attempt_id="attempt-missing", eval_id="eval-missing",
    )
    sqlite.commit()
    summary = build_task_performance_confidence(sqlite, agent_id=agent_id, target_stage="Trained")
    assert summary["selected_evaluation_count"] == 11
    assert summary["trusted_coverage_ratio"] == round(10 / 11, 4)


def test_task_confidence_fingerprint_deterministic(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    _seed_tasks_with_pece(sqlite, agent_id, 12, prefix="fp")
    sqlite.commit()
    a = build_task_performance_confidence(sqlite, agent_id=agent_id, target_stage="Trained")
    b = build_task_performance_confidence(sqlite, agent_id=agent_id, target_stage="Trained")
    assert a["source_fingerprint"] == b["source_fingerprint"]


def test_trusted_critical_hallucination_blocks(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_brain_readiness(monkeypatch)
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    for index in range(20):
        attempt_id = f"attempt-crit-{index}"
        task_id = f"task-crit-{index}"
        eval_id = f"eval-crit-{index}"
        audit_id = f"truth-{attempt_id}"
        _insert_passed_task(
            sqlite, agent_id=agent_id, task_id=task_id,
            attempt_id=attempt_id, eval_id=eval_id,
        )
        _insert_truth_audit(sqlite, attempt_id=attempt_id, hallucination=index == 0)
        persist_trusted_task_pece(sqlite, evaluation_id=eval_id, task_id=task_id)
        persist_trusted_truth_pece(sqlite, audit_id=audit_id, task_id=task_id)
    sqlite.commit()
    payload = _readiness(client)
    assert payload["readiness_label"] == "blocked"
    assert payload["truth_audit_confidence"]["trusted_critical_failure_count"] == 1


def test_untrusted_critical_not_verified(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    _insert_passed_task(
        sqlite, agent_id=agent_id, task_id="crit",
        attempt_id="attempt-crit", eval_id="eval-crit",
    )
    _insert_truth_audit(sqlite, attempt_id="attempt-crit", hallucination=True)
    sqlite.commit()
    summary = build_truth_audit_confidence(sqlite, agent_id=agent_id, target_stage="Trained")
    assert summary["trusted_critical_failure_count"] == 0
    assert summary["untrusted_critical_claim_count"] == 1


def test_insufficient_trusted_coverage_blocks(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_brain_readiness(monkeypatch)
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    _seed_tasks_with_pece(sqlite, agent_id, 5, prefix="partial", trusted=True)
    for index in range(15):
        task_id = f"legacy-{index}"
        _insert_passed_task(
            sqlite, agent_id=agent_id, task_id=task_id,
            attempt_id=f"attempt-leg-{index}", eval_id=f"eval-leg-{index}",
        )
    sqlite.commit()
    payload = _readiness(client)
    tp = payload["task_performance_confidence"]
    assert tp["satisfied"] is False
    assert tp["decision"] in {"insufficient_trusted_coverage", "insufficient_trusted_count", "mixed"}


def test_governance_consumes_readiness_summaries(client: TestClient) -> None:
    readiness = {
        "current_stage": "Hatchling",
        "candidate_next_stage": "Trained",
        "readiness_label": "near_evolution",
        "blocking_reasons": [],
        "missing_requirements": [],
        "missing_signals": [],
        "task_performance_confidence": {
            "required": True,
            "satisfied": False,
            "blocking_reasons": ["Task confidence insufficient."],
        },
        "golden_eval": {"required": False, "satisfied": True},
        "brain_health": {"required": True, "satisfied": True},
    }
    result = decide_evolution_governance(readiness)
    assert result.decision == "blocked"


def test_audit_task_performance_integrated(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_brain_readiness(monkeypatch)
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    _seed_tasks_with_pece(sqlite, agent_id, 20, prefix="audit")
    sqlite.commit()
    readiness = evaluate_evolution_readiness(sqlite, kuzu, agent_id)
    audit = build_evolution_signal_integration_audit(sqlite, kuzu, agent_id)
    task_signal = next(s for s in audit["signals"] if s["signal"] == "task_performance")
    assert task_signal["classification"] == "integrated"


def test_no_side_effects_from_readiness(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_brain_readiness(monkeypatch)
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    xp_before = _xp_ledger_count(sqlite)
    evo_before = _evolution_event_count(kuzu)
    _seed_tasks_with_pece(sqlite, agent_id, 5, prefix="side")
    sqlite.commit()
    evaluate_evolution_readiness(sqlite, kuzu, agent_id)
    assert _xp_ledger_count(sqlite) == xp_before
    assert _evolution_event_count(kuzu) == evo_before


def test_confidence_cannot_independently_satisfy_readiness(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    _seed_tasks_with_pece(sqlite, agent_id, 20, prefix="only-conf")
    sqlite.commit()
    payload = _readiness(client)
    assert payload["task_performance_confidence"]["satisfied"] is True
    assert payload["readiness_label"] != "near_evolution"


def test_readiness_api_includes_confidence_sections(client: TestClient) -> None:
    _agent_id(client)
    payload = _readiness(client)
    assert "task_performance_confidence" in payload
    assert "truth_audit_confidence" in payload
