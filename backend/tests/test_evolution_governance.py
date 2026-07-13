"""Evolution governance review tests (D-068)."""

from __future__ import annotations

import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.services import brain_health_service, evolution_readiness_service
from app.services.evolution_governance_service import (
    _valid_single_step_transition,
    decide_evolution_governance,
    review_agent_evolution,
)
from app.services.evolution_readiness_service import evaluate_evolution_readiness
from tests.conftest import complete_origin
from tests.evolution_pece_helpers import persist_trusted_task_pece, persist_trusted_truth_pece
from tests.test_agent_summary import _insert_passed_task
from tests.test_skillsmith_proposal import _xp_ledger_count
from tests.test_tasks import _avatar_snapshot, _evolution_event_count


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


def _agent_id(client: TestClient) -> str:
    origin = complete_origin(client)
    return origin["agent_id"]


def _review(client: TestClient) -> dict:
    response = client.post("/api/agent/evolution/review")
    assert response.status_code == 200, response.text
    return response.json()


def _insert_truth_audit(
    sqlite: sqlite3.Connection,
    *,
    attempt_id: str,
    hallucination: bool = False,
) -> None:
    sqlite.execute(
        """
        INSERT INTO truth_audits (
            id, task_attempt_id, unsupported_claims_json,
            hallucination_detected, fake_source_detected,
            uncertainty_handled_correctly, penalty_xp, created_at
        ) VALUES (?, ?, '[]', ?, 0, 1, 0, '2026-01-01T00:00:00Z')
        """,
        (f"truth-{attempt_id}", attempt_id, 1 if hallucination else 0),
    )


def _seed_hatchling_near_evolution(
    sqlite: sqlite3.Connection,
    agent_id: str,
) -> None:
    sqlite.execute(
        """
        INSERT INTO xp_ledger (
            id, agent_id, event_type, xp_delta, reason, created_at
        ) VALUES ('xp-evolve', ?, 'task_reward', 1200, 'test', '2026-01-02T00:00:00Z')
        """,
        (agent_id,),
    )
    for index in range(20):
        attempt_id = f"attempt-evolve-{index}"
        _insert_passed_task(
            sqlite,
            agent_id=agent_id,
            task_id=f"task-evolve-{index}",
            attempt_id=attempt_id,
            eval_id=f"eval-evolve-{index}",
            verdict="excellent" if index % 2 == 0 else "pass",
        )
        _insert_truth_audit(sqlite, attempt_id=attempt_id)
        persist_trusted_task_pece(
            sqlite,
            evaluation_id=f"eval-evolve-{index}",
            task_id=f"task-evolve-{index}",
        )
        persist_trusted_truth_pece(
            sqlite,
            audit_id=f"truth-{attempt_id}",
            task_id=f"task-evolve-{index}",
        )
    sqlite.commit()


def _kuzu_agent_stage(kuzu, agent_id: str) -> str:
    result = kuzu.execute(
        "MATCH (a:Agent {id: $id}) RETURN a.evolution_stage",
        {"id": agent_id},
    )
    if result.has_next():
        return str(result.get_next()[0])
    raise AssertionError(f"agent {agent_id} missing in Kuzu")


