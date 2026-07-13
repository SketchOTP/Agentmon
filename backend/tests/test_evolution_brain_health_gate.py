"""Evolution Brain Health gate and readiness integration tests (D-084)."""

from __future__ import annotations

import json
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from app.services import brain_health_service, evolution_readiness_service
from app.services.evolution_brain_health_gate_service import (
    build_evolution_brain_health_gate,
    gate_satisfied_for_stage,
)
from app.services.evolution_readiness_service import evaluate_evolution_readiness
from app.services.evolution_signal_integration_audit_service import audit_brain_health
from tests.conftest import complete_origin
from tests.test_agent_summary import _insert_passed_task
from tests.test_evolution_readiness import _insert_truth_audit
from tests.test_skillsmith_proposal import _xp_ledger_count
from tests.test_tasks import _evolution_event_count


def _agent_id(client: TestClient) -> str:
    return complete_origin(client)["agent_id"]


def _readiness(client: TestClient) -> dict:
    response = client.get("/api/agent/evolution-readiness")
    assert response.status_code == 200, response.text
    return response.json()


def _healthy_brain_template() -> dict:
    metric = {"value": 0, "status": "healthy", "reason": None}
    category = {"status": "healthy", "count": metric}
    return {
        "overall_status": "healthy",
        "key_risks": [],
        "missing_signals": [],
        "sqlite_health": {
            "status": "healthy",
            "xp_ledger_event_count": metric,
            "recent_xp_event_count": metric,
            "append_only_trigger_present": {"value": True, "status": "healthy"},
            "orphan_task_attempt_count": metric,
            "tasks_without_attempts_count": metric,
            "attempts_without_evaluation_count": metric,
            "attempts_without_truth_audit_count": metric,
            "agent_growth_projection_available": metric,
        },
        "kuzu_health": {
            "status": "healthy",
            "kuzu_available": metric,
            "agent_node_present": metric,
            "recent_task_nodes_count": metric,
            "recent_xp_nodes_count": metric,
            "task_attempt_nodes_count": metric,
            "known_sync_warnings": [],
            "sqlite_kuzu_task_count_delta": metric,
            "sqlite_kuzu_xp_count_delta": metric,
        },
        "sync_health": {
            "status": "healthy",
            "known_sync_warnings": [],
            "sqlite_kuzu_task_count_delta": metric,
            "sqlite_kuzu_xp_count_delta": metric,
        },
        "skill_health": {
            "status": "healthy",
            "total_moves": metric,
            "proposed_count": metric,
            "probation_count": metric,
            "active_count": metric,
            "mastered_count": metric,
            "rejected_count": metric,
            "harmful_count": metric,
            "high_irrelevant_usage_count": metric,
            "duplicate_risk_count": metric,
            "stale_or_dormant_count": metric,
        },
        "knowledge_health": {
            "status": "healthy",
            "open_unknown_count": metric,
            "resolved_unknown_count": metric,
            "stale_unknown_count": metric,
            "research_pending_count": metric,
            "knowledge_claim_count": metric,
            "conflict_count": metric,
            "missing_signal": [],
        },
        "embedding_health": {
            "status": "healthy",
            "embedding_provider_configured": metric,
            "embedding_provider_status": metric,
            "embedded_node_count": metric,
            "stale_embedding_count": metric,
            "failed_embedding_count": metric,
            "embedding_model_mismatch_detected": metric,
            "missing_signal": [],
        },
        "audit_health": category,
        "learning_health": category,
        "dedupe_link_health": {"status": "healthy", "duplicate_link_count": metric},
        "archive_outcome_health": {"status": "healthy", "archive_execution_count": metric},
    }


def _patch_brain(monkeypatch: pytest.MonkeyPatch, payload: dict) -> None:
    monkeypatch.setattr(brain_health_service, "build_brain_health", lambda *_a, **_k: payload)
    monkeypatch.setattr(
        evolution_readiness_service,
        "build_brain_health",
        lambda *_a, **_k: payload,
    )


