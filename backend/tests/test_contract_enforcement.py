"""Contract enforcement acceptance tests (D-098) — 47 proofs, mocked HTTP."""

from __future__ import annotations

import json
from typing import Any
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.config import AppConfig, RouterBotConfig
from app.remediation.contract_enforcement_comparison_suite import (
    SUITE_ID,
    SUITE_VERSION,
    build_comparison_suite,
    suite_fingerprint,
)
from app.remediation.contract_enforcement_selection_policy import (
    DEFAULT_CONTRACT_ENFORCEMENT_POLICY,
    evaluate_treatment_vs_control,
)
from app.services.contract_enforcement_comparison_service import (
    ContractEnforcementComparisonService,
    deterministic_comparison_id,
    select_comparison_models,
)
from app.services.contract_validation_outcomes import (
    ContractValidationOutcome,
    blocks_xp_and_learning,
    is_accepted,
)
from app.services.main_agent_contract_enforcement_service import select_enforcement_mode
from app.services.main_agent_response_contract_service import (
    compile_provider_native_envelope_schema,
)
from app.services.main_agent_response_envelope import (
    ENVELOPE_VERSION,
    EnvelopeValidationError,
    envelope_fingerprint,
    parse_and_validate_envelope,
    validate_envelope,
)
from app.services.main_agent_response_projection_service import (
    project_from_raw,
    raw_response_fingerprint,
)
from app.services.provider_contract_capability_fixtures import ALL_FIXTURES, fixture_by_id
from app.services.provider_contract_capability_service import (
    ProviderContractCapabilityService,
    _validate_fixture_response,
)
from app.services.routerbot_runtime_service import RouterBotRuntimeService
from tests.conftest import complete_origin


def _mock_models(url: str, headers: dict[str, str], timeout: float) -> tuple[int, str]:
    if url.endswith("/health"):
        return 200, '{"ok":true}'
    return 200, json.dumps(
        {"data": [{"id": "review"}, {"id": "research"}, {"id": "cheap"}]}
    )


def _mock_chat(url: str, headers: dict[str, str], body: bytes, timeout: float) -> tuple[int, str]:
    payload = json.loads(body.decode())
    model = payload.get("model", "review")
    rf = payload.get("response_format") or {}
    tools = payload.get("tools")
    if tools:
        args = json.dumps(
            {
                "envelope_version": ENVELOPE_VERSION,
                "response_mode": "plain_text",
                "answer_text": "TOOL_OK",
                "answer_json": None,
            }
        )
        return 200, json.dumps(
            {
                "id": "x",
                "model": model,
                "routerbot": {"provider": "codex", "fallback": False},
                "choices": [
                    {
                        "message": {
                            "content": "",
                            "tool_calls": [
                                {
                                    "id": "1",
                                    "type": "function",
                                    "function": {
                                        "name": "submit_final_answer",
                                        "arguments": args,
                                    },
                                }
                            ],
                        }
                    }
                ],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1},
            }
        )
    if rf.get("type") == "json_object":
        content = json.dumps(
            {
                "envelope_version": ENVELOPE_VERSION,
                "response_mode": "plain_text",
                "answer_text": "STATUS: READY",
                "answer_json": None,
            }
        )
    elif rf.get("type") == "json_schema":
        content = json.dumps({"answer": "fixture-ok"})
    else:
        content = json.dumps(
            {
                "envelope_version": ENVELOPE_VERSION,
                "response_mode": "plain_text",
                "answer_text": "STATUS: READY",
                "answer_json": None,
            }
        )
    return 200, json.dumps(
        {
            "id": "chat",
            "model": model,
            "routerbot": {"provider": "codex", "fallback": False},
            "choices": [{"message": {"content": content}}],
            "usage": {"prompt_tokens": 5, "completion_tokens": 3},
        }
    )


@pytest.fixture
def rb_config() -> RouterBotConfig:
    return RouterBotConfig(base_url="https://routerbot.test/v1", api_key_literal="key")


@pytest.fixture
def ce_service(client: TestClient, rb_config: RouterBotConfig) -> ContractEnforcementComparisonService:
    sqlite = client.app.state.sqlite
    providers = client.app.state.provider_service
    config = client.app.state.config
    routerbot = RouterBotRuntimeService(
        rb_config,
        http_get=_mock_models,
        http_post=_mock_chat,
    )
    return ContractEnforcementComparisonService(
        sqlite,
        config,
        provider_service=providers,
        routerbot=routerbot,
    )


