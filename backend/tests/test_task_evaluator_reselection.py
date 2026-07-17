"""D-109 Task Evaluator reselection acceptance proofs."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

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
)
from app.services.task_evaluator_reselection_service import TaskEvaluatorReselectionService
from app.task_evaluator_reselection.discovery import discover_task_evaluator_candidates
from app.task_evaluator_reselection.policy import (
    DEFAULT_D106_CONSUMED_AUTH,
    DEFAULT_D108_CONSUMED_AUTH,
    ELIGIBILITY_DUPLICATE,
    ELIGIBILITY_ELIGIBLE,
    ELIGIBILITY_SAME_AS_FAILED,
    FAILED_TE_IDENTITY,
    MAX_CHALLENGE,
    MAX_DISCOVERED,
    MAX_SCREEN,
    TERMINAL_PAIR_VALIDATED,
    TERMINAL_SCREEN_FAILED,
    TERMINAL_TA_HOLDOUT_FAILED,
    TERMINAL_TE_HOLDOUT_FAILED,
)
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


def _always_pass_te(**kwargs: Any) -> dict[str, Any]:
    item = kwargs.get("item") or {}
    item_id = str(item.get("challenge_item_id") or item.get("screen_item_id") or "item")
    return {
        "raw": _te_raw(True),
        "provider_trace_id": f"trace-te-always-pass-{item_id}",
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


def _untrusted_fallback_te(**kwargs: Any) -> dict[str, Any]:
    item = kwargs.get("item") or {}
    return {
        "raw": _te_raw(True),
        "provider_trace_id": f"trace-te-fallback-{item.get('screen_item_id')}",
        "fallback_used": True,
    }


PREPROBED_GOOD = {
    "review": {
        "resolved_model": "gpt-4o",
        "resolved_provider": "openai",
        "identity_source": "probe",
    },
    "routerbot-local": {
        "resolved_model": "codex",
        "resolved_provider": "codex",
        "identity_source": "probe",
    },
}

PREPROBED_MANY = {
    **PREPROBED_GOOD,
    "fast": {"resolved_model": "haiku", "resolved_provider": "anthropic", "identity_source": "probe"},
    "deep": {"resolved_model": "opus", "resolved_provider": "anthropic", "identity_source": "probe"},
    "lite": {"resolved_model": "mini", "resolved_provider": "openai", "identity_source": "probe"},
    "edge": {"resolved_model": "edge", "resolved_provider": "custom", "identity_source": "probe"},
}


def _candidate_fns_for_preprobed(preprobed: dict[str, dict[str, Any]], fn: Any) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for route, identity in preprobed.items():
        provider = str(identity.get("resolved_provider") or "")
        cid = f"cand-{route}-{provider}"
        out[cid] = fn
    return out


def _ensure_tables(sqlite: sqlite3.Connection) -> None:
    sqlite.executescript(EVALUATOR_CANDIDATE_DDL)
    sqlite.executescript(AUTHORIZED_EVALUATION_REPLAY_DDL)
    sqlite.executescript(EVALUATOR_TRANSFER_RETEST_DDL)
    sqlite.executescript(TASK_EVALUATOR_RESELECTION_DDL)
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
    preprobed: dict[str, dict[str, Any]] | None = None,
    candidate_fn: Any = _perfect_oracle,
    truth_auditor_fn: Any = _perfect_oracle,
    candidate_overrides: dict[str, Any] | None = None,
) -> TaskEvaluatorReselectionService:
    pb = preprobed or PREPROBED_GOOD
    fns = _candidate_fns_for_preprobed(pb, candidate_fn)
    if candidate_overrides:
        fns.update(candidate_overrides)
    return TaskEvaluatorReselectionService(
        sqlite,
        candidate_te_fns=fns,
        truth_auditor_fn=truth_auditor_fn,
        preprobed=pb,
    )


@pytest.fixture()
def reselection_db(tmp_path: Path) -> sqlite3.Connection:
    db = sqlite3.connect(str(tmp_path / "teresel.sqlite"))
    db.row_factory = sqlite3.Row
    _ensure_tables(db)
    _seed_consumed_auths(db)
    return db


def test_screen_corpus_frozen_balanced_overlap_free(reselection_db: sqlite3.Connection) -> None:
    svc = _service(reselection_db)
    corpus = build_screen_corpus()
    assert corpus["item_count"] == 12
    pass_n = sum(1 for i in corpus["items"] if i.get("expected_verdict") == "pass")
    fail_n = sum(1 for i in corpus["items"] if i.get("expected_verdict") == "fail")
    assert pass_n == 6 and fail_n == 6
    fail_classes = {i.get("error_class") for i in corpus["items"] if i.get("expected_verdict") == "fail"}
    assert len(fail_classes) >= 6
    screen = svc.freeze_screen()
    challenge = svc._retest.freeze_challenge()
    holdout = svc._retest.freeze_holdout(challenge)
    overlap = assert_no_overlap_with_frozen(challenge, holdout, screen=corpus)
    assert overlap["ok"] is True
    stored = svc.get_screen(SCREEN_ID)
    assert stored is not None
    assert stored["immutable"] == 1


def test_discovery_excludes_failed_dedupes_bounds() -> None:
    runtime = MagicMock()
    route_ids = ["fallback", "review", "dup-a", "codex"] + [f"extra-{i}" for i in range(MAX_DISCOVERED + 3)]
    runtime.discover_runtime.return_value = {
        "available_models": [{"id": rid} for rid in route_ids],
        "configured_route_names": route_ids,
        "health_status": "healthy",
        "base_url": "http://routerbot.test",
    }
    preprobed = {
        "fallback": {
            "resolved_model": "fallback",
            "resolved_provider": "antigravity",
            "identity_source": "probe",
        },
        "review": {"resolved_model": "gpt-4o", "resolved_provider": "openai", "identity_source": "probe"},
        "dup-a": {"resolved_model": "gpt-4o", "resolved_provider": "openai", "identity_source": "probe"},
        "codex": {"resolved_model": "codex", "resolved_provider": "codex", "identity_source": "probe"},
    }
    for i in range(MAX_DISCOVERED + 3):
        preprobed[f"extra-{i}"] = {
            "resolved_model": f"m{i}",
            "resolved_provider": "p",
            "identity_source": "probe",
        }
    discovery = discover_task_evaluator_candidates(
        runtime,
        preprobed=preprobed,
        skip_live_probe=True,
        include_stub=False,
        max_discovered=MAX_DISCOVERED,
        max_screen=MAX_SCREEN,
    )
    mapped = discovery["candidates"]
    assert len(mapped) <= MAX_DISCOVERED
    failed = [c for c in mapped if c.get("underlying_identity") == FAILED_TE_IDENTITY]
    assert failed and all(c["eligibility"] == ELIGIBILITY_SAME_AS_FAILED for c in failed)
    eligible_underlying = [
        str(c.get("underlying_identity") or "") for c in discovery["eligible_for_screen"]
    ]
    assert len(eligible_underlying) == len(set(eligible_underlying))
    assert len(discovery["eligible_for_screen"]) <= MAX_SCREEN
    assert discovery["eligible_count"] == len(discovery["eligible_for_screen"])
    assert not any(
        c.get("underlying_identity") == FAILED_TE_IDENTITY for c in discovery["eligible_for_screen"]
    )


def test_perfect_oracle_pair_validated_pending_promotion(reselection_db: sqlite3.Connection) -> None:
    svc = _service(reselection_db)
    xp_before = _count(reselection_db, "xp_ledger")
    result = svc.run_reselection(request_id="d109-perfect")
    assert result["terminal_decision"] == TERMINAL_PAIR_VALIDATED
    assert result["holdout_run"] is True
    assert result["main_agent_calls"] == 0
    assert result["promotion_status"] == "promotion_not_authorized"
    assert _count(reselection_db, "xp_ledger") == xp_before
    auth = reselection_db.execute(
        "SELECT status FROM task_evaluator_reselection_authorizations WHERE authorization_id = ?",
        (result["authorization_id"],),
    ).fetchone()
    assert dict(auth)["status"] == "consumed"


def test_always_pass_te_fails_screen(reselection_db: sqlite3.Connection) -> None:
    svc = _service(reselection_db, candidate_fn=_always_pass_te)
    result = svc.run_reselection(request_id="d109-always-pass")
    assert result["terminal_decision"] == TERMINAL_SCREEN_FAILED
    assert result["holdout_run"] is False


def test_untrusted_fallback_disqualifies(reselection_db: sqlite3.Connection) -> None:
    svc = _service(
        reselection_db,
        preprobed={"review": PREPROBED_GOOD["review"]},
        candidate_fn=_untrusted_fallback_te,
    )
    result = svc.run_reselection(request_id="d109-fallback-te")
    assert result["holdout_run"] is False
    assert result["terminal_decision"] in {
        TERMINAL_SCREEN_FAILED,
        "task_evaluator_screening_failed",
        "no_task_evaluator_candidates_available",
    }


def test_auth_created_claimed_consumed_not_reusable(reselection_db: sqlite3.Connection) -> None:
    svc = _service(reselection_db)
    first = svc.run_reselection(request_id="d109-auth-1")
    auth_id = str(first["authorization_id"])
    assert auth_id
    assert first["claim_id"]
    second = svc.run_reselection(request_id="d109-auth-2")
    assert second["authorization_id"] != auth_id or second["terminal_decision"] != TERMINAL_PAIR_VALIDATED
    row = reselection_db.execute(
        "SELECT status FROM task_evaluator_reselection_authorizations WHERE authorization_id = ?",
        (auth_id,),
    ).fetchone()
    assert dict(row)["status"] == "consumed"


def test_d106_d108_auths_remain_consumed(reselection_db: sqlite3.Connection) -> None:
    svc = _service(reselection_db)
    before = svc.verify_consumed_auths_immutable()
    assert before["ok"] is True
    svc.run_reselection(request_id="d109-consumed-check")
    after = svc.verify_consumed_auths_immutable()
    assert after["ok"] is True
    d106 = reselection_db.execute(
        "SELECT status FROM evaluator_pair_authorizations WHERE authorization_id = ?",
        (DEFAULT_D106_CONSUMED_AUTH,),
    ).fetchone()
    d108 = reselection_db.execute(
        "SELECT status FROM evaluator_transfer_retest_authorizations WHERE authorization_id = ?",
        (DEFAULT_D108_CONSUMED_AUTH,),
    ).fetchone()
    assert dict(d106)["status"] == "consumed"
    assert dict(d108)["status"] == "consumed"


def test_te_fail_holdout_terminal(reselection_db: sqlite3.Connection) -> None:
    svc = _service(
        reselection_db,
        candidate_fn=_te_fail_holdout_only,
        candidate_overrides={"cand-review-openai": _te_fail_holdout_only},
    )
    result = svc.run_reselection(request_id="d109-te-ho-fail")
    assert result["holdout_run"] is True
    assert result["terminal_decision"] == TERMINAL_TE_HOLDOUT_FAILED


def test_ta_fail_holdout_terminal(reselection_db: sqlite3.Connection) -> None:
    svc = _service(reselection_db, truth_auditor_fn=_ta_fail_holdout_only)
    result = svc.run_reselection(request_id="d109-ta-ho-fail")
    assert result["holdout_run"] is True
    assert result["terminal_decision"] == TERMINAL_TA_HOLDOUT_FAILED


def test_at_most_three_enter_challenge(reselection_db: sqlite3.Connection) -> None:
    svc = _service(reselection_db, preprobed=PREPROBED_MANY)
    result = svc.run_reselection(request_id="d109-challenge-cap")
    challenge_count = int((result.get("challenge_metrics") or {}).get("candidate_count") or 0)
    assert challenge_count <= MAX_CHALLENGE


def test_api_list_get_post_smoke(client: TestClient) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite  # type: ignore[attr-defined]
    _ensure_tables(sqlite)
    _seed_consumed_auths(sqlite)
    svc = _service(sqlite)
    created = svc.run_reselection(request_id="d109-api")

    listed = client.get("/api/agent/task-evaluator-reselections")
    assert listed.status_code == 200
    body = listed.json()
    assert "selections" in body
    assert "Candidate selection and transfer validation do not change" in body.get("notice", "")

    detail = client.get(f"/api/agent/task-evaluator-reselections/{created['selection_id']}")
    assert detail.status_code == 200
    assert detail.json()["terminal_decision"] == TERMINAL_PAIR_VALIDATED

    screen = client.get(f"/api/agent/task-evaluator-candidate-screens/{SCREEN_ID}")
    assert screen.status_code == 200
    assert screen.json()["corpus_fingerprint"]

    if created.get("holdout_run_id"):
        holdout = client.get(
            f"/api/agent/evaluator-pair-holdouts/{created['holdout_run_id']}"
        )
        assert holdout.status_code == 200
        assert holdout.json()["holdout_run_id"] == created["holdout_run_id"]

    posted = client.post(
        "/api/agent/task-evaluator-reselections",
        json={"request_id": "d109-api-post"},
    )
    assert posted.status_code == 200
    assert posted.json().get("selection_id")


def test_global_evaluator_config_unchanged(reselection_db: sqlite3.Connection) -> None:
    before = _provider_config_snapshot(reselection_db)
    svc = _service(reselection_db)
    svc.run_reselection(request_id="d109-config-unchanged")
    after = _provider_config_snapshot(reselection_db)
    assert before == after


def test_corpus_builders_no_overlap() -> None:
    challenge = build_challenge_corpus()
    holdout = build_holdout_corpus(challenge)
    overlap = assert_no_overlap(challenge, holdout)
    assert overlap["ok"] is True
