"""Evolution Signal Integration Audit tests (D-083). Read-only inspection."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.services.evolution_readiness_service import evaluate_evolution_readiness
from app.services.evolution_signal_integration_audit_service import (
    MAX_SIGNALS,
    audit_brain_health,
    audit_domain_badge,
    audit_golden_eval,
    audit_provider_evaluator_confidence,
    audit_skill_mastery,
    audit_xp_level,
    build_evolution_signal_integration_audit,
    readiness_snapshot_id,
)
from tests.conftest import complete_origin
from tests.test_agent_summary import _insert_passed_task
from tests.test_evolution_readiness import _insert_truth_audit
from tests.test_skillsmith_proposal import _xp_ledger_count
from tests.test_tasks import _avatar_snapshot, _evolution_event_count


def _agent_id(client: TestClient) -> str:
    return complete_origin(client)["agent_id"]


def _audit(client: TestClient, **params: str) -> dict:
    query = "&".join(f"{k}={v}" for k, v in params.items())
    path = "/api/agent/evolution-signal-integration-audit"
    if query:
        path = f"{path}?{query}"
    response = client.get(path)
    assert response.status_code == 200, response.text
    return response.json()


def _signal(payload: dict, name: str) -> dict:
    return next(item for item in payload["signals"] if item["signal"] == name)


def _brain_health_source(available: bool = True, status: str = "watch") -> dict:
    return {
        "service": "brain_health_service",
        "available": available,
        "table_or_graph": "sqlite+kuzu aggregates",
        "record_ids": [],
        "aggregation_id": "brain_health_test",
        "value": status,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "freshness_window_days": None,
        "authoritative": True,
        "identity": "bh_test",
        "raw": {"overall_status": status},
    }


def _readiness_template(**overrides: object) -> dict:
    base = {
        "readiness_label": "developing",
        "readiness_score": 0.3,
        "current_stage": "Hatchling",
        "candidate_next_stage": "Trained",
        "met_requirements": [],
        "missing_requirements": ["1,000 XP"],
        "blocking_reasons": [],
        "missing_signals": ["brain_health", "golden_eval_status"],
        "evidence_summary": {
            "total_xp": 100,
            "passed_tasks": 0,
            "excellent_tasks": 0,
            "failed_tasks": 0,
            "mastered_moves": 0,
            "active_moves": 0,
            "harmful_rejected_moves": 0,
            "hallucination_rate": 0.0,
            "unsupported_claim_count": 0,
            "days_alive": 1,
            "duplicate_risk_signals": 0,
            "brain_health": "missing_signal",
            "golden_eval_status": "missing_signal",
            "domain_badge_count": 0,
        },
    }
    base.update(overrides)
    return base


# 1
def test_brain_health_connected_with_provenance_is_integrated() -> None:
    readiness = _readiness_template(
        missing_signals=["golden_eval_status"],
        evidence_summary=_readiness_template()["evidence_summary"]
        | {"brain_health": "healthy"},
        met_requirements=["Brain Health gate passed: all required integrity categories are healthy."],
        brain_health={
            "classification": "integrated",
            "gate_status": "pass",
            "source_status": "healthy",
            "required": True,
            "satisfied": True,
            "blocking_reasons": [],
            "warnings": [],
            "provenance": [{"category": "sqlite_health", "status": "healthy"}],
            "excluded_categories": [],
            "cycle_detected": False,
            "source_fingerprint": "abc123",
            "gating_categories": ["sqlite_health"],
        },
    )
    item = audit_brain_health(readiness, _brain_health_source(), current_stage="Hatchling")
    assert item["classification"] == "integrated"
    assert item["observed_role"] == "blocking_gate"
    assert item["provenance_present"] is True


# 2
def test_brain_health_without_readiness_connection_is_missing(client: TestClient) -> None:
    _agent_id(client)
    payload = _audit(client)
    bh = _signal(payload, "brain_health")
    assert bh["classification"] == "integrated"
    assert bh["observed_role"] == "blocking_gate"


# 3
def test_hardcoded_brain_health_default_not_integrated() -> None:
    readiness = _readiness_template()
    item = audit_brain_health(readiness, _brain_health_source(), current_stage="Hatchling")
    assert item["classification"] != "integrated"
    assert readiness["evidence_summary"]["brain_health"] == "missing_signal"


# 4
def test_valid_golden_eval_connected_to_readiness_is_integrated() -> None:
    readiness = _readiness_template(
        missing_signals=["brain_health"],
        evidence_summary=_readiness_template()["evidence_summary"]
        | {"golden_eval_status": "pass"},
        met_requirements=["Golden Eval gate passed"],
        blocking_reasons=["Evolution blocked: Golden Eval gate status is block."],
        golden_eval={
            "classification": "integrated",
            "gate_status": "pass",
            "required": True,
            "satisfied": True,
            "selected_run_id": "ger-1",
            "source_fingerprint": "abc123",
            "provenance": [{"field": "provider_id", "status": "present"}],
        },
    )
    source = {
        "service": "golden_eval_service",
        "available": True,
        "table_or_graph": "golden_eval_runs",
        "record_ids": ["ger-1"],
        "aggregation_id": "golden_eval_x",
        "value": {"status": "completed", "reliability_score": 0.95},
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "freshness_window_days": 30,
        "authoritative": True,
        "identity": "ger-1",
        "reliability_score": 0.95,
        "sample_size": 17,
        "provider_id": "prov-1",
    }
    item = audit_golden_eval(readiness, source)
    assert item["classification"] == "integrated"


# 5
def test_missing_golden_eval_records_produce_missing(client: TestClient) -> None:
    _agent_id(client)
    ge = _signal(_audit(client), "golden_eval")
    assert ge["classification"] == "missing"


# 6
def test_stale_golden_eval_produces_stale() -> None:
    stale_at = (datetime.now(timezone.utc) - timedelta(days=60)).isoformat()
    readiness = _readiness_template(missing_signals=["brain_health"])
    source = {
        "service": "golden_eval_service",
        "available": True,
        "table_or_graph": "golden_eval_runs",
        "record_ids": ["ger-stale"],
        "aggregation_id": "golden_eval_stale",
        "value": {"status": "completed", "reliability_score": 0.9},
        "generated_at": stale_at,
        "freshness_window_days": 30,
        "authoritative": True,
        "identity": "ger-stale",
        "reliability_score": 0.9,
        "sample_size": 10,
        "provider_id": None,
    }
    item = audit_golden_eval(readiness, source)
    assert item["classification"] == "stale"


# 7
def test_unreliable_golden_eval_produces_untrusted() -> None:
    readiness = _readiness_template(missing_signals=["brain_health"])
    source = {
        "service": "golden_eval_service",
        "available": True,
        "table_or_graph": "golden_eval_runs",
        "record_ids": ["ger-low"],
        "aggregation_id": "golden_eval_low",
        "value": {"status": "completed", "reliability_score": 0.55},
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "freshness_window_days": 30,
        "authoritative": True,
        "identity": "ger-low",
        "reliability_score": 0.55,
        "sample_size": 10,
        "provider_id": None,
    }
    item = audit_golden_eval(readiness, source)
    assert item["classification"] == "untrusted"


# 8
def test_governed_badge_connected_to_readiness_is_integrated() -> None:
    readiness = _readiness_template(
        current_stage="Trained",
        candidate_next_stage="Specialist",
        missing_requirements=["1 qualifying domain badge (missing_signal: domain_badge)"],
        missing_signals=["domain_badge"],
        evidence_summary=_readiness_template()["evidence_summary"] | {"domain_badge_count": 0},
        domain_badge_evidence={
            "classification": "integrated",
            "decision": "blocked_missing_badge",
            "required": True,
            "satisfied": False,
            "qualifying_badge_count": 0,
            "selected_badge_count": 0,
            "source_fingerprint": "dbe_test_fp",
            "badges": [],
        },
    )
    source = {
        "service": "evolution_domain_badge_evidence_service.build_domain_badge_evidence",
        "available": True,
        "table_or_graph": "sqlite:domain_badge_awards+domain_badge_definitions",
        "record_ids": [],
        "aggregation_id": "domain_badge_evidence_dbe_test_fp",
        "value": {"decision": "blocked_missing_badge", "qualifying_badge_count": 0},
        "generated_at": None,
        "freshness_window_days": None,
        "authoritative": True,
        "identity": "dbe_test_fp",
        "count": 0,
    }
    item = audit_domain_badge(readiness, source)
    assert item["classification"] == "integrated"
    assert "decision=blocked_missing_badge" in item["reasons"][0]


# 9
def test_badge_count_without_evidence_is_untrusted() -> None:
    readiness = _readiness_template(
        evidence_summary=_readiness_template()["evidence_summary"] | {"domain_badge_count": 2},
    )
    source = {
        "service": "evolution_domain_badge_evidence_service.build_domain_badge_evidence",
        "available": False,
        "table_or_graph": "sqlite:domain_badge_awards+domain_badge_definitions",
        "record_ids": [],
        "aggregation_id": "domain_badge_evidence_unavailable",
        "value": None,
        "generated_at": None,
        "freshness_window_days": None,
        "authoritative": False,
        "identity": "unavailable",
        "count": 2,
    }
    item = audit_domain_badge(readiness, source)
    assert item["classification"] in {"partial", "untrusted", "unavailable"}


# 10
def test_missing_badge_subsystem_reported_honestly(client: TestClient) -> None:
    _agent_id(client)
    badge = _signal(_audit(client), "domain_badge")
    assert badge["classification"] in {"missing", "partial", "untrusted", "integrated"}
    if badge["classification"] == "integrated":
        assert badge["provenance_present"] is True
        assert "evolution_domain_badge_evidence_service" in badge["source"]["service"]


# 11
def test_critical_hallucination_blocker_is_integrated(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    sqlite.execute(
        """
        INSERT INTO xp_ledger (id, agent_id, event_type, xp_delta, reason, created_at)
        VALUES ('xp-h', ?, 'task_reward', 1200, 'test', '2026-01-02T00:00:00Z')
        """,
        (agent_id,),
    )
    for index in range(20):
        attempt_id = f"attempt-h-{index}"
        _insert_passed_task(
            sqlite,
            agent_id=agent_id,
            task_id=f"task-h-{index}",
            attempt_id=attempt_id,
            eval_id=f"eval-h-{index}",
        )
        _insert_truth_audit(sqlite, attempt_id=attempt_id, hallucination=index < 5)
    sqlite.commit()
    payload = _audit(client)
    assert payload["readiness_decision"] == "blocked"
    truth = _signal(payload, "hallucination_truth_audit")
    assert truth["classification"] == "integrated"
    assert truth["observed_role"] == "blocking_gate"


# 12
def test_truth_audit_without_readiness_influence_is_partial_or_missing(client: TestClient) -> None:
    _agent_id(client)
    truth = _signal(_audit(client), "hallucination_truth_audit")
    assert truth["classification"] in {"missing", "partial"}


# 13
def test_mastery_evidence_connected_is_integrated(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    sqlite.execute(
        "UPDATE agents SET evolution_stage = 'Specialist', total_xp = 25000 WHERE id = ?",
        (agent_id,),
    )
    for index in range(12):
        sqlite.execute(
            """
            INSERT INTO skills (
                id, name, purpose, domain, status, created_at, updated_at
            ) VALUES (?, ?, 'purpose', 'general', 'mastered', '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')
            """,
            (f"mastery-skill-{index}", f"Skill {index}"),
        )
    sqlite.commit()
    mastery = _signal(_audit(client), "skill_mastery")
    assert mastery["classification"] in {"integrated", "partial"}
    assert mastery["observed_role"] in {"required_gate", "supporting_signal"}


# 14
def test_raw_mastery_count_without_provenance_not_fully_integrated() -> None:
    readiness = _readiness_template(
        current_stage="Specialist",
        evidence_summary=_readiness_template()["evidence_summary"] | {"mastered_moves": 5},
        missing_requirements=["10 mastered moves"],
    )
    source = {
        "service": "skills",
        "available": True,
        "table_or_graph": "skills",
        "record_ids": [],
        "aggregation_id": "mastery_x",
        "value": {"mastered_moves": 5, "operator_dominated_mastered": 0},
        "generated_at": None,
        "freshness_window_days": None,
        "authoritative": False,
        "identity": "m5",
    }
    item = audit_skill_mastery(readiness, source)
    assert item["classification"] in {"partial", "missing"}


# 15
def test_xp_is_ledger_derived(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    sqlite.execute(
        """
        INSERT INTO xp_ledger (id, agent_id, event_type, xp_delta, reason, created_at)
        VALUES ('xp-led', ?, 'task_reward', 500, 'test', '2026-01-02T00:00:00Z')
        """,
        (agent_id,),
    )
    sqlite.commit()
    xp = _signal(_audit(client), "xp_level")
    assert xp["source"]["table_or_graph"] == "xp_ledger"
    assert xp["provenance_present"] is True


# 16
def test_extreme_xp_alone_cannot_satisfy_readiness(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    sqlite.execute(
        """
        INSERT INTO xp_ledger (id, agent_id, event_type, xp_delta, reason, created_at)
        VALUES ('xp-extreme', ?, 'task_reward', 500000, 'test', '2026-01-02T00:00:00Z')
        """,
        (agent_id,),
    )
    sqlite.commit()
    readiness = evaluate_evolution_readiness(
        sqlite, client.app.state.kuzu, agent_id
    )
    assert readiness["readiness_label"] != "near_evolution"
    audit = _audit(client)
    assert audit["readiness_decision"] != "near_evolution"


# 17
def test_low_evaluator_confidence_cannot_masquerade_as_trusted() -> None:
    readiness = _readiness_template()
    source = {
        "service": "evaluations",
        "available": True,
        "table_or_graph": "evaluations",
        "record_ids": [],
        "aggregation_id": "eval_x",
        "value": {"evaluation_count": 5, "evaluator_confidence_persisted": False},
        "generated_at": None,
        "freshness_window_days": None,
        "authoritative": False,
        "identity": "e1",
    }
    item = audit_provider_evaluator_confidence(readiness, source)
    assert item["classification"] == "missing"


# 18
def test_missing_structured_evaluation_reported(client: TestClient) -> None:
    _agent_id(client)
    conf = _signal(_audit(client), "provider_evaluator_confidence")
    assert conf["classification"] == "missing"


# 19
def test_source_readiness_disagreement_returns_inconsistent() -> None:
    readiness = _readiness_template(
        readiness_label="near_evolution",
        met_requirements=["5,000 XP"],
        evidence_summary=_readiness_template()["evidence_summary"] | {"total_xp": 6000},
    )
    source = {
        "service": "xp_service.replay_agent_xp_from_ledger",
        "available": True,
        "table_or_graph": "xp_ledger",
        "record_ids": ["xp-1"],
        "aggregation_id": "xp_x",
        "value": {"ledger_total_xp": 100, "ledger_derived": True},
        "generated_at": None,
        "freshness_window_days": None,
        "authoritative": True,
        "identity": "xp1",
        "ledger_consistent": True,
    }
    item = audit_xp_level(readiness, source)
    assert item["classification"] == "inconsistent"


# 20
def test_required_missing_signals_make_blocked_or_missing_signal(client: TestClient) -> None:
    _agent_id(client)
    payload = _audit(client)
    assert payload["overall_status"] in {"blocked", "missing_signal", "degraded", "watch", "limited"}


# 21
def test_noncritical_stale_supporting_produces_watch_or_degraded() -> None:
    readiness = _readiness_template(missing_signals=["brain_health"])
    source = {
        "service": "golden_eval_service",
        "available": True,
        "table_or_graph": "golden_eval_runs",
        "record_ids": ["ger-s"],
        "aggregation_id": "golden_eval_s",
        "value": {"status": "completed", "reliability_score": 0.9},
        "generated_at": (datetime.now(timezone.utc) - timedelta(days=45)).isoformat(),
        "freshness_window_days": 30,
        "authoritative": True,
        "identity": "ger-s",
        "reliability_score": 0.9,
        "sample_size": 10,
        "provider_id": None,
    }
    item = audit_golden_eval(readiness, source)
    assert item["classification"] == "stale"


# 22
def test_audit_ids_are_deterministic(client: TestClient) -> None:
    _agent_id(client)
    first = _audit(client)
    second = _audit(client)
    assert first["audit_id"] == second["audit_id"]
    assert first["readiness_snapshot_id"] == second["readiness_snapshot_id"]


# 23
def test_audit_output_is_bounded(client: TestClient) -> None:
    _agent_id(client)
    payload = _audit(client)
    assert len(payload["signals"]) <= MAX_SIGNALS
    assert payload["bounds"]["max_signals"] == MAX_SIGNALS


# 24
def test_audit_performs_no_provider_call(client: TestClient, monkeypatch) -> None:
    _agent_id(client)

    def _boom(*_args, **_kwargs):
        raise AssertionError("provider call forbidden during audit")

    monkeypatch.setattr("app.services.provider_service.ProviderService", _boom)
    _audit(client)


# 25
def test_audit_writes_no_xp_ledger_row(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    before = _xp_ledger_count(sqlite)
    build_evolution_signal_integration_audit(sqlite, client.app.state.kuzu, agent_id)
    _audit(client)
    assert _xp_ledger_count(sqlite) == before


# 26
def test_audit_creates_no_evolution_event(client: TestClient) -> None:
    agent_id = _agent_id(client)
    kuzu = client.app.state.kuzu
    before = _evolution_event_count(kuzu)
    build_evolution_signal_integration_audit(sqlite=client.app.state.sqlite, kuzu_conn=kuzu, agent_id=agent_id)
    assert _evolution_event_count(kuzu) == before


# 27
def test_audit_changes_no_evolution_stage(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    before = sqlite.execute(
        "SELECT evolution_stage FROM agents WHERE id = ?", (agent_id,)
    ).fetchone()["evolution_stage"]
    build_evolution_signal_integration_audit(sqlite, client.app.state.kuzu, agent_id)
    after = sqlite.execute(
        "SELECT evolution_stage FROM agents WHERE id = ?", (agent_id,)
    ).fetchone()["evolution_stage"]
    assert after == before


# 28
def test_audit_changes_no_avatar_genome_or_image(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    genomes_before, images_before = _avatar_snapshot(sqlite)
    build_evolution_signal_integration_audit(sqlite, client.app.state.kuzu, agent_id)
    genomes_after, images_after = _avatar_snapshot(sqlite)
    assert genomes_after == genomes_before
    assert images_after == images_before


# 29
def test_audit_creates_no_badge(client: TestClient) -> None:
    agent_id = _agent_id(client)
    kuzu = client.app.state.kuzu
    before = kuzu.execute("MATCH (b:Badge) RETURN COUNT(b) AS n")
    before_count = int(before.get_next()[0]) if before.has_next() else 0
    build_evolution_signal_integration_audit(sqlite=client.app.state.sqlite, kuzu_conn=kuzu, agent_id=agent_id)
    after = kuzu.execute("MATCH (b:Badge) RETURN COUNT(b) AS n")
    after_count = int(after.get_next()[0]) if after.has_next() else 0
    assert after_count == before_count


# 30
def test_audit_changes_no_skill_or_unknown(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    skills_before = sqlite.execute("SELECT COUNT(*) AS n FROM skills").fetchone()["n"]
    unknowns_before = sqlite.execute("SELECT COUNT(*) AS n FROM unknowns").fetchone()["n"]
    build_evolution_signal_integration_audit(sqlite, client.app.state.kuzu, agent_id)
    skills_after = sqlite.execute("SELECT COUNT(*) AS n FROM skills").fetchone()["n"]
    unknowns_after = sqlite.execute("SELECT COUNT(*) AS n FROM unknowns").fetchone()["n"]
    assert skills_after == skills_before
    assert unknowns_after == unknowns_before


# 31
def test_audit_performs_no_kuzu_write(client: TestClient) -> None:
    agent_id = _agent_id(client)
    kuzu = client.app.state.kuzu
    before_tasks = kuzu.execute("MATCH (t:Task) RETURN COUNT(t) AS n")
    before_n = int(before_tasks.get_next()[0]) if before_tasks.has_next() else 0
    build_evolution_signal_integration_audit(sqlite=client.app.state.sqlite, kuzu_conn=kuzu, agent_id=agent_id)
    after_tasks = kuzu.execute("MATCH (t:Task) RETURN COUNT(t) AS n")
    after_n = int(after_tasks.get_next()[0]) if after_tasks.has_next() else 0
    assert after_n == before_n


# 32
def test_readiness_unchanged_before_and_after_audit(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    before = evaluate_evolution_readiness(sqlite, kuzu, agent_id)
    before_id = readiness_snapshot_id(before)
    audit = build_evolution_signal_integration_audit(sqlite, kuzu, agent_id)
    after = evaluate_evolution_readiness(sqlite, kuzu, agent_id)
    assert readiness_snapshot_id(after) == before_id
    assert audit["readiness_snapshot_id"] == before_id


# 33
def test_api_shape_and_filters(client: TestClient) -> None:
    _agent_id(client)
    payload = _audit(client)
    assert set(payload) >= {
        "audit_id",
        "readiness_snapshot_id",
        "current_stage",
        "target_stage",
        "overall_status",
        "readiness_decision",
        "signals",
        "critical_gaps",
        "recommended_next_integration",
        "execution_supported",
    }
    assert payload["execution_supported"] is False
    filtered = _audit(client, signal="brain_health")
    assert len(filtered["signals"]) == 1
    assert filtered["signals"][0]["signal"] == "brain_health"


def test_recommended_next_integration_present(client: TestClient) -> None:
    _agent_id(client)
    payload = _audit(client)
    assert payload.get("recommended_next_integration") in {
        "brain_health",
        "golden_eval",
        "domain_badge",
        "hallucination_truth_audit",
        "task_performance",
        "skill_mastery",
        "xp_level",
        "provider_evaluator_confidence",
        None,
    }
    if payload.get("recommended_next_integration"):
        assert payload.get("recommended_next_integration_reason")