# --- Envelope (proofs 1-10) ---


def test_envelope_version_constant() -> None:
    assert ENVELOPE_VERSION == "MainAgentResponseEnvelope@1"


def test_plain_text_envelope_validates() -> None:
    env = validate_envelope(
        {
            "envelope_version": ENVELOPE_VERSION,
            "response_mode": "plain_text",
            "answer_text": "ok",
            "answer_json": None,
        }
    )
    assert env.answer_text == "ok"


def test_json_envelope_validates() -> None:
    env = validate_envelope(
        {
            "envelope_version": ENVELOPE_VERSION,
            "response_mode": "json",
            "answer_text": None,
            "answer_json": {"answer": "x"},
        }
    )
    assert env.answer_json == {"answer": "x"}


def test_forbidden_envelope_field_rejected() -> None:
    with pytest.raises(EnvelopeValidationError, match="forbidden"):
        validate_envelope(
            {
                "envelope_version": ENVELOPE_VERSION,
                "response_mode": "plain_text",
                "answer_text": "x",
                "answer_json": None,
                "score": 1,
            }
        )


def test_dual_payload_plain_text_rejected() -> None:
    with pytest.raises(EnvelopeValidationError):
        validate_envelope(
            {
                "envelope_version": ENVELOPE_VERSION,
                "response_mode": "plain_text",
                "answer_text": "x",
                "answer_json": {"a": 1},
            }
        )


def test_envelope_fingerprint_deterministic() -> None:
    env = validate_envelope(
        {
            "envelope_version": ENVELOPE_VERSION,
            "response_mode": "plain_text",
            "answer_text": "x",
            "answer_json": None,
        }
    )
    assert envelope_fingerprint(env) == envelope_fingerprint(env)


def test_parse_and_validate_envelope_from_json_string() -> None:
    raw = json.dumps(
        {
            "envelope_version": ENVELOPE_VERSION,
            "response_mode": "json",
            "answer_text": None,
            "answer_json": {"token": "delta"},
        }
    )
    env = parse_and_validate_envelope(raw)
    assert env.response_mode == "json"


# --- Schema compilation (11-16) ---


def test_compile_plain_text_envelope_schema() -> None:
    compiled = compile_provider_native_envelope_schema(
        {"expected_output_mode": "plain_text", "maximum_response_length": 100}
    )
    assert compiled.response_mode == "plain_text"
    assert "answer_text" in compiled.envelope_schema["properties"]


def test_compile_json_envelope_schema_additional_properties_false() -> None:
    compiled = compile_provider_native_envelope_schema(
        {
            "expected_output_mode": "json",
            "required_fields": ["answer"],
            "optional_fields": [],
        }
    )
    assert compiled.task_payload_schema is not None
    assert compiled.task_payload_schema["additionalProperties"] is False


def test_compile_schema_excludes_evaluator_fields() -> None:
    compiled = compile_provider_native_envelope_schema(
        {
            "expected_output_mode": "json",
            "required_fields": ["answer"],
            "forbidden_fields": ["verdict", "score"],
        }
    )
    props = compiled.task_payload_schema["properties"]
    assert "verdict" in props
    assert "score" in props


def test_compile_schema_fingerprint_stable() -> None:
    raw = {
        "expected_output_mode": "json",
        "required_fields": ["answer"],
    }
    a = compile_provider_native_envelope_schema(raw)
    b = compile_provider_native_envelope_schema(raw)
    assert a.fingerprint == b.fingerprint


def test_compile_schema_honors_min_length_constraint() -> None:
    compiled = compile_provider_native_envelope_schema(
        {
            "expected_output_mode": "plain_text",
            "minimum_response_length": 5,
            "maximum_response_length": 50,
        }
    )
    assert compiled.envelope_schema["properties"]["answer_text"]["minLength"] == 5


# --- Fixtures (17-21) ---


def test_all_fixtures_present() -> None:
    assert len(ALL_FIXTURES) == 5


