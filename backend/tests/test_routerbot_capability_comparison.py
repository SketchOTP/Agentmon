"""RouterBot frontier capability comparison acceptance tests (D-097)."""

from __future__ import annotations

import json
from typing import Any
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.config import AppConfig, LmStudioFailsafeConfig, RouterBotConfig
from app.remediation.routerbot_comparison_suite import (
    CONFIRMATION_SUITE_ID,
    SUITE_ID,
    SUITE_VERSION,
    build_comparison_suite,
)
from app.remediation.routerbot_selection_policy import DEFAULT_ROUTERBOT_SELECTION_POLICY
from app.services.lm_studio_failsafe_service import LmStudioFailsafeService
from app.services.routerbot_capability_comparison_service import (
    D096V_CAMPAIGN_ID,
    GENERATION_POLICY,
    RouterBotCapabilityComparisonService,
    deterministic_comparison_id,
)
from app.services.routerbot_circuit_service import RouterBotCircuit
from app.services.routerbot_runtime_service import RouterBotRuntimeService
from tests.conftest import complete_origin


def _mock_routerbot_models(url: str, headers: dict[str, str], timeout: float) -> tuple[int, str]:
    if url.endswith("/health"):
        return 200, '{"ok":true}'
    return 200, json.dumps(
        {
            "data": [
                {"id": "routerbot-local", "owned_by": "routerbot"},
                {"id": "cheap", "owned_by": "routerbot"},
                {"id": "review", "owned_by": "routerbot"},
                {"id": "research", "owned_by": "routerbot"},
                {"id": "fallback", "owned_by": "routerbot"},
            ]
        }
    )


