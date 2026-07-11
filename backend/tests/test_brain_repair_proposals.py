"""Brain Repair Proposal read-only tests (D-074)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.services.brain_repair_proposal_service import (
    MAX_PROPOSALS,
    _proposal_id,
    build_brain_repair_proposals,
)
from tests.conftest import complete_origin
from tests.test_skillsmith_proposal import _xp_ledger_count


def _agent_id(client: TestClient) -> str:
    origin = complete_origin(client)
    return origin["agent_id"]


def _proposals(client: TestClient) -> dict:
    response = client.get("/api/agent/brain-repair-proposals")
    assert response.status_code == 200, response.text
    return response.json()


def test_healthy_brain_yields_low_priority_proposals(client: TestClient) -> None:
    _agent_id(client)
    payload = _proposals(client)
    assert payload["overall_status"] in {"healthy", "watch", "degraded", "blocked"}
    for proposal in payload["proposals"]:
        assert proposal["severity"] in {"low", "medium", "high", "blocked"}
        assert proposal["status"] == "proposed"


def test_sqlite_kuzu_sync_warning_yields_sync_proposal(client: TestClient) -> None:
    _agent_id(client)
    sqlite = client.app.state.sqlite
    sqlite.execute(
        """
        INSERT INTO tasks (
            id, user_prompt, task_type, difficulty, domain, status, high_risk_domain
        ) VALUES ('sync-gap-task', 'sync gap task', 'battle', 'normal', 'general', 'completed', 0)
        """
    )
    sqlite.commit()

    payload = _proposals(client)
    types = {p["proposal_type"] for p in payload["proposals"]}
    assert "repair_sqlite_kuzu_sync_gap" in types


def test_missing_evaluation_coverage_yields_investigation_proposal(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    sqlite.execute(
        """
        INSERT INTO tasks (
            id, user_prompt, task_type, difficulty, domain, status, high_risk_domain
        ) VALUES ('eval-gap-task', 'task', 'battle', 'normal', 'general', 'completed', 0)
        """
    )
    sqlite.execute(
        """
        INSERT INTO task_attempts (
            id, task_id, agent_id, output, status, created_at
        ) VALUES ('eval-gap-attempt', 'eval-gap-task', ?, 'output', 'completed', '2026-01-01T00:00:00Z')
        """,
        (agent_id,),
    )
    sqlite.commit()

    payload = _proposals(client)
    types = {p["proposal_type"] for p in payload["proposals"]}
    assert "investigate_missing_evaluations" in types


def test_missing_truth_audit_coverage_yields_investigation_proposal(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    from tests.test_agent_summary import _insert_passed_task

    _insert_passed_task(
        sqlite,
        agent_id=agent_id,
        task_id="truth-gap-task",
        attempt_id="truth-gap-attempt",
        eval_id="truth-gap-eval",
    )
    sqlite.execute("DELETE FROM truth_audits WHERE task_attempt_id = 'truth-gap-attempt'")
    sqlite.commit()

    payload = _proposals(client)
    types = {p["proposal_type"] for p in payload["proposals"]}
    assert "investigate_missing_truth_audits" in types


def test_harmful_moves_yield_review_proposal(client: TestClient) -> None:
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
            'brp-harmful-1', 'Harmful Move', 'test', 'general', 'rejected', 'untrusted', '',
            '{}', '{}', '', 0, 0, 0, 2, 0, 0, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z'
        )
        """
    )
    sqlite.commit()

    payload = _proposals(client)
    harmful = [p for p in payload["proposals"] if p["proposal_type"] == "review_harmful_moves"]
    assert len(harmful) == 1
    assert "harmful" in harmful[0]["summary"].lower()
    assert harmful[0]["requires_governance_service"] is True


def test_high_irrelevant_moves_yield_review_proposal(client: TestClient) -> None:
    from tests.test_move_mastery_readiness import _create_active_skill, _seed_active_usage

    skill_id = _create_active_skill(client, name="Irrelevant Move")
    sqlite = client.app.state.sqlite
    _seed_active_usage(
        sqlite,
        skill_id,
        usage_count=6,
        helped_count=1,
        irrelevant_count=5,
    )

    payload = _proposals(client)
    types = {p["proposal_type"] for p in payload["proposals"]}
    assert "review_high_irrelevant_moves" in types


def test_missing_embedding_signal_yields_investigation_not_repair(client: TestClient) -> None:
    _agent_id(client)
    payload = _proposals(client)
    embedding = [
        p for p in payload["proposals"] if p["proposal_type"] == "review_embedding_missing_signal"
    ]
    assert embedding
    for proposal in embedding:
        assert "investig" in proposal["recommended_action"].lower()
        assert "reindex" not in proposal["recommended_action"].lower()
        assert "fixed" not in proposal["summary"].lower()


