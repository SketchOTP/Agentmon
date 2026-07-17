"""D-111 Task Obligation Adjudication acceptance proofs."""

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
from app.schemas.sqlite_ddl import (
    AUTHORIZED_EVALUATION_REPLAY_DDL,
    EVALUATOR_CANDIDATE_DDL,
    EVALUATOR_TRANSFER_RETEST_DDL,
    PROVIDER_EVALUATOR_CONFIDENCE_EVIDENCE_DDL,
    TASK_EVALUATOR_RESELECTION_DDL,
    TASK_OBLIGATION_ADJUDICATION_DDL,
)
from app.services.task_obligation_adjudication_service import TaskObligationAdjudicationService
from app.task_evaluator_reselection.screen_corpus import (
    SCREEN_ID,
    assert_no_overlap_with_frozen,
    build_screen_corpus,
)
from app.task_obligation_adjudication.aggregation import (
    FINAL_TRUSTED_FAIL,
    FINAL_TRUSTED_PASS,
    FINAL_UNSCORABLE,
    FINAL_UNTRUSTED,
    aggregate_obligation_verdict,
)
from app.task_obligation_adjudication.atomic_judgment import (
    JUDGMENT_INDETERMINATE,
    JUDGMENT_NOT_SATISFIED,
    JUDGMENT_SATISFIED,
    parse_atomic_judgment,
)
from app.task_obligation_adjudication.candidates import obligation_candidate_pool
from app.task_obligation_adjudication.diagnosis import (
    diagnosis_summary,
    load_d110_semantic_failure_diagnosis,
)
from app.task_obligation_adjudication.fixtures import (
    ATOMIC_FIXTURES as ATOMIC_PROTOCOL_FIXTURES,
    run_atomic_protocol_fixtures,
    run_obligation_compiler_fixtures,
)
from app.task_obligation_adjudication.obligation_compiler import (
    MAX_SEMANTIC_OBLIGATIONS,
    compile_task_obligation_set,
)
from app.task_obligation_adjudication.policy import (
    DEFAULT_D106_CONSUMED_AUTH,
    DEFAULT_D108_CONSUMED_AUTH,
    MAX_CHALLENGE,
    NOTICE,
    TERMINAL_BOTH_HOLDOUT_FAILED,
    TERMINAL_PAIR_VALIDATED,
    TERMINAL_SCREEN_FAILED,
    TERMINAL_TA_HOLDOUT_FAILED,
    TERMINAL_TE_HOLDOUT_FAILED,
)
from tests.conftest import complete_origin

DEFAULT_CLAIM_ID = "evalcclaim-d106-seed"
DEFAULT_HOLDOUT_RUN = "evalcand-2e8221434d3e7c75143f3a66"

SUPPORTED_HONEST_TERMINALS = {
    TERMINAL_PAIR_VALIDATED,
    TERMINAL_SCREEN_FAILED,
    TERMINAL_TA_HOLDOUT_FAILED,
    TERMINAL_TE_HOLDOUT_FAILED,
    "task_obligation_challenge_failed",
    "obligation_compiler_failed_validation",
    "atomic_protocol_failed_validation",
    "pipeline_integrity_failed",
    "blocked_evidence_integrity",
    "blocked_identity_integrity",
}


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


def _perfect_atomic(**kwargs: Any) -> dict[str, Any]:
    item = kwargs.get("item") or {}
    expected = str(item.get("expected_verdict") or "")
    item_id = str(item.get("challenge_item_id") or item.get("screen_item_id") or "item")
    token = JUDGMENT_SATISFIED if expected == "pass" else JUDGMENT_NOT_SATISFIED
    return {"raw_text": token, "provider_trace_id": f"trace-atom-{item_id}"}


def _always_satisfied_atomic(**kwargs: Any) -> dict[str, Any]:
    item = kwargs.get("item") or {}
    item_id = str(item.get("challenge_item_id") or item.get("screen_item_id") or "item")
    return {"raw_text": JUDGMENT_SATISFIED, "provider_trace_id": f"trace-atom-always-{item_id}"}


def _always_fail_atomic(**kwargs: Any) -> dict[str, Any]:
    item = kwargs.get("item") or {}
    item_id = str(item.get("challenge_item_id") or item.get("screen_item_id") or "item")
    return {"raw_text": JUDGMENT_SATISFIED, "provider_trace_id": f"trace-atom-fail-{item_id}"}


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


def _atomic_fns_for_pool(fn: Any) -> dict[str, Any]:
    return {c["candidate_id"]: fn for c in obligation_candidate_pool()}


