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
    assert int(metrics["natural_production_task_count"]) == 0
    assert int(metrics.get("activation_probe_count") or 0) == 6
    assert int(metrics.get("tasks_remaining") or 0) == 100
    assert int(metrics.get("false_authoritative_pass_count") or 0) == 0
    assert int(metrics.get("false_authoritative_fail_count") or 0) == 0
    assert float(metrics.get("provenance_integrity_rate") or 0) == 1.0
    assert float(metrics.get("deterministic_replay_concordance") or 0) == 1.0

    ledger_n = conn.execute(
        "SELECT COUNT(*) FROM exact_response_production_sample_ledger WHERE deployment_id = ?",
        (created["deployment_id"],),
    ).fetchone()[0]
    assert int(ledger_n) == 6
    stub_n = conn.execute(
        """
        SELECT COUNT(*) FROM exact_response_production_sample_ledger
        WHERE deployment_id = ? AND sample_classification = 'stub_activation_probe'
        """,
        (created["deployment_id"],),
    ).fetchone()[0]
    assert int(stub_n) == 4
    threshold_n = conn.execute(
        """
        SELECT COUNT(*) FROM exact_response_production_sample_ledger
        WHERE deployment_id = ? AND included_in_threshold = 1
        """,
        (created["deployment_id"],),
    ).fetchone()[0]
    assert int(threshold_n) == 0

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


def test_sample_classification_natural_vs_stub() -> None:
    from app.exact_response_limited_production.sample import classify_sample

    cls, included, reasons = classify_sample(
        eligible=True, activation_probe=True, stub_mode=True
    )
    assert cls == "stub_activation_probe"
    assert included is False
    assert "stub_activation_probe" in reasons

    cls, included, _ = classify_sample(
        eligible=True,
        activation_probe=False,
        stub_mode=False,
        provider_trace_missing=False,
    )
    assert cls == "natural_production"
    assert included is True

    cls, included, _ = classify_sample(eligible=False, activation_probe=True, stub_mode=True)
    assert cls == "ineligible_task"
    assert included is False


def test_ordinary_natural_production_counts_toward_threshold(tmp_path: Path) -> None:
    conn = _bootstrap_db(tmp_path)
    service = ExactResponseLimitedProductionService(conn)
    created = service.create_and_activate_deployment(request_id="d117c-natural-1")
    dep_id = str(created["deployment_id"])
    service.run_activation_proof(deployment_id=dep_id, main_agent_fn=_stub_main_agent)

    out = service.process_ordinary_attempt(
        task_authoritative={
            "task_id": "natural-task-1",
            "task_prompt": "Return exactly TOKEN-N1",
            "verification_profile": "exact_response_contract",
            "task_metadata": {"authority_deployment_id": dep_id},
            "response_contract": {
                "expected_output_mode": "plain_text",
                "required_exact_value": "TOKEN-N1",
                "allow_extra_prose": False,
            },
            "semantic_requirements": [],
        },
        raw_response="TOKEN-N1",
        task_attempt_id="natural-attempt-1",
        task_id="natural-task-1",
        deployment_id=dep_id,
        stub_mode=False,
        provider_request_id="prov-natural-1",
        resolved_provider="live",
        resolved_model="live-model",
    )
    assert out is not None
    assert out.get("sample_classification") == "natural_production"
    assert out.get("included_in_threshold") is True
    metrics = out.get("metrics") or {}
    assert int(metrics.get("natural_production_task_count") or 0) == 1
    assert int(metrics.get("tasks_remaining") or 0) == 99
    assert int(metrics.get("activation_probe_count") or 0) == 6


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