# 1
def test_healthy_brain_health_produces_satisfied_gate(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _agent_id(client)
    _patch_brain(monkeypatch, _healthy_brain_template())
    payload = _readiness(client)
    bh = payload["brain_health"]
    assert bh["classification"] == "integrated"
    assert bh["gate_status"] == "pass"
    assert bh["satisfied"] is True
    assert "brain_health" not in payload["missing_signals"]


# 2
def test_watch_brain_health_follows_stage_policy(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _agent_id(client)
    watch = _healthy_brain_template()
    watch["overall_status"] = "watch"
    watch["sqlite_health"]["status"] = "watch"
    _patch_brain(monkeypatch, watch)
    hatchling = _readiness(client)
    assert hatchling["brain_health"]["gate_status"] == "watch"
    assert hatchling["brain_health"]["satisfied"] is True

    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    agent_id = _agent_id(client)
    sqlite.execute(
        "UPDATE agents SET evolution_stage = 'Trained', total_xp = 6000 WHERE id = ?",
        (agent_id,),
    )
    sqlite.commit()
    kuzu.execute(
        "MATCH (a:Agent {id: $id}) SET a.evolution_stage = 'Trained'",
        {"id": agent_id},
    )
    trained = evaluate_evolution_readiness(sqlite, kuzu, agent_id)
    assert trained["brain_health"]["gate_status"] == "watch"
    assert trained["brain_health"]["satisfied"] is False


# 3
def test_degraded_brain_health_blocks_readiness(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _agent_id(client)
    degraded = _healthy_brain_template()
    degraded["overall_status"] = "degraded"
    degraded["embedding_health"]["status"] = "degraded"
    degraded["embedding_health"]["embedding_provider_status"] = {
        "value": "keyword_only",
        "status": "degraded",
        "reason": "offline",
    }
    _patch_brain(monkeypatch, degraded)
    payload = _readiness(client)
    assert payload["brain_health"]["gate_status"] == "block"
    assert payload["brain_health"]["satisfied"] is False
    assert any("Brain Health" in reason for reason in payload["blocking_reasons"])


# 4
def test_blocked_brain_health_blocks_readiness(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _agent_id(client)
    blocked = _healthy_brain_template()
    blocked["overall_status"] = "blocked"
    blocked["sqlite_health"]["status"] = "blocked"
    blocked["sqlite_health"]["append_only_trigger_present"] = {
        "value": False,
        "status": "blocked",
        "reason": "missing triggers",
    }
    _patch_brain(monkeypatch, blocked)
    payload = _readiness(client)
    assert payload["brain_health"]["gate_status"] == "block"
    assert payload["readiness_label"] in {"blocked", "not_ready", "developing"}


# 5
def test_missing_brain_health_blocks_readiness(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _agent_id(client)

    def _fail(*_a: object, **_k: object) -> dict:
        raise RuntimeError("unavailable")

    monkeypatch.setattr(brain_health_service, "build_brain_health", _fail)
    monkeypatch.setattr(evolution_readiness_service, "build_brain_health", _fail)
    payload = _readiness(client)
    assert payload["brain_health"]["gate_status"] == "missing_signal"
    assert payload["brain_health"]["satisfied"] is False
    assert "brain_health" in payload["missing_signals"]


# 6
def test_limited_brain_health_does_not_pass(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _agent_id(client)
    limited = _healthy_brain_template()
    limited["overall_status"] = "limited"
    limited["kuzu_health"]["status"] = "limited"
    _patch_brain(monkeypatch, limited)
    payload = _readiness(client)
    assert payload["brain_health"]["gate_status"] == "limited"
    assert payload["brain_health"]["satisfied"] is False


# 7
def test_placeholder_brain_health_not_accepted(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _agent_id(client)

    def _placeholder(*_a: object, **_k: object) -> dict:
        return {"overall_status": "missing_signal", "missing_signals": ["all"]}

    monkeypatch.setattr(brain_health_service, "build_brain_health", _placeholder)
    monkeypatch.setattr(evolution_readiness_service, "build_brain_health", _placeholder)
    payload = _readiness(client)
    assert payload["evidence_summary"]["brain_health"] == "missing_signal"
    assert payload["brain_health"]["gate_status"] == "missing_signal"


# 8
def test_brain_health_provenance_included(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _agent_id(client)
    _patch_brain(monkeypatch, _healthy_brain_template())
    payload = _readiness(client)
    assert payload["brain_health"]["provenance"]
    assert payload["brain_health"]["source_fingerprint"]


# 9
def test_evolution_derived_categories_excluded(client: TestClient) -> None:
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    agent_id = _agent_id(client)
    health = _healthy_brain_template()
    health["evolution_pipeline"] = {
        "status": "healthy",
        "note": {"value": "evolution_readiness snapshot", "status": "healthy"},
    }
    gate = build_evolution_brain_health_gate(
        sqlite,
        kuzu,
        agent_id,
        current_stage="Hatchling",
        brain_health_snapshot=health,
        allow_rebuild=False,
    )
    excluded = {item["category"] for item in gate["excluded_categories"]}
    assert "evolution_pipeline" in excluded or gate["cycle_detected"]


# 10
def test_dependency_cycle_blocks_readiness(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _agent_id(client)
    cyclic = _healthy_brain_template()
    cyclic["evolution_readiness"] = {
        "status": "healthy",
        "source": {"value": "evolution_governance", "status": "healthy"},
    }
    _patch_brain(monkeypatch, cyclic)
    payload = _readiness(client)
    assert payload["brain_health"]["cycle_detected"] is True
    assert payload["brain_health"]["gate_status"] == "block"


# 11
def test_one_brain_health_snapshot_per_readiness_request(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _agent_id(client)
    calls = {"n": 0}
    template = _healthy_brain_template()

    def _counting(*_a: object, **_k: object) -> dict:
        calls["n"] += 1
        return template

    monkeypatch.setattr(brain_health_service, "build_brain_health", _counting)
    monkeypatch.setattr(evolution_readiness_service, "build_brain_health", _counting)
    _readiness(client)
    assert calls["n"] == 1


# 12
def test_source_fingerprint_is_deterministic(client: TestClient) -> None:
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    agent_id = _agent_id(client)
    health = _healthy_brain_template()
    gate_a = build_evolution_brain_health_gate(
        sqlite, kuzu, agent_id, current_stage="Hatchling", brain_health_snapshot=health, allow_rebuild=False
    )
    gate_b = build_evolution_brain_health_gate(
        sqlite, kuzu, agent_id, current_stage="Hatchling", brain_health_snapshot=health, allow_rebuild=False
    )
    assert gate_a["source_fingerprint"] == gate_b["source_fingerprint"]


# 13
def test_gate_output_is_deterministic(client: TestClient) -> None:
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    agent_id = _agent_id(client)
    health = _healthy_brain_template()
    gate_a = build_evolution_brain_health_gate(
        sqlite, kuzu, agent_id, current_stage="Hatchling", brain_health_snapshot=health, allow_rebuild=False
    )
    gate_b = build_evolution_brain_health_gate(
        sqlite, kuzu, agent_id, current_stage="Hatchling", brain_health_snapshot=health, allow_rebuild=False
    )
    assert gate_a["status"] == gate_b["status"]
    assert gate_a["blocking_reasons"] == gate_b["blocking_reasons"]


# 14
def test_existing_non_brain_blockers_remain(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    _patch_brain(monkeypatch, _healthy_brain_template())
    for index in range(25):
        attempt_id = f"attempt-bh-{index}"
        _insert_passed_task(
            sqlite,
            agent_id=agent_id,
            task_id=f"task-bh-{index}",
            attempt_id=attempt_id,
            eval_id=f"eval-bh-{index}",
        )
        _insert_truth_audit(sqlite, attempt_id=attempt_id, hallucination=True)
    sqlite.commit()
    payload = _readiness(client)
    assert any("hallucination" in reason.lower() for reason in payload["blocking_reasons"])


# 15
def test_healthy_brain_alone_cannot_satisfy_readiness(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _agent_id(client)
    _patch_brain(monkeypatch, _healthy_brain_template())
    payload = _readiness(client)
    assert payload["readiness_label"] != "near_evolution"


# 16
def test_extreme_xp_with_unhealthy_brain_stays_blocked(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    blocked = _healthy_brain_template()
    blocked["overall_status"] = "blocked"
    _patch_brain(monkeypatch, blocked)
    sqlite.execute(
        """
        INSERT INTO xp_ledger (id, agent_id, event_type, xp_delta, reason, created_at)
        VALUES ('xp-bh-block', ?, 'task_reward', 50000, 'test', '2026-01-02T00:00:00Z')
        """,
        (agent_id,),
    )
    sqlite.commit()
    payload = _readiness(client)
    assert payload["brain_health"]["satisfied"] is False
    assert payload["readiness_label"] != "near_evolution"


# 17
def test_mastery_with_unhealthy_brain_stays_blocked(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    blocked = _healthy_brain_template()
    blocked["overall_status"] = "blocked"
    _patch_brain(monkeypatch, blocked)
    for index in range(12):
        sqlite.execute(
            """
            INSERT INTO skills (
                id, name, purpose, domain, status, trust_level, procedure,
                inputs_schema_json, outputs_schema_json, safety_notes,
                pinned, usage_count, success_count, failure_count, success_rate,
                avg_score_delta, created_at, updated_at
            ) VALUES (
                ?, ?, 'p', 'd', 'mastered', 'untrusted', 'proc',
                '{}', '{}', '', 0, 0, 0, 0, 0, 0, 't', 't'
            )
            """,
            (f"skill-bh-{index}", f"Move {index}"),
        )
    sqlite.commit()
    payload = _readiness(client)
    assert payload["brain_health"]["satisfied"] is False


# 18
def test_hallucination_blocker_effective_with_healthy_brain(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    _patch_brain(monkeypatch, _healthy_brain_template())
    for index in range(12):
        attempt_id = f"attempt-hall-{index}"
        _insert_passed_task(
            sqlite,
            agent_id=agent_id,
            task_id=f"task-hall-{index}",
            attempt_id=attempt_id,
            eval_id=f"eval-hall-{index}",
        )
        _insert_truth_audit(sqlite, attempt_id=attempt_id, hallucination=True)
    sqlite.commit()
    payload = _readiness(client)
    assert any("hallucination" in reason.lower() for reason in payload["blocking_reasons"])


# 19
def test_missing_golden_eval_unchanged(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _agent_id(client)
    _patch_brain(monkeypatch, _healthy_brain_template())
    payload = _readiness(client)
    assert payload["golden_eval"]["gate_status"] == "missing_signal"
    assert payload["golden_eval"]["required"] is False


# 20
def test_domain_badge_behavior_unchanged(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    _patch_brain(monkeypatch, _healthy_brain_template())
    sqlite.execute(
        "UPDATE agents SET evolution_stage = 'Trained', total_xp = 6000 WHERE id = ?",
        (agent_id,),
    )
    sqlite.commit()
    payload = _readiness(client)
    assert any("domain badge" in item.lower() for item in payload["missing_requirements"])


# 21
def test_readiness_reasons_explain_brain_health_influence(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _agent_id(client)
    _patch_brain(monkeypatch, _healthy_brain_template())
    payload = _readiness(client)
    combined = " ".join(
        payload["met_requirements"] + payload["blocking_reasons"] + payload["brain_health"]["warnings"]
    ).lower()
    assert "brain health" in combined


# 22
def test_audit_classifies_integrated_when_connected(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _agent_id(client)
    _patch_brain(monkeypatch, _healthy_brain_template())
    readiness = _readiness(client)
    source = {
        "service": "brain_health_service",
        "available": True,
        "table_or_graph": "sqlite+kuzu aggregates",
        "record_ids": [],
        "aggregation_id": "bh",
        "value": "healthy",
        "generated_at": "2026-01-01T00:00:00Z",
        "freshness_window_days": None,
        "authoritative": True,
        "identity": "bh",
        "raw": _healthy_brain_template(),
    }
    item = audit_brain_health(readiness, source, current_stage="Hatchling")
    assert item["classification"] == "integrated"
    assert item["observed_role"] == "blocking_gate"


# 23
def test_audit_partial_when_gate_not_consumed() -> None:
    readiness = {
        "missing_signals": ["brain_health"],
        "blocking_reasons": [],
        "met_requirements": [],
        "evidence_summary": {"brain_health": "missing_signal"},
    }
    source = {"available": True, "raw": _healthy_brain_template()}
    item = audit_brain_health(readiness, source, current_stage="Hatchling")
    assert item["classification"] in {"missing", "partial"}


# 24
def test_readiness_endpoint_creates_no_evolution_event(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _agent_id(client)
    _patch_brain(monkeypatch, _healthy_brain_template())
    kuzu = client.app.state.kuzu
    before = _evolution_event_count(kuzu)
    _readiness(client)
    assert _evolution_event_count(kuzu) == before


# 25
def test_readiness_endpoint_changes_no_evolution_stage(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    _patch_brain(monkeypatch, _healthy_brain_template())
    before = sqlite.execute(
        "SELECT evolution_stage FROM agents WHERE id = ?", (agent_id,)
    ).fetchone()["evolution_stage"]
    _readiness(client)
    after = sqlite.execute(
        "SELECT evolution_stage FROM agents WHERE id = ?", (agent_id,)
    ).fetchone()["evolution_stage"]
    assert after == before


# 26
def test_readiness_endpoint_writes_no_xp(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _agent_id(client)
    _patch_brain(monkeypatch, _healthy_brain_template())
    before = _xp_ledger_count(client.app.state.sqlite)
    _readiness(client)
    assert _xp_ledger_count(client.app.state.sqlite) == before


# 27
def test_readiness_endpoint_changes_no_avatar(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    _patch_brain(monkeypatch, _healthy_brain_template())
    before = sqlite.execute(
        "SELECT evolution_stage, current_avatar_genome_id FROM agents WHERE id = ?",
        (agent_id,),
    ).fetchone()
    _readiness(client)
    after = sqlite.execute(
        "SELECT evolution_stage, current_avatar_genome_id FROM agents WHERE id = ?",
        (agent_id,),
    ).fetchone()
    assert after == before


# 28
def test_readiness_endpoint_changes_no_skills_badges_unknowns(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _agent_id(client)
    sqlite = client.app.state.sqlite
    _patch_brain(monkeypatch, _healthy_brain_template())
    skills_before = sqlite.execute("SELECT COUNT(*) AS n FROM skills").fetchone()["n"]
    unknowns_before = sqlite.execute("SELECT COUNT(*) AS n FROM unknowns").fetchone()["n"]
    _readiness(client)
    assert sqlite.execute("SELECT COUNT(*) AS n FROM skills").fetchone()["n"] == skills_before
    assert sqlite.execute("SELECT COUNT(*) AS n FROM unknowns").fetchone()["n"] == unknowns_before


# 29
def test_brain_health_generation_no_new_kuzu_write(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _agent_id(client)
    _patch_brain(monkeypatch, _healthy_brain_template())
    kuzu = client.app.state.kuzu
    before = kuzu.execute("MATCH (n) RETURN COUNT(n)").get_next()[0]
    _readiness(client)
    after = kuzu.execute("MATCH (n) RETURN COUNT(n)").get_next()[0]
    assert after == before


# 30
def test_stage_watch_policy_table() -> None:
    assert gate_satisfied_for_stage("watch", current_stage="Hatchling") is True
    assert gate_satisfied_for_stage("watch", current_stage="Trained") is False


# Update existing evolution readiness missing-signals test expectations
def test_brain_health_no_longer_hardcoded_missing_signal(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _agent_id(client)
    _patch_brain(monkeypatch, _healthy_brain_template())
    payload = _readiness(client)
    assert "brain_health" not in payload["missing_signals"]
    assert payload["evidence_summary"]["brain_health"] == "healthy"
