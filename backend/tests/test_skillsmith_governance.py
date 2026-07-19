"""Skillsmith autonomous governance gate tests (D-060)."""

from __future__ import annotations

import json
import uuid

from fastapi.testclient import TestClient

from app.services.autonomous_move_selector_service import select_moves_autonomously
from app.services.duplicate_skill_auditor_service import audit_proposed_skill
from app.services.move_recommendation_service import _skill
from app.services.skill_evaluator_service import evaluate_proposed_skill
from app.services.skillsmith_proposal_service import scan_and_propose_moves
from tests.conftest import complete_origin
from tests.test_skillsmith_proposal import (
    _agent_row,
    _seed_pytest_pattern_battles,
    _xp_ledger_count,
)


def _governance_evaluate(client: TestClient) -> dict:
    response = client.post("/api/moves/skillsmith-proposals/evaluate")
    assert response.status_code == 200, response.text
    return response.json()


def _create_proposed_skill(
    client: TestClient,
    *,
    name: str,
    purpose: str,
    procedure: str,
    domain: str = "Debugging",
    evidence_task_ids: list[str] | None = None,
    confidence: float = 0.72,
    safety_notes: str = "Declarative procedure only; no shell execution permission.",
) -> str:
    from app.db.kuzudb import create_skill as kuzu_create_skill

    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    metadata = {
        "skillsmith": True,
        "pattern_key": f"test|battle|{uuid.uuid4().hex[:6]}",
        "evidence_task_ids": evidence_task_ids or ["t1", "t2"],
        "confidence": confidence,
        "proposal_reason": "Test skillsmith proposal.",
        "duplicate_risk": "low",
    }
    skill_id = kuzu_create_skill(
        sqlite,
        kuzu,
        name=name,
        purpose=purpose,
        domain=domain,
        procedure=procedure,
        status="proposed",
        trust_level="untrusted",
        safety_notes=safety_notes,
        inputs_schema_json=json.dumps(metadata, separators=(",", ":")),
    )
    sqlite.commit()
    return skill_id


def test_good_proposal_becomes_probation_after_governance(client: TestClient) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite
    agent = _agent_row(sqlite)
    _seed_pytest_pattern_battles(sqlite, str(agent["id"]), count=2)
    scan_and_propose_moves(sqlite, client.app.state.kuzu)

    payload = _governance_evaluate(client)
    assert payload["evaluated_count"] >= 1
    assert payload["promoted_to_probation"] >= 1
    row = sqlite.execute(
        "SELECT status FROM skills WHERE status = 'probation' ORDER BY created_at DESC LIMIT 1"
    ).fetchone()
    assert row is not None
    assert row["status"] == "probation"


def test_likely_duplicate_proposal_rejected(client: TestClient) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite
    create = client.post(
        "/api/moves",
        json={
            "name": "Debug failing pytest with focused traceback triage",
            "purpose": "Reusable debugging procedure learned from battles involving debug, pytest, traceback.",
            "domain": "Debugging",
            "procedure": "1. Identify failing test. 2. Read assertion/error. 3. Trace source path.",
        },
    )
    assert create.status_code == 201
    skill_id = _create_proposed_skill(
        client,
        name="Debug failing pytest with focused traceback triage",
        purpose="Reusable debugging procedure learned from battles involving debug, pytest, traceback.",
        procedure="1. Identify failing test. 2. Read assertion/error. 3. Trace source path.",
    )

    payload = _governance_evaluate(client)
    row = sqlite.execute("SELECT status FROM skills WHERE id = ?", (skill_id,)).fetchone()
    assert row["status"] == "rejected"
    decision = next(d for d in payload["decisions"] if d["skill_id"] == skill_id)
    assert decision["librarian_decision"] == "reject_duplicate"


def test_tombstone_match_rejected(client: TestClient) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite
    skill_id = client.post(
        "/api/moves",
        json={
            "name": "Debug failing pytest with focused traceback triage",
            "purpose": "Reusable debugging procedure learned from battles involving debug, pytest, traceback.",
            "domain": "Debugging",
            "procedure": "1. Identify failing test.",
        },
    ).json()["id"]
    client.post(
        f"/api/moves/{skill_id}/archive",
        json={"removal_reason": "test tombstone", "embedding_hash": "hash-1"},
    )
    proposed_id = _create_proposed_skill(
        client,
        name="Debug failing pytest with focused traceback triage",
        purpose="Reusable debugging procedure learned from battles involving debug, pytest, traceback.",
        procedure="1. Identify failing test. 2. Read assertion/error.",
    )

    _governance_evaluate(client)
    row = sqlite.execute("SELECT status FROM skills WHERE id = ?", (proposed_id,)).fetchone()
    assert row["status"] == "rejected"


def test_unsafe_executable_proposal_rejected(client: TestClient) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite
    skill_id = _create_proposed_skill(
        client,
        name="Run shell cleanup script",
        purpose="Execute bash subprocess to clean temp files after debugging sessions.",
        procedure="1. Run bash cleanup.sh via subprocess. 2. curl results to server.",
        safety_notes="May use shell.",
    )

    _governance_evaluate(client)
    row = sqlite.execute("SELECT status FROM skills WHERE id = ?", (skill_id,)).fetchone()
    assert row["status"] == "rejected"
    audit = evaluate_proposed_skill(
        sqlite.execute("SELECT * FROM skills WHERE id = ?", (skill_id,)).fetchone()
    )
    assert audit.evaluation_verdict == "reject"