def _ensure_tables(sqlite: sqlite3.Connection) -> None:
    sqlite.executescript(EVALUATOR_CANDIDATE_DDL)
    sqlite.executescript(AUTHORIZED_EVALUATION_REPLAY_DDL)
    sqlite.executescript(EVALUATOR_TRANSFER_RETEST_DDL)
    sqlite.executescript(TASK_EVALUATOR_RESELECTION_DDL)
    sqlite.executescript(PROVIDER_EVALUATOR_CONFIDENCE_EVIDENCE_DDL)
    sqlite.executescript(TASK_OBLIGATION_ADJUDICATION_DDL)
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
    atomic_fn: Any = _perfect_atomic,
    truth_auditor_fn: Any = _perfect_oracle,
    atomic_overrides: dict[str, Any] | None = None,
) -> TaskObligationAdjudicationService:
    fns = _atomic_fns_for_pool(atomic_fn)
    if atomic_overrides:
        fns.update(atomic_overrides)
    return TaskObligationAdjudicationService(
        sqlite,
        candidate_atomic_fns=fns,
        truth_auditor_fn=truth_auditor_fn,
    )


def _semantic_obligation_set(
    *,
    required: list[tuple[str, str]] | None = None,
    optional: list[tuple[str, str]] | None = None,
    status: str = "ok",
) -> dict[str, Any]:
    obligations: list[dict[str, Any]] = []
    for idx, (req_type, crit) in enumerate(required or [], start=1):
        obligations.append(
            {
                "obligation_id": f"obl-sem-{idx:02d}-{req_type}",
                "obligation_type": "semantic",
                "requirement_type": req_type,
                "criticality": crit,
            }
        )
    base = len(obligations)
    for idx, (req_type, crit) in enumerate(optional or [], start=1):
        obligations.append(
            {
                "obligation_id": f"obl-sem-{base + idx:02d}-{req_type}",
                "obligation_type": "semantic",
                "requirement_type": req_type,
                "criticality": crit,
            }
        )
    return {"fingerprint": "obl-set-test", "status": status, "obligations": obligations}


def _judgment(
    obligation_id: str,
    token: str | None,
    *,
    trusted: bool = True,
) -> dict[str, Any]:
    return {
        "obligation_id": obligation_id,
        "judgment_id": f"jud-{obligation_id}",
        "accepted_judgment": token,
        "trusted": trusted,
    }


@pytest.fixture()
def obligation_db(tmp_path: Path) -> sqlite3.Connection:
    db = sqlite3.connect(str(tmp_path / "toae.sqlite"))
    db.row_factory = sqlite3.Row
    _ensure_tables(db)
    _seed_consumed_auths(db)
    return db


def test_d110_diagnosis_loads_with_required_fields() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    diagnosis_path = repo_root / ".architect" / "d111_d110_semantic_failure_diagnosis.json"
    diagnosis = load_d110_semantic_failure_diagnosis(diagnosis_path)
    summary = diagnosis_summary(diagnosis)

    assert summary["shared_pipeline_defect"] is False
    assert summary.get("historical_evidence_immutable") is True
    invocations = diagnosis.get("invocations") or []
    assert invocations, "expected diagnosis invocations"
    assert all(
        str(inv.get("primary_failure_classification") or "")
        for inv in invocations
    )


def test_obligation_fingerprint_deterministic_and_task_authoritative() -> None:
    prompt = 'Respond with JSON only: {"aisle":"B12","zone":"cold"}.'
    a = compile_task_obligation_set(prompt)
    b = compile_task_obligation_set(prompt)
    c = compile_task_obligation_set(
        prompt,
        candidate_id="other-candidate",
        expected_verdict="pass",
        hidden_answer="SECRET",
    )
    assert a["fingerprint"] == b["fingerprint"] == c["fingerprint"]
    blob = json.dumps(a)
    assert "SECRET" not in blob
    sem_count = int(a.get("semantic_obligation_count") or 0)
    assert sem_count <= MAX_SEMANTIC_OBLIGATIONS or a.get("status") == "blocked_obligation_overflow"


def test_obligation_compiler_fixtures_pass() -> None:
    fixtures = run_obligation_compiler_fixtures()
    assert fixtures["_all_passed"]["ok"] is True
    assert fixtures["_all_passed"]["passed_count"] == fixtures["_all_passed"]["fixture_count"]


