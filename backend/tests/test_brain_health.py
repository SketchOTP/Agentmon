"""Brain Health read-only readiness tests (D-073)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.services.brain_health_service import build_brain_health
from tests.conftest import complete_origin
from tests.test_skillsmith_proposal import _xp_ledger_count


def _agent_id(client: TestClient) -> str:
    origin = complete_origin(client)
    return origin["agent_id"]


def _brain_health(client: TestClient) -> dict:
    response = client.get("/api/agent/brain-health")
    assert response.status_code == 200, response.text
    return response.json()


def test_brain_health_returns_overall_status(client: TestClient) -> None:
    _agent_id(client)
    payload = _brain_health(client)
    assert payload["overall_status"] in {"healthy", "watch", "degraded", "blocked"}
    assert "inspection_note" in payload


def test_brain_health_sqlite_ledger_metrics_present(client: TestClient) -> None:
    _agent_id(client)
    sqlite = client.app.state.sqlite
    payload = _brain_health(client)
    sqlite_health = payload["sqlite_health"]
    assert sqlite_health["xp_ledger_event_count"]["value"] == _xp_ledger_count(sqlite)
    assert isinstance(sqlite_health["recent_xp_event_count"]["value"], int)
    assert isinstance(sqlite_health["append_only_trigger_present"]["value"], bool)
    assert isinstance(sqlite_health["orphan_task_attempt_count"]["value"], int)
    assert isinstance(sqlite_health["tasks_without_attempts_count"]["value"], int)
    assert isinstance(sqlite_health["attempts_without_evaluation_count"]["value"], int)
    assert isinstance(sqlite_health["attempts_without_truth_audit_count"]["value"], int)
    assert sqlite_health["agent_growth_projection_available"]["value"] is True


def test_brain_health_skill_metrics_present(client: TestClient) -> None:
    _agent_id(client)
    payload = _brain_health(client)
    skill = payload["skill_health"]
    for key in (
        "total_moves",
        "proposed_count",
        "probation_count",
        "active_count",
        "mastered_count",
        "rejected_count",
        "harmful_count",
        "high_irrelevant_usage_count",
        "duplicate_risk_count",
        "stale_or_dormant_count",
    ):
        assert key in skill
        assert isinstance(skill[key]["value"], int)


def test_brain_health_unknown_knowledge_metrics_present(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    from tests.test_agent_summary import _insert_passed_task

    _insert_passed_task(
        sqlite,
        agent_id=agent_id,
        task_id="bh-task-1",
        attempt_id="bh-attempt-1",
        eval_id="bh-eval-1",
    )
    sqlite.execute(
        """
        INSERT INTO unknowns (
            id, task_id, description, unknown_type, priority, status,
            researchable, skill_candidate, created_at, updated_at
        ) VALUES (
            'bh-unknown-1', 'bh-task-1', 'test unknown', 'fact', 'normal', 'queued',
            1, 0, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z'
        )
        """
    )
    sqlite.commit()

    payload = _brain_health(client)
    unknown = payload["unknown_health"]
    assert unknown["open_unknown_count"]["value"] >= 1
    assert isinstance(unknown["resolved_unknown_count"]["value"], int)
    assert isinstance(unknown["research_pending_count"]["value"], int)
    assert "knowledge_claim_count" in unknown
    _ = agent_id


def test_brain_health_missing_signals_not_fabricated(client: TestClient) -> None:
    _agent_id(client)
    payload = _brain_health(client)
    assert "conflict_count" in payload["missing_signals"]
    assert payload["unknown_health"]["conflict_count"]["status"] == "missing_signal"
    assert payload["unknown_health"]["conflict_count"]["value"] is None
    assert payload["embedding_health"]["stale_embedding_count"]["status"] == "missing_signal"
    assert payload["embedding_health"]["failed_embedding_count"]["status"] == "missing_signal"


def test_brain_health_kuzu_limited_mode_honest(client: TestClient) -> None:
    _agent_id(client)
    payload = _brain_health(client)
    kuzu_health = payload["kuzu_health"]
    assert "kuzu_available" in kuzu_health
    if kuzu_health["kuzu_available"]["value"] is False:
        assert kuzu_health["agent_node_present"]["status"] == "limited"
    else:
        assert isinstance(kuzu_health["agent_node_present"]["value"], bool)


def test_brain_health_is_bounded(client: TestClient) -> None:
    _agent_id(client)
    payload = _brain_health(client)
    assert payload["bounds"]["recent_days"] == 7
    assert payload["bounds"]["max_kuzu_count_cap"] == 10_000
    assert len(payload["key_risks"]) <= 15


def test_brain_health_writes_no_xp_ledger_rows(client: TestClient) -> None:
    _agent_id(client)
    sqlite = client.app.state.sqlite
    before = _xp_ledger_count(sqlite)
    assert _brain_health(client)
    assert _xp_ledger_count(sqlite) == before


def test_brain_health_does_not_mutate_moves(client: TestClient) -> None:
    _agent_id(client)
    sqlite = client.app.state.sqlite
    before = sqlite.execute("SELECT id, status FROM skills ORDER BY id").fetchall()
    assert _brain_health(client)
    after = sqlite.execute("SELECT id, status FROM skills ORDER BY id").fetchall()
    assert [(row["id"], row["status"]) for row in before] == [
        (row["id"], row["status"]) for row in after
    ]


def test_brain_health_does_not_mutate_unknowns(client: TestClient) -> None:
    _agent_id(client)
    sqlite = client.app.state.sqlite
    before = sqlite.execute("SELECT id, status FROM unknowns ORDER BY id").fetchall()
    assert _brain_health(client)
    after = sqlite.execute("SELECT id, status FROM unknowns ORDER BY id").fetchall()
    assert [(row["id"], row["status"]) for row in before] == [
        (row["id"], row["status"]) for row in after
    ]


def test_brain_health_does_not_mutate_evolution_or_avatar(client: TestClient) -> None:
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

    assert _brain_health(client)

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


def test_build_brain_health_service_direct(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    payload = build_brain_health(sqlite, kuzu, agent_id)
    assert payload["overall_status"] in {"healthy", "watch", "degraded", "blocked"}
    assert payload["sqlite_health"]["xp_ledger_event_count"]["value"] >= 0
