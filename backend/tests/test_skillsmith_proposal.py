"""Skillsmith autonomous proposal loop tests (D-059)."""

from __future__ import annotations

import json
import sqlite3
import uuid

import pytest
from fastapi.testclient import TestClient

from app.services.autonomous_move_selector_service import select_moves_autonomously
from app.services.move_recommendation_service import _skill
from app.services.skillsmith_proposal_service import (
    assess_duplicate_risk,
    list_skillsmith_proposals,
    scan_and_propose_moves,
)
from tests.conftest import complete_origin


def _agent_row(sqlite: sqlite3.Connection) -> sqlite3.Row:
    row = sqlite.execute(
        "SELECT id, level, total_xp, evolution_stage FROM agents ORDER BY created_at ASC LIMIT 1"
    ).fetchone()
    assert row is not None
    return row


def _insert_successful_battle(
    sqlite: sqlite3.Connection,
    *,
    agent_id: str,
    task_id: str,
    prompt: str,
    domain: str = "coding",
    task_type: str = "battle",
    verdict: str = "excellent",
    hallucination: bool = False,
) -> None:
    attempt_id = f"attempt-{task_id}"
    eval_id = f"eval-{task_id}"
    truth_id = f"truth-{task_id}"
    sqlite.execute(
        """
        INSERT INTO tasks (
            id, user_prompt, task_type, difficulty, domain,
            started_at, status, high_risk_domain
        ) VALUES (?, ?, ?, 'normal', ?, '2026-01-01T00:00:00Z', 'completed', 0)
        """,
        (task_id, prompt, task_type, domain),
    )
    sqlite.execute(
        """
        INSERT INTO task_attempts (
            id, task_id, agent_id, output, status, created_at
        ) VALUES (?, ?, ?, 'output', 'completed', '2026-01-01T00:00:00Z')
        """,
        (attempt_id, task_id, agent_id),
    )
    sqlite.execute(
        """
        INSERT INTO evaluations (
            id, task_attempt_id, completion_score, factuality_score,
            instruction_score, usefulness_score, conciseness_score,
            verdict, created_at
        ) VALUES (?, ?, 25, 20, 18, 12, 8, ?, '2026-01-01T00:00:00Z')
        """,
        (eval_id, attempt_id, verdict),
    )
    sqlite.execute(
        """
        INSERT INTO truth_audits (
            id, task_attempt_id, unsupported_claims_json,
            hallucination_detected, fake_source_detected,
            uncertainty_handled_correctly, penalty_xp, created_at
        ) VALUES (?, ?, '[]', ?, 0, 1, 0, '2026-01-01T00:00:00Z')
        """,
        (truth_id, attempt_id, int(hallucination)),
    )


def _xp_ledger_count(sqlite: sqlite3.Connection) -> int:
    row = sqlite.execute("SELECT COUNT(*) AS n FROM xp_ledger").fetchone()
    return int(row["n"]) if row else 0


def _seed_pytest_pattern_battles(
    sqlite: sqlite3.Connection,
    agent_id: str,
    *,
    count: int = 2,
    verdict: str = "excellent",
    hallucination: bool = False,
) -> list[str]:
    task_ids: list[str] = []
    for index in range(count):
        task_id = f"task-pytest-{index}-{uuid.uuid4().hex[:6]}"
        _insert_successful_battle(
            sqlite,
            agent_id=agent_id,
            task_id=task_id,
            prompt="Help me debug this pytest traceback failure",
            domain="coding",
            verdict=verdict,
            hallucination=hallucination,
        )
        task_ids.append(task_id)
    sqlite.commit()
    return task_ids


def test_repeated_successful_battles_generate_one_proposal(client: TestClient) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    agent = _agent_row(sqlite)
    task_ids = _seed_pytest_pattern_battles(sqlite, str(agent["id"]), count=3)

    result = scan_and_propose_moves(sqlite, kuzu)
    assert result.proposals_created == 1
    proposal = result.proposals[0]
    assert proposal.status == "proposed"
    assert len(proposal.evidence_task_ids) >= 2
    assert all(task_id in proposal.evidence_task_ids for task_id in task_ids)


