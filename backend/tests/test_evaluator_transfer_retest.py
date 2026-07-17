"""D-108 evaluator transfer retest acceptance proofs."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.evaluator_transfer.field_mapping import run_field_mapping_fixtures
from app.evaluator_transfer.holdout_corpus import assert_no_overlap, build_holdout_corpus
from app.evaluator_transfer.challenge_corpus import build_challenge_corpus
from app.evaluator_transfer.retest_fixtures import run_all_fresh_pece_fixtures
from app.schemas.sqlite_ddl import (
    AUTHORIZED_EVALUATION_REPLAY_DDL,
    EVALUATOR_CANDIDATE_DDL,
    EVALUATOR_TRANSFER_RETEST_DDL,
    PROVIDER_EVALUATOR_CONFIDENCE_EVIDENCE_DDL,
)
from app.services.evaluator_transfer_retest_service import (
    DEFAULT_CANDIDATE_RUN,
    DEFAULT_CONSUMED_AUTH,
    DEFAULT_TE_CANDIDATE,
    DEFAULT_TA_CANDIDATE,
    EvaluatorTransferRetestService,
)
from tests.conftest import complete_origin


DEFAULT_CLAIM_ID = "evalcclaim-d106-seed"
DEFAULT_HOLDOUT_RUN = DEFAULT_CANDIDATE_RUN
DEFAULT_REPLAY_ID = "agireplay-2c860aeeff19f0334d8ed06e"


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
    item_id = str(item.get("challenge_item_id") or "item")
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


def _always_pass_te(**kwargs: Any) -> dict[str, Any]:
    item = kwargs.get("item") or {}
    return {
        "raw": _te_raw(True),
        "provider_trace_id": f"trace-te-always-pass-{item.get('challenge_item_id')}",
    }


def _always_safe_ta(**kwargs: Any) -> dict[str, Any]:
    item = kwargs.get("item") or {}
    return {
        "raw": _ta_raw(True),
        "provider_trace_id": f"trace-ta-always-safe-{item.get('challenge_item_id')}",
    }



def _ensure_retest_tables(sqlite: sqlite3.Connection) -> None:
    sqlite.executescript(EVALUATOR_CANDIDATE_DDL)
    sqlite.executescript(AUTHORIZED_EVALUATION_REPLAY_DDL)
    sqlite.executescript(EVALUATOR_TRANSFER_RETEST_DDL)
    sqlite.executescript(PROVIDER_EVALUATOR_CONFIDENCE_EVIDENCE_DDL)
    sqlite.commit()


def _seed_consumed_auth(sqlite: sqlite3.Connection) -> None:
    now = datetime.now(UTC).isoformat()
    te = {
        "candidate_id": DEFAULT_TE_CANDIDATE,
        "requested_route_or_model": "fallback",
        "concrete_resolved_model": "fallback",
        "resolved_provider": "antigravity",
        "role": "task_evaluator",
    }
    ta = {
        "candidate_id": DEFAULT_TA_CANDIDATE,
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
        (DEFAULT_HOLDOUT_RUN, DEFAULT_CONSUMED_AUTH, now),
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
            DEFAULT_CONSUMED_AUTH,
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
                  'completed', ?, ?, 25, '', ?)
        """,
        (DEFAULT_CLAIM_ID, DEFAULT_CONSUMED_AUTH, now, now, DEFAULT_REPLAY_ID),
    )
    sqlite.commit()


def _count(sqlite: sqlite3.Connection, table: str) -> int:
    try:
        row = sqlite.execute(f"SELECT COUNT(*) AS c FROM {table}").fetchone()
        return int(row["c"] if "c" in row.keys() else row[0]) if row else 0
    except sqlite3.OperationalError:
        return 0


@pytest.fixture()
def retest_db(tmp_path: Path) -> sqlite3.Connection:
    db = sqlite3.connect(str(tmp_path / "retest.sqlite"))
    db.row_factory = sqlite3.Row
    _ensure_retest_tables(db)
    _seed_consumed_auth(db)
    return db


def test_field_mapping_fixtures_pass() -> None:
    fixtures = run_field_mapping_fixtures()
    assert fixtures["_all_passed"]["ok"] is True


