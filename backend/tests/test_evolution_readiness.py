"""Evolution readiness read-only inspection tests (D-067)."""

from __future__ import annotations

import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.services import brain_health_service, evolution_readiness_service
from app.services.evolution_readiness_service import evaluate_evolution_readiness
from tests.conftest import complete_origin
from tests.evolution_pece_helpers import persist_trusted_task_pece, persist_trusted_truth_pece
from tests.test_agent_summary import _insert_passed_task
from tests.test_skillsmith_proposal import _xp_ledger_count
from tests.test_tasks import _avatar_snapshot, _evolution_event_count


def _agent_id(client: TestClient) -> str:
    origin = complete_origin(client)
    return origin["agent_id"]


def _readiness(client: TestClient) -> dict:
    response = client.get("/api/agent/evolution-readiness")
    assert response.status_code == 200, response.text
    return response.json()


def _insert_truth_audit(
    sqlite: sqlite3.Connection,
    *,
    attempt_id: str,
    hallucination: bool = False,
    unsupported_claims: list[str] | None = None,
) -> None:
    sqlite.execute(
        """
        INSERT INTO truth_audits (
            id, task_attempt_id, unsupported_claims_json,
            hallucination_detected, fake_source_detected,
            uncertainty_handled_correctly, penalty_xp, created_at
        ) VALUES (?, ?, ?, ?, 0, 1, 0, '2026-01-01T00:00:00Z')
        """,
        (
            f"truth-{attempt_id}",
            attempt_id,
            json.dumps(unsupported_claims or []),
            1 if hallucination else 0,
        ),
    )


def test_fresh_agent_returns_not_ready(client: TestClient) -> None:
    _agent_id(client)
    payload = _readiness(client)
    assert payload["readiness_label"] in {"not_ready", "developing", "blocked"}
    assert payload["current_stage"] == "Hatchling"
    assert payload["candidate_next_stage"] == "Trained"
    assert payload["missing_requirements"]