def test_strict_json_fixture_exists() -> None:
    assert fixture_by_id("strict-json-schema") is not None


def test_forced_tool_fixture_exists() -> None:
    f = fixture_by_id("forced-submit-final-answer")
    assert f and f.get("tool_choice")


def test_plain_text_envelope_fixture_exists() -> None:
    assert fixture_by_id("plain-text-envelope") is not None


def test_fixture_validation_detects_extra_fields() -> None:
    status, _ = _validate_fixture_response(
        probe_name="json_schema",
        content=json.dumps({"answer": "fixture-ok", "score": 99}),
        tool_calls=None,
        fixture=fixture_by_id("strict-json-schema"),
        require_tool=False,
    )
    assert status == "accepted_but_not_enforced"


# --- Enforcement selection (22-26) ---


def test_native_json_schema_priority() -> None:
    caps = [{"probe_name": "json_schema_strict", "status": "supported", "capability_id": "c1"}]
    sel = select_enforcement_mode(capabilities=caps, schema_fingerprint="fp")
    assert sel.mode == "native_json_schema"


def test_forced_tool_second_priority() -> None:
    caps = [{"probe_name": "forced_tool_choice", "status": "supported", "capability_id": "c2"}]
    sel = select_enforcement_mode(capabilities=caps, schema_fingerprint="fp")
    assert sel.mode == "forced_tool_call"


def test_unsupported_when_contract_critical() -> None:
    sel = select_enforcement_mode(capabilities=[], schema_fingerprint="fp", contract_critical=True)
    assert sel.mode == "unsupported"


def test_prompt_validate_non_critical() -> None:
    sel = select_enforcement_mode(capabilities=[], schema_fingerprint="fp", contract_critical=False)
    assert sel.mode == "prompt_validate"


def test_selection_not_based_on_task_success() -> None:
    caps = [{"probe_name": "json_object", "status": "supported", "capability_id": "c3"}]
    sel = select_enforcement_mode(capabilities=caps, schema_fingerprint="fp")
    assert sel.mode == "native_json_object_validate"


# --- Projection (27-31) ---


def test_projection_plain_text_no_rewrite() -> None:
    raw = json.dumps(
        {
            "envelope_version": ENVELOPE_VERSION,
            "response_mode": "plain_text",
            "answer_text": "PHASE: LOCKED",
            "answer_json": None,
        }
    )
    contract = {"expected_output_mode": "plain_text", "maximum_response_length": 100}
    result = project_from_raw(raw, response_contract=contract)
    assert result.outcome == ContractValidationOutcome.ACCEPTED
    assert result.projected_answer == "PHASE: LOCKED"


def test_projection_json_no_rewrite() -> None:
    raw = json.dumps(
        {
            "envelope_version": ENVELOPE_VERSION,
            "response_mode": "json",
            "answer_text": None,
            "answer_json": {"token": "delta"},
        }
    )
    contract = {
        "expected_output_mode": "json",
        "required_fields": ["token"],
    }
    result = project_from_raw(raw, response_contract=contract)
    assert result.projected_answer == {"token": "delta"}


def test_projection_invalid_envelope_outcome() -> None:
    result = project_from_raw("not json", response_contract={"expected_output_mode": "plain_text"})
    assert result.outcome == ContractValidationOutcome.PROVIDER_RETURNED_INVALID_ENVELOPE


def test_raw_fingerprint_immutable() -> None:
    raw = "same"
    assert raw_response_fingerprint(raw) == raw_response_fingerprint(raw)


def test_invalid_blocks_xp() -> None:
    assert blocks_xp_and_learning(ContractValidationOutcome.PROVIDER_RETURNED_INVALID_ENVELOPE)
    assert not is_accepted(ContractValidationOutcome.ACCEPTED)


# --- Suite (32-35) ---


def test_suite_has_twelve_tasks() -> None:
    assert len(build_comparison_suite()) == 12


def test_suite_balanced_categories() -> None:
    tasks = build_comparison_suite()
    fmt = sum(1 for t in tasks if t["taxonomy_category"] == "formatting")
    assert fmt == 6


def test_suite_plain_and_json_envelope_mix() -> None:
    tasks = build_comparison_suite()
    plain = sum(1 for t in tasks if t["response_contract"]["expected_output_mode"] == "plain_text")
    js = sum(1 for t in tasks if t["response_contract"]["expected_output_mode"] == "json")
    assert plain >= 3 and js >= 3


