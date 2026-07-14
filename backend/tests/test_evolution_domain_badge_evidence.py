"""Domain badge evidence projection tests (D-092)."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.domain_badges.definitions import definition_fingerprint, get_badge_definition
from app.services import brain_health_service, evolution_readiness_service
from app.services.evolution_domain_badge_evidence_service import (
    build_domain_badge_evidence,
    readiness_domain_badge_block,
)
from app.services.evolution_governance_service import review_agent_evolution
from app.services.evolution_readiness_service import evaluate_evolution_readiness
from app.services.evolution_signal_integration_audit_service import (
    audit_domain_badge,
    build_evolution_signal_integration_audit,
)
from tests.conftest import complete_origin
from tests.evolution_pece_helpers import persist_trusted_task_pece, persist_untrusted_task_pece
from tests.test_agent_summary import _insert_passed_task
from tests.test_evolution_brain_health_gate import _healthy_brain_template, _patch_brain
from tests.test_evolution_golden_eval_gate import _insert_golden_run
from tests.test_evolution_readiness import _insert_truth_audit, _patch_healthy_brain
from tests.test_skillsmith_proposal import _xp_ledger_count
from tests.test_tasks import _avatar_snapshot, _evolution_event_count


# --- helpers ---


def _agent_id(client: TestClient) -> str:
    return complete_origin(client)["agent_id"]


def _readiness(client: TestClient) -> dict:
    response = client.get("/api/agent/evolution-readiness")
    assert response.status_code == 200, response.text
    return response.json()


def _review(client: TestClient) -> dict:
    response = client.post("/api/agent/evolution/review")
    assert response.status_code == 200, response.text
    return response.json()


def _evidence(
    client: TestClient,
    agent_id: str,
    *,
    current_stage: str = "Trained",
    target_stage: str = "Specialist",
) -> dict[str, Any]:
    return build_domain_badge_evidence(
        client.app.state.sqlite,
        client.app.state.kuzu,
        agent_id=agent_id,
        current_stage=current_stage,
        target_stage=target_stage,
    )


def _set_stage(
    client: TestClient,
    agent_id: str,
    *,
    stage: str = "Trained",
    total_xp: int = 6000,
) -> None:
    now = datetime.now(UTC).isoformat()
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    sqlite.execute(
        "UPDATE agents SET evolution_stage = ?, total_xp = ?, updated_at = ? WHERE id = ?",
        (stage, total_xp, now, agent_id),
    )
    kuzu.execute(
        "MATCH (a:Agent {id: $id}) SET a.evolution_stage = $stage",
        {"id": agent_id, "stage": stage},
    )


def insert_test_definition(
    sqlite: sqlite3.Connection,
    *,
    badge_id: str = "badge-code",
    badge_version: str = "1",
    minimum_trusted_task_count: int = 0,
    required_task_evidence: int = 0,
    minimum_domain_case_count: int = 1,
    minimum_domain_score: float = 65.0,
    status: str = "active",
) -> None:
    sqlite.execute(
        """
        UPDATE domain_badge_definitions
        SET minimum_trusted_task_count = ?,
            required_task_evidence = ?,
            minimum_domain_case_count = ?,
            minimum_domain_score = ?,
            status = ?
        WHERE badge_id = ? AND badge_version = ?
        """,
        (
            minimum_trusted_task_count,
            required_task_evidence,
            minimum_domain_case_count,
            minimum_domain_score,
            status,
            badge_id,
            badge_version,
        ),
    )


def insert_authoritative_domain_ge_run(
    sqlite: sqlite3.Connection,
    *,
    run_id: str,
    domain: str = "code",
    domain_score: float = 85.0,
    sample_count: int = 2,
    benchmark_passed: int = 1,
    gate_eligible: int = 1,
    authority: str = "authoritative",
    run_kind: str = "legacy",
    status: str = "completed",
    suite_id: str = "core-specialist",
    suite_version: str = "1",
    completed_at: str | None = None,
    persist_pece: bool = True,
    confidence_evidence_id: str | None = None,
) -> tuple[str, str | None]:
    _insert_golden_run(
        sqlite,
        run_id=run_id,
        status=status,
        calibrate=True,
        persist_pece=persist_pece,
        completed_at=completed_at,
    )
    aggregation = {
        "domain_results": {
            domain: {
                "sample_count": sample_count,
                "pass_count": sample_count,
                "domain_score": domain_score,
            }
        }
    }
    sqlite.execute(
        """
        UPDATE golden_eval_runs
        SET suite_id = ?,
            suite_version = ?,
            benchmark_passed = ?,
            gate_eligible = ?,
            authority = ?,
            run_kind = ?,
            aggregation_json = ?
        WHERE id = ?
        """,
        (
            suite_id,
            suite_version,
            benchmark_passed,
            gate_eligible,
            authority,
            run_kind,
            json.dumps(aggregation),
            run_id,
        ),
    )
    row = sqlite.execute(
        "SELECT confidence_evidence_id FROM golden_eval_runs WHERE id = ?",
        (run_id,),
    ).fetchone()
    pece_id = confidence_evidence_id or (
        str(row["confidence_evidence_id"]) if row and row["confidence_evidence_id"] else None
    )
    if pece_id:
        sqlite.execute(
            "UPDATE golden_eval_runs SET confidence_evidence_id = ? WHERE id = ?",
            (pece_id, run_id),
        )
    return run_id, pece_id


def insert_award(
    sqlite: sqlite3.Connection,
    *,
    agent_id: str,
    award_event_id: str,
    badge_id: str = "badge-code",
    badge_version: str = "1",
    domain: str = "code",
    award_source: str = "governed_award",
    operator_action: str = "none",
    golden_eval_run_id: str | None = None,
    confidence_evidence_id: str | None = None,
    definition_fingerprint: str | None = None,
    status: str = "active",
    awarded_at: str | None = None,
    governance_actor: str = "system",
) -> None:
    defn = get_badge_definition(badge_id, badge_version) or {}
    fp = definition_fingerprint or defn.get("content_fingerprint") or ""
    now = awarded_at or datetime.now(UTC).isoformat()
    sqlite.execute(
        """
        INSERT INTO domain_badge_awards (
            award_event_id, agent_id, badge_id, badge_version, domain,
            governance_actor, award_source, operator_action,
            golden_eval_run_id, confidence_evidence_id, definition_fingerprint,
            status, awarded_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            award_event_id,
            agent_id,
            badge_id,
            badge_version,
            domain,
            governance_actor,
            award_source,
            operator_action,
            golden_eval_run_id,
            confidence_evidence_id,
            fp,
            status,
            now,
        ),
    )


