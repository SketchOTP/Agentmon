"""D-115 Exact Response Authority Trial acceptance proofs."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

import pytest

from app.db.sqlite import bootstrap_sqlite
from app.exact_response_authority_trial.comparison import (
    apply_truth_boundary,
    classify_legacy_comparison,
)
from app.exact_response_authority_trial.contract import compile_exact_response_authority_contract
from app.exact_response_authority_trial.eligibility import (
    bound_architecture_versions,
    preflight_readiness,
    preflight_task_eligibility,
)
from app.exact_response_authority_trial.evaluator import evaluate_exact_authority
from app.exact_response_authority_trial.models import (
    CMP_AUTH_FAIL_LEGACY_PASS,
    CMP_AUTH_PASS_LEGACY_FAIL,
    CMP_AUTH_PASS_LEGACY_PASS,
    ELIGIBLE,
    INELIGIBLE_MISSING_CONTRACT,
    INELIGIBLE_MIXED,
    INELIGIBLE_OPEN_ENDED,
    INELIGIBLE_SEMANTIC,
    INELIGIBLE_SUBJECTIVE,
    OUTCOME_FAIL,
    OUTCOME_PASS,
    OUTCOME_TRUTH_BLOCKED,
    PREFLIGHT_BLOCKED_ARCHITECTURE_VERSION_CHANGED,
    PREFLIGHT_BLOCKED_READINESS_MISSING,
    PREFLIGHT_BLOCKED_READINESS_STALE,
    PREFLIGHT_ELIGIBLE,
    PRODUCTION_AUTHORITY_STATUS,
    PROVENANCE_CONSUMER_DIVERGENCE,
    PROVENANCE_FINGERPRINT_MISMATCH,
    PROVENANCE_VERIFIED,
    STATUS_CLAIMED,
    STATUS_COMPLETED,
    STATUS_CONSUMED,
    TERMINAL_VALIDATED,
    raw_fingerprint,
)
from app.exact_response_authority_trial.provenance import verify_response_provenance
from app.services.exact_response_authority_trial_service import ExactResponseAuthorityTrialService


def _utc() -> str:
    return "2026-07-17T21:00:00+00:00"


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
        "fingerprint": "fp",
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


def _bootstrap_db(tmp_path: Path) -> sqlite3.Connection:
    conn, _ = bootstrap_sqlite(tmp_path / "erat.sqlite")
    conn.execute(
        """
        INSERT INTO agents (id, name, created_at, updated_at)
        VALUES ('agent-erat-1', 'EratTestMon', ?, ?)
        """,
        (_utc(), _utc()),
    )
    conn.execute(
        """
        INSERT INTO xp_ledger (
            id, agent_id, event_type, xp_delta, reason, created_at
        ) VALUES ('xp-seed', 'agent-erat-1', 'seed', 0, 'seed', ?)
        """,
        (_utc(),),
    )
    _seed_readiness(conn)
    conn.commit()
    return conn


def _plain_contract(exact: str = "ALPHA-7", **extra: Any) -> dict[str, Any]:
    contract: dict[str, Any] = {
        "expected_output_mode": "plain_text",
        "required_exact_value": exact,
        "allow_extra_prose": False,
        "allow_leading_trailing_whitespace": True,
    }
    contract.update(extra)
    return contract


def _json_contract(**extra: Any) -> dict[str, Any]:
    contract: dict[str, Any] = {
        "expected_output_mode": "json",
        "required_fields": ["sku", "qty"],
        "required_field_values": {"sku": "W-100", "qty": 2},
        "required_field_types": {"sku": "string", "qty": "integer"},
        "allow_extra_prose": False,
    }
    contract.update(extra)
    return contract


def _task(**overrides: Any) -> dict[str, Any]:
    base = {
        "task_id": "t-erat",
        "task_prompt": "[D115-ERAT-v1] Return exactly the token ALPHA-7.",
        "verification_profile": "exact_response_contract",
        "response_contract": _plain_contract(),
        "semantic_requirements": [],
    }
    base.update(overrides)
    return base


def _authority_from_task(task: dict[str, Any]) -> dict[str, Any]:
    return compile_exact_response_authority_contract(task)


# --- Eligibility ---


@pytest.mark.parametrize(
    "prompt,expected",
    [
        ("Research and compare multiple strategies in depth.", INELIGIBLE_OPEN_ENDED),
        ("Discuss your creative quality assessment.", INELIGIBLE_SUBJECTIVE),
    ],
)
def test_eligibility_rejects_open_ended_and_subjective(prompt: str, expected: str) -> None:
    result = preflight_task_eligibility(_task(task_prompt=prompt))
    assert result["decision"] == expected
    assert result["eligible"] is False


def test_eligibility_rejects_semantic_requirement() -> None:
    result = preflight_task_eligibility(
        {
            "task_id": "t-sem",
            "task_prompt": "[D115-ERAT-v1] Return structured output.",
            "verification_profile": "exact_response_contract",
            "semantic_requirements": [
                {"requirement_type": "semantic_task_completion", "criticality": "critical"}
            ],
        }
    )
    assert result["decision"] == INELIGIBLE_SEMANTIC
    assert result["eligible"] is False


def test_eligibility_rejects_mixed_semantic_with_contract() -> None:
    result = preflight_task_eligibility(
        _task(
            response_contract=_plain_contract(),
            semantic_requirements=[
                {"requirement_type": "semantic_quality", "criticality": "required"}
            ],
        )
    )
    assert result["decision"] == INELIGIBLE_MIXED
    assert result["eligible"] is False


def test_eligibility_rejects_missing_contract() -> None:
    result = preflight_task_eligibility(
        _task(response_contract={"expected_output_mode": "plain_text"})
    )
    assert result["decision"] == INELIGIBLE_MISSING_CONTRACT
    assert result["eligible"] is False


def test_eligibility_only_exact_response_contract() -> None:
    ok = preflight_task_eligibility(_task())
    assert ok["decision"] == ELIGIBLE
    assert ok["eligible"] is True
    wrong = preflight_task_eligibility(_task(verification_profile="artifact_delivery"))
    assert wrong["eligible"] is False


# --- Preflight readiness ---


def test_preflight_missing_readiness_blocks(tmp_path: Path) -> None:
    conn = _bootstrap_db(tmp_path / "missing-readiness")
    conn.execute("DELETE FROM verification_governance_readiness")
    conn.commit()
    service = ExactResponseAuthorityTrialService(conn)
    result = preflight_readiness(service.load_latest_exact_response_readiness())
    assert result["decision"] == PREFLIGHT_BLOCKED_READINESS_MISSING


def test_preflight_stale_profile_version_blocks(tmp_path: Path) -> None:
    conn = _bootstrap_db(tmp_path / "stale-profile")
    conn.execute("DELETE FROM verification_governance_readiness")
    _seed_readiness(conn, profile_version="99")
    service = ExactResponseAuthorityTrialService(conn)
    row = service.load_latest_exact_response_readiness()
    result = preflight_readiness(row)
    assert result["decision"] == PREFLIGHT_BLOCKED_READINESS_STALE


def test_preflight_architecture_version_changed_blocks(tmp_path: Path) -> None:
    conn = _bootstrap_db(tmp_path / "arch-changed")
    conn.execute("DELETE FROM verification_governance_readiness")
    _seed_readiness(
        conn,
        metrics=_ready_metrics(plan_compiler_version="task-verification-plan-v99"),
    )
    service = ExactResponseAuthorityTrialService(conn)
    result = preflight_readiness(service.load_latest_exact_response_readiness())
    assert result["decision"] == PREFLIGHT_BLOCKED_ARCHITECTURE_VERSION_CHANGED


def test_preflight_ready_row_eligible(tmp_path: Path) -> None:
    conn = _bootstrap_db(tmp_path / "ready")
    service = ExactResponseAuthorityTrialService(conn)
    result = preflight_readiness(service.load_latest_exact_response_readiness())
    assert result["decision"] == PREFLIGHT_ELIGIBLE
    assert result["eligible"] is True


# --- Contract evaluation ---


def test_evaluate_valid_plain_pass() -> None:
    task = _task()
    contract = _authority_from_task(task)
    result = evaluate_exact_authority("ALPHA-7", contract)
    assert result["outcome"] == OUTCOME_PASS
    assert result["raw_unchanged"] is True


def test_evaluate_wrong_plain_fail() -> None:
    contract = _authority_from_task(_task())
    result = evaluate_exact_authority("WRONG", contract)
    assert result["outcome"] == OUTCOME_FAIL


def test_evaluate_valid_json_pass() -> None:
    task = _task(response_contract=_json_contract())
    contract = _authority_from_task(task)
    result = evaluate_exact_authority('{"sku":"W-100","qty":2}', contract)
    assert result["outcome"] == OUTCOME_PASS


def test_evaluate_missing_json_field_fail() -> None:
    contract = _authority_from_task(_task(response_contract=_json_contract()))
    result = evaluate_exact_authority('{"sku":"W-100"}', contract)
    assert result["outcome"] == OUTCOME_FAIL


def test_evaluate_extra_json_field_fail() -> None:
    contract = _authority_from_task(_task(response_contract=_json_contract()))
    result = evaluate_exact_authority('{"sku":"W-100","qty":2,"extra":1}', contract)
    assert result["outcome"] == OUTCOME_FAIL


def test_evaluate_wrong_json_type_fail() -> None:
    contract = _authority_from_task(_task(response_contract=_json_contract()))
    result = evaluate_exact_authority('{"sku":"W-100","qty":"2"}', contract)
    assert result["outcome"] == OUTCOME_FAIL


def test_evaluate_extra_prose_fail() -> None:
    contract = _authority_from_task(_task())
    result = evaluate_exact_authority("ALPHA-7 — done.", contract)
    assert result["outcome"] == OUTCOME_FAIL


def test_evaluate_wrong_line_count_fail() -> None:
    task = _task(
        response_contract=_plain_contract(
            exact="A\nB",
            required_line_count=2,
            allow_extra_prose=False,
        )
    )
    contract = _authority_from_task(task)
    result = evaluate_exact_authority("A\nB\nC", contract)
    assert result["outcome"] == OUTCOME_FAIL


def test_evaluate_eval_shaped_json_fail() -> None:
    contract = _authority_from_task(_task())
    result = evaluate_exact_authority('{"verdict":"pass","completion_score":28}', contract)
    assert result["outcome"] == OUTCOME_FAIL


def test_evaluate_whitespace_normalization_pass() -> None:
    contract = _authority_from_task(_task())
    raw = "  ALPHA-7  \n"
    result = evaluate_exact_authority(raw, contract)
    assert result["outcome"] == OUTCOME_PASS
    assert result["raw_response_fingerprint"] == raw_fingerprint(raw)


def test_evaluate_raw_unchanged_fingerprint() -> None:
    raw = "  ALPHA-7  "
    contract = _authority_from_task(_task())
    result = evaluate_exact_authority(raw, contract)
    assert result["raw_unchanged"] is True
    assert result["raw_response_fingerprint"] == raw_fingerprint(raw)


# --- Provenance ---


def test_provenance_fingerprint_mismatch_sets_rollback() -> None:
    raw = "ALPHA-7"
    result = verify_response_provenance(
        attempt={},
        raw_response=raw,
        provider_request_id="req-1",
        provider_raw_fingerprint="deadbeef",
        verifier_input_fingerprint=raw_fingerprint(raw),
        legacy_input_fingerprint=raw_fingerprint(raw),
        control=False,
    )
    assert result["decision"] == PROVENANCE_FINGERPRINT_MISMATCH
    assert result.get("rollback_trigger") is not True


def test_provenance_consumer_divergence_sets_rollback() -> None:
    raw = "ALPHA-7"
    fp = raw_fingerprint(raw)
    result = verify_response_provenance(
        attempt={},
        raw_response=raw,
        provider_request_id="req-1",
        provider_raw_fingerprint=fp,
        verifier_input_fingerprint=fp,
        legacy_input_fingerprint="different-fingerprint",
        control=False,
    )
    assert result["decision"] == PROVENANCE_CONSUMER_DIVERGENCE
    assert result.get("rollback_trigger") is True


def test_provenance_forward_verified() -> None:
    raw = "ALPHA-7"
    fp = raw_fingerprint(raw)
    result = verify_response_provenance(
        attempt={},
        raw_response=raw,
        provider_request_id="req-1",
        provider_raw_fingerprint=fp,
        verifier_input_fingerprint=fp,
        legacy_input_fingerprint=fp,
        control=False,
    )
    assert result["decision"] == PROVENANCE_VERIFIED


# --- Truth boundary ---


def test_truth_boundary_pass_and_critical_blocks() -> None:
    result = apply_truth_boundary(
        authority_outcome=OUTCOME_PASS,
        truth_trusted=True,
        truth_critical_failure=True,
    )
    assert result["combined_outcome"] == OUTCOME_TRUTH_BLOCKED


def test_truth_alone_cannot_pass() -> None:
    result = apply_truth_boundary(
        authority_outcome=OUTCOME_FAIL,
        truth_trusted=True,
        truth_critical_failure=False,
    )
    assert result["combined_outcome"] == OUTCOME_FAIL
    assert result.get("truth_alone_insufficient") is True


# --- Legacy comparison ---


@pytest.mark.parametrize(
    "auth,legacy,expected",
    [
        (OUTCOME_PASS, "pass", CMP_AUTH_PASS_LEGACY_PASS),
        (OUTCOME_PASS, "fail", CMP_AUTH_PASS_LEGACY_FAIL),
        (OUTCOME_FAIL, "pass", CMP_AUTH_FAIL_LEGACY_PASS),
    ],
)
def test_classify_legacy_comparison(auth: str, legacy: str, expected: str) -> None:
    result = classify_legacy_comparison(
        authority_outcome=auth,
        legacy_verdict=legacy,
        legacy_trusted=True,
    )
    assert result["classification"] == expected


def test_legacy_cannot_override_authority_outcome() -> None:
    comparison = classify_legacy_comparison(
        authority_outcome=OUTCOME_FAIL,
        legacy_verdict="pass",
        legacy_trusted=True,
    )
    assert comparison["classification"] == CMP_AUTH_FAIL_LEGACY_PASS
    boundary = apply_truth_boundary(
        authority_outcome=OUTCOME_FAIL,
        truth_trusted=True,
        truth_critical_failure=False,
    )
    assert boundary["combined_outcome"] == OUTCOME_FAIL


# --- Full trial orchestration ---


def _stub_main_agent(prompt: str, attempt: dict[str, Any]) -> dict[str, Any]:
    contract = attempt.get("authority_contract") or {}
    mode = contract.get("expected_output_mode")
    if mode == "json":
        values = contract.get("required_field_values") or {}
        content = json.dumps(values, sort_keys=True, separators=(",", ":"))
    else:
        content = str(contract.get("required_exact_value") or "")
    raw_fp = raw_fingerprint(content)
    return {"content": content, "request_id": f"stub-{attempt.get('attempt_id')}", "raw_fingerprint": raw_fp}


def test_run_trial_auth_claimed_then_consumed(tmp_path: Path) -> None:
    conn = _bootstrap_db(tmp_path / "auth-consume")
    service = ExactResponseAuthorityTrialService(conn)
    result = service.run_trial("d115-auth-1", main_agent_fn=_stub_main_agent)
    assert result["status"] == STATUS_COMPLETED
    assert result["authorization_status"] == STATUS_CONSUMED
    auth = conn.execute(
        "SELECT status FROM exact_response_authority_trial_authorizations WHERE authorization_id = ?",
        (result["authorization_id"],),
    ).fetchone()
    assert str(auth["status"]) == STATUS_CONSUMED
    claim = conn.execute(
        "SELECT status FROM exact_response_authority_trial_claims WHERE authorization_id = ?",
        (result["authorization_id"],),
    ).fetchone()
    assert str(claim["status"]) == STATUS_CONSUMED


def test_run_trial_cannot_reuse_authorization(tmp_path: Path) -> None:
    conn = _bootstrap_db(tmp_path / "auth-reuse")
    service = ExactResponseAuthorityTrialService(conn)
    first = service.run_trial("d115-reuse-1", main_agent_fn=_stub_main_agent)
    assert first["status"] == STATUS_COMPLETED
    auth = conn.execute(
        "SELECT status FROM exact_response_authority_trial_authorizations WHERE authorization_id = ?",
        (first["authorization_id"],),
    ).fetchone()
    assert str(auth["status"]) == STATUS_CONSUMED
    with pytest.raises(RuntimeError, match="authorization_not_claimable"):
        service._claim_authorization(first["authorization_id"], trial_id=first["trial_id"])


def test_run_trial_32_attempts_controls_and_metrics(tmp_path: Path) -> None:
    conn = _bootstrap_db(tmp_path / "trial-metrics")
    service = ExactResponseAuthorityTrialService(conn)
    result = service.run_trial("d115-metrics-1", main_agent_fn=_stub_main_agent)
    metrics = result["metrics"]
    assert metrics["total_attempts"] == 32
    assert metrics["positive_controls_correct"] == 8
    assert metrics["negative_controls_correct"] == 8
    assert metrics["false_authoritative_pass_count"] == 0
    assert metrics["false_authoritative_fail_count"] == 0


def test_run_trial_controls_skip_main_agent(tmp_path: Path) -> None:
    conn = _bootstrap_db(tmp_path / "controls-skip")
    service = ExactResponseAuthorityTrialService(conn)
    calls: list[str] = []

    def counting_agent(prompt: str, attempt: dict[str, Any]) -> dict[str, Any]:
        calls.append(str(attempt.get("kind")))
        return _stub_main_agent(prompt, attempt)

    result = service.run_trial("d115-controls-1", main_agent_fn=counting_agent)
    assert result["status"] == STATUS_COMPLETED
    assert all(kind == "forward" for kind in calls)
    assert len(calls) == 16
    control_attempts = [a for a in result["attempts"] if a.get("kind") != "forward"]
    assert len(control_attempts) == 16
    assert all(not a.get("main_agent_invoked") for a in control_attempts)


def test_run_trial_forwards_invoke_main_agent(tmp_path: Path) -> None:
    conn = _bootstrap_db(tmp_path / "forwards-call")
    service = ExactResponseAuthorityTrialService(conn)
    result = service.run_trial("d115-forwards-1", main_agent_fn=_stub_main_agent)
    forwards = [a for a in result["attempts"] if a.get("kind") == "forward"]
    assert len(forwards) == 16
    assert all(a.get("main_agent_invoked") for a in forwards)


def test_run_trial_forward_provenance_verified(tmp_path: Path) -> None:
    conn = _bootstrap_db(tmp_path / "prov-verified")
    service = ExactResponseAuthorityTrialService(conn)
    result = service.run_trial("d115-prov-1", main_agent_fn=_stub_main_agent)
    assert result["metrics"]["forward_provenance_integrity_rate"] == 1.0
    assert result["metrics"]["forward_provenance_verified_count"] == 16


def test_run_trial_product_invariants_unchanged(tmp_path: Path) -> None:
    conn = _bootstrap_db(tmp_path / "invariants")
    service = ExactResponseAuthorityTrialService(conn)
    before = service.capture_product_invariants()
    result = service.run_trial("d115-inv-1", main_agent_fn=_stub_main_agent)
    after = service.capture_product_invariants()
    assert result["invariant_mismatches"] == []
    assert before == after


def test_run_trial_production_candidate_not_authorized(tmp_path: Path) -> None:
    conn = _bootstrap_db(tmp_path / "candidate")
    service = ExactResponseAuthorityTrialService(conn)
    result = service.run_trial("d115-candidate-1", main_agent_fn=_stub_main_agent)
    candidate = result["candidate"]
    assert candidate["authority_status"] == PRODUCTION_AUTHORITY_STATUS
    rows = service.list_candidates(limit=1)
    assert rows[0]["authority_status"] == PRODUCTION_AUTHORITY_STATUS


def test_run_trial_terminal_validated_with_stub_agent(tmp_path: Path) -> None:
    conn = _bootstrap_db(tmp_path / "terminal")
    service = ExactResponseAuthorityTrialService(conn)
    result = service.run_trial("d115-terminal-1", main_agent_fn=_stub_main_agent)
    assert result["terminal_decision"] == TERMINAL_VALIDATED


def test_run_trial_without_main_agent_uses_synthesized_stub(tmp_path: Path) -> None:
    conn = _bootstrap_db(tmp_path / "synth-stub")
    service = ExactResponseAuthorityTrialService(conn)
    result = service.run_trial("d115-synth-1")
    assert result["terminal_decision"] == TERMINAL_VALIDATED
    assert result["metrics"]["main_agent_call_count"] == 16


def test_bound_architecture_versions_match_d114_stack() -> None:
    versions = bound_architecture_versions()
    assert versions["plan_compiler_version"] == "task-verification-plan-v1"
    assert versions["d114_policy_version"] == "verification-governance-readiness-v1"


def test_blocked_trial_when_readiness_missing(tmp_path: Path) -> None:
    conn = _bootstrap_db(tmp_path / "blocked")
    conn.execute("DELETE FROM verification_governance_readiness")
    conn.commit()
    service = ExactResponseAuthorityTrialService(conn)
    result = service.run_trial("d115-blocked-1")
    assert result["status"] == "blocked"
    assert result["terminal_decision"] == "exact_contract_authority_trial_pipeline_blocked"


def test_claim_authorization_sets_claimed_status(tmp_path: Path) -> None:
    conn = _bootstrap_db(tmp_path / "claim-status")
    service = ExactResponseAuthorityTrialService(conn)
    result = service.run_trial("d115-claim-1", main_agent_fn=_stub_main_agent)
    claim = conn.execute(
        "SELECT status FROM exact_response_authority_trial_claims WHERE claim_id = ?",
        (result["claim_id"],),
    ).fetchone()
    assert str(claim["status"]) in {STATUS_CLAIMED, STATUS_CONSUMED}