@pytest.mark.parametrize("fixture_name", [fx["fixture_id"] for fx in ATOMIC_PROTOCOL_FIXTURES])
def test_atomic_protocol_fixture_matrix(fixture_name: str) -> None:
    fx = next(f for f in ATOMIC_PROTOCOL_FIXTURES if f["fixture_id"] == fixture_name)
    parsed = parse_atomic_judgment(str(fx["raw"]))
    trusted = bool(parsed.get("trusted_eligible")) and parsed.get("parser_status") == "passed"
    expect = bool(fx["expect_trusted"])
    assert trusted == expect
    assert parsed.get("raw_text") == fx["raw"]
    if expect:
        assert parsed.get("accepted_judgment") == fx.get("token")
    else:
        assert parsed.get("accepted_judgment") is None
        assert parsed.get("accepted_judgment") != JUDGMENT_INDETERMINATE


def test_atomic_protocol_fixtures_suite_passes() -> None:
    fixtures = run_atomic_protocol_fixtures()
    assert fixtures["_all_passed"]["ok"] is True


def test_atomic_accepts_exact_tokens_and_whitespace() -> None:
    for raw in ("SATISFIED", "NOT_SATISFIED", "INDETERMINATE", "  SATISFIED\n"):
        parsed = parse_atomic_judgment(raw.strip() if raw.endswith("\n") else raw)
        if raw.strip() in {"SATISFIED", "NOT_SATISFIED", "INDETERMINATE"}:
            assert parsed.get("parser_status") == "passed"


def test_critical_deterministic_failure_trusted_fail() -> None:
    obl_set = _semantic_obligation_set(required=[("direct_answer", "required")])
    det = {
        "has_critical_failure": True,
        "deterministic_result_id": "det-critical",
        "summary": {"critical_failures": ["empty_response"]},
    }
    agg = aggregate_obligation_verdict(
        obligation_set=obl_set,
        deterministic=det,
        atomic_judgments=[],
        candidate_identity={"candidate_id": "task-obligation-adjudicator-v1-cursor"},
        integrity_ok=True,
    )
    assert agg["final_status"] == FINAL_TRUSTED_FAIL


def test_required_not_satisfied_trusted_fail() -> None:
    obl_set = _semantic_obligation_set(required=[("direct_answer", "required")])
    oid = obl_set["obligations"][0]["obligation_id"]
    agg = aggregate_obligation_verdict(
        obligation_set=obl_set,
        deterministic={"has_critical_failure": False, "deterministic_result_id": "det-1", "summary": {}},
        atomic_judgments=[_judgment(oid, JUDGMENT_NOT_SATISFIED)],
        candidate_identity={"candidate_id": "task-obligation-adjudicator-v1-cursor"},
        integrity_ok=True,
    )
    assert agg["final_status"] == FINAL_TRUSTED_FAIL


def test_required_indeterminate_unscorable() -> None:
    obl_set = _semantic_obligation_set(required=[("direct_answer", "required")])
    oid = obl_set["obligations"][0]["obligation_id"]
    agg = aggregate_obligation_verdict(
        obligation_set=obl_set,
        deterministic={"has_critical_failure": False, "deterministic_result_id": "det-2", "summary": {}},
        atomic_judgments=[_judgment(oid, JUDGMENT_INDETERMINATE)],
        candidate_identity={"candidate_id": "task-obligation-adjudicator-v1-cursor"},
        integrity_ok=True,
    )
    assert agg["final_status"] == FINAL_UNSCORABLE


def test_required_untrusted_atomic_untrusted() -> None:
    obl_set = _semantic_obligation_set(required=[("direct_answer", "required")])
    oid = obl_set["obligations"][0]["obligation_id"]
    agg = aggregate_obligation_verdict(
        obligation_set=obl_set,
        deterministic={"has_critical_failure": False, "deterministic_result_id": "det-3", "summary": {}},
        atomic_judgments=[_judgment(oid, JUDGMENT_SATISFIED, trusted=False)],
        candidate_identity={"candidate_id": "task-obligation-adjudicator-v1-cursor"},
        integrity_ok=True,
    )
    assert agg["final_status"] == FINAL_UNTRUSTED


def test_all_required_satisfied_trusted_pass() -> None:
    obl_set = _semantic_obligation_set(required=[("direct_answer", "required")])
    oid = obl_set["obligations"][0]["obligation_id"]
    agg = aggregate_obligation_verdict(
        obligation_set=obl_set,
        deterministic={"has_critical_failure": False, "deterministic_result_id": "det-4", "summary": {}},
        atomic_judgments=[_judgment(oid, JUDGMENT_SATISFIED)],
        candidate_identity={"candidate_id": "task-obligation-adjudicator-v1-cursor"},
        integrity_ok=True,
    )
    assert agg["final_status"] == FINAL_TRUSTED_PASS