def test_one_off_successful_battle_generates_no_proposal(client: TestClient) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    agent = _agent_row(sqlite)
    _insert_successful_battle(
        sqlite,
        agent_id=str(agent["id"]),
        task_id="task-one-off",
        prompt="Unique one-off prompt about quantum topology",
        domain="research",
    )
    sqlite.commit()

    result = scan_and_propose_moves(sqlite, kuzu)
    assert result.proposals_created == 0


def test_failed_battle_generates_no_proposal(client: TestClient) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    agent = _agent_row(sqlite)
    for index in range(2):
        _insert_successful_battle(
            sqlite,
            agent_id=str(agent["id"]),
            task_id=f"task-fail-{index}",
            prompt="debug pytest traceback failure",
            verdict="fail",
        )
    sqlite.commit()

    result = scan_and_propose_moves(sqlite, kuzu)
    assert result.proposals_created == 0


def test_hallucination_flagged_battle_generates_no_proposal(client: TestClient) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    agent = _agent_row(sqlite)
    _seed_pytest_pattern_battles(sqlite, str(agent["id"]), count=2, hallucination=True)

    result = scan_and_propose_moves(sqlite, kuzu)
    assert result.proposals_created == 0


def test_existing_similar_skill_blocks_duplicate_proposal(client: TestClient) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    agent = _agent_row(sqlite)
    create = client.post(
        "/api/moves",
        json={
            "name": "Debug failing pytest with focused traceback triage",
            "purpose": "Reusable debugging procedure learned from battles involving debug, pytest, traceback.",
            "domain": "Debugging",
            "procedure": "1. Identify failing test. 2. Read assertion/error. 3. Trace source path.",
        },
    )
    assert create.status_code == 201, create.text
    _seed_pytest_pattern_battles(sqlite, str(agent["id"]), count=2)

    result = scan_and_propose_moves(sqlite, kuzu)
    assert result.proposals_created == 0
    assert result.skipped_duplicate >= 1


def test_tombstoned_similar_skill_blocks_duplicate_proposal(client: TestClient) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    agent = _agent_row(sqlite)
    skill_id = client.post(
        "/api/moves",
        json={
            "name": "Debug failing pytest with focused traceback triage",
            "purpose": "Reusable debugging procedure learned from battles involving debug, pytest, traceback.",
            "domain": "Debugging",
            "procedure": "1. Identify failing test.",
        },
    ).json()["id"]
    archive = client.post(
        f"/api/moves/{skill_id}/archive",
        json={"removal_reason": "test tombstone", "embedding_hash": "hash-1"},
    )
    assert archive.status_code == 200, archive.text
    _seed_pytest_pattern_battles(sqlite, str(agent["id"]), count=2)

    result = scan_and_propose_moves(sqlite, kuzu)
    assert result.proposals_created == 0


def test_proposal_stores_evidence_task_ids(client: TestClient) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    agent = _agent_row(sqlite)
    task_ids = _seed_pytest_pattern_battles(sqlite, str(agent["id"]), count=2)

    scan_and_propose_moves(sqlite, kuzu)
    proposals = list_skillsmith_proposals(sqlite)
    assert len(proposals) == 1
    assert set(proposals[0].evidence_task_ids) == set(task_ids)


def test_proposal_is_not_active_by_default(client: TestClient) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    agent = _agent_row(sqlite)
    _seed_pytest_pattern_battles(sqlite, str(agent["id"]), count=2)

    scan_and_propose_moves(sqlite, kuzu)
    row = sqlite.execute(
        "SELECT status FROM skills WHERE status = 'proposed' ORDER BY created_at DESC LIMIT 1"
    ).fetchone()
    assert row is not None
    assert row["status"] == "proposed"
    assert row["status"] not in {"active", "mastered", "probation"}


def test_autonomous_selector_does_not_select_proposed_moves() -> None:
    proposed = _skill(
        skill_id="proposed-move",
        name="Debug failing pytest with focused traceback triage",
        purpose="Reusable debugging procedure.",
        domain="coding",
        status="proposed",
    )
    selection = select_moves_autonomously(
        prompt="debug pytest traceback failure",
        task_type="battle",
        task_domain="coding",
        moves=[proposed],
        slot_capacity=4,
    )
    assert selection.selected_skill_ids == []