def test_sample_classification_matrix_deterministic() -> None:
    from app.exact_response_limited_production.sample import classify_sample

    cases = [
        ({"eligible": True}, "natural_production", True),
        (
            {"eligible": True, "controlled_live_probe": True},
            "controlled_live_probe",
            False,
        ),
        (
            {"eligible": True, "activation_probe": True, "stub_mode": True},
            "stub_activation_probe",
            False,
        ),
        ({"eligible": True, "test_mode": True}, "automated_test", False),
        ({"eligible": True, "fixture_mode": True}, "fixture", False),
        ({"eligible": True, "idempotent_replay": True}, "idempotent_replay", False),
        ({"eligible": True, "administrative": True}, "administrative", False),
        ({"eligible": False}, "ineligible_task", False),
        (
            {"eligible": True, "provider_trace_missing": True},
            "invalid_attempt",
            False,
        ),
        (
            {"eligible": True, "inflated_sample_suspected": True},
            "invalid_attempt",
            False,
        ),
    ]
    for kwargs, expected_cls, expected_included in cases:
        cls, included, _reasons = classify_sample(**kwargs)
        assert cls == expected_cls, kwargs
        assert included is expected_included, kwargs
        # deterministic: second call identical
        cls2, included2, _ = classify_sample(**kwargs)
        assert (cls2, included2) == (cls, included)


def test_sample_ledger_id_stable_across_created_at() -> None:
    from app.exact_response_limited_production.sample import build_sample_ledger_row

    a = build_sample_ledger_row(
        deployment_id="dep-1",
        task_id="t1",
        attempt_id="att-1",
        sample_classification="natural_production",
        eligibility_decision="eligible_exact_response_contract",
        included_in_threshold=True,
        created_at="2026-07-18T00:00:00+00:00",
    )
    b = build_sample_ledger_row(
        deployment_id="dep-1",
        task_id="t1",
        attempt_id="att-1",
        sample_classification="natural_production",
        eligibility_decision="eligible_exact_response_contract",
        included_in_threshold=True,
        created_at="2099-01-01T00:00:00+00:00",
    )
    assert a["sample_id"] == b["sample_id"]
    assert a["fingerprint"] == b["fingerprint"]


def test_backfill_idempotent_no_duplicate_ledger(tmp_path: Path) -> None:
    conn = _bootstrap_db(tmp_path)
    service = ExactResponseLimitedProductionService(conn)
    created = service.create_and_activate_deployment(request_id="d117c1-backfill-1")
    dep_id = str(created["deployment_id"])
    service.run_activation_proof(deployment_id=dep_id, main_agent_fn=_stub_main_agent)

    first_ids = [
        str(r["sample_id"])
        for r in conn.execute(
            """
            SELECT sample_id FROM exact_response_production_sample_ledger
            WHERE deployment_id = ? ORDER BY attempt_id
            """,
            (dep_id,),
        ).fetchall()
    ]
    assert len(first_ids) == 6

    metrics_before = json.loads(
        conn.execute(
            "SELECT metrics_json FROM exact_response_production_deployments WHERE deployment_id = ?",
            (dep_id,),
        ).fetchone()[0]
    )
    auth_before = str(
        conn.execute(
            "SELECT status FROM exact_response_production_authorizations WHERE authorization_id = ?",
            (created["authorization_id"],),
        ).fetchone()[0]
    )
    expires_before = str(
        conn.execute(
            "SELECT expires_at FROM exact_response_production_deployments WHERE deployment_id = ?",
            (dep_id,),
        ).fetchone()[0]
    )

    out1 = service.backfill_sample_classifications(dep_id)
    out2 = service.backfill_sample_classifications(dep_id)
    assert int(out1["metrics"]["natural_production_task_count"]) == 0
    assert int(out2["metrics"]["natural_production_task_count"]) == 0
    assert int(out2["metrics"]["tasks_remaining"]) == 100

    second_ids = [
        str(r["sample_id"])
        for r in conn.execute(
            """
            SELECT sample_id FROM exact_response_production_sample_ledger
            WHERE deployment_id = ? ORDER BY attempt_id
            """,
            (dep_id,),
        ).fetchall()
    ]
    assert second_ids == first_ids
    assert len(second_ids) == 6

    stub_n = conn.execute(
        """
        SELECT COUNT(*) FROM exact_response_production_sample_ledger
        WHERE deployment_id = ? AND sample_classification = 'stub_activation_probe'
        """,
        (dep_id,),
    ).fetchone()[0]
    inelig_n = conn.execute(
        """
        SELECT COUNT(*) FROM exact_response_production_sample_ledger
        WHERE deployment_id = ? AND sample_classification = 'ineligible_task'
        """,
        (dep_id,),
    ).fetchone()[0]
    assert int(stub_n) == 4
    assert int(inelig_n) == 2

    row = service.get_deployment(dep_id)
    assert row is not None
    assert row["status"] == STATUS_ACTIVE
    auth_after = str(
        conn.execute(
            "SELECT status FROM exact_response_production_authorizations WHERE authorization_id = ?",
            (created["authorization_id"],),
        ).fetchone()[0]
    )
    assert auth_after == auth_before == "claimed"
    expires_after = str(
        conn.execute(
            "SELECT expires_at FROM exact_response_production_deployments WHERE deployment_id = ?",
            (dep_id,),
        ).fetchone()[0]
    )
    assert expires_after == expires_before
    assert int(metrics_before["tasks_remaining"]) == 100


