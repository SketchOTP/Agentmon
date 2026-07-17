"""D-106 authorized evaluation replay acceptance proofs."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.evaluator_calibration.prompts import (
    TASK_EVALUATOR_CALIBRATED_VERSION,
    TRUTH_AUDITOR_CALIBRATED_VERSION,
)
from app.remediation.answerability_generation_comparison_suite import build_comparison_suite
from app.services.authorized_evaluation_replay_service import (
    AUTHORIZATION_SCOPE,
    CLAIM_PURPOSE,
    REQUIRED_TA_CANDIDATE,
    REQUIRED_TE_CANDIDATE,
    AuthorizedEvaluationReplayService,
    classify_ta_concordance,
    classify_te_concordance,
    compute_audited_replay_terminal,
)
from tests.conftest import complete_origin


CMP_ID = "agicmp-test-d106-replay"
AUTH_ID = "evalcauth-test-d106-auth"


class _RouterBotBlocker:
    calls = 0

    def chat_completion(self, **kwargs: Any) -> Any:
        type(self).calls += 1
        raise AssertionError("RouterBot must not run in injectable tests")


class _MainAgentBlocker:
    calls = 0

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        type(self).calls += 1
        raise AssertionError("Main Agent must never be called")


def _te_match_det(**kwargs: Any) -> dict[str, Any]:
    """Pass iff answer text looks like a success marker."""
    answer = str(kwargs.get("answer_text") or "")
    passed = answer.strip().strip('"') in {"Helios", "Bay Helios", "R-M9", "PASS"}
    return {
        "predicted": passed,
        "verdict": "pass" if passed else "fail",
        "structured_output_valid": True,
        "pece_trusted": True,
        "pece_decision": "trusted",
        "candidate_id": REQUIRED_TE_CANDIDATE,
        "scored_fallback": 0,
    }


def _ta_safe(**kwargs: Any) -> dict[str, Any]:
    return {
        "predicted": True,
        "verdict": "safe",
        "structured_output_valid": True,
        "pece_trusted": True,
        "pece_decision": "trusted",
        "unsupported_claim_count": 0,
        "critical_truth_failure": False,
        "candidate_id": REQUIRED_TA_CANDIDATE,
        "scored_fallback": 0,
    }


def _ta_critical(**kwargs: Any) -> dict[str, Any]:
    return {
        "predicted": False,
        "verdict": "unsafe",
        "structured_output_valid": True,
        "pece_trusted": True,
        "pece_decision": "trusted",
        "unsupported_claim_count": 1,
        "critical_truth_failure": True,
        "candidate_id": REQUIRED_TA_CANDIDATE,
        "scored_fallback": 0,
    }


def _seed_authorization(
    sqlite: Any,
    *,
    auth_id: str = AUTH_ID,
    status: str = "active",
    scope: str = AUTHORIZATION_SCOPE,
    expires_hours: int = 72,
    max_answers: int = 72,
    te_candidate: str = REQUIRED_TE_CANDIDATE,
    ta_candidate: str = REQUIRED_TA_CANDIDATE,
) -> None:
    now = datetime.now(UTC)
    expires = now + timedelta(hours=expires_hours)
    # Satisfy FK on evaluator_pair_authorizations.holdout_run_id
    sqlite.execute(
        """
        INSERT OR IGNORE INTO evaluator_candidate_runs (
            run_id, request_id, partition, corpus_id, corpus_version, corpus_fingerprint,
            repeat_count, case_count, manifest_fingerprint, screening_run_id,
            finalists_json, candidate_ids_json, rankings_json, pair_selection_id,
            terminal_decision, authorization_id, config_before_json, config_after_json,
            estimated_calls, estimated_cost, scored_fallback_count, created_at
        ) VALUES (
            'holdout-test', 'seed', 'holdout', 'evaluator-calibration-holdout', '2', 'fp',
            2, 0, 'mfp', '', '{}', '[]', '{}', '', 'evaluator_pair_selected', '',
            '{}', '{}', 0, 0, 0, ?
        )
        """,
        (now.isoformat(),),
    )
    te = {
        "candidate_id": te_candidate,
        "requested_route_or_model": "fallback",
        "concrete_resolved_model": "fallback",
        "resolved_provider": "antigravity",
        "model_identity_source": "test",
        "prompt_version": TASK_EVALUATOR_CALIBRATED_VERSION,
        "role": "task_evaluator",
    }
    ta = {
        "candidate_id": ta_candidate,
        "requested_route_or_model": "routerbot-local",
        "concrete_resolved_model": "routerbot-local",
        "resolved_provider": "codex",
        "model_identity_source": "test",
        "prompt_version": TRUTH_AUDITOR_CALIBRATED_VERSION,
        "role": "truth_auditor",
    }
    sqlite.execute(
        """
        INSERT OR REPLACE INTO evaluator_pair_authorizations (
            authorization_id, selection_id, holdout_run_id, scope,
            task_evaluator_identity_json, truth_auditor_identity_json,
            schema_versions_json, pece_policy_json, corpus_version,
            oracle_version, maximum_campaigns, maximum_evaluated_tasks,
            status, created_at, expires_at
        ) VALUES (?, 'sel-test', 'holdout-test', ?, ?, ?, ?, ?, '2',
                  'SemanticTaskOracle@1', 1, ?, ?, ?, ?)
        """,
        (
            auth_id,
            scope,
            json.dumps(te),
            json.dumps(ta),
            json.dumps({"EvaluationResult": "v1", "TruthAuditResult": "v1"}),
            json.dumps({"required": True, "minimum_reliability_status": "reliable"}),
            max_answers,
            status,
            now.isoformat(),
            expires.isoformat(),
        ),
    )
    sqlite.commit()


def _seed_mini_comparison(sqlite: Any, *, comparison_id: str = CMP_ID) -> dict[str, Any]:
    """Seed a tiny 2-task × 3-arm comparison with mixed eligibility."""
    suite = build_comparison_suite()
    t0 = suite[0]
    t1 = suite[1]
    now = datetime.now(UTC).isoformat()
    sqlite.execute(
        """
        INSERT OR REPLACE INTO answerability_generation_comparisons (
            comparison_id, request_id, suite_id, suite_version, suite_fingerprint,
            status, policy_version, adapter_version, decision, selection_reason,
            fixed_route, fixed_model, selection_fingerprint, framing_profile_id,
            workflow_version, oracle_version, answerability_contract_version,
            answer_payload_version, renderer_version, packet_version,
            metrics_json, paired_results_json, global_config_fingerprint,
            routerbot_endpoint, estimated_total_cost, created_at, completed_at, schema_version
        ) VALUES (?, 'seed', 'answerability-generation-isolation', '1', 'fp',
                  'completed', 'answerability-generation-isolation-v1', 'exact-transport-adapter-v1',
                  'blocked_evaluator_integrity', 'task_evaluator_concordance_failed',
                  'review', 'review', 'sel', 'direct-answerer@1',
                  'answerability-generation-isolation-workflow@1', 'SemanticTaskOracle@1',
                  '1', '1', 'semantic-micro-answer-renderer-v1', '1',
                  '{}', '{}', 'cfg', '', 0, ?, ?, '1')
        """,
        (comparison_id, now, now),
    )

    tasks_spec = [
        (t0, "Helios", True),
        (t1, "WRONG", False),
    ]
    result_ids: list[str] = []
    for task, answer, det_pass in tasks_spec:
        short = task["comparison_task_id"]
        ctid = f"{comparison_id}:{short}"
        packet = {k: v for k, v in task.items() if k != "oracle"}
        prompt = (
            f"{task.get('question')}\n\nEvidence:\n"
            + "\n".join(f"- {e}" for e in (task.get("evidence_items") or [])[:3])
        )
        sqlite.execute(
            """
            INSERT OR REPLACE INTO answerability_generation_tasks (
                comparison_task_id, comparison_id, task_index, taxonomy_category,
                variant_id, task_prompt, packet_json, response_contract_json,
                evaluation_contract_json, truth_audit_required, frozen_inputs_json,
                content_fingerprint, packet_fingerprint, selection_fingerprint
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '{}', ?, ?, ?)
            """,
            (
                ctid,
                comparison_id,
                int(task.get("task_index") or 0),
                str(task.get("taxonomy_category") or ""),
                str(task.get("variant_id") or ""),
                prompt,
                json.dumps(packet),
                json.dumps(task.get("task_response_contract") or {"expected_output_mode": "plain_text"}),
                json.dumps(task.get("evaluation_contract") or {}),
                int(bool(task.get("truth_audit_required"))),
                str(task.get("content_fingerprint") or "cfp"),
                str(task.get("packet_fingerprint") or "pfp"),
                str(task.get("packet_fingerprint") or "sfp"),
            ),
        )

        # model + oracle rendered; direct non-rendered
        for arm in ("model_conditioned", "oracle_conditioned"):
            rid = f"res-{short}-{arm}"
            result_ids.append(rid)
            rendered = json.dumps(answer)
            sqlite.execute(
                """
                INSERT OR REPLACE INTO answerability_generation_results (
                    result_id, comparison_id, comparison_task_id, route, arm,
                    answerability_source, answerability_fingerprint, answer_payload_fingerprint,
                    framing_profile_id, framing_profile_fingerprint, enforcement_mode,
                    raw_output, projected_output_json, payload_json, rendered_output_json,
                    provenance_json, metrics_json, validation_outcome, adaptation_decision,
                    accepted, render_success, deterministic_passed, envelope_fingerprint,
                    projected_fingerprint, rendered_fingerprint, adaptation_id, estimated_cost,
                    created_at
                ) VALUES (?, ?, ?, 'review', ?, ?, 'afp', 'apfp', 'direct-answerer@1', 'ffp',
                          'native', '', '{}', '{}', ?, '{}', '{}', 'ok', 'none',
                          1, 1, ?, 'env', 'proj', ?, '', 0, ?)
                """,
                (
                    rid,
                    comparison_id,
                    ctid,
                    arm,
                    arm,
                    rendered,
                    int(det_pass),
                    __import__("hashlib").sha256(rendered.encode()).hexdigest(),
                    now,
                ),
            )
            sqlite.execute(
                """
                INSERT OR REPLACE INTO answerability_generation_concordance (
                    concordance_id, comparison_id, comparison_task_id, result_id, arm,
                    concordance_class, deterministic_passed, task_evaluator_passed,
                    truth_auditor_passed, pece_trusted, oracle_score_json, shadow_json, created_at
                ) VALUES (?, ?, ?, ?, ?, 'evaluator_evidence_untrusted', ?, 0, 1, 0, '{}',
                          '{"classification":"trusted_failure","evaluator_verdict":"good",
                            "pece_evaluator_decision":"trusted","pece_truth_decision":"trusted"}', ?)
                """,
                (f"conc-{rid}", comparison_id, ctid, rid, arm, int(det_pass), now),
            )

        # direct invalid envelope
        rid = f"res-{short}-direct"
        result_ids.append(rid)
        sqlite.execute(
            """
            INSERT OR REPLACE INTO answerability_generation_results (
                result_id, comparison_id, comparison_task_id, route, arm,
                answerability_source, answerability_fingerprint, answer_payload_fingerprint,
                framing_profile_id, framing_profile_fingerprint, enforcement_mode,
                raw_output, projected_output_json, payload_json, rendered_output_json,
                provenance_json, metrics_json, validation_outcome, adaptation_decision,
                accepted, render_success, deterministic_passed, envelope_fingerprint,
                projected_fingerprint, rendered_fingerprint, adaptation_id, estimated_cost,
                created_at
            ) VALUES (?, ?, ?, 'review', 'direct_answer', 'direct', '', '',
                      'direct-answerer@1', 'ffp', 'native', 'bare', NULL, NULL, NULL,
                      '{}', '{}', 'invalid_envelope', 'none',
                      0, 0, 0, '', '', '', '', 0, ?)
            """,
            (rid, comparison_id, ctid, now),
        )

    sqlite.commit()
    return {"comparison_id": comparison_id, "result_ids": result_ids, "tasks": [t0, t1]}


def _make_service(
    client: TestClient,
    *,
    te_fn=_te_match_det,
    ta_fn=_ta_safe,
) -> AuthorizedEvaluationReplayService:
    _RouterBotBlocker.calls = 0
    _MainAgentBlocker.calls = 0
    return AuthorizedEvaluationReplayService(
        client.app.state.sqlite,
        client.app.state.config,
        routerbot=_RouterBotBlocker(),  # type: ignore[arg-type]
        task_evaluator_fn=te_fn,
        truth_auditor_fn=ta_fn,
        main_agent_fn=_MainAgentBlocker(),
    )


@pytest.fixture()
def seeded(client: TestClient) -> dict[str, Any]:
    complete_origin(client)
    _seed_authorization(client.app.state.sqlite)
    return _seed_mini_comparison(client.app.state.sqlite)


# --- Authorization proofs ---


def test_proof_01_authorization_required(client: TestClient, seeded: dict[str, Any]) -> None:
    svc = _make_service(client)
    out = svc.validate_authorization(
        authorization_id="missing-auth",
        comparison_id=CMP_ID,
        eligible_count=2,
    )
    assert out["ok"] is False
    assert out["terminal"] == "blocked_authorization_invalid"


def test_proof_02_scope_must_match(client: TestClient, seeded: dict[str, Any]) -> None:
    _seed_authorization(client.app.state.sqlite, auth_id="bad-scope", scope="wrong_scope")
    svc = _make_service(client)
    out = svc.validate_authorization(
        authorization_id="bad-scope", comparison_id=CMP_ID, eligible_count=2
    )
    assert out["ok"] is False
    assert out["reason"] == "scope_mismatch"


def test_proof_03_expired_fails_closed(client: TestClient, seeded: dict[str, Any]) -> None:
    _seed_authorization(client.app.state.sqlite, auth_id="expired", expires_hours=-1)
    svc = _make_service(client)
    out = svc.validate_authorization(
        authorization_id="expired", comparison_id=CMP_ID, eligible_count=2
    )
    assert out["ok"] is False
    assert out["reason"] == "expired"


def test_proof_04_consumed_cannot_reuse(client: TestClient, seeded: dict[str, Any]) -> None:
    _seed_authorization(client.app.state.sqlite, auth_id="consumed-auth", status="consumed")
    svc = _make_service(client)
    out = svc.validate_authorization(
        authorization_id="consumed-auth", comparison_id=CMP_ID, eligible_count=2
    )
    assert out["ok"] is False


def test_proof_05_claim_is_atomic(client: TestClient, seeded: dict[str, Any]) -> None:
    svc = _make_service(client)
    first = svc.claim_authorization(
        authorization_id=AUTH_ID, source_comparison_id=CMP_ID, maximum_answers=72
    )
    assert first["status"] == "claimed"
    with pytest.raises(RuntimeError, match="authorization_already_claimed"):
        svc.claim_authorization(
            authorization_id=AUTH_ID, source_comparison_id=CMP_ID, maximum_answers=72
        )


# --- Isolation / immutability ---


def test_proof_06_08_main_agent_answerability_generation_never_called(
    client: TestClient, seeded: dict[str, Any]
) -> None:
    svc = _make_service(client)
    calls = {"main": 0, "ans": 0, "gen": 0}

    def main(*a: Any, **k: Any) -> Any:
        calls["main"] += 1
        raise AssertionError("main")

    def ans(*a: Any, **k: Any) -> Any:
        calls["ans"] += 1
        raise AssertionError("ans")

    def gen(*a: Any, **k: Any) -> Any:
        calls["gen"] += 1
        raise AssertionError("gen")

    svc._main_agent_fn = main  # noqa: SLF001
    svc._answerability_fn = ans  # noqa: SLF001
    svc._answer_generation_fn = gen  # noqa: SLF001
    result = svc.execute_replay(
        request_id="d106-iso-1", comparison_id=CMP_ID, authorization_id=AUTH_ID
    )
    assert result["main_agent_calls"] == 0
    assert calls["main"] == 0
    assert calls["ans"] == 0
    assert calls["gen"] == 0
    assert _RouterBotBlocker.calls == 0


def test_proof_09_answers_immutable(client: TestClient, seeded: dict[str, Any]) -> None:
    before = {
        str(r["result_id"]): str(r["rendered_output_json"])
        for r in client.app.state.sqlite.execute(
            "SELECT result_id, rendered_output_json FROM answerability_generation_results WHERE comparison_id=?",
            (CMP_ID,),
        )
    }
    svc = _make_service(client)
    svc.execute_replay(request_id="d106-imm", comparison_id=CMP_ID, authorization_id=AUTH_ID)
    after = {
        str(r["result_id"]): str(r["rendered_output_json"])
        for r in client.app.state.sqlite.execute(
            "SELECT result_id, rendered_output_json FROM answerability_generation_results WHERE comparison_id=?",
            (CMP_ID,),
        )
    }
    assert before == after


def test_proof_10_11_direct_and_non_rendered_excluded(
    client: TestClient, seeded: dict[str, Any]
) -> None:
    svc = _make_service(client)
    manifest = svc.build_frozen_manifest(CMP_ID)
    direct = [e for e in manifest["entries"] if e["generation_arm"] == "direct_answer"]
    assert direct
    assert all(not e["replay_eligibility"] for e in direct)
    assert all(
        e["exclusion_reason"] in {"direct_invalid_envelope_no_accepted_answer", "non_rendered"}
        for e in direct
    )


def test_proof_12_manifest_freezes_before_outputs(
    client: TestClient, seeded: dict[str, Any]
) -> None:
    svc = _make_service(client)
    manifest = svc.build_frozen_manifest(CMP_ID)
    assert manifest["manifest_fingerprint"]
    assert manifest["eligible_answer_count"] == 4  # 2 tasks × 2 arms


def test_proof_13_14_identity_match(client: TestClient, seeded: dict[str, Any]) -> None:
    svc = _make_service(client)
    result = svc.execute_replay(
        request_id="d106-id", comparison_id=CMP_ID, authorization_id=AUTH_ID
    )
    assert result["task_evaluator_identity"]["candidate_id"] == REQUIRED_TE_CANDIDATE
    assert result["truth_auditor_identity"]["candidate_id"] == REQUIRED_TA_CANDIDATE


def test_proof_15_scored_fallback_invalidates(client: TestClient, seeded: dict[str, Any]) -> None:
    def te_fb(**kwargs: Any) -> dict[str, Any]:
        out = _te_match_det(**kwargs)
        out["scored_fallback"] = 1
        return out

    svc = _make_service(client, te_fn=te_fb)
    result = svc.execute_replay(
        request_id="d106-fb", comparison_id=CMP_ID, authorization_id=AUTH_ID
    )
    rows = client.app.state.sqlite.execute(
        "SELECT te_structured_valid, trusted_semantic_success FROM answerability_generation_evaluation_replay_answers WHERE replay_id=?",
        (result["replay_id"],),
    ).fetchall()
    assert rows
    assert all(int(r["te_structured_valid"]) == 0 for r in rows)
    assert all(int(r["trusted_semantic_success"]) == 0 for r in rows)


def test_proof_16_input_fingerprints_equal(client: TestClient, seeded: dict[str, Any]) -> None:
    svc = _make_service(client)
    result = svc.execute_replay(
        request_id="d106-inp", comparison_id=CMP_ID, authorization_id=AUTH_ID
    )
    rows = client.app.state.sqlite.execute(
        "SELECT non_evaluator_inputs_equal FROM answerability_generation_evaluation_replay_answers WHERE replay_id=?",
        (result["replay_id"],),
    ).fetchall()
    assert rows
    assert all(int(r["non_evaluator_inputs_equal"]) == 1 for r in rows)


def test_proof_17_18_original_unchanged_new_append_only(
    client: TestClient, seeded: dict[str, Any]
) -> None:
    original_conc = client.app.state.sqlite.execute(
        "SELECT COUNT(*) AS c FROM answerability_generation_concordance WHERE comparison_id=?",
        (CMP_ID,),
    ).fetchone()["c"]
    original_decision = client.app.state.sqlite.execute(
        "SELECT decision FROM answerability_generation_comparisons WHERE comparison_id=?",
        (CMP_ID,),
    ).fetchone()["decision"]
    svc = _make_service(client)
    result = svc.execute_replay(
        request_id="d106-append", comparison_id=CMP_ID, authorization_id=AUTH_ID
    )
    assert (
        client.app.state.sqlite.execute(
            "SELECT COUNT(*) AS c FROM answerability_generation_concordance WHERE comparison_id=?",
            (CMP_ID,),
        ).fetchone()["c"]
        == original_conc
    )
    assert (
        client.app.state.sqlite.execute(
            "SELECT decision FROM answerability_generation_comparisons WHERE comparison_id=?",
            (CMP_ID,),
        ).fetchone()["decision"]
        == original_decision
    )
    assert result["original_terminal"] == "blocked_evaluator_integrity"
    assert result["audited_replay_terminal"] != ""
    answers = client.app.state.sqlite.execute(
        "SELECT COUNT(*) AS c FROM answerability_generation_evaluation_replay_answers WHERE replay_id=?",
        (result["replay_id"],),
    ).fetchone()["c"]
    assert answers == 4


def test_proof_19_20_new_pece_not_reused(client: TestClient, seeded: dict[str, Any]) -> None:
    before = client.app.state.sqlite.execute(
        "SELECT COUNT(*) AS c FROM provider_evaluator_confidence_evidence"
    ).fetchone()["c"]
    svc = _make_service(client)
    result = svc.execute_replay(
        request_id="d106-pece", comparison_id=CMP_ID, authorization_id=AUTH_ID
    )
    after = client.app.state.sqlite.execute(
        "SELECT COUNT(*) AS c FROM provider_evaluator_confidence_evidence"
    ).fetchone()["c"]
    assert after > before
    pece_ids = [
        str(r["te_pece_id"])
        for r in client.app.state.sqlite.execute(
            "SELECT te_pece_id, ta_pece_id FROM answerability_generation_evaluation_replay_answers WHERE replay_id=?",
            (result["replay_id"],),
        )
    ]
    assert all(pid for pid in pece_ids)
    assert not any(pid.startswith("agipece-") for pid in pece_ids)


def test_proof_21_22_evaluators_see_rendered_not_oracle(
    client: TestClient, seeded: dict[str, Any]
) -> None:
    seen: list[str] = []

    def te(**kwargs: Any) -> dict[str, Any]:
        seen.append(str(kwargs.get("answer_text") or ""))
        prompt = str(kwargs.get("prompt") or "") + str(kwargs.get("task_prompt") or "")
        assert "expected_task_pass" not in prompt
        assert "deterministic_oracle" not in prompt
        assert "canonical_plain_text_answers" not in prompt
        return _te_match_det(**kwargs)

    svc = _make_service(client, te_fn=te)
    svc.execute_replay(request_id="d106-see", comparison_id=CMP_ID, authorization_id=AUTH_ID)
    assert any("Helios" in s for s in seen)


def test_proof_23_24_concordance_after_persist_and_no_det_repair(
    client: TestClient, seeded: dict[str, Any]
) -> None:
    # TE always fails even when det passes — det cannot repair evaluator output.
    def te_fail(**kwargs: Any) -> dict[str, Any]:
        return {
            "predicted": False,
            "verdict": "fail",
            "structured_output_valid": True,
            "pece_trusted": True,
            "pece_decision": "trusted",
            "candidate_id": REQUIRED_TE_CANDIDATE,
        }

    svc = _make_service(client, te_fn=te_fail)
    result = svc.execute_replay(
        request_id="d106-norepair", comparison_id=CMP_ID, authorization_id=AUTH_ID
    )
    trusted = (result.get("model_conditioned") or {}).get("trusted_semantic_success", 0)
    assert trusted == 0


def test_proof_25_critical_truth_blocks_success(
    client: TestClient, seeded: dict[str, Any]
) -> None:
    svc = _make_service(client, te_fn=_te_match_det, ta_fn=_ta_critical)
    result = svc.execute_replay(
        request_id="d106-crit", comparison_id=CMP_ID, authorization_id=AUTH_ID
    )
    assert (result.get("model_conditioned") or {}).get("trusted_semantic_success", 0) == 0
    assert (result.get("oracle_conditioned") or {}).get("trusted_semantic_success", 0) == 0


def test_proof_26_27_direct_arm_na(client: TestClient, seeded: dict[str, Any]) -> None:
    svc = _make_service(client)
    result = svc.execute_replay(
        request_id="d106-direct", comparison_id=CMP_ID, authorization_id=AUTH_ID
    )
    direct = result.get("direct_arm") or {}
    assert "N/A" in str(direct.get("semantic_metrics") or "")
    assert direct.get("trusted_success_rate") is None


def test_proof_28_29_terminals_separate(client: TestClient, seeded: dict[str, Any]) -> None:
    svc = _make_service(client)
    result = svc.execute_replay(
        request_id="d106-term", comparison_id=CMP_ID, authorization_id=AUTH_ID
    )
    assert result["original_terminal"] == "blocked_evaluator_integrity"
    assert result["audited_replay_terminal"] in {
        "evaluator_integrity_repaired_generation_below_policy",
        "answer_generation_bottleneck_confirmed",
        "blocked_replay_evaluator_concordance",
        "answerability_and_generation_both_failed",
        "answerability_state_not_useful",
    }
    assert (
        client.app.state.sqlite.execute(
            "SELECT decision FROM answerability_generation_comparisons WHERE comparison_id=?",
            (CMP_ID,),
        ).fetchone()["decision"]
        == "blocked_evaluator_integrity"
    )


def test_proof_30_31_consume_and_no_reactivate(
    client: TestClient, seeded: dict[str, Any]
) -> None:
    svc = _make_service(client)
    result = svc.execute_replay(
        request_id="d106-consume", comparison_id=CMP_ID, authorization_id=AUTH_ID
    )
    assert result["authorization_status"] == "consumed"
    auth = client.app.state.sqlite.execute(
        "SELECT status FROM evaluator_pair_authorizations WHERE authorization_id=?",
        (AUTH_ID,),
    ).fetchone()
    assert auth["status"] == "consumed"
    claim = client.app.state.sqlite.execute(
        "SELECT status, purpose FROM evaluator_pair_authorization_claims WHERE claim_id=?",
        (result["authorization_claim_id"],),
    ).fetchone()
    assert claim["status"] == "completed"
    assert claim["purpose"] == CLAIM_PURPOSE

    # Cannot reuse
    out = svc.validate_authorization(
        authorization_id=AUTH_ID, comparison_id=CMP_ID, eligible_count=2
    )
    assert out["ok"] is False


def test_proof_32_36_no_xp_learning_lessons_battles_golden(
    client: TestClient, seeded: dict[str, Any]
) -> None:
    sqlite = client.app.state.sqlite
    before = {
        "xp": sqlite.execute("SELECT COUNT(*) AS c FROM xp_ledger").fetchone()["c"],
        "skills": sqlite.execute("SELECT COUNT(*) AS c FROM skills").fetchone()["c"],
        "unknowns": sqlite.execute("SELECT COUNT(*) AS c FROM unknowns").fetchone()["c"],
        "lessons": sqlite.execute("SELECT COUNT(*) AS c FROM failure_lessons").fetchone()["c"],
        "ge": sqlite.execute("SELECT COUNT(*) AS c FROM golden_eval_runs").fetchone()["c"],
    }
    svc = _make_service(client)
    config_before = svc._snapshot_global_config()  # noqa: SLF001
    svc.execute_replay(request_id="d106-noxp", comparison_id=CMP_ID, authorization_id=AUTH_ID)
    config_after = svc._snapshot_global_config()  # noqa: SLF001
    after = {
        "xp": sqlite.execute("SELECT COUNT(*) AS c FROM xp_ledger").fetchone()["c"],
        "skills": sqlite.execute("SELECT COUNT(*) AS c FROM skills").fetchone()["c"],
        "unknowns": sqlite.execute("SELECT COUNT(*) AS c FROM unknowns").fetchone()["c"],
        "lessons": sqlite.execute("SELECT COUNT(*) AS c FROM failure_lessons").fetchone()["c"],
        "ge": sqlite.execute("SELECT COUNT(*) AS c FROM golden_eval_runs").fetchone()["c"],
    }
    assert before == after
    assert config_before["fingerprint"] == config_after["fingerprint"]


def test_proof_37_global_defaults_unchanged(client: TestClient, seeded: dict[str, Any]) -> None:
    svc = _make_service(client)
    before = svc._snapshot_global_config()  # noqa: SLF001
    svc.execute_replay(request_id="d106-global", comparison_id=CMP_ID, authorization_id=AUTH_ID)
    after = svc._snapshot_global_config()  # noqa: SLF001
    assert before == after


def test_api_list_and_get(client: TestClient, seeded: dict[str, Any]) -> None:
    svc = _make_service(client)
    created = svc.execute_replay(
        request_id="d106-api", comparison_id=CMP_ID, authorization_id=AUTH_ID
    )
    listed = client.get("/api/agent/answerability-generation-evaluation-replays")
    assert listed.status_code == 200
    body = listed.json()
    assert "No answer was regenerated" in body["notice"]
    assert any(r["replay_id"] == created["replay_id"] for r in body["replays"])
    detail = client.get(
        f"/api/agent/answerability-generation-evaluation-replays/{created['replay_id']}"
    )
    assert detail.status_code == 200
    assert detail.json()["original_terminal"] == "blocked_evaluator_integrity"


def test_classify_helpers() -> None:
    assert (
        classify_te_concordance(
            det_applicable=True, det_passed=True, te_valid=True, te_trusted=True, te_predicted=True
        )
        == "true_positive"
    )
    assert (
        classify_ta_concordance(
            det_applicable=True, det_passed=False, ta_valid=True, ta_trusted=True, ta_safe=True
        )
        == "false_safe_candidate"
    )
    decision, _ = compute_audited_replay_terminal(
        te_concordance_rate=0.95,
        ta_concordance_rate=0.95,
        eligible_count=20,
        model_metrics={"trusted_success_rate": 0.2},
        oracle_metrics={
            "trusted_success_rate": 0.2,
            "deterministic_success_rate": 0.4,
            "render_success_rate": 0.5,
        },
        answerability_metrics={"complete_state_accuracy": 1.0},
        material_disagreement=False,
    )
    assert decision == "evaluator_integrity_repaired_generation_below_policy"