def create_kuzu_badge(
    client: TestClient,
    *,
    agent_id: str,
    badge_id: str,
    domain: str = "code",
    earned_at: str | None = None,
) -> None:
    kuzu = client.app.state.kuzu
    when = earned_at or datetime.now(UTC).isoformat()
    kuzu.execute(
        """
        CREATE (b:Badge {
            id: $badge_id,
            name: $name,
            domain: $domain,
            created_at: $created_at
        })
        """,
        {
            "badge_id": badge_id,
            "name": f"Badge {badge_id}",
            "domain": domain,
            "created_at": when,
        },
    )
    kuzu.execute(
        """
        MATCH (a:Agent {id: $agent_id}), (b:Badge {id: $badge_id})
        CREATE (a)-[:AGENT_EARNED_BADGE {earned_at: $earned_at}]->(b)
        """,
        {"agent_id": agent_id, "badge_id": badge_id, "earned_at": when},
    )


def snapshot_mutation_state(client: TestClient, agent_id: str) -> dict[str, Any]:
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    return {
        "badge_awards": sqlite.execute(
            "SELECT COUNT(*) AS n FROM domain_badge_awards"
        ).fetchone()["n"],
        "skills": sqlite.execute("SELECT COUNT(*) AS n FROM skills").fetchone()["n"],
        "unknowns": sqlite.execute("SELECT COUNT(*) AS n FROM unknowns").fetchone()["n"],
        "xp_ledger": _xp_ledger_count(sqlite),
        "evolution_events": _evolution_event_count(kuzu),
        "evolution_stage": sqlite.execute(
            "SELECT evolution_stage FROM agents WHERE id = ?", (agent_id,)
        ).fetchone()["evolution_stage"],
        "avatar": _avatar_snapshot(sqlite),
        "golden_runs": sqlite.execute(
            "SELECT COUNT(*) AS n FROM golden_eval_runs"
        ).fetchone()["n"],
    }


def _seed_qualifying_badge(
    client: TestClient,
    agent_id: str,
    *,
    award_source: str = "governed_award",
    operator_action: str = "none",
    award_event_id: str = "award-qual-1",
    with_kuzu: bool = True,
    run_id: str = "ge-domain-code-1",
) -> tuple[str, str | None]:
    sqlite = client.app.state.sqlite
    insert_test_definition(sqlite)
    ge_id, pece_id = insert_authoritative_domain_ge_run(sqlite, run_id=run_id)
    insert_award(
        sqlite,
        agent_id=agent_id,
        award_event_id=award_event_id,
        award_source=award_source,
        operator_action=operator_action,
        golden_eval_run_id=ge_id,
        confidence_evidence_id=pece_id,
    )
    if with_kuzu:
        create_kuzu_badge(client, agent_id=agent_id, badge_id="badge-code", domain="code")
    _set_stage(client, agent_id)
    sqlite.commit()
    return ge_id, pece_id