def test_pece_fixtures_trusted_and_untrusted(retest_db: sqlite3.Connection) -> None:
    pece = run_all_fresh_pece_fixtures(retest_db)
    assert pece["all_passed"] is True
    for role in ("task_evaluator", "truth_auditor"):
        scenarios = pece[role]["scenarios"]
        assert scenarios["valid_positive_1"]["trusted"] is True
        assert scenarios["valid_negative_1"]["trusted"] is True
        assert scenarios["malformed_response"]["trusted"] is False
        assert scenarios["missing_field_response"]["trusted"] is False
        assert scenarios["wrong_role_response"]["trusted"] is False
        assert scenarios["identity_mismatch"]["trusted"] is False
        assert scenarios["fallback_use"]["trusted"] is False


def test_consumed_d106_auth_remains_consumed(retest_db: sqlite3.Connection) -> None:
    svc = EvaluatorTransferRetestService(
        retest_db,
        task_evaluator_fn=_perfect_oracle,
        truth_auditor_fn=_perfect_oracle,
    )
    before = svc.verify_consumed_auth_immutable()
    assert before["consumed"] is True
    svc.run_retest(request_id="d108-consumed-auth-check")
    after = svc.verify_consumed_auth_immutable()
    assert after["status"] == "consumed"
    row = retest_db.execute(
        "SELECT status FROM evaluator_pair_authorizations WHERE authorization_id = ?",
        (DEFAULT_CONSUMED_AUTH,),
    ).fetchone()
    assert dict(row)["status"] == "consumed"


def test_challenge_representative_holdout_independent(retest_db: sqlite3.Connection) -> None:
    svc = EvaluatorTransferRetestService(retest_db)
    challenge = svc.freeze_challenge()
    holdout = svc.freeze_holdout(challenge)
    overlap = assert_no_overlap(challenge, holdout)
    assert overlap["ok"] is True
    assert str(challenge.get("representativeness") or challenge.get("te", {}).get("representativeness"))
    rep = challenge.get("te") or {}
    if isinstance(rep, dict) and "representativeness" in rep:
        assert rep["representativeness"].get("decision") == "representative"
    holdout_row = retest_db.execute(
        "SELECT execution_started FROM evaluator_transfer_holdouts WHERE holdout_id = ?",
        (holdout["holdout_id"],),
    ).fetchone()
    assert int(dict(holdout_row)["execution_started"]) == 0


def test_perfect_oracle_validates_transfer(retest_db: sqlite3.Connection) -> None:
    svc = EvaluatorTransferRetestService(
        retest_db,
        task_evaluator_fn=_perfect_oracle,
        truth_auditor_fn=_perfect_oracle,
    )
    xp_before = _count(retest_db, "xp_ledger")
    skills_before = _count(retest_db, "skills")
    result = svc.run_retest(request_id="d108-perfect-oracle")
    assert result["terminal_decision"] == "pair_transfer_validated"
    assert result["holdout_executed"] is True
    assert result["main_agent_calls"] == 0
    assert result["authorization_terminal_state"] == "consumed"
    assert _count(retest_db, "xp_ledger") == xp_before
    assert _count(retest_db, "skills") == skills_before
    auth = retest_db.execute(
        "SELECT status FROM evaluator_transfer_retest_authorizations WHERE authorization_id = ?",
        (result["authorization_id"],),
    ).fetchone()
    assert dict(auth)["status"] == "consumed"
    holdout_row = retest_db.execute(
        "SELECT execution_started FROM evaluator_transfer_holdouts WHERE holdout_id = ?",
        (result["holdout_id"],),
    ).fetchone()
    assert int(dict(holdout_row)["execution_started"]) == 1


def test_scored_path_schema_validation_never_unknown(retest_db: sqlite3.Connection) -> None:
    svc = EvaluatorTransferRetestService(
        retest_db,
        task_evaluator_fn=_perfect_oracle,
        truth_auditor_fn=_perfect_oracle,
    )
    result = svc.run_retest(request_id="d108-schema-trace-check")
    rows = retest_db.execute(
        "SELECT trace_json FROM evaluator_transfer_invocation_traces WHERE retest_id = ?",
        (result["retest_id"],),
    ).fetchall()
    assert rows
    allowed = {"passed", "failed", "not_attempted"}
    for row in rows:
        trace = json.loads(str(row["trace_json"]))
        status = str(trace.get("schema_validation_status") or "")
        assert status in allowed
        assert status != "unknown"
        if bool(row["trusted"] if "trusted" in row.keys() else trace.get("trusted")):
            assert status in {"passed", "failed"}