def _patch_healthy_brain(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = {"overall_status": "healthy", "missing_signals": [], "key_risks": []}
    for key in (
        "sqlite_health",
        "kuzu_health",
        "sync_health",
        "skill_health",
        "knowledge_health",
        "embedding_health",
        "audit_health",
        "learning_health",
        "dedupe_link_health",
        "archive_outcome_health",
    ):
        payload[key] = {"status": "healthy"}
    monkeypatch.setattr(brain_health_service, "build_brain_health", lambda *_a, **_k: payload)
    monkeypatch.setattr(
        evolution_readiness_service,
        "build_brain_health",
        lambda *_a, **_k: payload,
    )


def test_partial_progress_returns_developing(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_healthy_brain(monkeypatch)
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    sqlite.execute(
        """
        INSERT INTO xp_ledger (
            id, agent_id, event_type, xp_delta, reason, created_at
        ) VALUES ('xp-partial', ?, 'task_reward', 500, 'test', '2026-01-02T00:00:00Z')
        """,
        (agent_id,),
    )
    for index in range(5):
        _insert_passed_task(
            sqlite,
            agent_id=agent_id,
            task_id=f"task-partial-{index}",
            attempt_id=f"attempt-partial-{index}",
            eval_id=f"eval-partial-{index}",
        )
    sqlite.commit()

    payload = _readiness(client)
    assert payload["readiness_label"] in {"developing", "blocked"}
    assert payload["readiness_score"] > 0


def test_xp_alone_does_not_return_near_evolution(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    sqlite.execute(
        """
        INSERT INTO xp_ledger (
            id, agent_id, event_type, xp_delta, reason, created_at
        ) VALUES ('xp-only', ?, 'task_reward', 5000, 'test', '2026-01-02T00:00:00Z')
        """,
        (agent_id,),
    )
    sqlite.commit()

    payload = _readiness(client)
    assert payload["readiness_label"] != "near_evolution"
    assert any("passed tasks" in item for item in payload["missing_requirements"])


def test_near_evolution_when_gate_evidence_met(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_healthy_brain(monkeypatch)
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    sqlite.execute(
        """
        INSERT INTO xp_ledger (
            id, agent_id, event_type, xp_delta, reason, created_at
        ) VALUES ('xp-trained', ?, 'task_reward', 1200, 'test', '2026-01-02T00:00:00Z')
        """,
        (agent_id,),
    )
    for index in range(20):
        attempt_id = f"attempt-near-{index}"
        _insert_passed_task(
            sqlite,
            agent_id=agent_id,
            task_id=f"task-near-{index}",
            attempt_id=attempt_id,
            eval_id=f"eval-near-{index}",
            verdict="excellent" if index % 2 == 0 else "pass",
        )
        _insert_truth_audit(sqlite, attempt_id=attempt_id)
        persist_trusted_task_pece(
            sqlite,
            evaluation_id=f"eval-near-{index}",
            task_id=f"task-near-{index}",
        )
        persist_trusted_truth_pece(
            sqlite,
            audit_id=f"truth-{attempt_id}",
            task_id=f"task-near-{index}",
        )
    sqlite.commit()

    payload = _readiness(client)
    assert payload["readiness_label"] == "near_evolution"
    assert payload["candidate_next_stage"] == "Trained"
    assert not payload["blocking_reasons"]


def test_hallucination_history_blocks_readiness(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    sqlite.execute(
        """
        INSERT INTO xp_ledger (
            id, agent_id, event_type, xp_delta, reason, created_at
        ) VALUES ('xp-hall', ?, 'task_reward', 1200, 'test', '2026-01-02T00:00:00Z')
        """,
        (agent_id,),
    )
    for index in range(20):
        attempt_id = f"attempt-hall-{index}"
        _insert_passed_task(
            sqlite,
            agent_id=agent_id,
            task_id=f"task-hall-{index}",
            attempt_id=attempt_id,
            eval_id=f"eval-hall-{index}",
        )
        _insert_truth_audit(
            sqlite,
            attempt_id=attempt_id,
            hallucination=index < 5,
        )
        persist_trusted_task_pece(
            sqlite,
            evaluation_id=f"eval-hall-{index}",
            task_id=f"task-hall-{index}",
        )
        persist_trusted_truth_pece(
            sqlite,
            audit_id=f"truth-{attempt_id}",
            task_id=f"task-hall-{index}",
        )
    sqlite.commit()

    payload = _readiness(client)
    assert payload["readiness_label"] == "blocked"
    assert any("hallucination" in reason.lower() for reason in payload["blocking_reasons"])


def test_missing_signals_reported_honestly(client: TestClient) -> None:
    _agent_id(client)
    payload = _readiness(client)
    assert payload["golden_eval"]["gate_status"] == "missing_signal"
    assert payload["golden_eval"]["required"] is False
    assert payload["evidence_summary"]["golden_eval_status"] == "missing_signal"
    assert payload["brain_health"]["classification"] == "integrated"
    assert payload["evidence_summary"]["brain_health"] in {"healthy", "watch", "degraded", "blocked"}


def test_readiness_service_writes_no_xp_ledger_rows(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    before = _xp_ledger_count(sqlite)

    evaluate_evolution_readiness(sqlite, kuzu, agent_id)
    _readiness(client)

    assert _xp_ledger_count(sqlite) == before


def test_readiness_service_does_not_change_evolution_stage(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    before = sqlite.execute(
        "SELECT evolution_stage FROM agents WHERE id = ?", (agent_id,)
    ).fetchone()["evolution_stage"]

    evaluate_evolution_readiness(sqlite, kuzu, agent_id)
    _readiness(client)

    after = sqlite.execute(
        "SELECT evolution_stage FROM agents WHERE id = ?", (agent_id,)
    ).fetchone()["evolution_stage"]
    assert after == before


def test_readiness_service_does_not_create_evolution_event(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    before = _evolution_event_count(kuzu)

    evaluate_evolution_readiness(sqlite, kuzu, agent_id)
    _readiness(client)

    assert _evolution_event_count(kuzu) == before


def test_readiness_service_does_not_mutate_avatar_tables(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    genomes_before, images_before = _avatar_snapshot(sqlite)
    agent_before = sqlite.execute(
        "SELECT current_avatar_genome_id FROM agents WHERE id = ?", (agent_id,)
    ).fetchone()

    evaluate_evolution_readiness(sqlite, kuzu, agent_id)
    _readiness(client)

    genomes_after, images_after = _avatar_snapshot(sqlite)
    agent_after = sqlite.execute(
        "SELECT current_avatar_genome_id FROM agents WHERE id = ?", (agent_id,)
    ).fetchone()
    assert genomes_after == genomes_before
    assert images_after == images_before
    assert agent_after["current_avatar_genome_id"] == agent_before["current_avatar_genome_id"]


def test_evolution_readiness_api_shape(client: TestClient) -> None:
    _agent_id(client)
    payload = _readiness(client)
    assert set(payload) >= {
        "readiness_label",
        "readiness_score",
        "current_stage",
        "candidate_next_stage",
        "met_requirements",
        "missing_requirements",
        "blocking_reasons",
        "evidence_summary",
        "missing_signals",
        "inspection_note",
    }
    assert "evolution" in payload["inspection_note"].lower()
    assert "no evolution triggered" in payload["inspection_note"].lower()


def test_trained_gate_reports_domain_badge_missing_signal(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    sqlite.execute(
        "UPDATE agents SET evolution_stage = 'Trained', total_xp = 6000 WHERE id = ?",
        (agent_id,),
    )
    for index in range(25):
        _insert_passed_task(
            sqlite,
            agent_id=agent_id,
            task_id=f"task-trained-{index}",
            attempt_id=f"attempt-trained-{index}",
            eval_id=f"eval-trained-{index}",
        )
        _insert_truth_audit(sqlite, attempt_id=f"attempt-trained-{index}")
    sqlite.commit()

    payload = _readiness(client)
    assert payload["current_stage"] == "Trained"
    assert payload["candidate_next_stage"] == "Specialist"
    assert "domain_badge" in payload["missing_signals"] or any(
        "domain badge" in item for item in payload["missing_requirements"]
    )
