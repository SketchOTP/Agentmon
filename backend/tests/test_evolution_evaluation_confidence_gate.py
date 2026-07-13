"""Evolution evaluation confidence gate tests (D-087)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from app.services.evolution_evaluation_confidence_gate_service import (
    validate_evaluation_confidence,
)
from app.services.evolution_golden_eval_gate_service import build_evolution_golden_eval_gate
from app.services.evolution_readiness_service import evaluate_evolution_readiness
from app.services.evolution_signal_integration_audit_service import (
    audit_golden_eval,
    audit_provider_evaluator_confidence,
    build_evolution_signal_integration_audit,
)
from app.services.provider_evaluator_confidence_evidence_service import (
    ProviderEvaluatorConfidenceEvidenceService,
)
from tests.conftest import complete_origin
from tests.test_evolution_brain_health_gate import _healthy_brain_template, _patch_brain
from tests.test_evolution_golden_eval_gate import (
    _all_category_results,
    _insert_golden_run,
    _persist_calibration,
    _readiness,
    _resolve_provider_id,
)
from tests.test_skillsmith_proposal import _xp_ledger_count
from tests.test_tasks import _evolution_event_count


def _agent_id(client: TestClient) -> str:
    return complete_origin(client)["agent_id"]


def _persist_pece(
    sqlite,
    *,
    run_id: str,
    provider_id: str | None = "prov-golden",
    reliability_score: float = 0.95,
    structured_output_valid: bool = True,
    schema_validation_status: str = "valid",
    calibration_status: str = "calibrated",
    reliability_status: str = "reliable",
    fallback_used: bool = False,
    retry_count: int = 0,
    evaluator_agent_id: str = "task_evaluator",
) -> str:
    provider_id = _resolve_provider_id(sqlite, provider_id)
    service = ProviderEvaluatorConfidenceEvidenceService(sqlite)
    evidence_id = service.persist_golden_eval_run(
        run_id=run_id,
        provider_id=provider_id,
        model_name="test-model",
        reliability_score=reliability_score,
        fixtures_passed=17,
        fixtures_total=17,
        structured_output_valid=structured_output_valid,
        fallback_used=fallback_used,
        retry_count=retry_count,
    )
    if schema_validation_status != "valid" or calibration_status != "calibrated" or reliability_status != "reliable":
        sqlite.execute(
            """
            UPDATE provider_evaluator_confidence_evidence
            SET schema_validation_status = ?, calibration_status = ?, reliability_status = ?,
                evaluator_agent_id = ?
            WHERE evidence_id = ?
            """,
            (schema_validation_status, calibration_status, reliability_status, evaluator_agent_id, evidence_id),
        )
    sqlite.execute(
        "UPDATE golden_eval_runs SET confidence_evidence_id = ? WHERE id = ?",
        (evidence_id, run_id),
    )
    return evidence_id


# 1 trusted linked PECE allows valid gate
def test_trusted_pece_allows_golden_eval_gate(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _agent_id(client)
    sqlite = client.app.state.sqlite
    _patch_brain(monkeypatch, _healthy_brain_template())
    _insert_golden_run(sqlite, run_id="trusted-pece")
    sqlite.commit()
    payload = _readiness(client)
    assert payload["golden_eval"]["gate_status"] == "pass"
    assert payload["golden_eval"]["confidence"]["decision"] == "trusted"
    assert payload["golden_eval"]["satisfied"] is True


# 2 missing evidence
def test_missing_confidence_evidence(client: TestClient) -> None:
    sqlite = client.app.state.sqlite
    _insert_golden_run(sqlite, run_id="anchor-pece", persist_pece=True)
    _insert_golden_run(sqlite, run_id="missing-pece", persist_pece=False)
    sqlite.commit()
    result = validate_evaluation_confidence(
        sqlite,
        evaluation_type="golden_eval",
        evaluation_id="missing-pece",
        target_stage="Trained",
    )
    assert result["decision"] == "missing_evidence"


# 3 legacy missing
def test_legacy_missing_confidence(client: TestClient) -> None:
    sqlite = client.app.state.sqlite
    _insert_golden_run(sqlite, run_id="legacy-run", persist_pece=False)
    sqlite.commit()
    result = validate_evaluation_confidence(
        sqlite,
        evaluation_type="golden_eval",
        evaluation_id="legacy-run",
        target_stage="Trained",
    )
    assert result["decision"] == "legacy_missing"


# 4 inconsistent linkage
def test_inconsistent_linkage_blocks(client: TestClient) -> None:
    sqlite = client.app.state.sqlite
    _insert_golden_run(sqlite, run_id="run-a", persist_pece=False)
    evidence_id = _persist_pece(sqlite, run_id="run-b")
    sqlite.execute(
        "UPDATE golden_eval_runs SET confidence_evidence_id = ? WHERE id = ?",
        (evidence_id, "run-a"),
    )
    sqlite.commit()
    result = validate_evaluation_confidence(
        sqlite,
        evaluation_type="golden_eval",
        evaluation_id="run-a",
        target_stage="Trained",
    )
    assert result["decision"] == "inconsistent_linkage"


# 5 reverse lookup
def test_reverse_lookup_resolves_evidence(client: TestClient) -> None:
    sqlite = client.app.state.sqlite
    _insert_golden_run(sqlite, run_id="reverse-run", persist_pece=False)
    _persist_pece(sqlite, run_id="reverse-run")
    sqlite.execute("UPDATE golden_eval_runs SET confidence_evidence_id = NULL WHERE id = 'reverse-run'")
    sqlite.commit()
    result = validate_evaluation_confidence(
        sqlite,
        evaluation_type="golden_eval",
        evaluation_id="reverse-run",
        target_stage="Trained",
    )
    assert result["decision"] == "trusted"


# 6 invalid structured output
def test_invalid_structured_output_blocks(client: TestClient) -> None:
    sqlite = client.app.state.sqlite
    _insert_golden_run(sqlite, run_id="bad-struct", persist_pece=False)
    _persist_pece(sqlite, run_id="bad-struct", structured_output_valid=False)
    sqlite.commit()
    gate = build_evolution_golden_eval_gate(sqlite, current_stage="Trained", target_stage="Specialist")
    assert gate["confidence"]["decision"] == "invalid_structured_output"
    assert gate["status"] == "untrusted"


# 7 failed schema validation
def test_failed_schema_validation_blocks(client: TestClient) -> None:
    sqlite = client.app.state.sqlite
    _insert_golden_run(sqlite, run_id="bad-schema", persist_pece=False)
    _persist_pece(sqlite, run_id="bad-schema", schema_validation_status="invalid")
    sqlite.commit()
    result = validate_evaluation_confidence(
        sqlite,
        evaluation_type="golden_eval",
        evaluation_id="bad-schema",
        target_stage="Specialist",
    )
    assert result["decision"] == "failed_schema_validation"


# 8 missing schema evidence when required
def test_missing_schema_evidence_blocks(client: TestClient) -> None:
    sqlite = client.app.state.sqlite
    _insert_golden_run(sqlite, run_id="no-schema", persist_pece=False)
    _persist_pece(sqlite, run_id="no-schema", schema_validation_status="missing")
    sqlite.commit()
    result = validate_evaluation_confidence(
        sqlite,
        evaluation_type="golden_eval",
        evaluation_id="no-schema",
        target_stage="Specialist",
    )
    assert result["decision"] == "failed_schema_validation"


# 9 failed calibration
def test_failed_calibration_blocks(client: TestClient) -> None:
    sqlite = client.app.state.sqlite
    _insert_golden_run(sqlite, run_id="bad-cal", persist_pece=False)
    _persist_pece(sqlite, run_id="bad-cal", calibration_status="failed")
    sqlite.commit()
    result = validate_evaluation_confidence(
        sqlite,
        evaluation_type="golden_eval",
        evaluation_id="bad-cal",
        target_stage="Specialist",
    )
    assert result["decision"] == "failed_calibration"


# 10 missing calibration when required
def test_missing_calibration_blocks(client: TestClient) -> None:
    sqlite = client.app.state.sqlite
    _insert_golden_run(sqlite, run_id="no-cal", persist_pece=False)
    _persist_pece(sqlite, run_id="no-cal", calibration_status="missing")
    sqlite.commit()
    result = validate_evaluation_confidence(
        sqlite,
        evaluation_type="golden_eval",
        evaluation_id="no-cal",
        target_stage="Specialist",
    )
    assert result["decision"] == "failed_calibration"


# 11 insufficient reliability
def test_insufficient_reliability_blocks(client: TestClient) -> None:
    sqlite = client.app.state.sqlite
    _insert_golden_run(sqlite, run_id="low-rel", persist_pece=False)
    _persist_pece(sqlite, run_id="low-rel", reliability_status="untrusted", reliability_score=0.4)
    sqlite.commit()
    result = validate_evaluation_confidence(
        sqlite,
        evaluation_type="golden_eval",
        evaluation_id="low-rel",
        target_stage="Specialist",
    )
    assert result["decision"] == "insufficient_reliability"


# 12 watch follows stage policy
def test_reliability_watch_allowed_on_trained(client: TestClient) -> None:
    sqlite = client.app.state.sqlite
    _insert_golden_run(sqlite, run_id="watch-run", persist_pece=False)
    _persist_pece(sqlite, run_id="watch-run", reliability_status="watch", reliability_score=0.72)
    sqlite.commit()
    result = validate_evaluation_confidence(
        sqlite,
        evaluation_type="golden_eval",
        evaluation_id="watch-run",
        target_stage="Trained",
    )
    assert result["decision"] == "watch"
    assert result["satisfied"] is True


# 13 current reliability changes do not change historical evidence
def test_current_reliability_does_not_rewrite_history(client: TestClient) -> None:
    sqlite = client.app.state.sqlite
    _insert_golden_run(sqlite, run_id="hist-run", persist_pece=False)
    _persist_pece(sqlite, run_id="hist-run", reliability_status="reliable", reliability_score=0.95)
    first = validate_evaluation_confidence(
        sqlite,
        evaluation_type="golden_eval",
        evaluation_id="hist-run",
        target_stage="Specialist",
    )
    now = datetime.now(UTC).isoformat()
    sqlite.execute(
        """
        INSERT INTO system_state (key, value_json, updated_at)
        VALUES ('evaluator_reliability', ?, ?)
        ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json
        """,
        (json.dumps({"reliability_score": 0.1, "run_id": "other-run"}), now),
    )
    second = validate_evaluation_confidence(
        sqlite,
        evaluation_type="golden_eval",
        evaluation_id="hist-run",
        target_stage="Specialist",
    )
    assert first == second


# 14 fallback provider validated
def test_fallback_provider_metadata_retained(client: TestClient) -> None:
    sqlite = client.app.state.sqlite
    _insert_golden_run(sqlite, run_id="fallback-run", persist_pece=False)
    evidence_id = _persist_pece(sqlite, run_id="fallback-run", fallback_used=True)
    row = ProviderEvaluatorConfidenceEvidenceService(sqlite).get_by_id(evidence_id)
    assert row is not None
    assert row["fallback_used"] is True
    gate = build_evolution_golden_eval_gate(sqlite, current_stage="Trained", target_stage="Specialist")
    assert gate["confidence"]["fallback_used"] is True


# 15 retry metadata retained
def test_retry_metadata_retained(client: TestClient) -> None:
    sqlite = client.app.state.sqlite
    _insert_golden_run(sqlite, run_id="retry-run", persist_pece=False)
    _persist_pece(sqlite, run_id="retry-run", retry_count=2)
    gate = build_evolution_golden_eval_gate(sqlite, current_stage="Trained", target_stage="Specialist")
    assert gate["confidence"]["retry_count"] == 2


# 16 missing provider identity
def test_missing_provider_identity_blocks(client: TestClient) -> None:
    sqlite = client.app.state.sqlite
    _insert_golden_run(sqlite, run_id="no-prov", persist_pece=False)
    evidence_id = _persist_pece(sqlite, run_id="no-prov")
    sqlite.execute(
        "UPDATE provider_evaluator_confidence_evidence SET provider_id = NULL WHERE evidence_id = ?",
        (evidence_id,),
    )
    sqlite.commit()
    result = validate_evaluation_confidence(
        sqlite,
        evaluation_type="golden_eval",
        evaluation_id="no-prov",
        target_stage="Specialist",
    )
    assert result["decision"] == "untrusted"


# 17 missing model identity
def test_missing_model_identity_blocks(client: TestClient) -> None:
    sqlite = client.app.state.sqlite
    _insert_golden_run(sqlite, run_id="no-model", persist_pece=False)
    evidence_id = _persist_pece(sqlite, run_id="no-model")
    sqlite.execute(
        """
        UPDATE provider_evaluator_confidence_evidence
        SET model_id = NULL, model_name = NULL
        WHERE evidence_id = ?
        """,
        (evidence_id,),
    )
    sqlite.commit()
    result = validate_evaluation_confidence(
        sqlite,
        evaluation_type="golden_eval",
        evaluation_id="no-model",
        target_stage="Specialist",
    )
    assert result["decision"] == "untrusted"


# 18 missing evaluator identity
def test_missing_evaluator_identity_blocks(client: TestClient) -> None:
    sqlite = client.app.state.sqlite
    _insert_golden_run(sqlite, run_id="no-evaluator", persist_pece=False)
    _persist_pece(sqlite, run_id="no-evaluator", evaluator_agent_id="")
    sqlite.execute(
        "UPDATE provider_evaluator_confidence_evidence SET evaluator_agent_id = NULL WHERE golden_eval_run_id = ?",
        ("no-evaluator",),
    )
    sqlite.commit()
    result = validate_evaluation_confidence(
        sqlite,
        evaluation_type="golden_eval",
        evaluation_id="no-evaluator",
        target_stage="Specialist",
    )
    assert result["decision"] == "untrusted"


# 19 older trusted run does not bypass newer untrusted
def test_newer_untrusted_not_bypassed_by_older_trusted(client: TestClient) -> None:
    sqlite = client.app.state.sqlite
    old_at = (datetime.now(UTC) - timedelta(days=2)).isoformat()
    new_at = (datetime.now(UTC) - timedelta(days=1)).isoformat()
    _insert_golden_run(sqlite, run_id="older-trusted", completed_at=old_at, persist_pece=False)
    _persist_pece(sqlite, run_id="older-trusted")
    _insert_golden_run(
        sqlite,
        run_id="newer-untrusted",
        completed_at=new_at,
        reliability_score=0.95,
        persist_pece=False,
    )
    _persist_pece(
        sqlite,
        run_id="newer-untrusted",
        reliability_status="untrusted",
        reliability_score=0.4,
    )
    sqlite.commit()
    gate = build_evolution_golden_eval_gate(sqlite, current_stage="Trained", target_stage="Specialist")
    assert gate["selected_run_id"] == "newer-untrusted"
    assert gate["confidence"]["decision"] == "insufficient_reliability"
    assert gate["status"] == "untrusted"


# 20 incomplete newer run does not displace applicable completed run
def test_incomplete_newer_does_not_displace_completed(client: TestClient) -> None:
    sqlite = client.app.state.sqlite
    _insert_golden_run(sqlite, run_id="completed-run", persist_pece=True)
    _insert_golden_run(sqlite, run_id="running-run", status="running", calibrate=False, persist_pece=False)
    sqlite.commit()
    gate = build_evolution_golden_eval_gate(sqlite, current_stage="Trained", target_stage="Specialist")
    assert gate["selected_run_id"] == "completed-run"


# 21 deterministic fingerprint
def test_confidence_fingerprint_deterministic(client: TestClient) -> None:
    sqlite = client.app.state.sqlite
    _insert_golden_run(sqlite, run_id="fp-run", persist_pece=True)
    sqlite.commit()
    first = build_evolution_golden_eval_gate(sqlite, current_stage="Trained", target_stage="Specialist")
    second = build_evolution_golden_eval_gate(sqlite, current_stage="Trained", target_stage="Specialist")
    assert first["confidence"]["source_fingerprint"] == second["confidence"]["source_fingerprint"]


# 22 one snapshot reused per readiness
def test_one_confidence_snapshot_per_readiness(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _agent_id(client)
    sqlite = client.app.state.sqlite
    _patch_brain(monkeypatch, _healthy_brain_template())
    _insert_golden_run(sqlite, run_id="snap-run", persist_pece=True)
    sqlite.commit()
    payload = _readiness(client)
    assert payload["golden_eval"]["confidence"]["evidence_id"]


# 23 passing confidence cannot override failing score
def test_confidence_cannot_override_failing_score(client: TestClient) -> None:
    sqlite = client.app.state.sqlite
    _insert_golden_run(
        sqlite,
        run_id="low-score",
        fixtures_passed=8,
        fixtures_total=17,
        results_json=_all_category_results(
            fail_categories=frozenset(
                {"simple_factual", "formatting", "legal_financial", "research", "skill_use", "conciseness"}
            )
        ),
        persist_pece=True,
    )
    sqlite.commit()
    gate = build_evolution_golden_eval_gate(sqlite, current_stage="Trained", target_stage="Specialist")
    assert gate["confidence"]["decision"] == "trusted"
    assert gate["status"] == "block"


# 24 stale not overridden by confidence
def test_confidence_cannot_override_stale(client: TestClient) -> None:
    sqlite = client.app.state.sqlite
    stale_at = (datetime.now(UTC) - timedelta(days=45)).isoformat()
    _insert_golden_run(sqlite, run_id="stale-conf", completed_at=stale_at, persist_pece=True)
    sqlite.commit()
    gate = build_evolution_golden_eval_gate(sqlite, current_stage="Trained", target_stage="Specialist")
    assert gate["confidence"]["decision"] == "trusted"
    assert gate["status"] == "stale"


# 25 insufficient benchmark coverage
def test_confidence_cannot_override_insufficient_coverage(client: TestClient) -> None:
    sqlite = client.app.state.sqlite
    small = json.dumps(
        [
            {
                "fixture_id": f"gf-{index}",
                "category": "simple_factual",
                "passed": True,
                "evaluator_total": 90,
                "details": "ok",
            }
            for index in range(12)
        ]
    )
    _insert_golden_run(
        sqlite,
        run_id="tiny",
        fixtures_passed=12,
        fixtures_total=12,
        results_json=small,
        persist_pece=True,
    )
    sqlite.commit()
    gate = build_evolution_golden_eval_gate(sqlite, current_stage="Trained", target_stage="Specialist")
    assert gate["confidence"]["decision"] == "trusted"
    assert gate["status"] == "insufficient_coverage"


# 26 brain health block
def test_confidence_cannot_override_brain_health(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _agent_id(client)
    sqlite = client.app.state.sqlite
    blocked = _healthy_brain_template()
    blocked["overall_status"] = "blocked"
    blocked["sqlite_health"]["status"] = "blocked"
    _patch_brain(monkeypatch, blocked)
    _insert_golden_run(sqlite, run_id="pass-conf", persist_pece=True)
    sqlite.commit()
    payload = _readiness(client)
    assert payload["golden_eval"]["confidence"]["decision"] == "trusted"
    assert payload["brain_health"]["gate_status"] == "block"


# 27 hallucination blockers
def test_confidence_cannot_override_hallucination(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.test_agent_summary import _insert_passed_task
    from tests.test_evolution_readiness import _insert_truth_audit

    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    _patch_brain(monkeypatch, _healthy_brain_template())
    _insert_golden_run(sqlite, run_id="pass-hall", persist_pece=True)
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
    assert payload["golden_eval"]["confidence"]["decision"] == "trusted"
    assert any("hallucination" in reason.lower() for reason in payload["blocking_reasons"])


# 28 confidence not independently sufficient
def test_confidence_not_independently_sufficient(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _agent_id(client)
    sqlite = client.app.state.sqlite
    _patch_brain(monkeypatch, _healthy_brain_template())
    _insert_golden_run(sqlite, run_id="only-ge", persist_pece=True)
    sqlite.execute("UPDATE agents SET evolution_stage = 'Trained', total_xp = 6000 WHERE id = ?", (_agent_id(client),))
    sqlite.commit()
    payload = _readiness(client)
    assert payload["golden_eval"]["confidence"]["decision"] == "trusted"
    assert payload["missing_requirements"]


# 29 governance blocks unsatisfied confidence
def test_governance_blocks_unsatisfied_confidence(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services.evolution_governance_service import decide_evolution_governance

    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    _patch_brain(monkeypatch, _healthy_brain_template())
    _insert_golden_run(sqlite, run_id="legacy-gov", persist_pece=False)
    sqlite.execute(
        "UPDATE agents SET evolution_stage = 'Trained', total_xp = 6000 WHERE id = ?",
        (agent_id,),
    )
    sqlite.commit()
    readiness = evaluate_evolution_readiness(sqlite, client.app.state.kuzu, agent_id)
    assert readiness["current_stage"] == "Trained"
    assert readiness["golden_eval"]["required"] is True
    assert readiness["golden_eval"]["satisfied"] is False
    assert readiness["golden_eval"]["confidence"]["decision"] in {
        "legacy_missing",
        "missing_evidence",
    }
    decision = decide_evolution_governance(readiness)
    assert decision.new_stage is None


# 30 golden eval audit reports confidence provenance
def test_golden_eval_audit_reports_confidence(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    _patch_brain(monkeypatch, _healthy_brain_template())
    _insert_golden_run(sqlite, run_id="audit-conf", persist_pece=True)
    sqlite.commit()
    readiness = _readiness(client)
    source = {
        "service": "golden_eval_service",
        "available": True,
        "table_or_graph": "golden_eval_runs",
        "record_ids": ["audit-conf"],
        "aggregation_id": "golden_eval_x",
        "value": {"status": "completed"},
        "generated_at": datetime.now(UTC).isoformat(),
        "freshness_window_days": 30,
        "authoritative": True,
        "identity": "audit-conf",
        "reliability_score": 0.95,
    }
    item = audit_golden_eval(readiness, source)
    assert item["classification"] == "integrated"
    assert any("Golden Eval confidence decision=" in reason for reason in item["reasons"])


# 31 provider confidence audit remains partial
def test_provider_confidence_audit_all_paths_connected(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _agent_id(client)
    sqlite = client.app.state.sqlite
    _patch_brain(monkeypatch, _healthy_brain_template())
    _insert_golden_run(sqlite, run_id="partial-audit", persist_pece=True)
    sqlite.commit()
    audit = build_evolution_signal_integration_audit(sqlite, client.app.state.kuzu, _agent_id(client))
    signal = next(item for item in audit["signals"] if item["signal"] == "provider_evaluator_confidence")
    assert signal["classification"] == "integrated"
    assert any("Golden Eval" in reason for reason in signal["reasons"])


# 32 brain health visibility without duplicate readiness penalty
def test_brain_health_visibility_without_double_penalty(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    _patch_brain(monkeypatch, _healthy_brain_template())
    _insert_golden_run(sqlite, run_id="vis-run", persist_pece=False)
    sqlite.execute(
        "UPDATE agents SET evolution_stage = 'Trained', total_xp = 6000 WHERE id = ?",
        (agent_id,),
    )
    sqlite.commit()
    readiness = _readiness(client)
    health = client.get("/api/agent/brain-health").json()
    assert readiness["current_stage"] == "Trained"
    assert readiness["golden_eval"]["confidence"]["decision"] in {
        "legacy_missing",
        "missing_evidence",
    }
    assert readiness["golden_eval"]["satisfied"] is False
    risk_kinds = {item["kind"] for item in health.get("key_risks") or []}
    assert "legacy_golden_eval_missing_confidence" in risk_kinds or "selected_golden_eval_missing_confidence" in risk_kinds


# 33-43 read-only side effects
def test_readiness_no_confidence_side_effects(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _agent_id(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    _patch_brain(monkeypatch, _healthy_brain_template())
    _insert_golden_run(sqlite, run_id="side-effect", persist_pece=True)
    sqlite.commit()
    pece_before = sqlite.execute(
        "SELECT COUNT(*) AS n FROM provider_evaluator_confidence_evidence"
    ).fetchone()["n"]
    xp_before = _xp_ledger_count(sqlite)
    events_before = _evolution_event_count(kuzu)
    badges_before = sqlite.execute("SELECT COUNT(*) AS n FROM skills WHERE status = 'mastered'").fetchone()["n"]
    stage_before = sqlite.execute("SELECT evolution_stage FROM agents LIMIT 1").fetchone()["evolution_stage"]
    _readiness(client)
    assert sqlite.execute("SELECT COUNT(*) AS n FROM provider_evaluator_confidence_evidence").fetchone()["n"] == pece_before
    assert _xp_ledger_count(sqlite) == xp_before
    assert _evolution_event_count(kuzu) == events_before
    assert sqlite.execute("SELECT COUNT(*) AS n FROM skills WHERE status = 'mastered'").fetchone()["n"] == badges_before
    assert sqlite.execute("SELECT evolution_stage FROM agents LIMIT 1").fetchone()["evolution_stage"] == stage_before