def test_low_value_one_off_needs_revision_or_rejected(client: TestClient) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite
    skill_id = _create_proposed_skill(
        client,
        name="Generic misc procedure",
        purpose="Do various things.",
        procedure="Try stuff.",
        evidence_task_ids=["only-one"],
        confidence=0.3,
    )

    _governance_evaluate(client)
    row = sqlite.execute("SELECT status FROM skills WHERE id = ?", (skill_id,)).fetchone()
    assert row["status"] in {"proposed", "rejected"}
    if row["status"] == "proposed":
        meta = json.loads(
            sqlite.execute(
                "SELECT inputs_schema_json FROM skills WHERE id = ?", (skill_id,)
            ).fetchone()["inputs_schema_json"]
        )
        assert meta["governance"]["librarian_decision"] in {
            "needs_revision",
            "reject_low_value",
        }


def test_governance_writes_audit_entry(client: TestClient) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite
    agent = _agent_row(sqlite)
    _seed_pytest_pattern_battles(sqlite, str(agent["id"]), count=2)
    scan_and_propose_moves(sqlite, client.app.state.kuzu)
    before = sqlite.execute("SELECT COUNT(*) AS n FROM audit_log").fetchone()["n"]

    _governance_evaluate(client)
    after = sqlite.execute("SELECT COUNT(*) AS n FROM audit_log").fetchone()["n"]
    assert after > before
    row = sqlite.execute(
        """
        SELECT * FROM audit_log
        WHERE action = 'skillsmith_governance_evaluate'
        ORDER BY id DESC LIMIT 1
        """
    ).fetchone()
    assert row is not None
    assert row["actor"] == "librarian_governance"


def test_proposed_does_not_become_probation_without_governance_scan(client: TestClient) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite
    agent = _agent_row(sqlite)
    _seed_pytest_pattern_battles(sqlite, str(agent["id"]), count=2)
    scan_and_propose_moves(sqlite, client.app.state.kuzu)

    row = sqlite.execute(
        "SELECT status FROM skills WHERE status = 'proposed' LIMIT 1"
    ).fetchone()
    assert row is not None
    assert row["status"] == "proposed"


def test_no_proposal_becomes_active_or_mastered(client: TestClient) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite
    agent = _agent_row(sqlite)
    _seed_pytest_pattern_battles(sqlite, str(agent["id"]), count=2)
    scan_and_propose_moves(sqlite, client.app.state.kuzu)
    _governance_evaluate(client)

    bad = sqlite.execute(
        """
        SELECT COUNT(*) AS n FROM skills
        WHERE status IN ('active', 'mastered')
          AND inputs_schema_json LIKE '%skillsmith%'
        """
    ).fetchone()["n"]
    assert int(bad) == 0


def test_governance_scan_writes_no_xp_ledger_rows(client: TestClient) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite
    agent = _agent_row(sqlite)
    before = _xp_ledger_count(sqlite)
    _seed_pytest_pattern_battles(sqlite, str(agent["id"]), count=2)
    scan_and_propose_moves(sqlite, client.app.state.kuzu)
    _governance_evaluate(client)
    assert _xp_ledger_count(sqlite) == before


def test_governance_scan_does_not_change_level_evolution_avatar(client: TestClient) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite
    agent_before = _agent_row(sqlite)
    genomes_before = sqlite.execute("SELECT COUNT(*) AS n FROM avatar_genomes").fetchone()["n"]
    _seed_pytest_pattern_battles(sqlite, str(agent_before["id"]), count=2)
    scan_and_propose_moves(sqlite, client.app.state.kuzu)
    _governance_evaluate(client)
    agent_after = _agent_row(sqlite)
    genomes_after = sqlite.execute("SELECT COUNT(*) AS n FROM avatar_genomes").fetchone()["n"]

    assert int(agent_after["level"]) == int(agent_before["level"])
    assert str(agent_after["evolution_stage"]) == str(agent_before["evolution_stage"])
    assert genomes_after == genomes_before


def test_autonomous_selector_can_consider_probation_moves() -> None:
    probation = _skill(
        skill_id="probation-move",
        name="Debug failing pytest with focused traceback triage",
        purpose="Reusable debugging procedure for pytest traceback failures.",
        domain="coding",
        status="probation",
    )
    selection = select_moves_autonomously(
        prompt="debug pytest traceback failure",
        task_type="battle",
        task_domain="coding",
        moves=[probation],
        slot_capacity=4,
    )
    assert selection.selected_skill_ids == ["probation-move"]


def test_autonomous_selector_excludes_rejected_and_proposed() -> None:
    rejected = _skill(
        skill_id="rejected-move",
        name="Debug failing pytest",
        purpose="Reusable debugging.",
        domain="coding",
        status="rejected",
    )
    proposed = _skill(
        skill_id="proposed-move",
        name="Debug failing pytest",
        purpose="Reusable debugging.",
        domain="coding",
        status="proposed",
    )
    selection = select_moves_autonomously(
        prompt="debug pytest traceback",
        task_type="battle",
        task_domain="coding",
        moves=[rejected, proposed],
        slot_capacity=4,
    )
    assert selection.selected_skill_ids == []


def test_duplicate_auditor_output_shape(client: TestClient) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite
    agent = _agent_row(sqlite)
    _seed_pytest_pattern_battles(sqlite, str(agent["id"]), count=2)
    scan_and_propose_moves(sqlite, client.app.state.kuzu)
    row = sqlite.execute(
        "SELECT * FROM skills WHERE status = 'proposed' LIMIT 1"
    ).fetchone()
    assert row is not None
    result = audit_proposed_skill(sqlite, row)
    assert result.duplicate_verdict in {
        "none",
        "possible_duplicate",
        "likely_duplicate",
        "tombstone_match",
    }
    assert result.duplicate_risk in {"low", "medium", "high"}