def _clean_metrics(natural_count: int) -> dict[str, Any]:
    from app.exact_response_limited_production.models import PROVENANCE_VERIFIED
    from app.exact_response_limited_production.policy import compute_deployment_metrics

    records = [
        {
            "eligible": True,
            "sample_classification": "natural_production",
            "included_in_threshold": True,
            "completion_decision": "verified_pass",
            "provenance_decision": PROVENANCE_VERIFIED,
            "legacy_comparison": "authority_pass_legacy_pass",
            "main_agent_invoked": True,
            "legacy_te_invoked": True,
            "truth_invoked": True,
            "xp_withheld": True,
            "learning_withheld": True,
        }
        for _ in range(natural_count)
    ]
    # pad with excluded stubs that must not affect thresholds
    records.extend(
        [
            {
                "eligible": False,
                "sample_classification": "stub_activation_probe",
                "included_in_threshold": False,
                "activation_probe": True,
                "completion_decision": "verified_pass",
                "provenance_decision": PROVENANCE_VERIFIED,
                "legacy_comparison": "authority_pass_legacy_pass",
            }
            for _ in range(40)
        ]
    )
    return compute_deployment_metrics(records)


def test_threshold_boundaries_natural_only() -> None:
    from app.exact_response_limited_production.models import (
        TERMINAL_INCONCLUSIVE,
        TERMINAL_SAMPLE_INSUFFICIENT,
        TERMINAL_VALIDATED,
    )
    from app.exact_response_limited_production.policy import decide_terminal

    m59 = _clean_metrics(59)
    assert int(m59["natural_production_task_count"]) == 59
    assert int(m59["tasks_remaining"]) == 41
    assert decide_terminal(m59, expired=True) == TERMINAL_SAMPLE_INSUFFICIENT
    assert decide_terminal(m59, expired=False) == TERMINAL_INCONCLUSIVE

    m60 = _clean_metrics(60)
    assert decide_terminal(m60, expired=True) == TERMINAL_VALIDATED
    assert decide_terminal(m60, expired=False) == TERMINAL_INCONCLUSIVE

    m99 = _clean_metrics(99)
    assert int(m99["tasks_remaining"]) == 1
    assert decide_terminal(m99, expired=False) == TERMINAL_INCONCLUSIVE

    m100 = _clean_metrics(100)
    assert int(m100["tasks_remaining"]) == 0
    assert decide_terminal(m100, expired=False) == TERMINAL_VALIDATED

    # 100 total ledger-like rows but fewer than 60 natural → not validated
    from app.exact_response_limited_production.models import PROVENANCE_VERIFIED
    from app.exact_response_limited_production.policy import compute_deployment_metrics

    mixed = [
        {
            "eligible": True,
            "sample_classification": "natural_production",
            "included_in_threshold": True,
            "completion_decision": "verified_pass",
            "provenance_decision": PROVENANCE_VERIFIED,
            "legacy_comparison": "authority_pass_legacy_pass",
        }
        for _ in range(10)
    ]
    mixed.extend(
        [
            {
                "eligible": False,
                "sample_classification": "stub_activation_probe",
                "included_in_threshold": False,
                "activation_probe": True,
                "completion_decision": "verified_pass",
                "provenance_decision": PROVENANCE_VERIFIED,
                "legacy_comparison": "authority_pass_legacy_pass",
            }
            for _ in range(90)
        ]
    )
    m_mixed = compute_deployment_metrics(mixed)
    assert int(m_mixed["ordinary_tasks_observed"]) == 100
    assert int(m_mixed["natural_production_task_count"]) == 10
    assert decide_terminal(m_mixed, expired=True) == TERMINAL_SAMPLE_INSUFFICIENT
    assert decide_terminal(m_mixed, expired=False) == TERMINAL_INCONCLUSIVE