# --- classification proofs ---


def test_governed_autonomously_earned_qualifies(client: TestClient) -> None:
    agent_id = _agent_id(client)
    _seed_qualifying_badge(client, agent_id, award_source="autonomously_earned")
    evidence = _evidence(client, agent_id)
    badge = evidence["badges"][0]
    assert badge["classification"] == "autonomously_earned"
    assert badge["qualifies_for_evolution"] is True
    assert evidence["decision"] == "satisfied"


def test_operator_triggered_governed_still_qualifies(client: TestClient) -> None:
    agent_id = _agent_id(client)
    _seed_qualifying_badge(
        client,
        agent_id,
        award_source="governed_award",
        operator_action="none",
    )
    evidence = _evidence(client, agent_id)
    assert evidence["badges"][0]["qualifies_for_evolution"] is True

    sqlite = client.app.state.sqlite
    sqlite.execute(
        """
        UPDATE domain_badge_awards
        SET award_source = 'operator_confirmed', operator_action = 'confirmed'
        WHERE award_event_id = 'award-qual-1'
        """
    )
    sqlite.commit()
    evidence2 = _evidence(client, agent_id)
    assert evidence2["badges"][0]["qualifies_for_evolution"] is True


def test_operator_confirmed_no_extra_weight(client: TestClient) -> None:
    agent_id = _agent_id(client)
    _seed_qualifying_badge(
        client,
        agent_id,
        award_source="operator_confirmed",
        operator_action="confirmed",
    )
    evidence = _evidence(client, agent_id)
    assert evidence["qualifying_badge_count"] == 1
    assert evidence["decision"] == "satisfied"


def test_operator_granted_does_not_qualify(client: TestClient) -> None:
    agent_id = _agent_id(client)
    _seed_qualifying_badge(
        client,
        agent_id,
        award_source="operator_granted",
        operator_action="granted",
    )
    evidence = _evidence(client, agent_id)
    assert evidence["badges"][0]["classification"] == "operator_granted"
    assert evidence["badges"][0]["qualifies_for_evolution"] is False
    assert evidence["decision"] == "blocked_operator_granted"


def test_legacy_unknown_does_not_qualify(client: TestClient) -> None:
    agent_id = _agent_id(client)
    _seed_qualifying_badge(client, agent_id, award_source="legacy_unknown")
    evidence = _evidence(client, agent_id)
    assert evidence["badges"][0]["classification"] == "legacy_unknown"
    assert evidence["qualifying_badge_count"] == 0