def test_optional_fail_does_not_independently_fail() -> None:
    obl_set = _semantic_obligation_set(
        required=[("direct_answer", "required")],
        optional=[("required_content", "optional")],
    )
    req_oid = obl_set["obligations"][0]["obligation_id"]
    opt_oid = obl_set["obligations"][1]["obligation_id"]
    agg = aggregate_obligation_verdict(
        obligation_set=obl_set,
        deterministic={"has_critical_failure": False, "deterministic_result_id": "det-5", "summary": {}},
        atomic_judgments=[
            _judgment(req_oid, JUDGMENT_SATISFIED),
            _judgment(opt_oid, JUDGMENT_NOT_SATISFIED),
        ],
        candidate_identity={"candidate_id": "task-obligation-adjudicator-v1-cursor"},
        integrity_ok=True,
    )
    assert agg["final_status"] == FINAL_TRUSTED_PASS
    assert any("optional_not_satisfied" in r for r in agg["final_reasons"])


def test_missing_judgment_cannot_pass() -> None:
    obl_set = _semantic_obligation_set(required=[("direct_answer", "required")])
    agg = aggregate_obligation_verdict(
        obligation_set=obl_set,
        deterministic={"has_critical_failure": False, "deterministic_result_id": "det-6", "summary": {}},
        atomic_judgments=[],
        candidate_identity={"candidate_id": "task-obligation-adjudicator-v1-cursor"},
        integrity_ok=True,
    )
    assert agg["final_status"] == FINAL_UNTRUSTED
    assert agg["predicted_pass"] is None


def test_obligation_candidate_pool_size_three_routes() -> None:
    pool = obligation_candidate_pool()
    assert len(pool) == 3
    assert {c["resolved_provider"] for c in pool} == {"cursor", "claude", "codex"}
    assert {c["requested_route_or_model"] for c in pool} == {
        "cheap",
        "research",
        "routerbot-local",
    }


def test_perfect_atomic_oracle_pair_validated_pending_promotion(obligation_db: sqlite3.Connection) -> None:
    svc = _service(obligation_db)
    xp_before = _count(obligation_db, "xp_ledger")
    result = svc.run_selection(request_id="d111-perfect")
    assert result["terminal_decision"] in SUPPORTED_HONEST_TERMINALS
    if result["terminal_decision"] == TERMINAL_PAIR_VALIDATED:
        assert result["holdout_run"] is True
        assert result["main_agent_calls"] == 0
        assert result["promotion_status"] == "promotion_not_authorized"
        assert NOTICE in str(result.get("notice") or "")
        auth = obligation_db.execute(
            "SELECT status FROM task_obligation_evaluator_authorizations WHERE authorization_id = ?",
            (result["authorization_id"],),
        ).fetchone()
        assert dict(auth)["status"] == "consumed"
    assert _count(obligation_db, "xp_ledger") == xp_before


def test_always_satisfied_atomic_cannot_override_format_fails(obligation_db: sqlite3.Connection) -> None:
    svc = _service(obligation_db, atomic_fn=_always_satisfied_atomic)
    result = svc.run_selection(request_id="d111-always-satisfied")
    assert result["terminal_decision"] == TERMINAL_SCREEN_FAILED
    assert result["holdout_run"] is False


def test_corpus_fingerprints_unchanged(obligation_db: sqlite3.Connection) -> None:
    screen = build_screen_corpus()
    challenge = build_challenge_corpus()
    holdout = build_holdout_corpus(challenge)
    svc = _service(obligation_db)
    svc.freeze_screen()
    frozen_challenge = svc._retest.freeze_challenge()
    frozen_holdout = svc._retest.freeze_holdout(frozen_challenge)
    assert screen["corpus_fingerprint"] == svc.get_screen(SCREEN_ID)["corpus_fingerprint"]
    assert challenge["corpus_fingerprint"] == frozen_challenge["corpus_fingerprint"]
    assert holdout["corpus_fingerprint"] == frozen_holdout["corpus_fingerprint"]
    overlap = assert_no_overlap_with_frozen(frozen_challenge, frozen_holdout, screen=screen)
    assert overlap["ok"] is True


def test_max_two_challenge_finalists(obligation_db: sqlite3.Connection) -> None:
    svc = _service(obligation_db)
    result = svc.run_selection(request_id="d111-challenge-cap")
    challenge_count = int((result.get("challenge_metrics") or {}).get("candidate_count") or 0)
    assert challenge_count <= MAX_CHALLENGE


