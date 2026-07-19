"""D-117 Exact Response Limited Production acceptance proofs."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

import pytest

from app.db.sqlite import bootstrap_sqlite
from app.exact_response_limited_production.eligibility import (
    preflight_deployment_eligibility,
    preflight_task_eligibility,
)
from app.exact_response_limited_production.models import (
    CONSUMER_WITHHELD,
    ELIGIBLE_EXACT_RESPONSE_CONTRACT,
    INELIGIBLE_MIXED,
    INELIGIBLE_OPEN_ENDED,
    PREFLIGHT_BLOCKED_CANARY_INVALID,
    PREFLIGHT_BLOCKED_TRIAL_INVALID,
    PREFLIGHT_ELIGIBLE,
    PRODUCTION_AUTHORITY_STATUS,
    STATUS_ACTIVE,
    STATUS_KILLED,
    STATUS_ROLLED_BACK,
)
from app.exact_response_limited_production.quarantine import consumer_decision
from app.exact_response_authority_canary.models import (
    CANDIDATE_READY_LIMITED,
    TERMINAL_VALIDATED as D116_TERMINAL_VALIDATED,
)
from app.exact_response_authority_trial.models import (
    CANDIDATE_READY,
    TERMINAL_VALIDATED as D115_TERMINAL_VALIDATED,
)
from app.services.exact_response_limited_production_service import (
    ExactResponseLimitedProductionService,
)


def _utc() -> str:
    return "2026-07-18T22:00:00+00:00"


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


def _seed_readiness(conn: sqlite3.Connection) -> None:
    metrics = _ready_metrics()
    conn.execute(
        """
        INSERT INTO verification_governance_readiness (
          readiness_id, profile_id, profile_version, cohort_id, policy_version,
          positive_authority_state, negative_authority_state, overall_state,
          metrics_json, blocking_reasons_json, high_severity_json,
          authority_status, fingerprint, created_at
        ) VALUES (?, 'exact_response_contract', '1', 'vgc', 'verification-governance-readiness-v1',
          'ready_for_bounded_authority_trial', 'ready_for_bounded_authority_trial', 'ready',
          ?, '[]', '[]', 'read_only_recommendation', 'fp-ready', ?)
        """,
        ("vgr-test-ready", json.dumps(metrics), _utc()),
    )
    conn.commit()


def _seed_lineage(conn: sqlite3.Connection) -> tuple[str, str, str, str]:
    trial_id = "erat-seed-validated"
    readiness_id = "vgr-test-ready"
    trial_candidate_id = "erpac-seed-ready"
    canary_id = "erac-523b8fe7009172c5256426f0"
    deployment_candidate_id = "erpdc-seed-ready"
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
        (trial_id, readiness_id, D115_TERMINAL_VALIDATED, json.dumps(metrics), _utc(), _utc()),
    )
    conn.execute(
        """
        INSERT INTO exact_response_authority_candidates (
          candidate_id, trial_id, readiness_id, candidate_status, authority_status,
          record_json, fingerprint, created_at
        ) VALUES (?, ?, ?, ?, 'not_authorized_for_production', '{}', 'fp-cand', ?)
        """,
        (trial_candidate_id, trial_id, readiness_id, CANDIDATE_READY, _utc()),
    )
    canary_metrics = {
        "false_authoritative_pass_count": 0,
        "false_authoritative_fail_count": 0,
        "provenance_integrity_rate": 1.0,
        "unresolved_disagreement_count": 0,
        "verified_pass_count": 24,
        "verified_fail_count": 0,
        "total_attempts": 24,
    }
    conn.execute(
        """
        INSERT INTO exact_response_authority_canaries (
          canary_id, request_id, profile, profile_version, readiness_id, trial_id,
          production_candidate_id, authorization_id, cohort_id, status, kill_switch_status,
          authority_scope, production_authority, maximum_tasks, maximum_duration_hours,
          expires_at, terminal_decision, metrics_json, pre_invariants_json,
          post_invariants_json, candidate_json, fingerprint, record_json, created_at, completed_at
        ) VALUES (?, 'd116', 'exact_response_contract', '1', ?, ?, ?, 'eracauth-consumed',
          'cohort', 'consumed', 'completed_without_trigger', 'ordinary_pipeline_canary_only',
          0, 24, 72, ?, ?, ?, '{}', '{}', '{}', 'fp', ?, ?, ?)
        """,
        (
            canary_id,
            readiness_id,
            trial_id,
            trial_candidate_id,
            _utc(),
            D116_TERMINAL_VALIDATED,
            json.dumps(canary_metrics),
            json.dumps({"architecture_version": "exact-response-authority-canary-v1"}),
            _utc(),
            _utc(),
        ),
    )
    conn.execute(
        """
        INSERT INTO exact_response_authority_canary_authorizations (
          authorization_id, canary_id, scope, readiness_id, trial_id,
          production_candidate_id, cohort_fingerprint, bound_versions_json,
          status, claim_id, maximum_tasks, maximum_main_agent_calls,
          maximum_legacy_te_calls, maximum_truth_calls, maximum_authorizations,
          expires_at, claimed_at, consumed_at, failure_reason, fingerprint, created_at
        ) VALUES ('eracauth-consumed', ?, 'exact_response_contract_ordinary_pipeline_canary',
          ?, ?, ?, 'cfp', '{}', 'consumed', 'claim', 24, 24, 24, 24, 1, ?, ?, ?, '', 'fp', ?)
        """,
        (canary_id, readiness_id, trial_id, trial_candidate_id, _utc(), _utc(), _utc(), _utc()),
    )
    conn.execute(
        """
        INSERT INTO exact_response_production_deployment_candidates (
          candidate_id, canary_id, trial_id, readiness_id, production_candidate_id,
          candidate_status, authority_status, record_json, fingerprint, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, 'not_authorized_for_permanent_production', '{}', 'fp', ?)
        """,
        (
            deployment_candidate_id,
            canary_id,
            trial_id,
            readiness_id,
            trial_candidate_id,
            CANDIDATE_READY_LIMITED,
            _utc(),
        ),
    )
    conn.commit()
    return trial_id, canary_id, deployment_candidate_id, readiness_id


def _bootstrap_db(tmp_path: Path) -> sqlite3.Connection:
    conn, _ = bootstrap_sqlite(tmp_path / "erpd.sqlite")
    conn.execute(
        """
        INSERT INTO agents (id, name, created_at, updated_at)
        VALUES ('agent-erpd-1', 'ErpdTestMon', ?, ?)
        """,
        (_utc(), _utc()),
    )
    conn.execute(
        """
        INSERT INTO xp_ledger (id, agent_id, event_type, xp_delta, reason, created_at)
        VALUES ('xp-seed', 'agent-erpd-1', 'seed', 0, 'seed', ?)
        """,
        (_utc(),),
    )
    _seed_readiness(conn)
    _seed_lineage(conn)
    conn.commit()
    return conn


def _stub_main_agent(prompt: str, attempt: dict[str, Any]) -> dict[str, Any]:
    from app.exact_response_limited_production.models import raw_fingerprint

    expected = str(attempt.get("expected_raw") or "")
    content = expected if expected else "stub"
    fp = raw_fingerprint(content)
    return {"content": content, "request_id": "req-stub", "raw_fingerprint": fp}


def test_preflight_requires_canary_and_trial(tmp_path: Path) -> None:
    conn = _bootstrap_db(tmp_path)
    service = ExactResponseLimitedProductionService(conn)
    readiness = service.load_latest_exact_response_readiness()
    trial = service.load_latest_validated_trial()
    canary = service.load_latest_validated_canary()
    candidate = service.load_canary_deployment_candidate(str(canary["canary_id"]))
    auth = service.load_canary_authorization(str(canary["authorization_id"]))

    ok = preflight_deployment_eligibility(
        readiness_row=readiness,
        trial_row=trial,
        canary_row=canary,
        deployment_candidate_row=candidate,
        canary_auth_row=auth,
    )
    assert ok["decision"] == PREFLIGHT_ELIGIBLE
    assert ok["eligible"] is True

    blocked = preflight_deployment_eligibility(
        readiness_row=readiness,
        trial_row=None,
        canary_row=canary,
        deployment_candidate_row=candidate,
    )
    assert blocked["decision"] == PREFLIGHT_BLOCKED_TRIAL_INVALID

    bad_canary = dict(canary)
    bad_canary["terminal_decision"] = "failed"
    blocked2 = preflight_deployment_eligibility(
        readiness_row=readiness,
        trial_row=trial,
        canary_row=bad_canary,
        deployment_candidate_row=candidate,
        canary_auth_row=auth,
    )
    assert blocked2["decision"] == PREFLIGHT_BLOCKED_CANARY_INVALID


def test_eligibility_exact_vs_open_vs_mixed() -> None:
    plain = preflight_task_eligibility(
        {
            "task_id": "t1",
            "task_prompt": "Return exactly X",
            "verification_profile": "exact_response_contract",
            "response_contract": {
                "expected_output_mode": "plain_text",
                "required_exact_value": "X",
                "allow_extra_prose": False,
            },
            "semantic_requirements": [],
        }
    )
    assert plain["decision"] == ELIGIBLE_EXACT_RESPONSE_CONTRACT

    open_ended = preflight_task_eligibility(
        {
            "task_id": "t2",
            "task_prompt": "Write an essay",
            "verification_profile": "open_ended",
            "response_contract": {},
            "semantic_requirements": [],
        }
    )
    assert open_ended["decision"] in {INELIGIBLE_OPEN_ENDED, "ineligible_wrong_profile", "ineligible_profile_mismatch"}
    assert open_ended["eligible"] is False

    mixed = preflight_task_eligibility(
        {
            "task_id": "t3",
            "task_prompt": "Return X and explain",
            "verification_profile": "exact_response_contract",
            "response_contract": {
                "expected_output_mode": "plain_text",
                "required_exact_value": "X",
                "allow_extra_prose": False,
            },
            "semantic_requirements": ["quality"],
        }
    )
    assert mixed["eligible"] is False
    assert mixed["decision"] in {INELIGIBLE_MIXED, "ineligible_semantic_requirement", "ineligible_subjective_requirement"}


def test_consequence_hold_decision() -> None:
    d = consumer_decision("xp_ledger")
    assert d["decision"] == CONSUMER_WITHHELD
    assert d["allowed"] is False


def test_activate_and_activation_proof(tmp_path: Path) -> None:
    conn = _bootstrap_db(tmp_path)
    service = ExactResponseLimitedProductionService(conn)
    created = service.create_and_activate_deployment(
        request_id="d117-exact-response-limited-production-1"
    )
    assert created["status"] == STATUS_ACTIVE
    assert created.get("authorization_id")
    assert created.get("kill_switch_status") == "armed"

    result = service.run_activation_proof(
        deployment_id=str(created["deployment_id"]),
        main_agent_fn=_stub_main_agent,
    )
    assert result["status"] == STATUS_ACTIVE
    assert result.get("activation_proof") is True
    metrics = result["metrics"]
    assert int(metrics.get("eligible_task_count") or 0) == 4
    assert int(metrics.get("ineligible_task_count") or 0) == 2
    assert int(metrics.get("false_authoritative_pass_count") or 0) == 0
    assert int(metrics.get("false_authoritative_fail_count") or 0) == 0
    assert float(metrics.get("provenance_integrity_rate") or 0) == 1.0

    row = service.get_deployment(str(created["deployment_id"]))
    assert row is not None
    assert row["status"] == STATUS_ACTIVE
    assert PRODUCTION_AUTHORITY_STATUS == "not_authorized_for_unbounded_operation"

    # authorization not consumed on successful activation
    auth = conn.execute(
        "SELECT status FROM exact_response_production_authorizations WHERE authorization_id = ?",
        (created["authorization_id"],),
    ).fetchone()
    assert str(auth["status"]) == "claimed"


def test_disable_and_rollback_one_way(tmp_path: Path) -> None:
    conn = _bootstrap_db(tmp_path)
    service = ExactResponseLimitedProductionService(conn)
    created = service.create_and_activate_deployment(request_id="d117-disable-1")
    dep_id = str(created["deployment_id"])
    disabled = service.disable_deployment(dep_id, actor="operator", reason="stop")
    assert disabled["status"] == STATUS_KILLED

    rolled = service.rollback_deployment(dep_id, actor="operator", reason="restore_legacy")
    assert rolled["status"] == STATUS_ROLLED_BACK
    assert rolled["history_rewritten"] is False

    with pytest.raises(RuntimeError):
        service.disable_deployment(dep_id, actor="operator", reason="again")


def test_permanent_authority_remains_unauthorized(tmp_path: Path) -> None:
    assert PRODUCTION_AUTHORITY_STATUS == "not_authorized_for_unbounded_operation"