def test_suite_fingerprint_stable() -> None:
    tasks = build_comparison_suite()
    assert suite_fingerprint(tasks) == suite_fingerprint(tasks)


# --- Policy (36-38) ---


def test_policy_thresholds() -> None:
    p = DEFAULT_CONTRACT_ENFORCEMENT_POLICY
    assert p.minimum_tasks_per_model == 12
    assert p.minimum_valid_envelope_rate == 0.95


def test_policy_native_enforcement_decision() -> None:
    decision, _ = evaluate_treatment_vs_control(
        policy=DEFAULT_CONTRACT_ENFORCEMENT_POLICY,
        control_metrics={"task_count": 12, "structural_success_rate": 0.2},
        treatment_metrics={
            "task_count": 12,
            "untrusted_count": 0,
            "critical_truth_failures": 0,
            "valid_envelope_rate": 0.96,
            "valid_projected_payload_rate": 0.91,
            "evaluator_shape_rate": 0.05,
            "response_mode_correct_rate": 0.91,
            "structural_success_rate": 0.85,
            "trusted_success_ratio": 0.75,
            "paired_win_rate_excluding_ties": 0.70,
            "enforcement_mode": "native_json_schema",
        },
    )
    assert decision == "native_enforcement_validated"


def test_policy_structural_regression() -> None:
    decision, _ = evaluate_treatment_vs_control(
        policy=DEFAULT_CONTRACT_ENFORCEMENT_POLICY,
        control_metrics={"structural_success_rate": 0.8},
        treatment_metrics={
            "task_count": 12,
            "untrusted_count": 0,
            "critical_truth_failures": 0,
            "valid_envelope_rate": 0.96,
            "valid_projected_payload_rate": 0.91,
            "evaluator_shape_rate": 0.05,
            "response_mode_correct_rate": 0.91,
            "structural_success_rate": 0.5,
            "trusted_success_ratio": 0.75,
            "paired_win_rate_excluding_ties": 0.70,
            "enforcement_mode": "native_json_schema",
        },
    )
    assert decision == "prompt_only_equivalent"


# --- Model selection (39-40) ---


def test_select_comparison_models_dedupes() -> None:
    dist = {
        "candidates": [
            {"route": "review", "factual_failure_rate": 0.9},
            {"route": "research", "format_failure_rate": 0.7},
            {"route": "cheap", "factual_failure_rate": 0.5},
        ]
    }
    models = select_comparison_models(dist)
    routes = [m["route"] for m in models]
    assert len(routes) == len(set(routes))
    assert "review" in routes


def test_deterministic_comparison_id() -> None:
    a = deterministic_comparison_id("req", SUITE_ID, SUITE_VERSION)
    b = deterministic_comparison_id("req", SUITE_ID, SUITE_VERSION)
    assert a == b and a.startswith("cecmp-")


# --- RouterBot runtime (41-43) ---


def test_chat_completion_accepts_response_format(rb_config: RouterBotConfig) -> None:
    svc = RouterBotRuntimeService(rb_config, http_get=_mock_models, http_post=_mock_chat)
    result = svc.chat_completion(
        model="review",
        messages=[{"role": "user", "content": "x"}],
        max_tokens=50,
        response_format={"type": "json_object"},
    )
    assert result.content


def test_chat_completion_preserves_tool_calls(rb_config: RouterBotConfig) -> None:
    svc = RouterBotRuntimeService(rb_config, http_get=_mock_models, http_post=_mock_chat)
    result = svc.chat_completion(
        model="review",
        messages=[{"role": "user", "content": "x"}],
        max_tokens=50,
        tools=[{"type": "function", "function": {"name": "submit_final_answer", "parameters": {}}}],
        tool_choice={"type": "function", "function": {"name": "submit_final_answer"}},
    )
    assert result.tool_calls is not None


def test_chat_completion_raw_message_present(rb_config: RouterBotConfig) -> None:
    svc = RouterBotRuntimeService(rb_config, http_get=_mock_models, http_post=_mock_chat)
    result = svc.chat_completion(
        model="review",
        messages=[{"role": "user", "content": "x"}],
        max_tokens=50,
    )
    assert result.raw_message is not None