def test_near_evolution_agent_evolve_one_stage(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    _seed_hatchling_near_evolution(sqlite, agent_id)

    payload = _review(client)
    assert payload["decision"] == "evolve"
    assert payload["evolved"] is True
    assert payload["previous_stage"] == "Hatchling"
    assert payload["new_stage"] == "Trained"
    assert payload["current_stage"] == "Trained"
    assert payload["evolution_event_id"]

    row = sqlite.execute(
        "SELECT evolution_stage FROM agents WHERE id = ?", (agent_id,)
    ).fetchone()
    assert row["evolution_stage"] == "Trained"
    assert _kuzu_agent_stage(kuzu, agent_id) == "Trained"
    assert _evolution_event_count(kuzu) == 1


def test_high_xp_alone_does_not_evolve(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    sqlite.execute(
        """
        INSERT INTO xp_ledger (
            id, agent_id, event_type, xp_delta, reason, created_at
        ) VALUES ('xp-only-gov', ?, 'task_reward', 5000, 'test', '2026-01-02T00:00:00Z')
        """,
        (agent_id,),
    )
    sqlite.commit()

    payload = _review(client)
    assert payload["decision"] == "needs_more_evidence"
    assert payload["evolved"] is False
    assert payload["current_stage"] == "Hatchling"


def test_hallucination_blocking_prevents_evolution(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    sqlite.execute(
        """
        INSERT INTO xp_ledger (
            id, agent_id, event_type, xp_delta, reason, created_at
        ) VALUES ('xp-hall-gov', ?, 'task_reward', 1200, 'test', '2026-01-02T00:00:00Z')
        """,
        (agent_id,),
    )
    for index in range(20):
        attempt_id = f"attempt-hall-gov-{index}"
        _insert_passed_task(
            sqlite,
            agent_id=agent_id,
            task_id=f"task-hall-gov-{index}",
            attempt_id=attempt_id,
            eval_id=f"eval-hall-gov-{index}",
        )
        _insert_truth_audit(sqlite, attempt_id=attempt_id, hallucination=index < 5)
    sqlite.commit()

    payload = _review(client)
    assert payload["decision"] == "blocked"
    assert payload["evolved"] is False


def test_missing_critical_domain_badge_blocks_trained_to_specialist(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_healthy_brain(monkeypatch)
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    sqlite.execute(
        "UPDATE agents SET evolution_stage = 'Trained', total_xp = 6000 WHERE id = ?",
        (agent_id,),
    )
    kuzu = client.app.state.kuzu
    kuzu.execute(
        "MATCH (a:Agent {id: $id}) SET a.evolution_stage = 'Trained'",
        {"id": agent_id},
    )
    for index in range(25):
        attempt_id = f"attempt-trained-gov-{index}"
        _insert_passed_task(
            sqlite,
            agent_id=agent_id,
            task_id=f"task-trained-gov-{index}",
            attempt_id=attempt_id,
            eval_id=f"eval-trained-gov-{index}",
        )
        _insert_truth_audit(sqlite, attempt_id=attempt_id)
    sqlite.commit()

    payload = _review(client)
    assert payload["decision"] in {"needs_more_evidence", "blocked"}
    assert payload["evolved"] is False
    combined = (payload.get("reason") or "") + " ".join(payload.get("missing_requirements") or [])
    assert "domain_badge" in combined.lower() or "domain badge" in combined.lower() or "golden eval" in combined.lower()


def test_invalid_stage_skip_rejected() -> None:
    assert not _valid_single_step_transition("Hatchling", "Specialist")
    readiness = {
        "current_stage": "Hatchling",
        "candidate_next_stage": "Specialist",
        "readiness_label": "near_evolution",
        "blocking_reasons": [],
        "missing_requirements": [],
        "missing_signals": [],
    }
    result = decide_evolution_governance(readiness)
    assert result.decision == "blocked"
    assert "Invalid stage transition" in result.reason


def test_duplicate_review_does_not_create_duplicate_event(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_healthy_brain(monkeypatch)
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    _seed_hatchling_near_evolution(sqlite, agent_id)

    first = _review(client)
    assert first["evolved"] is True
    events_after_first = _evolution_event_count(kuzu)

    second = _review(client)
    assert second["decision"] in {"continue_current_stage", "needs_more_evidence", "blocked"}
    assert second["evolved"] is False
    assert _evolution_event_count(kuzu) == events_after_first


def test_evolution_stage_updates_only_after_event_persistence(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    audit = client.app.state.audit
    _seed_hatchling_near_evolution(sqlite, agent_id)

    before_stage = sqlite.execute(
        "SELECT evolution_stage FROM agents WHERE id = ?", (agent_id,)
    ).fetchone()["evolution_stage"]
    assert before_stage == "Hatchling"
    assert _evolution_event_count(kuzu) == 0

    record = review_agent_evolution(sqlite, kuzu, audit, agent_id)
    assert record.evolved is True
    assert record.evolution_event_id is not None

    after_stage = sqlite.execute(
        "SELECT evolution_stage FROM agents WHERE id = ?", (agent_id,)
    ).fetchone()["evolution_stage"]
    assert after_stage == "Trained"
    assert _evolution_event_count(kuzu) == 1


def test_evolution_review_writes_no_xp_ledger_rows(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    _seed_hatchling_near_evolution(sqlite, agent_id)
    before = _xp_ledger_count(sqlite)

    _review(client)

    assert _xp_ledger_count(sqlite) == before


def test_evolution_review_does_not_mutate_avatar_tables(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    _seed_hatchling_near_evolution(sqlite, agent_id)
    genomes_before, images_before = _avatar_snapshot(sqlite)
    agent_before = sqlite.execute(
        "SELECT current_avatar_genome_id FROM agents WHERE id = ?", (agent_id,)
    ).fetchone()

    _review(client)

    genomes_after, images_after = _avatar_snapshot(sqlite)
    agent_after = sqlite.execute(
        "SELECT current_avatar_genome_id FROM agents WHERE id = ?", (agent_id,)
    ).fetchone()
    assert genomes_after == genomes_before
    assert images_after == images_before
    assert agent_after["current_avatar_genome_id"] == agent_before["current_avatar_genome_id"]


def test_evolution_review_does_not_mutate_badges_or_moves(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    _seed_hatchling_near_evolution(sqlite, agent_id)

    skills_before = sqlite.execute("SELECT id, status FROM skills").fetchall()
    badge_result = kuzu.execute("MATCH (b:Badge) RETURN COUNT(b) AS n")
    badges_before = int(badge_result.get_next()[0]) if badge_result.has_next() else 0

    _review(client)

    skills_after = sqlite.execute("SELECT id, status FROM skills").fetchall()
    badge_result = kuzu.execute("MATCH (b:Badge) RETURN COUNT(b) AS n")
    badges_after = int(badge_result.get_next()[0]) if badge_result.has_next() else 0
    assert skills_after == skills_before
    assert badges_after == badges_before


def test_readiness_endpoint_remains_read_only(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    _seed_hatchling_near_evolution(sqlite, agent_id)

    before_stage = sqlite.execute(
        "SELECT evolution_stage FROM agents WHERE id = ?", (agent_id,)
    ).fetchone()["evolution_stage"]
    events_before = _evolution_event_count(kuzu)

    readiness = client.get("/api/agent/evolution-readiness")
    assert readiness.status_code == 200
    assert readiness.json()["readiness_label"] == "near_evolution"

    after_stage = sqlite.execute(
        "SELECT evolution_stage FROM agents WHERE id = ?", (agent_id,)
    ).fetchone()["evolution_stage"]
    assert after_stage == before_stage
    assert _evolution_event_count(kuzu) == events_before


def test_evolved_review_includes_avatar_deferred_note(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    _seed_hatchling_near_evolution(sqlite, agent_id)

    payload = _review(client)
    assert payload["avatar_update_note"] == "Avatar update pending future directive."
    assert "Avatar update pending" in payload["inspection_note"]
    assert "Hatchling" in payload["inspection_note"]
    assert "Trained" in payload["inspection_note"]
