"""Brain Repair Execution tests (D-075)."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from app.db.kuzudb import _kuzu_node_exists, sync_task_to_kuzu
from app.services.brain_repair_execution_service import (
    EXECUTABLE_PROPOSAL_TYPE,
    PROJECTION_SYNC_HELPERS,
    evaluate_graph_curator_governance,
    execute_brain_repair_proposal,
    find_proposal_by_id,
    is_proposal_executable,
)
from app.services.brain_repair_proposal_service import build_brain_repair_proposals
from tests.conftest import complete_origin
from tests.test_skillsmith_proposal import _xp_ledger_count


def _agent_id(client: TestClient) -> str:
    origin = complete_origin(client)
    return origin["agent_id"]


def _proposals(client: TestClient) -> dict:
    response = client.get("/api/agent/brain-repair-proposals")
    assert response.status_code == 200, response.text
    return response.json()


def _sync_gap_proposal(client: TestClient) -> dict:
    sqlite = client.app.state.sqlite
    sqlite.execute(
        """
        INSERT INTO tasks (
            id, user_prompt, task_type, difficulty, domain, status, high_risk_domain
        ) VALUES ('exec-sync-gap-task', 'sync gap', 'battle', 'normal', 'general', 'completed', 0)
        """
    )
    sqlite.commit()
    payload = _proposals(client)
    matches = [
        p for p in payload["proposals"] if p["proposal_type"] == EXECUTABLE_PROPOSAL_TYPE
    ]
    assert len(matches) == 1
    return matches[0]


def _execute(client: TestClient, proposal_id: str) -> dict:
    response = client.post(f"/api/agent/brain-repair-proposals/{proposal_id}/execute")
    assert response.status_code == 200, response.text
    return response.json()


def test_sync_gap_proposal_executes_when_sqlite_source_exists(client: TestClient) -> None:
    _agent_id(client)
    proposal = _sync_gap_proposal(client)
    kuzu = client.app.state.kuzu
    assert not _kuzu_node_exists(kuzu, "Task", "exec-sync-gap-task")

    result = _execute(client, proposal["proposal_id"])
    assert result["decision"] == "execute_repair"
    assert any(
        ref["type"] == "task" and ref["id"] == "exec-sync-gap-task"
        for ref in result["repaired_refs"]
    )
    assert _kuzu_node_exists(kuzu, "Task", "exec-sync-gap-task")


def test_missing_sqlite_source_blocks_repair(client: TestClient, monkeypatch) -> None:
    _agent_id(client)
    proposal = _sync_gap_proposal(client)

    def _fake_discover(*_args, **_kwargs):
        return ([{"type": "task", "id": "ghost-task"}], [], [])

    monkeypatch.setattr(
        "app.services.brain_repair_execution_service._discover_missing_projection_refs",
        _fake_discover,
    )
    result = _execute(client, proposal["proposal_id"])
    assert result["decision"] == "blocked"
    assert any(
        ref.get("reason") == "sqlite_source_missing" for ref in result["blocked_refs"]
    )


def test_unsupported_proposal_type_returns_unsupported(client: TestClient) -> None:
    _agent_id(client)
    sqlite = client.app.state.sqlite
    sqlite.execute(
        """
        INSERT INTO skills (
            id, name, purpose, domain, status, trust_level, procedure,
            inputs_schema_json, outputs_schema_json, safety_notes,
            pinned, usage_count, success_count, failure_count, success_rate,
            avg_score_delta, created_at, updated_at
        ) VALUES (
            'exec-harmful-1', 'Harmful', 'test', 'general', 'rejected', 'untrusted', '',
            '{}', '{}', '', 0, 0, 0, 2, 0, 0, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z'
        )
        """
    )
    sqlite.commit()
    payload = _proposals(client)
    harmful = next(
        p for p in payload["proposals"] if p["proposal_type"] == "review_harmful_moves"
    )

    result = _execute(client, harmful["proposal_id"])
    assert result["decision"] == "unsupported_for_execution"


def test_missing_projection_helper_returns_blocked(client: TestClient, monkeypatch) -> None:
    _agent_id(client)
    proposal = _sync_gap_proposal(client)
    trimmed = {k: v for k, v in PROJECTION_SYNC_HELPERS.items() if k != "task"}
    monkeypatch.setattr(
        "app.services.brain_repair_execution_service.PROJECTION_SYNC_HELPERS",
        trimmed,
    )

    def _fake_discover(*_args, **_kwargs):
        return ([{"type": "task", "id": "exec-sync-gap-task"}], [], [])

    monkeypatch.setattr(
        "app.services.brain_repair_execution_service._discover_missing_projection_refs",
        _fake_discover,
    )

    result = _execute(client, proposal["proposal_id"])
    assert result["decision"] == "blocked"
    assert result["reason"] == "blocked_missing_projection_helper"
    assert result["blocked_refs"]


def test_repair_uses_existing_kuzu_helper(client: TestClient) -> None:
    _agent_id(client)
    proposal = _sync_gap_proposal(client)
    kuzu = client.app.state.kuzu
    sqlite = client.app.state.sqlite
    row = sqlite.execute(
        "SELECT * FROM tasks WHERE id = 'exec-sync-gap-task'"
    ).fetchone()
    assert row is not None
    sync_task_to_kuzu(kuzu, row)
    kuzu.execute("MATCH (t:Task {id: 'exec-sync-gap-task'}) DELETE t")

    result = _execute(client, proposal["proposal_id"])
    assert result["decision"] == "execute_repair"
    assert _kuzu_node_exists(kuzu, "Task", "exec-sync-gap-task")


def test_rerun_repair_is_idempotent(client: TestClient) -> None:
    _agent_id(client)
    proposal = _sync_gap_proposal(client)
    proposal_id = proposal["proposal_id"]
    first = _execute(client, proposal_id)
    assert first["decision"] == "execute_repair"
    second = _execute(client, proposal_id)
    assert second["decision"] in {"skip_noop", "blocked", "execute_repair"}
    if second["decision"] == "execute_repair":
        assert len(second["repaired_refs"]) == 0
    if second["decision"] == "blocked":
        assert second["reason"] in {"proposal_not_found", "blocked_missing_projection_helper"}


def test_repair_writes_audit_log(client: TestClient) -> None:
    _agent_id(client)
    proposal = _sync_gap_proposal(client)
    sqlite = client.app.state.sqlite
    before = sqlite.execute(
        "SELECT COUNT(*) AS n FROM audit_log WHERE action = 'brain_repair_execute'"
    ).fetchone()["n"]
    result = _execute(client, proposal["proposal_id"])
    after = sqlite.execute(
        "SELECT COUNT(*) AS n FROM audit_log WHERE action = 'brain_repair_execute'"
    ).fetchone()["n"]
    assert after == before + 1
    row = sqlite.execute(
        """
        SELECT details_json, actor FROM audit_log
        WHERE action = 'brain_repair_execute'
        ORDER BY id DESC LIMIT 1
        """
    ).fetchone()
    details = json.loads(row["details_json"])
    assert row["actor"] == "graph_curator_governance"
    assert details["proposal_id"] == proposal["proposal_id"]
    assert details["decision"] == result["decision"]


def test_repair_writes_no_xp_ledger_rows(client: TestClient) -> None:
    _agent_id(client)
    proposal = _sync_gap_proposal(client)
    sqlite = client.app.state.sqlite
    before = _xp_ledger_count(sqlite)
    _execute(client, proposal["proposal_id"])
    assert _xp_ledger_count(sqlite) == before


def test_repair_does_not_mutate_tasks_except_kuzu_projection(client: TestClient) -> None:
    _agent_id(client)
    proposal = _sync_gap_proposal(client)
    sqlite = client.app.state.sqlite
    before = sqlite.execute("SELECT * FROM tasks ORDER BY id").fetchall()
    _execute(client, proposal["proposal_id"])
    after = sqlite.execute("SELECT * FROM tasks ORDER BY id").fetchall()
    assert [dict(row) for row in before] == [dict(row) for row in after]


def test_repair_does_not_mutate_skills(client: TestClient) -> None:
    _agent_id(client)
    proposal = _sync_gap_proposal(client)
    sqlite = client.app.state.sqlite
    before = sqlite.execute("SELECT id, status FROM skills ORDER BY id").fetchall()
    _execute(client, proposal["proposal_id"])
    after = sqlite.execute("SELECT id, status FROM skills ORDER BY id").fetchall()
    assert [(row["id"], row["status"]) for row in before] == [
        (row["id"], row["status"]) for row in after
    ]


def test_repair_does_not_mutate_unknowns(client: TestClient) -> None:
    _agent_id(client)
    proposal = _sync_gap_proposal(client)
    sqlite = client.app.state.sqlite
    before = sqlite.execute("SELECT id, status FROM unknowns ORDER BY id").fetchall()
    _execute(client, proposal["proposal_id"])
    after = sqlite.execute("SELECT id, status FROM unknowns ORDER BY id").fetchall()
    assert [(row["id"], row["status"]) for row in before] == [
        (row["id"], row["status"]) for row in after
    ]


def test_repair_does_not_mutate_evolution_or_avatar(client: TestClient) -> None:
    _agent_id(client)
    proposal = _sync_gap_proposal(client)
    sqlite = client.app.state.sqlite
    agents_before = sqlite.execute(
        "SELECT id, evolution_stage, level, total_xp FROM agents"
    ).fetchall()
    genomes_before = sqlite.execute("SELECT id FROM avatar_genomes").fetchall()
    images_before = sqlite.execute("SELECT id FROM avatar_images").fetchall()
    _execute(client, proposal["proposal_id"])
    agents_after = sqlite.execute(
        "SELECT id, evolution_stage, level, total_xp FROM agents"
    ).fetchall()
    genomes_after = sqlite.execute("SELECT id FROM avatar_genomes").fetchall()
    images_after = sqlite.execute("SELECT id FROM avatar_images").fetchall()
    assert [dict(row) for row in agents_before] == [dict(row) for row in agents_after]
    assert [row["id"] for row in genomes_before] == [row["id"] for row in genomes_after]
    assert [row["id"] for row in images_before] == [row["id"] for row in images_after]


def test_governance_blocks_when_no_sync_gap(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    payload = build_brain_repair_proposals(sqlite, kuzu, agent_id)
    sync_props = [
        p for p in payload["proposals"] if p["proposal_type"] == EXECUTABLE_PROPOSAL_TYPE
    ]
    if not sync_props:
        proposal = {
            "proposal_type": EXECUTABLE_PROPOSAL_TYPE,
            "source_health_category": "sync_health",
            "affected_refs": [{"type": "graph", "id": "sqlite_kuzu_sync"}],
        }
        decision, _ = evaluate_graph_curator_governance(proposal, sqlite, kuzu, agent_id)
        assert decision == "skip_noop"
        return

    proposal = sync_props[0]
    decision, _ = evaluate_graph_curator_governance(proposal, sqlite, kuzu, agent_id)
    assert decision in {"execute_repair", "skip_noop"}


def test_is_proposal_executable_only_sync_gap() -> None:
    assert is_proposal_executable(EXECUTABLE_PROPOSAL_TYPE)
    assert not is_proposal_executable("review_harmful_moves")


def test_find_proposal_by_id(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    payload = build_brain_repair_proposals(sqlite, kuzu, agent_id)
    if not payload["proposals"]:
        return
    first = payload["proposals"][0]
    found = find_proposal_by_id(sqlite, kuzu, agent_id, first["proposal_id"])
    assert found is not None
    assert found["proposal_id"] == first["proposal_id"]


def test_missing_helper_registry_blocks_task_repair(
    client: TestClient, monkeypatch
) -> None:
    _agent_id(client)
    proposal = _sync_gap_proposal(client)
    trimmed = {k: v for k, v in PROJECTION_SYNC_HELPERS.items() if k != "task"}
    monkeypatch.setattr(
        "app.services.brain_repair_execution_service.PROJECTION_SYNC_HELPERS",
        trimmed,
    )

    def _fake_discover(*_args, **_kwargs):
        return ([{"type": "task", "id": "exec-sync-gap-task"}], [], [])

    monkeypatch.setattr(
        "app.services.brain_repair_execution_service._discover_missing_projection_refs",
        _fake_discover,
    )
    result = _execute(client, proposal["proposal_id"])
    assert result["decision"] == "blocked"
    assert any(
        ref.get("reason") == "blocked_missing_projection_helper"
        for ref in result["blocked_refs"]
    )


def test_proposals_include_execution_status(client: TestClient) -> None:
    _agent_id(client)
    proposal = _sync_gap_proposal(client)
    proposal_id = proposal["proposal_id"]
    payload = _proposals(client)
    sync_item = next(p for p in payload["proposals"] if p["proposal_id"] == proposal_id)
    assert sync_item["execution"]["executable"] is True
    result = _execute(client, proposal_id)
    assert result["decision"] == "execute_repair"
    row = client.app.state.sqlite.execute(
        """
        SELECT details_json FROM audit_log
        WHERE action = 'brain_repair_execute' AND resource = ?
        ORDER BY id DESC LIMIT 1
        """,
        (f"proposal:{proposal_id}",),
    ).fetchone()
    details = json.loads(row["details_json"])
    assert details["repaired_refs"]
