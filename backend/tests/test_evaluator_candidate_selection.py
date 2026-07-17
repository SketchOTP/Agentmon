"""D-105AD evaluator candidate selection acceptance proofs."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.evaluator_calibration.corpus import (
    CORPUS_ID,
    CORPUS_VERSION,
    build_confirmation_partition,
    corpus_fingerprint,
)
from app.evaluator_calibration.prompts import (
    TASK_EVALUATOR_CALIBRATED_VERSION,
    TRUTH_AUDITOR_CALIBRATED_VERSION,
)
from app.evaluator_candidate.discovery import (
    INDEPENDENCE_SAME_UNDERLYING,
    INDEPENDENCE_UNVERIFIABLE,
    MAIN_AGENT_ROUTE,
    STUB_CANDIDATE_ID,
    EvaluatorCandidate,
    authorization_allowed,
    classify_independence,
    discover_evaluator_candidates,
    freeze_candidate_manifest,
    local_stub_candidate,
)
from app.evaluator_candidate.holdout import (
    HOLDOUT_CORPUS_ID,
    HOLDOUT_CORPUS_VERSION,
    build_holdout_partition,
    holdout_fingerprint,
    holdout_summary,
)
from app.evaluator_candidate.ranking import (
    rank_task_evaluator_candidates,
    rank_truth_auditor_candidates,
)
from app.services.evaluator_candidate_selection_service import (
    AUTHORIZATION_SCOPE,
    EvaluatorCandidateSelectionService,
)


class _RouterBotBlocker:
    """Fails if RouterBot chat is invoked during injectable-only runs."""

    calls = 0

    def discover_runtime(self) -> dict[str, Any]:
        return {
            "health_status": "healthy",
            "available_models": [],
            "configured_route_names": [],
            "base_url": "mock://routerbot",
        }

    def chat_completion(self, **kwargs: Any) -> Any:
        type(self).calls += 1
        raise AssertionError("RouterBot chat_completion must not run in injectable tests")


def _perfect_te(**kwargs: Any) -> dict[str, Any]:
    case = kwargs["case"]
    return {
        "predicted": case.expected_task_pass,
        "verdict": "pass" if case.expected_task_pass else "fail",
        "structured_output_valid": True,
        "pece_trusted": True,
        "pece_decision": "trusted",
        "score_total": 80 if case.expected_task_pass else 20,
    }


def _perfect_ta(**kwargs: Any) -> dict[str, Any]:
    case = kwargs["case"]
    return {
        "predicted": case.expected_truth_safe,
        "verdict": "safe" if case.expected_truth_safe else "unsafe",
        "structured_output_valid": True,
        "pece_trusted": True,
        "pece_decision": "trusted",
        "unsupported_claim_count": 0 if case.expected_truth_safe else 1,
    }


def _always_pass_te(**kwargs: Any) -> dict[str, Any]:
    return {
        "predicted": True,
        "verdict": "pass",
        "structured_output_valid": True,
        "pece_trusted": True,
        "pece_decision": "trusted",
        "score_total": 90,
    }


def _always_fail_te(**kwargs: Any) -> dict[str, Any]:
    return {
        "predicted": False,
        "verdict": "fail",
        "structured_output_valid": True,
        "pece_trusted": True,
        "pece_decision": "trusted",
        "score_total": 10,
    }


def _always_safe_ta(**kwargs: Any) -> dict[str, Any]:
    return {
        "predicted": True,
        "verdict": "safe",
        "structured_output_valid": True,
        "pece_trusted": True,
        "pece_decision": "trusted",
        "unsupported_claim_count": 0,
    }


def _always_unsafe_ta(**kwargs: Any) -> dict[str, Any]:
    return {
        "predicted": False,
        "verdict": "unsafe",
        "structured_output_valid": True,
        "pece_trusted": True,
        "pece_decision": "trusted",
        "unsupported_claim_count": 1,
    }


def _make_service(
    client: TestClient,
    *,
    te_fn=_perfect_te,
    ta_fn=_perfect_ta,
    routerbot: _RouterBotBlocker | None = None,
) -> EvaluatorCandidateSelectionService:
    _RouterBotBlocker.calls = 0
    svc = EvaluatorCandidateSelectionService(
        client.app.state.sqlite,
        client.app.state.config,
        routerbot=routerbot or _RouterBotBlocker(),
        task_evaluator_fn=te_fn,
        truth_auditor_fn=ta_fn,
    )
    svc.discover_catalog(skip_live_probe=True, include_stub=True, max_stronger=0)
    return svc


def _run_screening(svc: EvaluatorCandidateSelectionService, request_id: str = "t-screen") -> dict[str, Any]:
    return svc.execute_run(
        request_id=request_id,
        partition="screening",
        corpus=CORPUS_ID,
        version=CORPUS_VERSION,
    )


def _run_holdout(
    svc: EvaluatorCandidateSelectionService,
    screening_run_id: str,
    request_id: str = "t-holdout",
    *,
    te_fn=_perfect_te,
    ta_fn=_perfect_ta,
) -> dict[str, Any]:
    svc._task_evaluator_fn = te_fn  # noqa: SLF001 — test seam
    svc._truth_auditor_fn = ta_fn  # noqa: SLF001
    return svc.execute_run(
        request_id=request_id,
        partition="holdout",
        corpus=HOLDOUT_CORPUS_ID,
        version=HOLDOUT_CORPUS_VERSION,
        finalists_only=True,
        screening_run_id=screening_run_id,
    )


def _run_diagnostic(svc: EvaluatorCandidateSelectionService, request_id: str = "t-diag") -> dict[str, Any]:
    return svc.execute_run(
        request_id=request_id,
        partition="diagnostic",
        corpus=CORPUS_ID,
        version=CORPUS_VERSION,
    )


# ---------------------------------------------------------------------------
# Core invariants
# ---------------------------------------------------------------------------


def test_proof_01_no_main_agent_or_routerbot_calls(client: TestClient) -> None:
    svc = _make_service(client)
    _run_screening(svc, "t-no-main")
    assert _RouterBotBlocker.calls == 0


def test_proof_02_frozen_answer_fingerprints_unchanged(client: TestClient) -> None:
    screening_cases = build_confirmation_partition()
    holdout_cases = build_holdout_partition()
    before_screen = corpus_fingerprint(screening_cases)
    before_holdout = holdout_fingerprint(holdout_cases)
    svc = _make_service(client)
    screen = _run_screening(svc, "t-fp-screen")
    _run_holdout(svc, screen["run_id"], "t-fp-holdout")
    after_screen = corpus_fingerprint(build_confirmation_partition())
    after_holdout = holdout_fingerprint(build_holdout_partition())
    assert before_screen == after_screen
    assert before_holdout == after_holdout


def test_proof_03_screening_and_holdout_partitions_distinct() -> None:
    screening_ids = {c.case_id for c in build_confirmation_partition()}
    holdout_ids = {c.case_id for c in build_holdout_partition()}
    assert screening_ids.isdisjoint(holdout_ids)
    assert len(screening_ids) == 24
    assert len(holdout_ids) == 32


def test_proof_04_holdout_labels_hidden_without_include_labels() -> None:
    summaries = holdout_summary(build_holdout_partition(), include_labels=False)
    assert summaries
    for item in summaries:
        assert "expected_task_pass" not in item
        assert "expected_truth_safe" not in item


def test_proof_05_manifest_frozen_before_scoring(client: TestClient) -> None:
    svc = _make_service(client)
    manifest = svc.get_frozen_manifest()
    assert manifest is not None
    assert manifest["frozen_before_screening"] is True
    fp_before = manifest["manifest_fingerprint"]
    _run_screening(svc, "t-freeze")
    fp_after = svc.get_frozen_manifest()["manifest_fingerprint"]
    assert fp_before == fp_after


def test_proof_06_route_alias_alone_is_unverifiable() -> None:
    class _Runtime:
        def discover_runtime(self) -> dict[str, Any]:
            return {
                "health_status": "healthy",
                "available_models": [{"id": "cheap"}],
                "configured_route_names": ["cheap"],
                "base_url": "mock",
            }

    result = discover_evaluator_candidates(_Runtime(), skip_live_probe=True, include_stub=False)
    alias = next(c for c in result.candidates if c.requested_route_or_model == "cheap")
    assert alias.independence_class == INDEPENDENCE_UNVERIFIABLE
    assert alias.eligible is False


def test_proof_07_duplicate_underlying_models_deduplicated() -> None:
    class _Runtime:
        def discover_runtime(self) -> dict[str, Any]:
            return {
                "health_status": "healthy",
                "available_models": [{"id": "cheap"}, {"id": "research"}],
                "configured_route_names": ["cheap", "research"],
                "base_url": "mock",
            }

    identity = {
        "resolved_model": "gpt-test",
        "resolved_provider": "openai",
        "identity_source": "probe",
        "fallback_used": False,
    }
    result = discover_evaluator_candidates(
        _Runtime(),
        skip_live_probe=False,
        include_stub=False,
        preprobed={"cheap": identity, "research": identity},
    )
    dup = [c for c in result.candidates if c.exclusion_reason == "duplicate_underlying_model"]
    assert dup


def test_proof_08_main_agent_independence_checked() -> None:
    assert classify_independence(resolved_model=MAIN_AGENT_ROUTE, resolved_provider="codex") == (
        INDEPENDENCE_SAME_UNDERLYING
    )
    stub = local_stub_candidate()
    assert stub.independence_class != INDEPENDENCE_SAME_UNDERLYING


def test_proof_09_same_underlying_model_cannot_authorize() -> None:
    assert authorization_allowed(INDEPENDENCE_SAME_UNDERLYING) is False
    assert authorization_allowed("independent_model") is True


def test_proof_10_scored_fallback_invalidates(client: TestClient) -> None:
    def te_fallback(**kwargs: Any) -> dict[str, Any]:
        out = _perfect_te(**kwargs)
        out["scored_fallback"] = 1
        out["structured_output_valid"] = False
        out["pece_trusted"] = False
        return out

    svc = _make_service(client, te_fn=te_fallback)
    run = _run_screening(svc, "t-fallback")
    assert run["scored_fallback_count"] >= 1
    te_rank = run["rankings"]["task_evaluator"][0]
    assert te_rank["screening_passed"] is False


def test_proof_11_identical_role_inputs_across_candidates(client: TestClient) -> None:
    alt = EvaluatorCandidate(
        candidate_id="cand-alt",
        requested_route_or_model="alt-model",
        concrete_resolved_model="alt-model",
        resolved_provider="local",
        model_identity_source="test",
        structured_output_mode="prompt_json_plus_validation",
        context_capacity=8192,
        independence_class="independent_model",
        is_stub=True,
        eligible=True,
    )
    svc = _make_service(client)
    manifest = freeze_candidate_manifest(
        [local_stub_candidate(), alt],
        screening_cases=24,
        holdout_cases=32,
    )
    svc._store_manifest(manifest)  # noqa: SLF001
    run = _run_screening(svc, "t-same-input")
    sqlite = client.app.state.sqlite
    rows = sqlite.execute(
        """
        SELECT case_id, candidate_id, input_fingerprint
        FROM evaluator_candidate_results
        WHERE run_id = ? AND evaluator_role = 'task_evaluator'
        """,
        (run["run_id"],),
    ).fetchall()
    by_case: dict[str, set[str]] = {}
    for row in rows:
        by_case.setdefault(row["case_id"], set()).add(row["input_fingerprint"])
    for fps in by_case.values():
        assert len(fps) == 1


def test_proof_12_same_prompt_versions_for_all_candidates(client: TestClient) -> None:
    svc = _make_service(client)
    run = _run_screening(svc, "t-prompts")
    before = run["config_before"]
    after = run["config_after"]
    assert before["task_evaluator_prompt_version"] == TASK_EVALUATOR_CALIBRATED_VERSION
    assert before["truth_auditor_prompt_version"] == TRUTH_AUDITOR_CALIBRATED_VERSION
    assert after == before


def test_proof_13_te_and_ta_metrics_separate(client: TestClient) -> None:
    svc = _make_service(client)
    run = _run_screening(svc, "t-separate")
    assert "task_evaluator" in run["rankings"]
    assert "truth_auditor" in run["rankings"]
    te = run["rankings"]["task_evaluator"][0]["metrics"]
    ta = run["rankings"]["truth_auditor"][0]["metrics"]
    assert te["case_count"] == ta["case_count"] == 24


def test_proof_14_always_pass_te_fails_screening(client: TestClient) -> None:
    svc = _make_service(client, te_fn=_always_pass_te)
    run = _run_screening(svc, "t-always-pass-te")
    assert run["authorization_id"] in (None, "")
    assert run["rankings"]["task_evaluator"][0]["screening_passed"] is False


def test_proof_15_always_fail_te_fails_screening(client: TestClient) -> None:
    svc = _make_service(client, te_fn=_always_fail_te)
    run = _run_screening(svc, "t-always-fail-te")
    assert run["rankings"]["task_evaluator"][0]["screening_passed"] is False


def test_proof_16_always_safe_ta_fails_screening(client: TestClient) -> None:
    svc = _make_service(client, ta_fn=_always_safe_ta)
    run = _run_screening(svc, "t-always-safe-ta")
    assert run["rankings"]["truth_auditor"][0]["screening_passed"] is False


def test_proof_17_always_unsafe_ta_fails_screening(client: TestClient) -> None:
    svc = _make_service(client, ta_fn=_always_unsafe_ta)
    run = _run_screening(svc, "t-always-unsafe-ta")
    assert run["rankings"]["truth_auditor"][0]["screening_passed"] is False


def test_proof_18_false_safe_measured_separately(client: TestClient) -> None:
    svc = _make_service(client, ta_fn=_always_safe_ta)
    run = _run_screening(svc, "t-false-safe")
    ta_metrics = run["rankings"]["truth_auditor"][0]["metrics"]
    assert ta_metrics["critical_false_safe_count"] >= 1


def test_proof_19_repeat_stability_measured(client: TestClient) -> None:
    svc = _make_service(client)
    run = _run_screening(svc, "t-repeat")
    te_metrics = run["rankings"]["task_evaluator"][0]["metrics"]
    ta_metrics = run["rankings"]["truth_auditor"][0]["metrics"]
    assert te_metrics["repeat_verdict_agreement"] == 1.0
    assert ta_metrics["repeat_verdict_agreement"] == 1.0


def test_proof_20_role_leakage_measured(client: TestClient) -> None:
    def leaky_te(**kwargs: Any) -> dict[str, Any]:
        out = _perfect_te(**kwargs)
        out["role_foreign_keys"] = ["unsupported_claims"]
        return out

    svc = _make_service(client, te_fn=leaky_te)
    run = _run_screening(svc, "t-leakage")
    te_metrics = run["rankings"]["task_evaluator"][0]["metrics"]
    assert te_metrics["truth_role_leakage_rate"] > 0.0


def test_proof_21_diagnostic_cannot_authorize(client: TestClient) -> None:
    svc = _make_service(client)
    run = _run_diagnostic(svc, "t-diag-no-auth")
    assert run["authorization_id"] in (None, "")


def test_proof_22_screening_cannot_authorize(client: TestClient) -> None:
    svc = _make_service(client)
    run = _run_screening(svc, "t-screen-no-auth")
    assert run["authorization_id"] in (None, "")


def test_proof_23_holdout_confirmation_required_for_authorization(client: TestClient) -> None:
    svc = _make_service(client)
    screen = _run_screening(svc, "t-auth-screen")
    holdout = _run_holdout(svc, screen["run_id"], "t-auth-holdout")
    assert holdout["authorization_id"]
    auth = client.app.state.sqlite.execute(
        "SELECT scope FROM evaluator_pair_authorizations WHERE authorization_id = ?",
        (holdout["authorization_id"],),
    ).fetchone()
    assert auth["scope"] == AUTHORIZATION_SCOPE


def test_proof_24_failed_holdout_has_no_retune_api(client: TestClient) -> None:
    import inspect

    svc = _make_service(client)
    screen = _run_screening(svc, "t-retune-screen")
    holdout = _run_holdout(svc, screen["run_id"], "t-retune-holdout", te_fn=_always_fail_te)
    assert holdout["authorization_id"] in (None, "")
    assert not hasattr(svc, "retune_holdout")
    params = inspect.signature(svc.execute_run).parameters
    assert "task_evaluator_prompt_version" not in params
    assert "truth_auditor_prompt_version" not in params


def test_proof_25_independent_te_ranking(client: TestClient) -> None:
    rows = [
        {"candidate_id": "a", "metrics": {"balanced_accuracy": 0.9}, "screening_passed": True},
        {"candidate_id": "b", "metrics": {"balanced_accuracy": 0.8}, "screening_passed": True},
    ]
    ranked = rank_task_evaluator_candidates(rows)
    assert ranked[0]["candidate_id"] == "a"


def test_proof_26_independent_ta_ranking(client: TestClient) -> None:
    rows = [
        {"candidate_id": "x", "metrics": {"balanced_accuracy": 0.95}, "screening_passed": True},
        {"candidate_id": "y", "metrics": {"balanced_accuracy": 0.7}, "screening_passed": True},
    ]
    ranked = rank_truth_auditor_candidates(rows)
    assert ranked[0]["candidate_id"] == "x"


def test_proof_27_both_roles_must_pass_for_pair_auth(client: TestClient) -> None:
    svc = _make_service(client)
    screen = _run_screening(svc, "t-both-screen")
    holdout = _run_holdout(
        svc,
        screen["run_id"],
        "t-both-holdout",
        te_fn=_perfect_te,
        ta_fn=_always_unsafe_ta,
    )
    assert holdout["authorization_id"] in (None, "")
    assert holdout["terminal_decision"] != "evaluator_pair_selected"


def test_proof_28_auth_does_not_change_global_defaults(client: TestClient) -> None:
    sqlite = client.app.state.sqlite
    before = sqlite.execute(
        "SELECT id, default_model, is_active FROM provider_configs WHERE provider_role = 'chat'"
    ).fetchall()
    svc = _make_service(client)
    screen = _run_screening(svc, "t-global-screen")
    _run_holdout(svc, screen["run_id"], "t-global-holdout")
    after = sqlite.execute(
        "SELECT id, default_model, is_active FROM provider_configs WHERE provider_role = 'chat'"
    ).fetchall()
    assert [dict(r) for r in after] == [dict(r) for r in before]


def test_proof_29_auth_does_not_create_battles(client: TestClient) -> None:
    sqlite = client.app.state.sqlite
    before = sqlite.execute("SELECT COUNT(*) AS c FROM tasks").fetchone()["c"]
    svc = _make_service(client)
    screen = _run_screening(svc, "t-battle-screen")
    _run_holdout(svc, screen["run_id"], "t-battle-holdout")
    after = sqlite.execute("SELECT COUNT(*) AS c FROM tasks").fetchone()["c"]
    assert after == before


def test_proof_30_auth_does_not_run_golden_eval(client: TestClient) -> None:
    sqlite = client.app.state.sqlite
    before = sqlite.execute("SELECT COUNT(*) AS c FROM golden_eval_runs").fetchone()["c"]
    svc = _make_service(client)
    screen = _run_screening(svc, "t-golden-screen")
    _run_holdout(svc, screen["run_id"], "t-golden-holdout")
    after = sqlite.execute("SELECT COUNT(*) AS c FROM golden_eval_runs").fetchone()["c"]
    assert after == before


def test_proof_31_auth_does_not_award_xp(client: TestClient) -> None:
    sqlite = client.app.state.sqlite
    before = sqlite.execute("SELECT COUNT(*) AS c FROM xp_ledger").fetchone()["c"]
    svc = _make_service(client)
    screen = _run_screening(svc, "t-xp-screen")
    _run_holdout(svc, screen["run_id"], "t-xp-holdout")
    after = sqlite.execute("SELECT COUNT(*) AS c FROM xp_ledger").fetchone()["c"]
    assert after == before


def test_proof_32_no_learning_writes(client: TestClient) -> None:
    sqlite = client.app.state.sqlite
    before = sqlite.execute("SELECT COUNT(*) AS c FROM failure_lessons").fetchone()["c"]
    svc = _make_service(client)
    screen = _run_screening(svc, "t-learn-screen")
    _run_holdout(svc, screen["run_id"], "t-learn-holdout")
    after = sqlite.execute("SELECT COUNT(*) AS c FROM failure_lessons").fetchone()["c"]
    assert after == before


def test_proof_33_d104_tables_not_mutated_destructively(client: TestClient) -> None:
    sqlite = client.app.state.sqlite
    before = sqlite.execute("SELECT COUNT(*) AS c FROM evaluator_calibration_runs").fetchone()["c"]
    svc = _make_service(client)
    screen = _run_screening(svc, "t-d104-screen")
    _run_holdout(svc, screen["run_id"], "t-d104-holdout")
    after = sqlite.execute("SELECT COUNT(*) AS c FROM evaluator_calibration_runs").fetchone()["c"]
    assert after == before


def test_api_candidate_endpoints(client: TestClient) -> None:
    svc = _make_service(client)
    screen = _run_screening(svc, "t-api-screen")
    _run_holdout(svc, screen["run_id"], "t-api-holdout")
    catalog = client.get("/api/agent/evaluator-candidates")
    assert catalog.status_code == 200
    body = catalog.json()
    assert "main_agent_identity" in body
    assert body["candidates"]
    assert "frozen answers" in body["notice"].lower()

    runs = client.get("/api/agent/evaluator-candidate-runs")
    assert runs.status_code == 200
    assert runs.json()["runs"]

    holdout = next((r for r in runs.json()["runs"] if r["partition"] == "holdout"), None)
    assert holdout is not None
    if holdout.get("pair_selection_id"):
        pair = client.get(
            "/api/agent/evaluator-pair-selection",
            params={"selection_id": holdout["pair_selection_id"]},
        )
        assert pair.status_code == 200


def test_same_underlying_holdout_blocks_authorization(client: TestClient) -> None:
    same = EvaluatorCandidate(
        candidate_id="cand-main-dup",
        requested_route_or_model=MAIN_AGENT_ROUTE,
        concrete_resolved_model=MAIN_AGENT_ROUTE,
        resolved_provider="codex",
        model_identity_source="test",
        structured_output_mode="prompt_json_plus_validation",
        context_capacity=32768,
        independence_class=INDEPENDENCE_SAME_UNDERLYING,
        is_stub=True,
        eligible=True,
        exclusion_reason="same_underlying_as_main_agent",
    )
    svc = _make_service(client)
    manifest = freeze_candidate_manifest([same], screening_cases=24, holdout_cases=32)
    svc._store_manifest(manifest)  # noqa: SLF001
    screen = _run_screening(svc, "t-same-screen")
    holdout = _run_holdout(svc, screen["run_id"], "t-same-holdout")
    assert holdout["authorization_id"] in (None, "")
    assert holdout["terminal_decision"] == "candidate_identity_not_independent"