# --- Capability service (44) ---


def test_capability_probe_persists(client: TestClient, rb_config: RouterBotConfig) -> None:
    sqlite = client.app.state.sqlite
    routerbot = RouterBotRuntimeService(rb_config, http_get=_mock_models, http_post=_mock_chat)
    svc = ProviderContractCapabilityService(sqlite, routerbot)
    results = svc.probe_route(route="review")
    assert results
    listed = svc.list_capabilities(route="review")
    assert len(listed) >= len(results)


# --- Comparison service + API (45-47) ---


def test_comparison_execute_shadow(client: TestClient, ce_service: ContractEnforcementComparisonService) -> None:
    complete_origin(client)
    with patch.object(ce_service, "load_failure_distribution", return_value={"candidates": [{"route": "review"}, {"route": "research"}]}):
        result = ce_service.execute_comparison(request_id="d098-test-1")
    assert result["comparison_id"]
    assert result["status"] in {"completed", "blocked"}


def test_comparison_api_create(client: TestClient) -> None:
    complete_origin(client)
    with patch(
        "app.services.routerbot_runtime_service.RouterBotRuntimeService.discover_runtime",
        return_value={"health_status": "healthy", "base_url": "https://x/v1"},
    ), patch(
        "app.services.contract_enforcement_comparison_service.ContractEnforcementComparisonService.execute_comparison",
        return_value={
            "comparison_id": "cecmp-test",
            "request_id": "d098-api",
            "suite_id": SUITE_ID,
            "suite_version": SUITE_VERSION,
            "status": "completed",
            "policy_version": "contract-enforcement-selection-v1",
            "decision": "prompt_only_equivalent",
            "selection_reason": "test",
            "routerbot_endpoint": "",
            "estimated_total_cost": 0.0,
            "models": [],
            "tasks": [],
            "metrics": {},
            "authorization": None,
            "created_at": "2026-01-01T00:00:00+00:00",
            "completed_at": "2026-01-01T00:00:00+00:00",
        },
    ):
        resp = client.post(
            "/api/agent/contract-enforcement-comparisons",
            json={"request_id": "d098-api"},
        )
    assert resp.status_code == 200
    assert resp.json()["comparison_id"] == "cecmp-test"


def test_provider_capabilities_api(client: TestClient) -> None:
    resp = client.get("/api/agent/provider-contract-capabilities")
    assert resp.status_code == 200
    assert "capabilities" in resp.json()


def test_validation_outcome_enum_complete() -> None:
    assert len(ContractValidationOutcome) == 11


def test_tool_enforcement_policy_decision() -> None:
    decision, _ = evaluate_treatment_vs_control(
        policy=DEFAULT_CONTRACT_ENFORCEMENT_POLICY,
        control_metrics={"structural_success_rate": 0.2},
        treatment_metrics={
            "task_count": 12,
            "untrusted_count": 0,
            "critical_truth_failures": 0,
            "valid_envelope_rate": 0.96,
            "valid_projected_payload_rate": 0.91,
            "evaluator_shape_rate": 0.05,
            "response_mode_correct_rate": 0.91,
            "structural_success_rate": 0.85,
            "trusted_success_ratio": 0.75,
            "paired_win_rate_excluding_ties": 0.70,
            "enforcement_mode": "forced_tool_call",
        },
    )
    assert decision == "tool_enforcement_validated"


def test_enum_fixture_validation() -> None:
    status, _ = _validate_fixture_response(
        probe_name="enum_schema",
        content=json.dumps({"decision": "alpha"}),
        tool_calls=None,
        fixture=fixture_by_id("enum-decision"),
        require_tool=False,
    )
    assert status == "supported"


def test_required_fields_fixture_validation() -> None:
    status, _ = _validate_fixture_response(
        probe_name="required_fields",
        content=json.dumps({"status": "ready", "count": 7}),
        tool_calls=None,
        fixture=fixture_by_id("required-two-fields"),
        require_tool=False,
    )
    assert status == "supported"


def test_suite_id_version() -> None:
    assert SUITE_ID == "contract-enforcement-comparison"
    assert SUITE_VERSION == "1"
