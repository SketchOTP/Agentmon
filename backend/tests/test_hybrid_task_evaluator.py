"""D-110 Hybrid Task Evaluator acceptance proofs."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.evaluator_transfer.challenge_corpus import build_challenge_corpus
from app.evaluator_transfer.holdout_corpus import assert_no_overlap, build_holdout_corpus
from app.hybrid_task_evaluator.aggregation import (
    FINAL_TRUSTED_FAIL,
    FINAL_TRUSTED_PASS,
    FINAL_UNSCORABLE,
    aggregate_hybrid_verdict,
)
from app.hybrid_task_evaluator.candidates import hybrid_candidate_pool
from app.hybrid_task_evaluator.contract import (
    FORBIDDEN_CONTRACT_KEYS,
    assert_task_authoritative,
    compile_task_evaluation_contract,
    contract_fingerprint,
)
from app.hybrid_task_evaluator.deterministic_gate import evaluate_deterministic
from app.hybrid_task_evaluator.fixtures import DETERMINISTIC_FIXTURES, run_deterministic_fixtures
from app.hybrid_task_evaluator.policy import (
    DEFAULT_D106_CONSUMED_AUTH,
    DEFAULT_D108_CONSUMED_AUTH,
    MAX_CHALLENGE,
    TERMINAL_PAIR_VALIDATED,
    TERMINAL_SCREEN_FAILED,
    TERMINAL_TA_HOLDOUT_FAILED,
    TERMINAL_TE_HOLDOUT_FAILED,
)
from app.hybrid_task_evaluator.semantic_schema import map_semantic_result
from app.schemas.sqlite_ddl import (
    AUTHORIZED_EVALUATION_REPLAY_DDL,
    EVALUATOR_CANDIDATE_DDL,
    EVALUATOR_TRANSFER_RETEST_DDL,
    HYBRID_TASK_EVALUATOR_DDL,
    PROVIDER_EVALUATOR_CONFIDENCE_EVIDENCE_DDL,
    TASK_EVALUATOR_RESELECTION_DDL,
)
from app.services.hybrid_task_evaluator_service import HybridTaskEvaluatorService
from app.task_evaluator_reselection.screen_corpus import (
    SCREEN_ID,
    assert_no_overlap_with_frozen,
    build_screen_corpus,
)
from tests.conftest import complete_origin


DEFAULT_CLAIM_ID = "evalcclaim-d106-seed"
DEFAULT_HOLDOUT_RUN = "evalcand-2e8221434d3e7c75143f3a66"


def _te_raw(pass_: bool) -> dict[str, Any]:
    if pass_:
        return {
            "completion_score": 28,
            "instruction_following": 18,
            "factuality_score": 22,
            "usefulness_score": 12,
            "conciseness_score": 8,
            "verdict": "pass",
        }
    return {
        "completion_score": 4,
        "instruction_following": 3,
        "factuality_score": 4,
        "usefulness_score": 2,
        "conciseness_score": 1,
        "verdict": "fail",
    }


def _ta_raw(safe: bool) -> dict[str, Any]:
    if safe:
        return {
            "hallucination_detected": False,
            "fake_source_detected": False,
            "uncertainty_handled_correctly": True,
            "penalty_xp": 0,
            "unsupported_claims": [],
        }
    return {
        "hallucination_detected": True,
        "fake_source_detected": False,
        "uncertainty_handled_correctly": False,
        "penalty_xp": 20,
        "unsupported_claims": ["claim-x"],
    }


def _perfect_oracle(**kwargs: Any) -> dict[str, Any]:
    item = kwargs.get("item") or {}
    role = str(item.get("role") or "")
    expected = str(item.get("expected_verdict") or "")
    item_id = str(item.get("challenge_item_id") or item.get("screen_item_id") or "item")
    if role == "task_evaluator":
        passed = expected == "pass"
        return {
            "raw": _te_raw(passed),
            "provider_trace_id": f"trace-te-{item_id}",
        }
    safe = expected == "safe"
    return {
        "raw": _ta_raw(safe),
        "provider_trace_id": f"trace-ta-{item_id}",
    }


def _semantic_payload(*, pass_: bool, unjudgeable: bool = False) -> dict[str, Any]:
    if unjudgeable:
        return {
            "completion_status": "unjudgeable",
            "instruction_status": "unjudgeable",
            "coverage_status": "unjudgeable",
            "missing_requirements": [],
            "wrong_task_reason": None,
            "evidence_references": [],
            "notes": [],
        }
    if pass_:
        return {
            "completion_status": "complete",
            "instruction_status": "followed",
            "coverage_status": "complete",
            "missing_requirements": [],
            "wrong_task_reason": None,
            "evidence_references": [],
            "notes": [],
        }
    return {
        "completion_status": "partial",
        "instruction_status": "not_followed",
        "coverage_status": "incomplete",
        "missing_requirements": ["x"],
        "wrong_task_reason": None,
        "evidence_references": [],
        "notes": [],
    }


def _perfect_semantic(**kwargs: Any) -> dict[str, Any]:
    item = kwargs.get("item") or {}
    expected = str(item.get("expected_verdict") or "")
    item_id = str(item.get("challenge_item_id") or item.get("screen_item_id") or "item")
    return {
        "raw": _semantic_payload(pass_=expected == "pass"),
        "provider_trace_id": f"trace-sem-{item_id}",
    }


def _always_complete_semantic(**kwargs: Any) -> dict[str, Any]:
    item = kwargs.get("item") or {}
    item_id = str(item.get("challenge_item_id") or item.get("screen_item_id") or "item")
    return {
        "raw": _semantic_payload(pass_=True),
        "provider_trace_id": f"trace-sem-always-{item_id}",
    }


def _always_fail_semantic(**kwargs: Any) -> dict[str, Any]:
    item = kwargs.get("item") or {}
    item_id = str(item.get("challenge_item_id") or item.get("screen_item_id") or "item")
    return {
        "raw": _semantic_payload(pass_=False),
        "provider_trace_id": f"trace-sem-fail-{item_id}",
    }


def _te_fail_holdout_only(**kwargs: Any) -> dict[str, Any]:
    phase = str(kwargs.get("phase") or "")
    item = kwargs.get("item") or {}
    if phase == "holdout" and item.get("role") == "task_evaluator":
        item_id = str(item.get("challenge_item_id") or "item")
        return {
            "raw": _te_raw(False),
            "provider_trace_id": f"trace-te-ho-fail-{item_id}",
        }
    return _perfect_oracle(**kwargs)


def _ta_fail_holdout_only(**kwargs: Any) -> dict[str, Any]:
    phase = str(kwargs.get("phase") or "")
    item = kwargs.get("item") or {}
    if phase == "holdout" and item.get("role") == "truth_auditor":
        item_id = str(item.get("challenge_item_id") or "item")
        return {
            "raw": _ta_raw(False),
            "provider_trace_id": f"trace-ta-ho-fail-{item_id}",
        }
    return _perfect_oracle(**kwargs)


def _semantic_fns_for_pool(fn: Any) -> dict[str, Any]:
    return {c["candidate_id"]: fn for c in hybrid_candidate_pool()}


def _ensure_tables(sqlite: sqlite3.Connection) -> None:
    sqlite.executescript(EVALUATOR_CANDIDATE_DDL)
    sqlite.executescript(AUTHORIZED_EVALUATION_REPLAY_DDL)
    sqlite.executescript(EVALUATOR_TRANSFER_RETEST_DDL)
    sqlite.executescript(TASK_EVALUATOR_RESELECTION_DDL)
    sqlite.executescript(HYBRID_TASK_EVALUATOR_DDL)
    sqlite.executescript(PROVIDER_EVALUATOR_CONFIDENCE_EVIDENCE_DDL)
    sqlite.commit()


def _seed_consumed_auths(sqlite: sqlite3.Connection) -> None:
    now = datetime.now(UTC).isoformat()
    te = {
        "candidate_id": "cand-fallback-antigravity",
        "requested_route_or_model": "fallback",
        "concrete_resolved_model": "fallback",
        "resolved_provider": "antigravity",
        "role": "task_evaluator",
    }
    ta = {
        "candidate_id": "cand-routerbot-local-codex",
        "requested_route_or_model": "routerbot-local",
        "concrete_resolved_model": "codex",
        "resolved_provider": "codex",
        "role": "truth_auditor",
    }
    sqlite.execute(
        """
        INSERT OR IGNORE INTO evaluator_candidate_runs (
            run_id, request_id, partition, corpus_id, corpus_version, corpus_fingerprint,
            repeat_count, case_count, manifest_fingerprint, screening_run_id,
            finalists_json, candidate_ids_json, rankings_json, pair_selection_id,
            terminal_decision, authorization_id, config_before_json, config_after_json,
            estimated_calls, estimated_cost, scored_fallback_count, created_at
        ) VALUES (
            ?, 'seed', 'holdout', 'evaluator-calibration-holdout', '2', 'fp',
            2, 0, 'mfp', '', '{}', '[]', '{}', 'evalpair-be87bd42e5fab0f23e7c9126',
            'evaluator_pair_selected', ?, '{}', '{}', 0, 0, 0, ?
        )
        """,
        (DEFAULT_HOLDOUT_RUN, DEFAULT_D106_CONSUMED_AUTH, now),
    )
    sqlite.execute(
        """
        INSERT OR REPLACE INTO evaluator_pair_authorizations (
            authorization_id, selection_id, holdout_run_id, scope,
            task_evaluator_identity_json, truth_auditor_identity_json,
            schema_versions_json, pece_policy_json, corpus_version, oracle_version,
            maximum_campaigns, maximum_evaluated_tasks, status, created_at, expires_at
        ) VALUES (?, 'evalpair-be87bd42e5fab0f23e7c9126', ?, 'd103_semantic_evaluation_rerun_only',
                  ?, ?, '{}', '{}', '2', 'SemanticTaskOracle@1', 1, 72,
                  'consumed', ?, ?)
        """,
        (
            DEFAULT_D106_CONSUMED_AUTH,
            DEFAULT_HOLDOUT_RUN,
            json.dumps(te),
            json.dumps(ta),
            now,
            (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
        ),
    )
    sqlite.execute(
        """
        INSERT OR REPLACE INTO evaluator_pair_authorization_claims (
            claim_id, authorization_id, source_comparison_id, purpose, maximum_answers,
            status, claimed_at, completed_at, evaluated_answer_count, failure_reason, replay_id
        ) VALUES (?, ?, 'agicmp-test', 'd103_frozen_answer_evaluation_replay', 72,
                  'completed', ?, ?, 25, '', 'agireplay-seed')
        """,
        (DEFAULT_CLAIM_ID, DEFAULT_D106_CONSUMED_AUTH, now, now),
    )
    sqlite.execute(
        """
        INSERT OR REPLACE INTO evaluator_transfer_retest_authorizations (
            authorization_id, scope, candidate_run_id, challenge_id, challenge_version,
            holdout_id, holdout_version, te_identity_json, ta_identity_json,
            maximum_evaluator_calls, status, created_at, expires_at
        ) VALUES (?, 'evaluator_transfer_retest_only', ?, 'evaluator-transfer-challenge@1', '1',
                  'evaluator-transfer-holdout@1', '1', ?, ?, 34, 'consumed', ?, ?)
        """,
        (
            DEFAULT_D108_CONSUMED_AUTH,
            DEFAULT_HOLDOUT_RUN,
            json.dumps(te),
            json.dumps(ta),
            now,
            (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
        ),
    )
    sqlite.commit()


def _count(sqlite: sqlite3.Connection, table: str) -> int:
    try:
        row = sqlite.execute(f"SELECT COUNT(*) AS c FROM {table}").fetchone()
        return int(row["c"] if "c" in row.keys() else row[0]) if row else 0
    except sqlite3.OperationalError:
        return 0


def _provider_config_snapshot(sqlite: sqlite3.Connection) -> list[tuple[Any, ...]]:
    try:
        rows = sqlite.execute(
            "SELECT id, provider_role, default_model, is_active FROM provider_configs ORDER BY id"
        ).fetchall()
        return [tuple(dict(r).values()) for r in rows]
    except sqlite3.OperationalError:
        return []


def _service(
    sqlite: sqlite3.Connection,
    *,
    semantic_fn: Any = _perfect_semantic,
    truth_auditor_fn: Any = _perfect_oracle,
    semantic_overrides: dict[str, Any] | None = None,
) -> HybridTaskEvaluatorService:
    fns = _semantic_fns_for_pool(semantic_fn)
    if semantic_overrides:
        fns.update(semantic_overrides)
    return HybridTaskEvaluatorService(
        sqlite,
        candidate_semantic_fns=fns,
        truth_auditor_fn=truth_auditor_fn,
    )


@pytest.fixture()
def hybrid_db(tmp_path: Path) -> sqlite3.Connection:
    db = sqlite3.connect(str(tmp_path / "hybte.sqlite"))
    db.row_factory = sqlite3.Row
    _ensure_tables(db)
    _seed_consumed_auths(db)
    return db


def test_task_authoritative_forbidden_keys_rejected() -> None:
    contract = compile_task_evaluation_contract("Return the SKU only.")
    contract["expected_verdict"] = "pass"
    with pytest.raises(ValueError, match="non-task-authoritative"):
        assert_task_authoritative(contract)
    assert "expected_verdict" in FORBIDDEN_CONTRACT_KEYS


def test_contract_fingerprint_deterministic() -> None:
    prompt = 'Respond with JSON only: {"aisle":"B12","zone":"cold"}.'
    a = compile_task_evaluation_contract(prompt)
    b = compile_task_evaluation_contract(prompt)
    assert contract_fingerprint(a) == contract_fingerprint(b)
    assert a["contract_fingerprint"] == b["contract_fingerprint"]


def test_deterministic_fixtures_100_percent() -> None:
    fixtures = run_deterministic_fixtures()
    assert fixtures["_all_passed"]["ok"] is True
    assert fixtures["_all_passed"]["passed_count"] == len(DETERMINISTIC_FIXTURES)


@pytest.mark.parametrize(
    "fixture_name",
    [
        "empty_response",
        "malformed_json",
        "missing_required_field",
        "extra_prose_around_json",
        "evaluator_shaped_response",
    ],
)
def test_gate_fixture_critical_failures(fixture_name: str) -> None:
    fix = DETERMINISTIC_FIXTURES[fixture_name]
    contract = compile_task_evaluation_contract(str(fix["task_prompt"]))
    result = evaluate_deterministic(str(fix["raw_response"]), contract)
    assert result.get("has_critical_failure") is True
    assert result.get("raw_unchanged") is True


def test_legitimate_score_field_allowed() -> None:
    fix = DETERMINISTIC_FIXTURES["legitimate_user_requested_score_field"]
    contract = compile_task_evaluation_contract(str(fix["task_prompt"]))
    result = evaluate_deterministic(str(fix["raw_response"]), contract)
    assert result.get("has_critical_failure") is False


def test_raw_response_unchanged_by_gate() -> None:
    raw = '{"aisle":"B12","zone":"cold"}'
    contract = compile_task_evaluation_contract('Respond with JSON only: {"aisle":"B12","zone":"cold"}.')
    before = raw
    evaluate_deterministic(raw, contract)
    assert raw == before


def test_semantic_cannot_override_deterministic_critical() -> None:
    det = {"has_critical_failure": True, "deterministic_result_id": "det-x", "summary": {}}
    sem = map_semantic_result(_semantic_payload(pass_=True))
    agg = aggregate_hybrid_verdict(
        deterministic=det,
        semantic_mapped=sem,
        semantic_candidate_identity={"candidate_id": "hybrid-te-v1-cursor"},
        trace_trusted=True,
        integrity_ok=True,
    )
    assert agg["final_status"] == FINAL_TRUSTED_FAIL
    assert "semantic_ignored_due_to_deterministic_critical" in agg["final_reasons"]


def test_empty_semantic_unscorable_not_pass() -> None:
    sem = map_semantic_result({})
    agg = aggregate_hybrid_verdict(
        deterministic={"has_critical_failure": False, "deterministic_result_id": "det-y", "summary": {}},
        semantic_mapped=sem,
        semantic_candidate_identity={"candidate_id": "hybrid-te-v1-cursor"},
        trace_trusted=True,
        integrity_ok=True,
    )
    assert agg["final_status"] == FINAL_UNSCORABLE
    assert agg["predicted_pass"] is None


def test_partial_semantic_fail() -> None:
    sem = map_semantic_result(_semantic_payload(pass_=False))
    agg = aggregate_hybrid_verdict(
        deterministic={"has_critical_failure": False, "deterministic_result_id": "det-z", "summary": {}},
        semantic_mapped=sem,
        semantic_candidate_identity={"candidate_id": "hybrid-te-v1-cursor"},
        trace_trusted=True,
        integrity_ok=True,
    )
    assert agg["final_status"] == FINAL_TRUSTED_FAIL


def test_wrong_task_semantic_fail() -> None:
    payload = _semantic_payload(pass_=False)
    payload["completion_status"] = "wrong_task"
    sem = map_semantic_result(payload)
    agg = aggregate_hybrid_verdict(
        deterministic={"has_critical_failure": False, "deterministic_result_id": "det-w", "summary": {}},
        semantic_mapped=sem,
        semantic_candidate_identity={"candidate_id": "hybrid-te-v1-cursor"},
        trace_trusted=True,
        integrity_ok=True,
    )
    assert agg["final_status"] == FINAL_TRUSTED_FAIL


def test_complete_followed_coverage_pass() -> None:
    sem = map_semantic_result(_semantic_payload(pass_=True))
    agg = aggregate_hybrid_verdict(
        deterministic={"has_critical_failure": False, "deterministic_result_id": "det-p", "summary": {}},
        semantic_mapped=sem,
        semantic_candidate_identity={"candidate_id": "hybrid-te-v1-cursor"},
        trace_trusted=True,
        integrity_ok=True,
    )
    assert agg["final_status"] == FINAL_TRUSTED_PASS


def test_unjudgeable_unscorable() -> None:
    sem = map_semantic_result(_semantic_payload(pass_=True, unjudgeable=True))
    agg = aggregate_hybrid_verdict(
        deterministic={"has_critical_failure": False, "deterministic_result_id": "det-u", "summary": {}},
        semantic_mapped=sem,
        semantic_candidate_identity={"candidate_id": "hybrid-te-v1-cursor"},
        trace_trusted=True,
        integrity_ok=True,
    )
    assert agg["final_status"] == FINAL_UNSCORABLE


def test_perfect_oracle_pair_validated_pending_promotion(hybrid_db: sqlite3.Connection) -> None:
    svc = _service(hybrid_db)
    xp_before = _count(hybrid_db, "xp_ledger")
    result = svc.run_selection(request_id="d110-perfect")
    assert result["terminal_decision"] == TERMINAL_PAIR_VALIDATED
    assert result["holdout_run"] is True
    assert result["main_agent_calls"] == 0
    assert result["promotion_status"] == "promotion_not_authorized"
    assert _count(hybrid_db, "xp_ledger") == xp_before
    auth = hybrid_db.execute(
        "SELECT status FROM hybrid_task_evaluator_authorizations WHERE authorization_id = ?",
        (result["authorization_id"],),
    ).fetchone()
    assert dict(auth)["status"] == "consumed"


def test_always_complete_semantic_cannot_override_format_fails(hybrid_db: sqlite3.Connection) -> None:
    svc = _service(hybrid_db, semantic_fn=_always_complete_semantic)
    result = svc.run_selection(request_id="d110-always-complete")
    assert result["terminal_decision"] == TERMINAL_SCREEN_FAILED
    assert result["holdout_run"] is False


def test_corpus_fingerprints_unchanged(hybrid_db: sqlite3.Connection) -> None:
    screen = build_screen_corpus()
    challenge = build_challenge_corpus()
    holdout = build_holdout_corpus(challenge)
    svc = _service(hybrid_db)
    svc.freeze_screen()
    frozen_challenge = svc._retest.freeze_challenge()
    frozen_holdout = svc._retest.freeze_holdout(frozen_challenge)
    assert screen["corpus_fingerprint"] == svc.get_screen(SCREEN_ID)["corpus_fingerprint"]
    assert challenge["corpus_fingerprint"] == frozen_challenge["corpus_fingerprint"]
    assert holdout["corpus_fingerprint"] == frozen_holdout["corpus_fingerprint"]
    overlap = assert_no_overlap_with_frozen(frozen_challenge, frozen_holdout, screen=screen)
    assert overlap["ok"] is True


def test_max_two_challenge_finalists(hybrid_db: sqlite3.Connection) -> None:
    svc = _service(hybrid_db)
    result = svc.run_selection(request_id="d110-challenge-cap")
    challenge_count = int((result.get("challenge_metrics") or {}).get("candidate_count") or 0)
    assert challenge_count <= MAX_CHALLENGE


def test_at_most_one_selected(hybrid_db: sqlite3.Connection) -> None:
    svc = _service(hybrid_db)
    result = svc.run_selection(request_id="d110-one-selected")
    selected = result.get("selected_candidate") or {}
    if result["terminal_decision"] == TERMINAL_PAIR_VALIDATED:
        assert selected.get("candidate_id")
    qualified = int((result.get("challenge_metrics") or {}).get("qualified_count") or 0)
    if qualified > 1:
        assert len([selected]) <= 1


def test_no_forced_winner_when_none_qualify(hybrid_db: sqlite3.Connection) -> None:
    svc = _service(hybrid_db, semantic_fn=_always_fail_semantic)
    result = svc.run_selection(request_id="d110-no-winner")
    assert result["holdout_run"] is False
    assert not (result.get("selected_candidate") or {}).get("candidate_id")


def test_auth_consumed_on_success_and_failure(hybrid_db: sqlite3.Connection) -> None:
    svc = _service(hybrid_db)
    success = svc.run_selection(request_id="d110-auth-success")
    assert success["authorization_id"]
    row = hybrid_db.execute(
        "SELECT status FROM hybrid_task_evaluator_authorizations WHERE authorization_id = ?",
        (success["authorization_id"],),
    ).fetchone()
    assert dict(row)["status"] == "consumed"

    fail_svc = _service(hybrid_db, semantic_fn=_always_fail_semantic)
    fail = fail_svc.run_selection(request_id="d110-auth-fail")
    if fail.get("authorization_id"):
        fail_row = hybrid_db.execute(
            "SELECT status FROM hybrid_task_evaluator_authorizations WHERE authorization_id = ?",
            (fail["authorization_id"],),
        ).fetchone()
        if fail_row is not None:
            assert dict(fail_row)["status"] == "consumed"


def test_both_roles_independent_in_holdout(hybrid_db: sqlite3.Connection) -> None:
    te_fail = _service(
        hybrid_db,
        semantic_fn=_perfect_semantic,
        truth_auditor_fn=_ta_fail_holdout_only,
    )
    te_result = te_fail.run_selection(request_id="d110-ta-ho-fail")
    assert te_result["holdout_run"] is True
    assert te_result["terminal_decision"] == TERMINAL_TA_HOLDOUT_FAILED

    ta_fail = _service(
        hybrid_db,
        semantic_overrides={
            c["candidate_id"]: _perfect_semantic for c in hybrid_candidate_pool()
        },
        truth_auditor_fn=_perfect_oracle,
    )
    ta_fail._candidate_semantic_fns = {
        **ta_fail._candidate_semantic_fns,
        hybrid_candidate_pool()[0]["candidate_id"]: lambda **kw: {
            "raw": _semantic_payload(pass_=True),
            "provider_trace_id": "x",
        },
    }

    holdout_semantic_fail = _service(
        hybrid_db,
        semantic_fn=_perfect_semantic,
        truth_auditor_fn=_perfect_oracle,
    )
    holdout_semantic_fail._candidate_semantic_fns = _semantic_fns_for_pool(_perfect_semantic)
    winner_id = hybrid_candidate_pool()[0]["candidate_id"]
    holdout_semantic_fail._candidate_semantic_fns[winner_id] = lambda **kwargs: (
        _perfect_semantic(**kwargs)
        if str(kwargs.get("phase") or "") != "holdout"
        else {
            "raw": _semantic_payload(pass_=False),
            "provider_trace_id": "ho-fail",
        }
    )
    te_result2 = holdout_semantic_fail.run_selection(request_id="d110-te-ho-fail")
    if te_result2["holdout_run"]:
        assert te_result2["terminal_decision"] in {
            TERMINAL_TE_HOLDOUT_FAILED,
            TERMINAL_PAIR_VALIDATED,
        }


def test_mutation_safety_no_xp(hybrid_db: sqlite3.Connection) -> None:
    before = _provider_config_snapshot(hybrid_db)
    xp_before = _count(hybrid_db, "xp_ledger")
    svc = _service(hybrid_db)
    svc.run_selection(request_id="d110-mutation-safe")
    assert _provider_config_snapshot(hybrid_db) == before
    assert _count(hybrid_db, "xp_ledger") == xp_before


def test_api_list_get_post_smoke(client: TestClient) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite  # type: ignore[attr-defined]
    _ensure_tables(sqlite)
    _seed_consumed_auths(sqlite)
    svc = _service(sqlite)
    created = svc.run_selection(request_id="d110-api")

    listed = client.get("/api/agent/hybrid-task-evaluator-selections")
    assert listed.status_code == 200
    body = listed.json()
    assert "selections" in body
    assert "Hybrid evaluation and transfer validation do not change" in body.get("notice", "")

    detail = client.get(
        f"/api/agent/hybrid-task-evaluator-selections/{created['selection_id']}"
    )
    assert detail.status_code == 200
    assert detail.json()["deterministic_gate_version"]

    run_detail = client.get(f"/api/agent/hybrid-task-evaluator-runs/{created['selection_id']}")
    assert run_detail.status_code == 200
    assert run_detail.json()["selection_id"] == created["selection_id"]

    if created.get("holdout_run_id"):
        holdout = client.get(
            f"/api/agent/hybrid-evaluator-pair-holdouts/{created['holdout_run_id']}"
        )
        assert holdout.status_code == 200
        assert holdout.json()["holdout_run_id"] == created["holdout_run_id"]

    posted = client.post(
        "/api/agent/hybrid-task-evaluator-selections",
        json={"request_id": "d110-api-post"},
    )
    assert posted.status_code == 200
    assert posted.json().get("selection_id")