def test_limited_kuzu_signal_yields_investigation_proposal(client: TestClient, monkeypatch) -> None:
    _agent_id(client)

    def _fail_kuzu(*_args, **_kwargs):
        return {
            "status": "degraded",
            "kuzu_available": {"value": False, "status": "degraded", "reason": "Kuzu query failed"},
            "agent_node_present": {"value": None, "status": "limited", "reason": "Kuzu unavailable"},
            "recent_task_nodes_count": {"value": None, "status": "limited", "reason": "Kuzu unavailable"},
            "recent_xp_nodes_count": {"value": None, "status": "limited", "reason": "Kuzu unavailable"},
            "task_attempt_nodes_count": {"value": None, "status": "limited", "reason": "Kuzu unavailable"},
            "known_sync_warnings": ["Kuzu unavailable"],
            "sqlite_kuzu_task_count_delta": {"value": None, "status": "limited", "reason": "Kuzu unavailable"},
            "sqlite_kuzu_xp_count_delta": {"value": None, "status": "limited", "reason": "Kuzu unavailable"},
        }, []

    from app.services import brain_health_service

    monkeypatch.setattr(brain_health_service, "_build_kuzu_health", lambda *_a, **_k: _fail_kuzu())

    payload = _proposals(client)
    types = {p["proposal_type"] for p in payload["proposals"]}
    assert "review_kuzu_limited_signal" in types


def test_proposal_ids_are_deterministic() -> None:
    refs = [{"type": "skill", "id": "move-1"}]
    first = _proposal_id("review_harmful_moves", "harmful_count", refs)
    second = _proposal_id("review_harmful_moves", "harmful_count", refs)
    assert first == second
    assert first.startswith("brp_")


def test_duplicate_source_signals_do_not_create_duplicate_proposals(client: TestClient) -> None:
    _agent_id(client)
    payload = _proposals(client)
    ids = [p["proposal_id"] for p in payload["proposals"]]
    assert len(ids) == len(set(ids))


def test_proposal_list_is_bounded(client: TestClient) -> None:
    _agent_id(client)
    payload = _proposals(client)
    assert len(payload["proposals"]) <= MAX_PROPOSALS
    assert payload["bounds"]["max_proposals"] == MAX_PROPOSALS


def test_endpoint_writes_no_xp_ledger_rows(client: TestClient) -> None:
    _agent_id(client)
    sqlite = client.app.state.sqlite
    before = _xp_ledger_count(sqlite)
    assert _proposals(client)
    assert _xp_ledger_count(sqlite) == before


def test_endpoint_does_not_mutate_moves(client: TestClient) -> None:
    _agent_id(client)
    sqlite = client.app.state.sqlite
    before = sqlite.execute("SELECT id, status FROM skills ORDER BY id").fetchall()
    assert _proposals(client)
    after = sqlite.execute("SELECT id, status FROM skills ORDER BY id").fetchall()
    assert [(row["id"], row["status"]) for row in before] == [
        (row["id"], row["status"]) for row in after
    ]


def test_endpoint_does_not_mutate_unknowns(client: TestClient) -> None:
    _agent_id(client)
    sqlite = client.app.state.sqlite
    before = sqlite.execute("SELECT id, status FROM unknowns ORDER BY id").fetchall()
    assert _proposals(client)
    after = sqlite.execute("SELECT id, status FROM unknowns ORDER BY id").fetchall()
    assert [(row["id"], row["status"]) for row in before] == [
        (row["id"], row["status"]) for row in after
    ]


def test_endpoint_does_not_mutate_evolution_or_avatar(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    before_stage = sqlite.execute(
        "SELECT evolution_stage, current_avatar_genome_id FROM agents WHERE id = ?",
        (agent_id,),
    ).fetchone()
    events_before = kuzu.execute("MATCH (e:EvolutionEvent) RETURN COUNT(e) AS n").get_next()[0]
    genomes_before = sqlite.execute("SELECT COUNT(*) AS n FROM avatar_genomes").fetchone()[0]
    images_before = sqlite.execute("SELECT COUNT(*) AS n FROM avatar_images").fetchone()[0]

    assert _proposals(client)

    after_stage = sqlite.execute(
        "SELECT evolution_stage, current_avatar_genome_id FROM agents WHERE id = ?",
        (agent_id,),
    ).fetchone()
    events_after = kuzu.execute("MATCH (e:EvolutionEvent) RETURN COUNT(e) AS n").get_next()[0]
    genomes_after = sqlite.execute("SELECT COUNT(*) AS n FROM avatar_genomes").fetchone()[0]
    images_after = sqlite.execute("SELECT COUNT(*) AS n FROM avatar_images").fetchone()[0]

    assert after_stage["evolution_stage"] == before_stage["evolution_stage"]
    assert after_stage["current_avatar_genome_id"] == before_stage["current_avatar_genome_id"]
    assert events_after == events_before
    assert genomes_after == genomes_before
    assert images_after == images_before


def test_build_brain_repair_proposals_service_direct(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    payload = build_brain_repair_proposals(sqlite, kuzu, agent_id)
    assert "proposals" in payload
    assert payload["inspection_note"].startswith("Read-only")