def test_repair_restored_requires_recoverable_ge(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    insert_test_definition(sqlite)
    ge_id, pece_id = insert_authoritative_domain_ge_run(
        sqlite, run_id="ge-repair-ok", benchmark_passed=1
    )
    insert_award(
        sqlite,
        agent_id=agent_id,
        award_event_id="award-repair-ok",
        award_source="repair_restored",
        golden_eval_run_id=ge_id,
        confidence_evidence_id=pece_id,
    )
    _set_stage(client, agent_id)
    sqlite.commit()
    evidence_ok = _evidence(client, agent_id)
    assert evidence_ok["badges"][0]["classification"] == "repair_restored"
    assert evidence_ok["badges"][0]["qualifies_for_evolution"] is True

    ge_bad, _ = insert_authoritative_domain_ge_run(
        sqlite, run_id="ge-repair-bad", benchmark_passed=0
    )
    insert_award(
        sqlite,
        agent_id=agent_id,
        award_event_id="award-repair-bad",
        award_source="repair_restored",
        golden_eval_run_id=ge_bad,
        confidence_evidence_id=None,
    )
    sqlite.commit()
    evidence_bad = _evidence(client, agent_id)
    repair_bad = next(b for b in evidence_bad["badges"] if b["award_event_id"] == "award-repair-bad")
    assert repair_bad["qualifies_for_evolution"] is False


def test_revoked_does_not_qualify(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    _seed_qualifying_badge(client, agent_id, with_kuzu=False)
    sqlite.execute(
        "UPDATE domain_badge_awards SET status = 'revoked' WHERE award_event_id = 'award-qual-1'"
    )
    sqlite.commit()
    evidence = _evidence(client, agent_id)
    assert evidence["badges"][0]["classification"] == "revoked"
    assert evidence["qualifying_badge_count"] == 0


def test_stale_badge_age_blocks(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    stale_at = (datetime.now(UTC) - timedelta(days=120)).isoformat()
    insert_test_definition(sqlite)
    ge_id, pece_id = insert_authoritative_domain_ge_run(sqlite, run_id="ge-stale-age")
    insert_award(
        sqlite,
        agent_id=agent_id,
        award_event_id="award-stale",
        golden_eval_run_id=ge_id,
        confidence_evidence_id=pece_id,
        awarded_at=stale_at,
    )
    _set_stage(client, agent_id)
    sqlite.commit()
    evidence = _evidence(client, agent_id)
    assert evidence["badges"][0]["classification"] == "stale"
    assert evidence["decision"] == "blocked_stale_evidence"


# --- projection / store proofs ---


def test_raw_kuzu_count_insufficient_for_readiness(client: TestClient) -> None:
    agent_id = _agent_id(client)
    create_kuzu_badge(client, agent_id=agent_id, badge_id="badge-code", domain="code")
    _set_stage(client, agent_id)
    client.app.state.sqlite.commit()
    payload = _readiness(client)
    assert payload["evidence_summary"]["domain_badge_count"] == 0
    assert payload["domain_badge_evidence"]["qualifying_badge_count"] == 0
    assert payload["domain_badge_evidence"]["selected_badge_count"] >= 1


def test_kuzu_only_does_not_qualify(client: TestClient) -> None:
    agent_id = _agent_id(client)
    create_kuzu_badge(client, agent_id=agent_id, badge_id="badge-code", domain="code")
    _set_stage(client, agent_id)
    client.app.state.sqlite.commit()
    evidence = _evidence(client, agent_id)
    assert evidence["badges"][0]["sqlite_present"] is False
    assert evidence["badges"][0]["kuzu_present"] is True
    assert "kuzu_only_badge" in evidence["badges"][0]["blocking_reasons"]


def test_sqlite_missing_kuzu_warns_but_can_qualify(client: TestClient) -> None:
    agent_id = _agent_id(client)
    _seed_qualifying_badge(client, agent_id, with_kuzu=False)
    evidence = _evidence(client, agent_id)
    assert evidence["badges"][0]["qualifies_for_evolution"] is True
    assert "kuzu_projection_missing" in evidence["warnings"]


def test_conflicting_sqlite_kuzu_domain_is_inconsistent(client: TestClient) -> None:
    agent_id = _agent_id(client)
    _seed_qualifying_badge(client, agent_id, with_kuzu=False)
    create_kuzu_badge(
        client, agent_id=agent_id, badge_id="badge-code", domain="writing"
    )
    evidence = _evidence(client, agent_id)
    badge = evidence["badges"][0]
    assert badge["classification"] == "inconsistent"
    assert "sqlite_kuzu_domain_mismatch" in badge["blocking_reasons"]


def test_duplicate_kuzu_relationships_inconsistent(client: TestClient) -> None:
    agent_id = _agent_id(client)
    _seed_qualifying_badge(client, agent_id, with_kuzu=False)
    create_kuzu_badge(client, agent_id=agent_id, badge_id="badge-code", domain="code")
    kuzu = client.app.state.kuzu
    when = datetime.now(UTC).isoformat()
    kuzu.execute(
        """
        MATCH (a:Agent {id: $agent_id}), (b:Badge {id: 'badge-code'})
        CREATE (a)-[:AGENT_EARNED_BADGE {earned_at: $earned_at}]->(b)
        """,
        {"agent_id": agent_id, "earned_at": f"{when}-dup"},
    )
    evidence = _evidence(client, agent_id)
    assert any(
        "duplicate_kuzu_relationships" in (b.get("blocking_reasons") or [])
        for b in evidence["badges"]
    )


# --- definition / award proofs ---


def test_missing_award_blocks_at_trained(client: TestClient) -> None:
    agent_id = _agent_id(client)
    _set_stage(client, agent_id)
    client.app.state.sqlite.commit()
    evidence = _evidence(client, agent_id)
    assert evidence["required"] is True
    assert evidence["decision"] == "blocked_missing_badge"
    required, satisfied, blocking, _ = readiness_domain_badge_block(
        evidence, current_stage="Trained"
    )
    assert required is True
    assert satisfied is False
    assert blocking


def test_missing_definition_blocks(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    insert_test_definition(sqlite)
    ge_id, pece_id = insert_authoritative_domain_ge_run(sqlite, run_id="ge-unknown")
    insert_award(
        sqlite,
        agent_id=agent_id,
        award_event_id="award-unknown",
        badge_id="badge-unknown",
        badge_version="99",
        domain="code",
        golden_eval_run_id=ge_id,
        confidence_evidence_id=pece_id,
        definition_fingerprint="deadbeef",
    )
    _set_stage(client, agent_id)
    sqlite.commit()
    evidence = _evidence(client, agent_id)
    assert "missing_badge_definition" in evidence["badges"][0]["blocking_reasons"]


def test_inactive_definition_does_not_qualify(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    insert_test_definition(sqlite, status="deprecated")
    ge_id, pece_id = insert_authoritative_domain_ge_run(sqlite, run_id="ge-inactive")
    insert_award(
        sqlite,
        agent_id=agent_id,
        award_event_id="award-inactive",
        golden_eval_run_id=ge_id,
        confidence_evidence_id=pece_id,
    )
    _set_stage(client, agent_id)
    sqlite.commit()
    evidence = _evidence(client, agent_id)
    assert "definition_status:deprecated" in evidence["badges"][0]["blocking_reasons"]


def test_definition_fingerprint_mismatch_inconsistent(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    insert_test_definition(sqlite)
    ge_id, pece_id = insert_authoritative_domain_ge_run(sqlite, run_id="ge-fp")
    insert_award(
        sqlite,
        agent_id=agent_id,
        award_event_id="award-fp",
        golden_eval_run_id=ge_id,
        confidence_evidence_id=pece_id,
        definition_fingerprint="wrong-fingerprint-value",
    )
    _set_stage(client, agent_id)
    sqlite.commit()
    evidence = _evidence(client, agent_id)
    assert evidence["badges"][0]["classification"] == "inconsistent"
    assert "definition_fingerprint_mismatch" in evidence["badges"][0]["blocking_reasons"]


# --- golden eval / PECE proofs ---


def test_failed_ge_cannot_support_badge(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    insert_test_definition(sqlite)
    ge_id, pece_id = insert_authoritative_domain_ge_run(
        sqlite, run_id="ge-failed", benchmark_passed=0
    )
    insert_award(
        sqlite,
        agent_id=agent_id,
        award_event_id="award-failed-ge",
        golden_eval_run_id=ge_id,
        confidence_evidence_id=pece_id,
    )
    _set_stage(client, agent_id)
    sqlite.commit()
    evidence = _evidence(client, agent_id)
    assert "golden_eval_benchmark_failed" in evidence["badges"][0]["blocking_reasons"]


def test_non_authoritative_ge_cannot_support(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    insert_test_definition(sqlite)
    ge_id, pece_id = insert_authoritative_domain_ge_run(
        sqlite, run_id="ge-nonauth", authority="fixture"
    )
    insert_award(
        sqlite,
        agent_id=agent_id,
        award_event_id="award-nonauth",
        golden_eval_run_id=ge_id,
        confidence_evidence_id=pece_id,
    )
    _set_stage(client, agent_id)
    sqlite.commit()
    evidence = _evidence(client, agent_id)
    assert any("golden_eval_non_authoritative" in r for r in evidence["badges"][0]["blocking_reasons"])


def test_calibration_only_run_cannot_support(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    insert_test_definition(sqlite)
    ge_id, pece_id = insert_authoritative_domain_ge_run(
        sqlite, run_id="ge-cal", authority="calibration", run_kind="calibration_only"
    )
    insert_award(
        sqlite,
        agent_id=agent_id,
        award_event_id="award-cal",
        golden_eval_run_id=ge_id,
        confidence_evidence_id=pece_id,
    )
    _set_stage(client, agent_id)
    sqlite.commit()
    evidence = _evidence(client, agent_id)
    reasons = evidence["badges"][0]["blocking_reasons"]
    assert any("golden_eval_disallowed_kind" in r or "golden_eval_non_authoritative" in r for r in reasons)


def test_missing_pece_blocks(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    insert_test_definition(sqlite)
    ge_id, _ = insert_authoritative_domain_ge_run(
        sqlite, run_id="ge-no-pece", persist_pece=False
    )
    sqlite.execute(
        "UPDATE golden_eval_runs SET confidence_evidence_id = NULL WHERE id = ?",
        (ge_id,),
    )
    insert_award(
        sqlite,
        agent_id=agent_id,
        award_event_id="award-no-pece",
        golden_eval_run_id=ge_id,
        confidence_evidence_id=None,
    )
    _set_stage(client, agent_id)
    sqlite.commit()
    evidence = _evidence(client, agent_id)
    assert "missing_pece" in evidence["badges"][0]["blocking_reasons"]


def test_untrusted_pece_blocks(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    insert_test_definition(sqlite)
    ge_id, _ = insert_authoritative_domain_ge_run(
        sqlite, run_id="ge-bad-pece", persist_pece=False
    )
    bad_pece = persist_untrusted_task_pece(
        sqlite, evaluation_id=ge_id, task_id="task-pece-bad"
    )
    sqlite.execute(
        "UPDATE provider_evaluator_confidence_evidence SET evaluation_type = 'golden_eval' WHERE evidence_id = ?",
        (bad_pece,),
    )
    sqlite.execute(
        "UPDATE golden_eval_runs SET confidence_evidence_id = ? WHERE id = ?",
        (bad_pece, ge_id),
    )
    insert_award(
        sqlite,
        agent_id=agent_id,
        award_event_id="award-bad-pece",
        golden_eval_run_id=ge_id,
        confidence_evidence_id=bad_pece,
    )
    _set_stage(client, agent_id)
    sqlite.commit()
    evidence = _evidence(client, agent_id)
    assert any("pece_not_trusted" in r for r in evidence["badges"][0]["blocking_reasons"])


def test_trusted_pece_supports_valid_badge(client: TestClient) -> None:
    agent_id = _agent_id(client)
    _seed_qualifying_badge(client, agent_id)
    evidence = _evidence(client, agent_id)
    assert evidence["badges"][0]["golden_eval"]["confidence_decision"] == "trusted"
    assert evidence["badges"][0]["qualifies_for_evolution"] is True


def test_general_run_without_domain_coverage_blocks(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    insert_test_definition(sqlite)
    ge_id, pece_id = insert_authoritative_domain_ge_run(
        sqlite,
        run_id="ge-no-domain",
        domain="writing",
        domain_score=90.0,
    )
    insert_award(
        sqlite,
        agent_id=agent_id,
        award_event_id="award-no-domain",
        domain="code",
        golden_eval_run_id=ge_id,
        confidence_evidence_id=pece_id,
    )
    _set_stage(client, agent_id)
    sqlite.commit()
    evidence = _evidence(client, agent_id)
    assert any("missing_domain_coverage" in r for r in evidence["badges"][0]["blocking_reasons"])


def test_domain_score_enforced(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    insert_test_definition(sqlite, minimum_domain_score=80.0)
    ge_id, pece_id = insert_authoritative_domain_ge_run(
        sqlite, run_id="ge-low-score", domain_score=50.0
    )
    insert_award(
        sqlite,
        agent_id=agent_id,
        award_event_id="award-low-score",
        golden_eval_run_id=ge_id,
        confidence_evidence_id=pece_id,
    )
    _set_stage(client, agent_id)
    sqlite.commit()
    evidence = _evidence(client, agent_id)
    assert any("domain_score_below_minimum" in r for r in evidence["badges"][0]["blocking_reasons"])


def test_domain_case_count_enforced(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    insert_test_definition(sqlite, minimum_domain_case_count=3)
    ge_id, pece_id = insert_authoritative_domain_ge_run(
        sqlite, run_id="ge-low-cases", sample_count=1
    )
    insert_award(
        sqlite,
        agent_id=agent_id,
        award_event_id="award-low-cases",
        golden_eval_run_id=ge_id,
        confidence_evidence_id=pece_id,
    )
    _set_stage(client, agent_id)
    sqlite.commit()
    evidence = _evidence(client, agent_id)
    assert any("domain_case_count_below_minimum" in r for r in evidence["badges"][0]["blocking_reasons"])


# --- stage / readiness proofs ---


def test_hatchling_returns_not_required(client: TestClient) -> None:
    agent_id = _agent_id(client)
    evidence = _evidence(
        client, agent_id, current_stage="Hatchling", target_stage="Trained"
    )
    required, satisfied, blocking, _ = readiness_domain_badge_block(
        evidence, current_stage="Hatchling"
    )
    assert evidence["decision"] == "not_required"
    assert required is False
    assert satisfied is True
    assert blocking == []


def test_missing_domain_evidence_blocks(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    insert_test_definition(sqlite)
    insert_award(
        sqlite,
        agent_id=agent_id,
        award_event_id="award-no-ge",
        golden_eval_run_id=None,
        confidence_evidence_id=None,
    )
    _set_stage(client, agent_id)
    sqlite.commit()
    evidence = _evidence(client, agent_id)
    assert evidence["decision"] in {"blocked_missing_domain_evidence", "blocked_missing_badge"}


def test_fingerprint_deterministic(client: TestClient) -> None:
    agent_id = _agent_id(client)
    _seed_qualifying_badge(client, agent_id)
    first = _evidence(client, agent_id)
    second = _evidence(client, agent_id)
    assert first["source_fingerprint"] == second["source_fingerprint"]


def test_one_snapshot_reused_per_readiness(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    agent_id = _agent_id(client)
    _seed_qualifying_badge(client, agent_id)
    _patch_brain(monkeypatch, _healthy_brain_template())
    calls: list[str] = []
    original = build_domain_badge_evidence

    def _spy(*args, **kwargs):
        calls.append("build")
        return original(*args, **kwargs)

    monkeypatch.setattr(
        evolution_readiness_service, "build_domain_badge_evidence", _spy
    )
    payload = _readiness(client)
    assert payload["domain_badge_evidence"]["qualifying_badge_count"] == 1
    assert len(calls) == 1


# --- cannot override other gates ---


def test_qualifying_badge_cannot_override_failed_golden_eval(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    agent_id = _agent_id(client)
    _seed_qualifying_badge(client, agent_id)
    _patch_brain(monkeypatch, _healthy_brain_template())
    payload = _readiness(client)
    assert payload["domain_badge_evidence"]["satisfied"] is True
    assert payload["readiness_label"] != "near_evolution"
    assert payload["missing_requirements"]


def test_qualifying_badge_cannot_override_brain_watch(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    agent_id = _agent_id(client)
    _seed_qualifying_badge(client, agent_id)
    watch = _healthy_brain_template()
    watch["overall_status"] = "watch"
    watch["sqlite_health"]["status"] = "watch"
    _patch_brain(monkeypatch, watch)
    payload = _readiness(client)
    assert payload["domain_badge_evidence"]["satisfied"] is True
    assert payload["brain_health"]["gate_status"] in {"watch", "block"}


def test_qualifying_badge_cannot_override_truth_blockers(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    _seed_qualifying_badge(client, agent_id)
    _patch_brain(monkeypatch, _healthy_brain_template())
    for index in range(12):
        attempt_id = f"attempt-truth-{index}"
        _insert_passed_task(
            sqlite,
            agent_id=agent_id,
            task_id=f"task-truth-{index}",
            attempt_id=attempt_id,
            eval_id=f"eval-truth-{index}",
        )
        _insert_truth_audit(sqlite, attempt_id=attempt_id, hallucination=True)
    sqlite.commit()
    payload = _readiness(client)
    assert payload["domain_badge_evidence"]["satisfied"] is True
    assert any("hallucination" in r.lower() for r in payload["blocking_reasons"])


def test_qualifying_badge_cannot_override_missing_xp(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    agent_id = _agent_id(client)
    _seed_qualifying_badge(client, agent_id, with_kuzu=True)
    _set_stage(client, agent_id, total_xp=100)
    client.app.state.sqlite.commit()
    _patch_brain(monkeypatch, _healthy_brain_template())
    payload = _readiness(client)
    assert payload["domain_badge_evidence"]["satisfied"] is True
    assert any("XP" in item for item in payload["missing_requirements"])


# --- governance / audit ---


def test_governance_blocks_on_operator_granted_only(client: TestClient) -> None:
    agent_id = _agent_id(client)
    _seed_qualifying_badge(
        client,
        agent_id,
        award_source="operator_granted",
        operator_action="granted",
    )
    payload = _review(client)
    assert payload["evolved"] is False
    assert payload["decision"] in {"blocked", "needs_more_evidence"}


def test_d083_audit_integrated_when_evidence_connected(client: TestClient) -> None:
    agent_id = _agent_id(client)
    _seed_qualifying_badge(client, agent_id)
    audit = build_evolution_signal_integration_audit(
        client.app.state.sqlite, client.app.state.kuzu, agent_id
    )
    badge_signal = next(s for s in audit["signals"] if s["signal"] == "domain_badge")
    assert badge_signal["classification"] == "integrated"
    assert "evolution_domain_badge_evidence_service" in badge_signal["source"]["service"]


def test_d083_audit_decision_distinct_from_readiness(client: TestClient) -> None:
    agent_id = _agent_id(client)
    _set_stage(client, agent_id)
    client.app.state.sqlite.commit()
    readiness = evaluate_evolution_readiness(
        client.app.state.sqlite, client.app.state.kuzu, agent_id
    )
    source = {
        "service": "evolution_domain_badge_evidence_service.build_domain_badge_evidence",
        "available": True,
        "table_or_graph": "sqlite:domain_badge_awards+domain_badge_definitions",
        "record_ids": [],
        "aggregation_id": f"domain_badge_evidence_{readiness['domain_badge_evidence']['source_fingerprint']}",
        "value": readiness["domain_badge_evidence"],
        "generated_at": None,
        "freshness_window_days": None,
        "authoritative": True,
        "identity": readiness["domain_badge_evidence"]["source_fingerprint"],
        "count": readiness["domain_badge_evidence"]["qualifying_badge_count"],
    }
    item = audit_domain_badge(readiness, source)
    assert item["classification"] == "integrated"
    assert item["observed_role"] in {
        "blocking_gate",
        "watch_gate",
        "supporting_evidence",
        "required_gate",
    }
    assert readiness["domain_badge_evidence"]["decision"] == "blocked_missing_badge"
    assert item["classification"] != readiness["domain_badge_evidence"]["decision"]


def test_brain_health_does_not_double_count_badge_block(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    agent_id = _agent_id(client)
    _set_stage(client, agent_id)
    client.app.state.sqlite.commit()
    _patch_healthy_brain(monkeypatch)
    bh = client.get("/api/agent/brain-health")
    assert bh.status_code == 200
    payload = bh.json()
    summary = payload.get("domain_badge_evidence_summary") or {}
    assert summary.get("domain_badge_evidence_health_status") in {"degraded", "watch"}
    assert payload["overall_status"] in {"healthy", "watch", "degraded"}


# --- no-mutation proofs ---


@pytest.mark.parametrize("call_index", range(5))
def test_readiness_inspection_does_not_mutate_state(
    client: TestClient, call_index: int
) -> None:
    agent_id = _agent_id(client)
    _seed_qualifying_badge(client, agent_id)
    before = snapshot_mutation_state(client, agent_id)
    _readiness(client)
    after = snapshot_mutation_state(client, agent_id)
    assert after == before


def test_readiness_no_provider_calls(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    agent_id = _agent_id(client)
    _seed_qualifying_badge(client, agent_id)
    _patch_brain(monkeypatch, _healthy_brain_template())

    def _boom(*_a, **_k):
        raise AssertionError("provider should not be called during readiness")

    monkeypatch.setattr(
        client.app.state.provider_service, "chat_completion", _boom, raising=False
    )
    monkeypatch.setattr(
        client.app.state.provider_service, "structured_completion", _boom, raising=False
    )
    payload = _readiness(client)
    assert payload["domain_badge_evidence"]["classification"] == "integrated"


def test_governance_review_with_operator_granted_no_mutation(client: TestClient) -> None:
    agent_id = _agent_id(client)
    _seed_qualifying_badge(
        client,
        agent_id,
        award_source="operator_granted",
        operator_action="granted",
    )
    before = snapshot_mutation_state(client, agent_id)
    _review(client)
    after = snapshot_mutation_state(client, agent_id)
    assert after == before


def test_audit_build_no_mutation(client: TestClient) -> None:
    agent_id = _agent_id(client)
    _seed_qualifying_badge(client, agent_id)
    before = snapshot_mutation_state(client, agent_id)
    build_evolution_signal_integration_audit(
        client.app.state.sqlite, client.app.state.kuzu, agent_id
    )
    after = snapshot_mutation_state(client, agent_id)
    assert after == before


def test_direct_evidence_build_no_mutation(client: TestClient) -> None:
    agent_id = _agent_id(client)
    _seed_qualifying_badge(client, agent_id)
    before = snapshot_mutation_state(client, agent_id)
    build_domain_badge_evidence(
        client.app.state.sqlite,
        client.app.state.kuzu,
        agent_id=agent_id,
        current_stage="Trained",
        target_stage="Specialist",
    )
    after = snapshot_mutation_state(client, agent_id)
    assert after == before


def test_governance_review_blocked_badge_no_evolution_event(client: TestClient) -> None:
    agent_id = _agent_id(client)
    _set_stage(client, agent_id)
    client.app.state.sqlite.commit()
    kuzu = client.app.state.kuzu
    before_events = _evolution_event_count(kuzu)
    review_agent_evolution(
        client.app.state.sqlite,
        kuzu,
        client.app.state.audit,
        agent_id,
    )
    assert _evolution_event_count(kuzu) == before_events


# --- import smoke ---


def test_previous_gate_modules_still_import() -> None:
    from app.services.evolution_golden_eval_gate_service import (  # noqa: F401
        build_evolution_golden_eval_gate,
    )
    from app.services.evolution_evaluation_confidence_gate_service import (  # noqa: F401
        validate_evaluation_confidence,
    )
    from app.services.move_mastery_readiness_service import (  # noqa: F401
        evaluate_mastery_readiness,
    )
    from app.services.evolution_signal_integration_audit_service import (  # noqa: F401
        build_evolution_signal_integration_audit,
    )