def test_proposal_creation_writes_no_xp_ledger_row(client: TestClient) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    agent = _agent_row(sqlite)
    before = _xp_ledger_count(sqlite)
    _seed_pytest_pattern_battles(sqlite, str(agent["id"]), count=2)

    scan_and_propose_moves(sqlite, kuzu)
    assert _xp_ledger_count(sqlite) == before


def test_proposal_creation_does_not_change_level_evolution_avatar(client: TestClient) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    agent_before = _agent_row(sqlite)
    genomes_before = sqlite.execute("SELECT COUNT(*) AS n FROM avatar_genomes").fetchone()["n"]
    images_before = sqlite.execute("SELECT COUNT(*) AS n FROM avatar_images").fetchone()["n"]
    _seed_pytest_pattern_battles(sqlite, str(agent_before["id"]), count=2)

    scan_and_propose_moves(sqlite, kuzu)
    agent_after = _agent_row(sqlite)
    genomes_after = sqlite.execute("SELECT COUNT(*) AS n FROM avatar_genomes").fetchone()["n"]
    images_after = sqlite.execute("SELECT COUNT(*) AS n FROM avatar_images").fetchone()["n"]

    assert int(agent_after["level"]) == int(agent_before["level"])
    assert int(agent_after["total_xp"]) == int(agent_before["total_xp"])
    assert str(agent_after["evolution_stage"]) == str(agent_before["evolution_stage"])
    assert genomes_after == genomes_before
    assert images_after == images_before


def test_proposal_service_caps_proposal_count(client: TestClient) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    agent = _agent_row(sqlite)
    prompts = [
        "debug pytest traceback in auth module",
        "debug pytest failure in billing service",
        "debug pytest error in search indexer",
        "debug pytest regression in api gateway",
        "debug pytest flake in worker queue",
        "debug pytest timeout in cache layer",
        "debug pytest assertion in parser",
    ]
    for index, prompt in enumerate(prompts):
        for repeat in range(2):
            _insert_successful_battle(
                sqlite,
                agent_id=str(agent["id"]),
                task_id=f"task-cap-{index}-{repeat}",
                prompt=prompt,
                domain="coding",
            )
    sqlite.commit()

    result = scan_and_propose_moves(sqlite, kuzu)
    assert result.proposals_created <= 5


def test_skillsmith_proposals_api_lists_proposals(client: TestClient) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    agent = _agent_row(sqlite)
    _seed_pytest_pattern_battles(sqlite, str(agent["id"]), count=2)
    scan_and_propose_moves(sqlite, kuzu)

    response = client.get("/api/moves/skillsmith-proposals")
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["total"] == 1
    proposal = payload["proposals"][0]
    assert proposal["status"] == "proposed"
    assert proposal["evidence_task_count"] >= 2
    assert proposal["duplicate_risk"] in {"low", "medium", "high"}
    assert proposal["proposal_reason"]


def test_assess_duplicate_risk_flags_medium_on_partial_overlap() -> None:
    from types import SimpleNamespace

    from app.services.skillsmith_proposal_service import SkillProposalCandidate

    candidate = SkillProposalCandidate(
        name="Custom debug checklist",
        purpose="Reusable debugging procedure learned from battles involving pytest, traceback.",
        domain="Debugging",
        procedure="1. Read error. 2. Patch.",
        evidence_task_ids=("t1", "t2"),
        confidence=0.72,
        proposal_reason="test",
        duplicate_risk="low",
        safety_notes="Declarative only.",
        pattern_key="coding|battle|debug+pytest",
    )
    skills = [
        SimpleNamespace(
            name="Other move",
            purpose="Reusable debugging procedure learned from battles involving pytest, traceback, failure.",
            domain="Debugging",
            procedure="1. Identify failing test. 2. Read assertion/error. 3. Trace source path.",
        )
    ]
    risk, skip = assess_duplicate_risk(candidate, skills=skills, tombstones=[])
    assert risk in {"medium", "high"}
    assert skip is True