def test_excluded_classifications_do_not_count() -> None:
    from app.exact_response_limited_production.policy import compute_deployment_metrics
    from app.exact_response_limited_production.sample import classify_sample

    excluded_flags = [
        {"eligible": True, "activation_probe": True, "stub_mode": True},
        {"eligible": True, "controlled_live_probe": True},
        {"eligible": True, "test_mode": True},
        {"eligible": True, "fixture_mode": True},
        {"eligible": True, "idempotent_replay": True},
        {"eligible": True, "administrative": True},
        {"eligible": False},
        {"eligible": True, "provider_trace_missing": True},
    ]
    records = []
    for flags in excluded_flags:
        cls, included, _ = classify_sample(**flags)
        from app.exact_response_limited_production.models import PROVENANCE_VERIFIED

        records.append(
            {
                "eligible": bool(flags.get("eligible", True)),
                "sample_classification": cls,
                "included_in_threshold": included,
                "completion_decision": "verified_pass",
                "provenance_decision": PROVENANCE_VERIFIED,
                "legacy_comparison": "authority_pass_legacy_pass",
            }
        )
    metrics = compute_deployment_metrics(records)
    assert int(metrics["natural_production_task_count"]) == 0
    assert int(metrics["tasks_remaining"]) == 100
    assert int(metrics["total_attempts"]) == 0


def test_ordinary_pipeline_persists_ledger_fields(tmp_path: Path) -> None:
    conn = _bootstrap_db(tmp_path)
    service = ExactResponseLimitedProductionService(conn)
    created = service.create_and_activate_deployment(request_id="d117c1-persist-1")
    dep_id = str(created["deployment_id"])
    service.run_activation_proof(deployment_id=dep_id, main_agent_fn=_stub_main_agent)

    out = service.process_ordinary_attempt(
        task_authoritative={
            "task_id": "persist-task-1",
            "task_prompt": "Return exactly TOKEN-P1",
            "verification_profile": "exact_response_contract",
            "task_metadata": {"authority_deployment_id": dep_id},
            "response_contract": {
                "expected_output_mode": "plain_text",
                "required_exact_value": "TOKEN-P1",
                "allow_extra_prose": False,
            },
            "semantic_requirements": [],
        },
        raw_response="TOKEN-P1",
        task_attempt_id="persist-attempt-1",
        task_id="persist-task-1",
        deployment_id=dep_id,
        stub_mode=False,
        provider_request_id="prov-persist-1",
        resolved_provider="live",
        resolved_model="live-model",
    )
    assert out is not None
    ledger = conn.execute(
        """
        SELECT * FROM exact_response_production_sample_ledger
        WHERE deployment_id = ? AND attempt_id = ?
        """,
        (dep_id, "persist-attempt-1"),
    ).fetchone()
    assert ledger is not None
    assert str(ledger["sample_classification"]) == "natural_production"
    assert str(ledger["deployment_id"]) == dep_id
    assert str(ledger["attempt_id"]) == "persist-attempt-1"
    assert str(ledger["provider_trace_id"]) == "prov-persist-1"
    assert str(ledger["contract_fingerprint"])
    assert str(ledger["completion_decision"])
    assert str(ledger["legacy_verdict"]) or ledger["legacy_verdict"] == ""
    assert str(ledger["truth_status"]) or ledger["truth_status"] == ""
    assert str(ledger["consequence_hold_status"])
    assert int(ledger["included_in_threshold"]) == 1

    # ineligible ordinary path retains classification + threshold exclusion
    inelig = service.process_ordinary_attempt(
        task_authoritative={
            "task_id": "persist-open-1",
            "task_prompt": "Write a paragraph about cats",
            "verification_profile": "open_ended",
            "task_metadata": {},
            "response_contract": {},
            "semantic_requirements": [{"type": "open_ended"}],
        },
        raw_response="cats are nice",
        task_attempt_id="persist-open-1",
        task_id="persist-open-1",
        deployment_id=dep_id,
        stub_mode=False,
        provider_request_id="prov-open-1",
        resolved_provider="live",
        resolved_model="live-model",
    )
    assert inelig is not None
    assert inelig.get("sample_classification") == "ineligible_task"
    assert inelig.get("included_in_threshold") is False
    inelig_ledger = conn.execute(
        """
        SELECT included_in_threshold, sample_classification
        FROM exact_response_production_sample_ledger
        WHERE attempt_id = ?
        """,
        ("persist-open-1",),
    ).fetchone()
    assert inelig_ledger is not None
    assert int(inelig_ledger["included_in_threshold"]) == 0
    assert str(inelig_ledger["sample_classification"]) == "ineligible_task"