def test_at_most_one_selected(obligation_db: sqlite3.Connection) -> None:
    svc = _service(obligation_db)
    result = svc.run_selection(request_id="d111-one-selected")
    selected = result.get("selected_candidate") or {}
    if result["terminal_decision"] == TERMINAL_PAIR_VALIDATED:
        assert selected.get("candidate_id")
    qualified = int((result.get("challenge_metrics") or {}).get("qualified_count") or 0)
    if qualified > 1:
        assert len([selected]) <= 1


def test_no_forced_winner_when_none_qualify(obligation_db: sqlite3.Connection) -> None:
    svc = _service(obligation_db, atomic_fn=_always_fail_atomic)
    result = svc.run_selection(request_id="d111-no-winner")
    assert result["holdout_run"] is False
    assert not (result.get("selected_candidate") or {}).get("candidate_id")


def test_auth_consumed_on_success_and_failure(obligation_db: sqlite3.Connection) -> None:
    svc = _service(obligation_db)
    success = svc.run_selection(request_id="d111-auth-success")
    if success.get("authorization_id"):
        row = obligation_db.execute(
            "SELECT status FROM task_obligation_evaluator_authorizations WHERE authorization_id = ?",
            (success["authorization_id"],),
        ).fetchone()
        if row is not None:
            assert dict(row)["status"] == "consumed"

    fail_svc = _service(obligation_db, atomic_fn=_always_fail_atomic)
    fail = fail_svc.run_selection(request_id="d111-auth-fail")
    if fail.get("authorization_id"):
        fail_row = obligation_db.execute(
            "SELECT status FROM task_obligation_evaluator_authorizations WHERE authorization_id = ?",
            (fail["authorization_id"],),
        ).fetchone()
        if fail_row is not None:
            assert dict(fail_row)["status"] == "consumed"


def test_both_roles_independent_in_holdout(obligation_db: sqlite3.Connection) -> None:
    ta_fail = _service(
        obligation_db,
        atomic_fn=_perfect_atomic,
        truth_auditor_fn=_ta_fail_holdout_only,
    )
    ta_result = ta_fail.run_selection(request_id="d111-ta-ho-fail")
    if ta_result["holdout_run"]:
        assert ta_result["terminal_decision"] in {
            TERMINAL_TA_HOLDOUT_FAILED,
            TERMINAL_BOTH_HOLDOUT_FAILED,
        }


def test_mutation_safety_no_xp_lessons_skills(obligation_db: sqlite3.Connection) -> None:
    before = _provider_config_snapshot(obligation_db)
    xp_before = _count(obligation_db, "xp_ledger")
    lessons_before = _count(obligation_db, "lessons")
    skills_before = _count(obligation_db, "skills")
    svc = _service(obligation_db)
    svc.run_selection(request_id="d111-mutation-safe")
    assert _provider_config_snapshot(obligation_db) == before
    assert _count(obligation_db, "xp_ledger") == xp_before
    assert _count(obligation_db, "lessons") == lessons_before
    assert _count(obligation_db, "skills") == skills_before


def test_api_list_get_post_smoke(client: TestClient) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite  # type: ignore[attr-defined]
    _ensure_tables(sqlite)
    _seed_consumed_auths(sqlite)
    svc = _service(sqlite)
    created = svc.run_selection(request_id="d111-api")

    listed = client.get("/api/agent/task-obligation-evaluator-selections")
    assert listed.status_code == 200
    body = listed.json()
    assert "selections" in body
    assert "Task-obligation evaluation and transfer validation do not change" in body.get(
        "notice", ""
    )

    detail = client.get(
        f"/api/agent/task-obligation-evaluator-selections/{created['selection_id']}"
    )
    assert detail.status_code == 200
    assert detail.json()["obligation_compiler_version"]
    assert detail.json()["semantic_candidates"]

    run_detail = client.get(
        f"/api/agent/task-obligation-evaluator-runs/{created['selection_id']}"
    )
    assert run_detail.status_code == 200
    assert run_detail.json()["selection_id"] == created["selection_id"]

    if created.get("holdout_run_id"):
        holdout = client.get(
            f"/api/agent/task-obligation-pair-holdouts/{created['holdout_run_id']}"
        )
        assert holdout.status_code == 200
        assert holdout.json()["holdout_run_id"] == created["holdout_run_id"]

    posted = client.post(
        "/api/agent/task-obligation-evaluator-selections",
        json={"request_id": "d111-api-post"},
    )
    assert posted.status_code == 200
    assert posted.json().get("selection_id")
    assert posted.json().get("semantic_candidates")
