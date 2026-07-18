"""D-116 Exact Response Authority Canary acceptance proofs."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

import pytest

from app.db.sqlite import bootstrap_sqlite
from app.exact_response_authority_canary.eligibility import (
    preflight_canary_eligibility,
    preflight_task_eligibility,
)
from app.exact_response_authority_canary.models import (
    ELIGIBLE_EXACT_RESPONSE_CONTRACT,
    INELIGIBLE_OPEN_ENDED,
    INELIGIBLE_SUBJECTIVE,
    INELIGIBLE_MIXED,
    PREFLIGHT_BLOCKED_READINESS_MISSING,
    PREFLIGHT_BLOCKED_TRIAL_MISSING,
    PREFLIGHT_BLOCKED_TRIAL_NOT_VALIDATED,
    PREFLIGHT_ELIGIBLE,
    PRODUCTION_AUTHORITY_STATUS,
    STATUS_ACTIVE,
    STATUS_COMPLETED,
    STATUS_CONSUMED,
    STATUS_KILLED,
    TERMINAL_VALIDATED,
    CONSUMER_SKIPPED_CANARY,
)
from app.exact_response_authority_canary.quarantine import consumer_decision
from app.exact_response_authority_trial.models import (
    CANDIDATE_READY,
    TERMINAL_VALIDATED as D115_TERMINAL_VALIDATED,
)
from app.exact_response_authority_trial.evaluator import evaluate_exact_authority
from app.exact_response_authority_trial.models import OUTCOME_PASS
from app.services.exact_response_authority_canary_service import ExactResponseAuthorityCanaryService
from app.services.exact_response_authority_trial_service import ExactResponseAuthorityTrialService


def _utc() -> str:
    return "2026-07-18T12:00:00+00:00"


def _ready_metrics(**overrides: Any) -> dict[str, Any]:
    base = {
        "false_verified_pass_count": 0,
        "false_verified_fail_count": 0,
        "conflicting_evidence": 0,
        "all_high_severity_disagreements_explained": True,
        "plan_compiler_version": "task-verification-plan-v1",
        "aggregation_policy_version": "task-verification-aggregation-v1",
        "evidence_schema_version": "1",
    }
    base.update(overrides)
    return base


def _seed_readiness(conn: sqlite3.Connection, **overrides: Any) -> None:
    metrics = _ready_metrics(**(overrides.pop("metrics", {}) or {}))
    row = {
        "readiness_id": "vgr-test-ready",
        "profile_id": "exact_response_contract",
        "profile_version": "1",
        "cohort_id": "vgc-test",
        "policy_version": "verification-governance-readiness-v1",
        "positive_authority_state": "ready_for_bounded_authority_trial",
        "negative_authority_state": "ready_for_bounded_authority_trial",
        "overall_state": "ready",
        "authority_status": "read_only_recommendation",
        "fingerprint": "fp-ready",
        "created_at": _utc(),
    }
    row.update(overrides)
    conn.execute(
        """
        INSERT INTO verification_governance_readiness (
          readiness_id, profile_id, profile_version, cohort_id, policy_version,
          positive_authority_state, negative_authority_state, overall_state,
          metrics_json, blocking_reasons_json, high_severity_json,
          authority_status, fingerprint, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, '[]', '[]', ?, ?, ?)
        """,
        (
            row["readiness_id"],
            row["profile_id"],
            row["profile_version"],
            row["cohort_id"],
            row["policy_version"],
            row["positive_authority_state"],
            row["negative_authority_state"],
            row["overall_state"],
            json.dumps(metrics),
            row["authority_status"],
            row["fingerprint"],
            row["created_at"],
        ),
    )
    conn.commit()


def _seed_validated_trial_and_candidate(conn: sqlite3.Connection) -> tuple[str, str]:
    trial_id = "erat-seed-validated"
    readiness_id = "vgr-test-ready"
    candidate_id = "erpac-seed-ready"
    metrics = {
        "false_authoritative_pass_count": 0,
        "false_authoritative_fail_count": 0,
        "forward_provenance_integrity_rate": 1.0,
        "total_attempts": 32,
    }
    conn.execute(
        """
        INSERT INTO exact_response_authority_trials (
          trial_id, request_id, profile, profile_version, readiness_id,
          authorization_id, cohort_id, status, authority_scope, production_authority,
          maximum_tasks, terminal_decision, metrics_json, pre_invariants_json,
          post_invariants_json, candidate_json, fingerprint, record_json,
          created_at, completed_at
        ) VALUES (?, 'seed', 'exact_response_contract', '1', ?, '', 'cohort', 'completed',
          'isolated_trial_only', 0, 32, ?, ?, '{}', '{}', '{}', 'fp', '{}', ?, ?)
        """,
        (
            trial_id,
            readiness_id,
            D115_TERMINAL_VALIDATED,
            json.dumps(metrics),
            _utc(),
            _utc(),
        ),
    )
    conn.execute(
        """
        INSERT INTO exact_response_authority_candidates (
          candidate_id, trial_id, readiness_id, candidate_status, authority_status,
          record_json, fingerprint, created_at
        ) VALUES (?, ?, ?, ?, ?, '{}', 'fp-cand', ?)
        """,
        (
            candidate_id,
            trial_id,
            readiness_id,
            CANDIDATE_READY,
            "not_authorized_for_production",
            _utc(),
        ),
    )
    conn.commit()
    return trial_id, candidate_id


def _bootstrap_db(tmp_path: Path) -> sqlite3.Connection:
    conn, _ = bootstrap_sqlite(tmp_path / "erac.sqlite")
    conn.execute(
        """
        INSERT INTO agents (id, name, created_at, updated_at)
        VALUES ('agent-erac-1', 'EracTestMon', ?, ?)
        """,
        (_utc(), _utc()),
    )
    conn.execute(
        """
        INSERT INTO xp_ledger (id, agent_id, event_type, xp_delta, reason, created_at)
        VALUES ('xp-seed', 'agent-erac-1', 'seed', 0, 'seed', ?)
        """,
        (_utc(),),
    )
    _seed_readiness(conn)
    _seed_validated_trial_and_candidate(conn)
    conn.commit()
    return conn


def _task(**overrides: Any) -> dict[str, Any]:
    base = {
        "task_id": "t-erac",
        "task_prompt": "[D116-ERAC-v1] Return exactly the token CANARY-P1.",
        "verification_profile": "exact_response_contract",
        "response_contract": {
            "expected_output_mode": "plain_text",
            "required_exact_value": "CANARY-P1",
            "allow_extra_prose": False,
        },
        "semantic_requirements": [],
    }
    base.update(overrides)
    return base


def _stub_main_agent(prompt: str, attempt: dict[str, Any]) -> dict[str, Any]:
    expected = str(attempt.get("expected_raw") or "")
    if expected:
        content = expected
    else:
        contract = attempt.get("authority_contract") or {}
        mode = contract.get("expected_output_mode")
        if mode == "json":
            values = contract.get("required_field_values") or {}
            content = json.dumps(values, sort_keys=True, separators=(",", ":"))
        else:
            content = str(contract.get("required_exact_value") or "")
    return {"content": content, "request_id": f"stub-{attempt.get('attempt_id')}"}


# --- Preflight ---


def test_preflight_blocks_without_readiness(tmp_path: Path) -> None:
    conn = _bootstrap_db(tmp_path / "no-readiness")
    conn.execute("DELETE FROM verification_governance_readiness")
    conn.commit()
    service = ExactResponseAuthorityCanaryService(conn)
    result = preflight_canary_eligibility(
        readiness_row=service.load_latest_exact_response_readiness(),
        trial_row=service.load_latest_validated_trial(),
        candidate_row=None,
    )
    assert result["decision"] == PREFLIGHT_BLOCKED_READINESS_MISSING


def test_preflight_blocks_without_validated_trial(tmp_path: Path) -> None:
    conn = _bootstrap_db(tmp_path / "no-trial")
    conn.execute("DELETE FROM exact_response_authority_trials")
    conn.execute("DELETE FROM exact_response_authority_candidates")
    conn.commit()
    service = ExactResponseAuthorityCanaryService(conn)
    result = preflight_canary_eligibility(
        readiness_row=service.load_latest_exact_response_readiness(),
        trial_row=service.load_latest_validated_trial(),
        candidate_row=None,
    )
    assert result["decision"] == PREFLIGHT_BLOCKED_TRIAL_MISSING


def test_preflight_blocks_trial_not_validated(tmp_path: Path) -> None:
    conn = _bootstrap_db(tmp_path / "bad-trial")
    conn.execute(
        """
        UPDATE exact_response_authority_trials
        SET terminal_decision = 'exact_contract_authority_trial_inconclusive'
        """
    )
    conn.commit()
    service = ExactResponseAuthorityCanaryService(conn)
    trial = service.load_latest_validated_trial()
    assert trial is None
    result = preflight_canary_eligibility(
        readiness_row=service.load_latest_exact_response_readiness(),
        trial_row={"trial_id": "x", "terminal_decision": "bad", "metrics": {}},
        candidate_row=service.load_trial_production_candidate("erat-seed-validated"),
    )
    assert result["decision"] == PREFLIGHT_BLOCKED_TRIAL_NOT_VALIDATED


def test_preflight_eligible_with_seed_stack(tmp_path: Path) -> None:
    conn = _bootstrap_db(tmp_path / "eligible")
    service = ExactResponseAuthorityCanaryService(conn)
    trial = service.load_latest_validated_trial()
    candidate = service.load_trial_production_candidate(str(trial.get("trial_id") or ""))
    result = preflight_canary_eligibility(
        readiness_row=service.load_latest_exact_response_readiness(),
        trial_row=trial,
        candidate_row=candidate,
    )
    assert result["decision"] == PREFLIGHT_ELIGIBLE
    assert result["eligible"] is True


# --- Task eligibility ---


@pytest.mark.parametrize(
    "prompt,expected",
    [
        ("Analyze multiple strategies in depth without a fixed answer.", INELIGIBLE_OPEN_ENDED),
        ("Discuss your subjective quality.", INELIGIBLE_SUBJECTIVE),
    ],
)
def test_task_eligibility_rejects_open_ended_and_subjective(
    prompt: str, expected: str
) -> None:
    result = preflight_task_eligibility(_task(task_prompt=prompt))
    assert result["decision"] == expected
    assert result["eligible"] is False


def test_task_eligibility_rejects_mixed_semantic() -> None:
    result = preflight_task_eligibility(
        _task(
            semantic_requirements=[
                {"requirement_type": "semantic_quality", "criticality": "required"}
            ],
        )
    )
    assert result["decision"] == INELIGIBLE_MIXED


def test_task_eligibility_exact_contract_ok() -> None:
    result = preflight_task_eligibility(_task())
    assert result["decision"] == ELIGIBLE_EXACT_RESPONSE_CONTRACT
    assert result["eligible"] is True


def test_evaluate_exact_token_and_json() -> None:
    from app.exact_response_authority_trial.contract import compile_exact_response_authority_contract

    plain = compile_exact_response_authority_contract(_task())
    assert evaluate_exact_authority("CANARY-P1", plain)["outcome"] == OUTCOME_PASS
    json_task = _task(
        response_contract={
            "expected_output_mode": "json",
            "required_fields": ["code", "n"],
            "required_field_values": {"code": "CJ1", "n": 1},
            "required_field_types": {"code": "string", "n": "integer"},
            "allow_extra_prose": False,
        }
    )
    json_contract = compile_exact_response_authority_contract(json_task)
    assert (
        evaluate_exact_authority('{"code":"CJ1","n":1}', json_contract)["outcome"] == OUTCOME_PASS
    )


# --- Quarantine ---


def test_consumer_decision_skips_xp() -> None:
    decision = consumer_decision("xp_ledger")
    assert decision["decision"] == CONSUMER_SKIPPED_CANARY
    assert decision["allowed"] is False


# --- Service orchestration ---


def test_create_and_activate_auth_claimed(tmp_path: Path) -> None:
    conn = _bootstrap_db(tmp_path / "activate")
    service = ExactResponseAuthorityCanaryService(conn)
    result = service.create_and_activate_canary("d116-activate-1")
    assert result["status"] == STATUS_ACTIVE
    auth = conn.execute(
        "SELECT status FROM exact_response_authority_canary_authorizations WHERE authorization_id = ?",
        (result["authorization_id"],),
    ).fetchone()
    assert str(auth["status"]) == "claimed"


def test_run_canary_auth_consumed(tmp_path: Path) -> None:
    conn = _bootstrap_db(tmp_path / "run-consume")
    service = ExactResponseAuthorityCanaryService(conn)
    created = service.create_and_activate_canary("d116-run-1")
    result = service.run_canary(
        canary_id=str(created["canary_id"]),
        main_agent_fn=_stub_main_agent,
    )
    assert result["status"] in {STATUS_COMPLETED, "paused"}
    auth = conn.execute(
        "SELECT status FROM exact_response_authority_canary_authorizations WHERE authorization_id = ?",
        (created["authorization_id"],),
    ).fetchone()
    assert str(auth["status"]) == STATUS_CONSUMED


def test_authorization_cannot_be_reclaimed(tmp_path: Path) -> None:
    conn = _bootstrap_db(tmp_path / "auth-reuse")
    service = ExactResponseAuthorityCanaryService(conn)
    created = service.create_and_activate_canary("d116-reuse-1")
    service.run_canary(canary_id=str(created["canary_id"]), main_agent_fn=_stub_main_agent)
    with pytest.raises(RuntimeError, match="authorization_not_claimable"):
        service._claim_authorization(str(created["authorization_id"]), canary_id=str(created["canary_id"]))


def test_run_canary_product_invariants_unchanged(tmp_path: Path) -> None:
    conn = _bootstrap_db(tmp_path / "invariants")
    service = ExactResponseAuthorityCanaryService(conn)
    before = service.capture_product_invariants()
    created = service.create_and_activate_canary("d116-inv-1")
    result = service.run_canary(
        canary_id=str(created["canary_id"]),
        main_agent_fn=_stub_main_agent,
    )
    after = service.capture_product_invariants()
    assert result["invariant_mismatches"] == []
    assert before["xp_ledger_count"] == after["xp_ledger_count"]
    assert before["skills_count"] == after["skills_count"]
    assert before["evaluations_count"] == after["evaluations_count"]


def test_run_canary_terminal_validated_stub(tmp_path: Path) -> None:
    conn = _bootstrap_db(tmp_path / "validated")
    service = ExactResponseAuthorityCanaryService(conn)
    created = service.create_and_activate_canary("d116-validated-1")
    result = service.run_canary(
        canary_id=str(created["canary_id"]),
        main_agent_fn=_stub_main_agent,
    )
    assert result["terminal_decision"] == TERMINAL_VALIDATED
    assert result["metrics"]["total_attempts"] == 24


def test_disable_canary_one_way(tmp_path: Path) -> None:
    conn = _bootstrap_db(tmp_path / "disable")
    service = ExactResponseAuthorityCanaryService(conn)
    created = service.create_and_activate_canary("d116-disable-1")
    disabled = service.disable_canary(
        str(created["canary_id"]),
        actor="operator",
        reason="test_kill",
    )
    assert disabled["status"] == STATUS_KILLED
    payload = service.get_canary(str(created["canary_id"]))
    assert payload is not None
    assert payload["status"] == STATUS_KILLED
    assert payload["kill_switch_status"] == "triggered_operator"


def test_run_canary_records_consumer_audit(tmp_path: Path) -> None:
    conn = _bootstrap_db(tmp_path / "consumer-audit")
    service = ExactResponseAuthorityCanaryService(conn)
    created = service.create_and_activate_canary("d116-audit-1")
    service.run_canary(canary_id=str(created["canary_id"]), main_agent_fn=_stub_main_agent)
    audits = service.list_consumer_audit(str(created["canary_id"]))
    assert len(audits) > 0
    assert any(str(a.get("decision")) == CONSUMER_SKIPPED_CANARY for a in audits)


def test_create_blocked_without_d115_stack(tmp_path: Path) -> None:
    conn = _bootstrap_db(tmp_path / "blocked-create")
    conn.execute("DELETE FROM exact_response_authority_trials")
    conn.execute("DELETE FROM exact_response_authority_candidates")
    conn.commit()
    service = ExactResponseAuthorityCanaryService(conn)
    result = service.create_and_activate_canary("d116-blocked-1")
    assert result["status"] == "blocked"


def test_idempotent_canary_create_same_request(tmp_path: Path) -> None:
    conn = _bootstrap_db(tmp_path / "idempotent")
    service = ExactResponseAuthorityCanaryService(conn)
    first = service.create_and_activate_canary("d116-idem-1")
    second = service.create_and_activate_canary("d116-idem-1")
    assert first["canary_id"] == second["canary_id"]