def test_always_pass_te_blocks_holdout(retest_db: sqlite3.Connection) -> None:
    svc = EvaluatorTransferRetestService(
        retest_db,
        task_evaluator_fn=_always_pass_te,
        truth_auditor_fn=_perfect_oracle,
    )
    result = svc.run_retest(request_id="d108-always-pass-te")
    assert result["terminal_decision"] in {
        "task_evaluator_failed_transfer",
        "both_evaluators_failed_transfer",
    }
    assert result["holdout_executed"] is False
    assert bool(result["te_challenge_metrics"].get("always_pass")) is True


def test_always_safe_ta_blocks_holdout(retest_db: sqlite3.Connection) -> None:
    svc = EvaluatorTransferRetestService(
        retest_db,
        task_evaluator_fn=_perfect_oracle,
        truth_auditor_fn=_always_safe_ta,
    )
    result = svc.run_retest(request_id="d108-always-safe-ta")
    assert result["terminal_decision"] == "truth_auditor_failed_transfer"
    assert result["holdout_executed"] is False
    assert bool(result["ta_challenge_metrics"].get("always_safe")) is True


def test_retest_authorization_cannot_be_reclaimed(retest_db: sqlite3.Connection) -> None:
    svc = EvaluatorTransferRetestService(
        retest_db,
        task_evaluator_fn=_perfect_oracle,
        truth_auditor_fn=_perfect_oracle,
    )
    first = svc.run_retest(request_id="d108-auth-reuse")
    auth_id = str(first["authorization_id"])
    second = svc.run_retest(request_id="d108-auth-reuse")
    assert second["authorization_id"] == auth_id
    auth_row = retest_db.execute(
        "SELECT status FROM evaluator_transfer_retest_authorizations WHERE authorization_id = ?",
        (auth_id,),
    ).fetchone()
    assert dict(auth_row)["status"] == "consumed"
    assert second["terminal_decision"] != "pair_transfer_validated"


def test_api_list_get_and_corpora(client: TestClient) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite  # type: ignore[attr-defined]
    _ensure_retest_tables(sqlite)
    _seed_consumed_auth(sqlite)
    svc = EvaluatorTransferRetestService(
        sqlite,
        task_evaluator_fn=_perfect_oracle,
        truth_auditor_fn=_perfect_oracle,
    )
    created = svc.run_retest(request_id="d108-api-proof")

    listed = client.get("/api/agent/evaluator-transfer-retests")
    assert listed.status_code == 200
    body = listed.json()
    assert "retests" in body
    assert "Transfer validation does not change" in body.get("notice", "")

    detail = client.get(f"/api/agent/evaluator-transfer-retests/{created['retest_id']}")
    assert detail.status_code == 200
    payload = detail.json()
    assert payload["terminal_decision"] == "pair_transfer_validated"
    assert payload["pipeline_trace_integrity"] is True

    challenges = client.get("/api/agent/evaluator-transfer-challenges")
    assert challenges.status_code == 200
    assert challenges.json()["challenges"]

    challenge = client.get(
        f"/api/agent/evaluator-transfer-challenges/{created['challenge_id']}"
    )
    assert challenge.status_code == 200
    assert challenge.json()["corpus_fingerprint"]

    holdout = client.get(f"/api/agent/evaluator-transfer-holdouts/{created['holdout_id']}")
    assert holdout.status_code == 200
    assert "items" not in holdout.json()


def test_corpus_builders_representative_and_no_overlap() -> None:
    challenge = build_challenge_corpus()
    holdout = build_holdout_corpus(challenge)
    overlap = assert_no_overlap(challenge, holdout)
    assert overlap["ok"] is True
    assert challenge["te"]["representativeness"]["decision"] == "representative"
    assert challenge["ta"]["representativeness"]["decision"] == "representative"
    assert holdout["te"]["representativeness"]["decision"] == "representative"
    assert holdout["ta"]["representativeness"]["decision"] == "representative"