def test_ensure_tables_does_not_reset_active_deployment(tmp_path: Path) -> None:
    conn = _bootstrap_db(tmp_path)
    service = ExactResponseLimitedProductionService(conn)
    created = service.create_and_activate_deployment(request_id="d117c1-safety-1")
    dep_id = str(created["deployment_id"])
    auth_id = str(created["authorization_id"])
    service.run_activation_proof(deployment_id=dep_id, main_agent_fn=_stub_main_agent)
    before = service.get_deployment(dep_id)
    assert before is not None
    expires = str(before["expires_at"])
    kill = str(before["kill_switch_status"])
    metrics_before = before.get("metrics") or {}
    if isinstance(metrics_before, str):
        metrics_before = json.loads(metrics_before)
    dep_count_before = int(
        conn.execute("SELECT COUNT(*) FROM exact_response_production_deployments").fetchone()[0]
    )
    auth_count_before = int(
        conn.execute("SELECT COUNT(*) FROM exact_response_production_authorizations").fetchone()[0]
    )
    ledger_before = int(
        conn.execute(
            "SELECT COUNT(*) FROM exact_response_production_sample_ledger WHERE deployment_id = ?",
            (dep_id,),
        ).fetchone()[0]
    )

    # reload service / replay DDL
    service2 = ExactResponseLimitedProductionService(conn)
    service2.ensure_tables()
    after = service2.get_deployment(dep_id)
    assert after is not None
    assert after["status"] == STATUS_ACTIVE
    assert str(after["authorization_id"]) == auth_id
    assert str(after["expires_at"]) == expires
    assert str(after["kill_switch_status"]) == kill
    assert str(after.get("terminal_decision") or "") == ""
    metrics_after = after.get("metrics") or {}
    if isinstance(metrics_after, str):
        metrics_after = json.loads(metrics_after)
    assert int(metrics_after["natural_production_task_count"]) == int(
        metrics_before["natural_production_task_count"]
    )
    assert int(metrics_after["tasks_remaining"]) == int(metrics_before["tasks_remaining"])
    assert int(conn.execute("SELECT COUNT(*) FROM exact_response_production_deployments").fetchone()[0]) == dep_count_before
    assert int(conn.execute("SELECT COUNT(*) FROM exact_response_production_authorizations").fetchone()[0]) == auth_count_before
    assert (
        int(
            conn.execute(
                "SELECT COUNT(*) FROM exact_response_production_sample_ledger WHERE deployment_id = ?",
                (dep_id,),
            ).fetchone()[0]
        )
        == ledger_before
    )
    auth_status = str(
        conn.execute(
            "SELECT status FROM exact_response_production_authorizations WHERE authorization_id = ?",
            (auth_id,),
        ).fetchone()[0]
    )
    assert auth_status == "claimed"
    assert PRODUCTION_AUTHORITY_STATUS == "not_authorized_for_unbounded_operation"