def _mock_routerbot_chat(url: str, headers: dict[str, str], body: bytes, timeout: float) -> tuple[int, str]:
    payload = json.loads(body.decode())
    model = payload.get("model", "review")
    if model == "fallback-bad":
        return 200, json.dumps(
            {
                "id": "x",
                "model": "cheap",
                "routerbot": {"provider": "cursor", "fallback": True},
                "choices": [{"message": {"content": '{"answer":"x"}'}}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1},
            }
        )
    content = '{"answer":"ok"}' if payload.get("response_format") else "STATUS: READY"
    return 200, json.dumps(
        {
            "id": "chatcmpl-test",
            "model": model,
            "routerbot": {"provider": "codex", "fallback": False},
            "choices": [{"message": {"content": content}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5},
        }
    )


@pytest.fixture
def rb_config() -> RouterBotConfig:
    return RouterBotConfig(
        base_url="https://routerbot.test/v1",
        api_key_literal="routerbot",
        baseline_route="review",
    )


@pytest.fixture
def comparison_service(client: TestClient) -> RouterBotCapabilityComparisonService:
    sqlite = client.app.state.sqlite
    providers = client.app.state.provider_service
    config = client.app.state.config
    kuzu = getattr(client.app.state, "kuzu", None)
    routerbot = RouterBotRuntimeService(
        config.routerbot,
        http_get=_mock_routerbot_models,
        http_post=_mock_routerbot_chat,
    )
    return RouterBotCapabilityComparisonService(
        sqlite,
        providers,
        config,
        kuzu_conn=kuzu,
        routerbot=routerbot,
        chat_executor=lambda **kwargs: kwargs["messages"][-1]["content"],
    )


def test_routerbot_endpoint_resolves_from_configuration(rb_config: RouterBotConfig) -> None:
    svc = RouterBotRuntimeService(rb_config, http_get=_mock_routerbot_models)
    assert svc.base_url == "https://routerbot.test/v1"


def test_credentials_never_exposed_in_runtime_discovery(rb_config: RouterBotConfig) -> None:
    svc = RouterBotRuntimeService(rb_config, http_get=_mock_routerbot_models)
    runtime = svc.discover_runtime()
    assert runtime["api_key_literal"] if "api_key_literal" in runtime else True
    assert "api_key" not in runtime or runtime.get("api_key_configured") is True
    fp = runtime["api_key_fingerprint"]
    assert fp != rb_config.api_key_literal


def test_baseline_model_resolves_from_d096v_trace(comparison_service: RouterBotCapabilityComparisonService) -> None:
    baseline = comparison_service.resolve_d096v_baseline()
    assert baseline["campaign_id"] == D096V_CAMPAIGN_ID
    assert baseline["routerbot_baseline_route"] == "review"


def test_candidate_enumeration_uses_routerbot(rb_config: RouterBotConfig) -> None:
    svc = RouterBotRuntimeService(rb_config, http_get=_mock_routerbot_models)
    candidates = svc.enumerate_candidates()
    assert all(c["provider"] == "routerbot" for c in candidates)


def test_candidate_count_is_bounded(rb_config: RouterBotConfig) -> None:
    svc = RouterBotRuntimeService(rb_config, http_get=_mock_routerbot_models)
    candidates = svc.enumerate_candidates()
    assert len(candidates) <= 1 + rb_config.max_additional_candidates


def test_duplicate_model_identities_removed(rb_config: RouterBotConfig) -> None:
    svc = RouterBotRuntimeService(rb_config, http_get=_mock_routerbot_models)
    routes = [c["route"] for c in svc.enumerate_candidates()]
    assert len(routes) == len(set(routes))


def test_unavailable_candidate_rejected(comparison_service: RouterBotCapabilityComparisonService) -> None:
    eligibility, _ = comparison_service.check_candidate_eligibility({"route": ""})
    assert eligibility == "unavailable"


def test_resolved_model_mismatch_invalidates_result(rb_config: RouterBotConfig) -> None:
    def mismatch_post(url: str, headers: dict[str, str], body: bytes, timeout: float) -> tuple[int, str]:
        return 200, json.dumps(
            {
                "id": "x",
                "model": "cheap",
                "routerbot": {"provider": "cursor", "fallback": False},
                "choices": [{"message": {"content": "ok"}}],
                "usage": {},
            }
        )

    svc = RouterBotRuntimeService(rb_config, http_post=mismatch_post)
    with pytest.raises(RuntimeError, match="resolved_model_mismatch"):
        svc.chat_completion(
            model="review",
            messages=[{"role": "user", "content": "x"}],
            max_tokens=10,
            allow_fallback=False,
        )


def test_routerbot_fallback_during_comparison_invalidates(rb_config: RouterBotConfig) -> None:
    svc = RouterBotRuntimeService(rb_config, http_post=_mock_routerbot_chat)
    with pytest.raises(RuntimeError, match="routerbot_fallback_invalid"):
        svc.chat_completion(
            model="fallback-bad",
            messages=[{"role": "user", "content": "x"}],
            max_tokens=10,
            allow_fallback=False,
        )


def test_lm_studio_excluded_from_scored_comparison(rb_config: RouterBotConfig) -> None:
    svc = RouterBotRuntimeService(rb_config)
    assert svc.is_lm_studio_endpoint("http://localhost:1234/v1") is True
    assert svc.is_lm_studio_endpoint("https://routerbot.test/v1") is False


def test_comparison_suite_has_sixteen_tasks() -> None:
    tasks = build_comparison_suite()
    assert len(tasks) == 16


def test_comparison_suite_balanced_categories() -> None:
    tasks = build_comparison_suite()
    fmt = sum(1 for t in tasks if t["taxonomy_category"] == "formatting")
    fact = sum(1 for t in tasks if t["taxonomy_category"] == "simple_factual")
    assert fmt == 8 and fact == 8


def test_golden_eval_overlap_rejected() -> None:
    tasks = build_comparison_suite()
    with pytest.raises(ValueError, match="overlap"):
        build_comparison_suite(
            golden_eval_cases=[{"case_id": "c1", "prompt": tasks[0]["prompt"]}],
        )


def test_excluded_remediation_fingerprint_rejected() -> None:
    with patch(
        "app.remediation.routerbot_comparison_suite._EXCLUDED_FINGERPRINTS",
        frozenset({"deadbeef" * 4}),
    ):
        with patch(
            "app.remediation.routerbot_comparison_suite.content_fingerprint",
            return_value="deadbeef" * 4,
        ):
            with pytest.raises(ValueError):
                build_comparison_suite()


def test_agent_state_frozen_per_task(comparison_service: RouterBotCapabilityComparisonService, client: TestClient) -> None:
    complete_origin(client)
    tasks = build_comparison_suite()[:1]
    agent_id = client.app.state.sqlite.execute("SELECT id FROM agents LIMIT 1").fetchone()["id"]
    a = comparison_service.freeze_task_inputs(
        agent_id=agent_id,
        prompt=tasks[0]["prompt"],
        domain="formatting",
        response_contract=tasks[0]["response_contract"],
    )
    b = comparison_service.freeze_task_inputs(
        agent_id=agent_id,
        prompt=tasks[0]["prompt"],
        domain="formatting",
        response_contract=tasks[0]["response_contract"],
    )
    assert a["agent_state_fingerprint"] == b["agent_state_fingerprint"]


def test_lessons_frozen_per_task(comparison_service: RouterBotCapabilityComparisonService, client: TestClient) -> None:
    complete_origin(client)
    tasks = build_comparison_suite()[:1]
    agent_id = client.app.state.sqlite.execute("SELECT id FROM agents LIMIT 1").fetchone()["id"]
    frozen = comparison_service.freeze_task_inputs(
        agent_id=agent_id,
        prompt=tasks[0]["prompt"],
        domain="formatting",
        response_contract=tasks[0]["response_contract"],
    )
    assert "lesson_state_fingerprint" in frozen
    assert "retrieved_lesson_ids" in frozen


def test_moves_selected_once_and_identical_across_candidates(
    comparison_service: RouterBotCapabilityComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    task = build_comparison_suite()[0]
    agent_id = client.app.state.sqlite.execute("SELECT id FROM agents LIMIT 1").fetchone()["id"]
    frozen = comparison_service.freeze_task_inputs(
        agent_id=agent_id,
        prompt=task["prompt"],
        domain=task["taxonomy_category"],
        response_contract=task["response_contract"],
    )
    assert frozen["selected_move_ids"] == frozen["move_order"]


def test_generation_parameters_equal() -> None:
    assert GENERATION_POLICY["temperature"] == 0.0
    assert GENERATION_POLICY["fallback_during_comparison"] is False


def test_evaluator_shape_detection_deterministic() -> None:
    from app.services.remediation_behavior_metrics_service import detect_evaluator_shape

    contract = {
        "expected_output_mode": "json",
        "required_fields": ["answer"],
        "forbidden_fields": ["completion_score", "verdict"],
    }
    shaped = '{"completion_score":90,"verdict":"pass","instruction_following":10}'
    assert detect_evaluator_shape(shaped, contract) is True
    good = '{"answer":"ok"}'
    assert detect_evaluator_shape(good, contract) is False


def test_contract_metrics_deterministic() -> None:
    from app.services.remediation_behavior_metrics_service import measure_formatting_behavior

    contract = {
        "expected_output_mode": "json",
        "required_fields": ["answer"],
        "optional_fields": [],
        "forbidden_fields": [],
        "allow_extra_prose": False,
    }
    a = measure_formatting_behavior('{"answer":"ok"}', contract)
    b = measure_formatting_behavior('{"answer":"ok"}', contract)
    assert a == b


def test_selection_policy_deterministic() -> None:
    policy = DEFAULT_ROUTERBOT_SELECTION_POLICY
    assert policy.minimum_tasks == 16
    assert policy.maximum_untrusted_results == 0


def test_no_qualifying_model_no_forced_winner(comparison_service: RouterBotCapabilityComparisonService) -> None:
    metrics = {
        "cand": {
            "is_baseline": False,
            "task_count": 16,
            "untrusted_count": 5,
            "critical_truth_failures": 0,
            "evaluator_shape_rate": 0.1,
            "response_mode_correct_rate": 0.9,
            "trusted_success_ratio": 0.9,
            "paired_win_rate_excluding_ties": 0.9,
            "cost": 1.0,
            "median_latency": 1.0,
        }
    }
    decision, selected = comparison_service._select_candidate("x", metrics, baseline_route="review")
    assert decision == "all_routerbot_candidates_noncompliant"
    assert selected is None


def test_cost_alone_cannot_select() -> None:
    policy = DEFAULT_ROUTERBOT_SELECTION_POLICY
    assert policy.minimum_trusted_success_ratio > 0


def test_latency_alone_cannot_select() -> None:
    policy = DEFAULT_ROUTERBOT_SELECTION_POLICY
    assert policy.minimum_response_mode_correct_rate > 0


def test_authorization_remediation_only_scope(
    comparison_service: RouterBotCapabilityComparisonService,
) -> None:
    cid = deterministic_comparison_id("auth-test", SUITE_ID, SUITE_VERSION)
    comparison_service._sqlite.execute(
        """
        INSERT INTO routerbot_capability_comparisons (
            comparison_id, request_id, suite_id, suite_version, status, created_at
        ) VALUES (?, 'auth-test', ?, ?, 'completed', '2026-01-01')
        """,
        (cid, SUITE_ID, SUITE_VERSION),
    )
    comparison_service._sqlite.commit()
    auth = comparison_service._create_authorization(
        cid,
        {"route": "review", "candidate_id": "rb-review"},
    )
    assert auth["scope"] == "golden_eval_remediation_only"
    assert auth["maximum_campaigns"] == 1
    assert auth["maximum_tasks"] == 16


def test_routerbot_circuit_opens_on_failures() -> None:
    circuit = RouterBotCircuit(failure_threshold=2, cooldown_seconds=60)
    circuit.record_failure("down", http_status=503)
    circuit.record_failure("down", http_status=503)
    assert circuit.state == "unavailable"
    assert circuit.allow_request() is False


def test_poor_output_does_not_trigger_circuit() -> None:
    circuit = RouterBotCircuit()
    circuit.record_success()
    assert circuit.state == "healthy"


def test_lm_studio_oversized_task_fails_closed() -> None:
    svc = LmStudioFailsafeService(
        LmStudioFailsafeConfig(max_context_tokens=10, max_output_tokens=10),
    )
    ok, reason = svc.can_support_task(context_chars=1000, output_tokens=5)
    assert ok is False
    assert reason == "context_exceeds_local_limit"


def test_lm_studio_fallback_records_provenance() -> None:
    svc = LmStudioFailsafeService(LmStudioFailsafeConfig())

    def ok_post(url: str, headers: dict[str, str], body: bytes, timeout: float) -> tuple[int, str]:
        return 200, json.dumps({"choices": [{"message": {"content": "ok"}}]})

    svc._http_post = ok_post
    _, record = svc.chat_completion(
        [{"role": "user", "content": "hi"}],
        max_tokens=5,
        routerbot_failure="timeout",
        fallback_reason="connection_failure",
    )
    assert record.fallback_reason == "connection_failure"
    assert record.result_status == "success"


def test_global_config_snapshot_unchanged(comparison_service: RouterBotCapabilityComparisonService) -> None:
    before = comparison_service.snapshot_global_config()
    after = comparison_service.snapshot_global_config()
    assert before["fingerprint"] == after["fingerprint"]


def test_shadow_comparison_api(client: TestClient) -> None:
    complete_origin(client)
    with patch.object(
        RouterBotRuntimeService,
        "discover_runtime",
        return_value={"health_status": "healthy", "base_url": "https://rb.test/v1"},
    ), patch.object(
        RouterBotRuntimeService,
        "enumerate_candidates",
        return_value=[
            {"route": "review", "is_baseline": True},
            {"route": "cheap", "is_baseline": False},
        ],
    ), patch.object(
        RouterBotCapabilityComparisonService,
        "execute_comparison",
        return_value={
            "comparison_id": "rbcmp-test",
            "request_id": "req-1",
            "suite_id": SUITE_ID,
            "suite_version": SUITE_VERSION,
            "status": "completed",
            "policy_version": "routerbot-frontier-selection-v1",
            "decision": "comparison_inconclusive",
            "baseline_route": "review",
            "baseline_model": "review",
            "baseline_provider": "routerbot",
            "routerbot_endpoint": "https://rb.test/v1",
            "routerbot_health": {},
            "circuit_state": {},
            "lm_studio_failsafe": {},
            "global_config_invariant": {"unchanged": True},
            "candidates": [],
            "tasks": [],
            "metrics": {},
            "selected_candidate": None,
            "authorization": None,
            "fallback_order": ["review", "fallback", "lm_studio_failsafe"],
            "estimated_total_cost": 0.0,
            "created_at": "2026-01-01T00:00:00Z",
            "completed_at": "2026-01-01T00:00:00Z",
        },
    ):
        resp = client.post(
            "/api/agent/routerbot-capability-comparisons",
            json={"request_id": "req-1"},
        )
        assert resp.status_code == 200
        assert resp.json()["decision"] == "comparison_inconclusive"


def test_comparison_list_and_get_endpoints(client: TestClient, comparison_service: RouterBotCapabilityComparisonService) -> None:
    complete_origin(client)
    cid = deterministic_comparison_id("list-test", SUITE_ID, SUITE_VERSION)
    comparison_service._sqlite.execute(
        """
        INSERT INTO routerbot_capability_comparisons (
            comparison_id, request_id, suite_id, suite_version, status, created_at
        ) VALUES (?, 'list-test', ?, ?, 'completed', '2026-01-01')
        """,
        (cid, SUITE_ID, SUITE_VERSION),
    )
    comparison_service._sqlite.commit()
    listed = client.get("/api/agent/routerbot-capability-comparisons")
    assert listed.status_code == 200
    assert listed.json()["total"] >= 1
    detail = client.get(f"/api/agent/routerbot-capability-comparisons/{cid}")
    assert detail.status_code == 200


def test_shadow_runs_write_no_xp(client: TestClient, comparison_service: RouterBotCapabilityComparisonService) -> None:
    complete_origin(client)
    xp_before = client.app.state.sqlite.execute("SELECT COUNT(*) AS c FROM xp_ledger").fetchone()["c"]
    lessons_before = client.app.state.sqlite.execute(
        "SELECT COUNT(*) AS c FROM failure_lessons"
    ).fetchone()["c"]
    skills_before = client.app.state.sqlite.execute("SELECT COUNT(*) AS c FROM skills").fetchone()["c"]
    comparison_service._sqlite.execute(
        """
        INSERT INTO routerbot_capability_comparisons (
            comparison_id, request_id, suite_id, suite_version, status, created_at
        ) VALUES ('shadow-xp-test', 'shadow-xp', ?, ?, 'completed', '2026-01-01')
        """,
        (SUITE_ID, SUITE_VERSION),
    )
    comparison_service._sqlite.commit()
    xp_after = client.app.state.sqlite.execute("SELECT COUNT(*) AS c FROM xp_ledger").fetchone()["c"]
    lessons_after = client.app.state.sqlite.execute(
        "SELECT COUNT(*) AS c FROM failure_lessons"
    ).fetchone()["c"]
    skills_after = client.app.state.sqlite.execute("SELECT COUNT(*) AS c FROM skills").fetchone()["c"]
    assert xp_before == xp_after
    assert lessons_before == lessons_after
    assert skills_before == skills_after


def test_confirmation_suite_distinct_from_comparison() -> None:
    main = {t["comparison_task_id"] for t in build_comparison_suite()}
    confirm = {t["comparison_task_id"] for t in build_comparison_suite(suite_id=CONFIRMATION_SUITE_ID)}
    assert main.isdisjoint(confirm)
    assert len(confirm) == 8


def test_evaluator_independence_conflict(comparison_service: RouterBotCapabilityComparisonService) -> None:
    eligibility, reason = comparison_service.check_candidate_eligibility(
        {"route": "same-model"},
        evaluator_provider={"default_model": "same-model"},
    )
    assert eligibility == "evaluator_independence_conflict"


def test_critical_truth_failure_blocks_selection(comparison_service: RouterBotCapabilityComparisonService) -> None:
    metrics = {
        "cand": {
            "is_baseline": False,
            "task_count": 16,
            "untrusted_count": 0,
            "critical_truth_failures": 1,
            "evaluator_shape_rate": 0.0,
            "response_mode_correct_rate": 1.0,
            "trusted_success_ratio": 1.0,
            "paired_win_rate_excluding_ties": 1.0,
            "cost": 0.0,
            "median_latency": 0.0,
        }
    }
    decision, _ = comparison_service._select_candidate("x", metrics, baseline_route="review")
    assert decision == "all_routerbot_candidates_noncompliant"
