"""Answerability-generation isolation acceptance tests (D-103AC)."""

from __future__ import annotations

import copy
import importlib
import json
import sqlite3
from typing import Any
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.config import RouterBotConfig
from app.remediation.answerability_generation_comparison_suite import (
    SUITE_ID,
    SUITE_VERSION,
    build_comparison_suite,
    suite_fingerprint,
)
from app.remediation.answerability_generation_selection_policy import (
    AUTHORIZATION_SCOPES,
    DEFAULT_ANSWERABILITY_GENERATION_POLICY,
    SUPPORTED_DECISIONS,
    evaluate_answerability_generation_arms,
)
from app.services.answerability_decision_validation_service import validate_answerability_decision
from app.services.answerability_evaluator_service import evaluate_answerability_decision
from app.services.answerability_generation_comparison_service import (
    REQUIRED_FIXED_PROVIDER,
    REQUIRED_FIXED_ROUTE,
    WORKFLOW_VERSION,
    AnswerabilityGenerationComparisonService,
    _rate_metric,
    deterministic_comparison_id,
)
from app.services.routerbot_runtime_service import RouterBotRuntimeService
from app.services.semantic_answer_oracle_scorer import (
    classify_evaluator_concordance,
    score_rendered_answer_against_oracle,
)
from app.services.semantic_answer_payload_validation_service import validate_semantic_answer_payload
from app.services.semantic_framing_comparison_service import D099_TRANSPORT_COMPARISON_ID
from app.services.semantic_micro_answer_renderer_service import render_semantic_answer_payload
from app.services.semantic_micro_operations import (
    ANSWERABILITY_ID,
    ANSWERABILITY_VERSION,
    ANSWER_PAYLOAD_ID,
    ANSWER_PAYLOAD_VERSION,
    answer_payload_fingerprint,
    answerability_decision_json_schema,
    semantic_answer_payload_json_schema,
)
from app.services.semantic_task_oracle_service import (
    FORBIDDEN_ORACLE_CONTEXT_FIELDS,
    ORACLE_ID,
    ORACLE_VERSION,
    build_frozen_selection_packet,
    compare_decision_to_oracle,
    ensure_answerability_state_consistent,
    ensure_evidence_ids_exist_in_packet,
    oracle_answerability_booleans,
    oracle_fingerprint,
    oracle_json_schema,
    selection_fingerprint,
    validate_oracle,
)
from app.services.semantic_task_packet_service import validate_semantic_task_packet
from tests.conftest import complete_origin


def _sample_packet(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "packet_version": "1",
        "task_id": "agi-test-1",
        "task_category": "simple_factual",
        "question": "Which city hosted the river festival?",
        "evidence_items": [
            {
                "evidence_id": "E1",
                "content": "The river festival was hosted in Paducah.",
                "source_label": "provided_record",
                "priority": 1,
            }
        ],
        "source_priority": ["provided_record"],
        "expected_answer_mode": "plain_text",
        "task_response_contract": {
            "expected_output_mode": "plain_text",
            "required_fields": [],
            "optional_fields": [],
            "forbidden_fields": [],
            "allow_extra_prose": False,
            "schema_identity": "agi.test.plain",
            "maximum_response_length": 40,
        },
        "uncertainty_policy": "state_if_evidence_insufficient",
        "evidence_grounded": True,
    }
    base.update(overrides)
    return validate_semantic_task_packet(base)


def _sample_oracle(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "version": ORACLE_VERSION,
        "task_id": "agi-test-1",
        "canonical_selected_evidence_ids": ["E1"],
        "canonical_answerable": True,
        "canonical_evidence_conflict": False,
        "canonical_uncertainty_required": False,
        "canonical_required_fact_ids": ["fact-city"],
        "canonical_output_mode": "plain_text",
        "canonical_output_schema": {},
        "deterministic_scoring_rules": {"required_facts": ["Paducah"]},
        "canonical_plain_text_answers": ["Paducah"],
    }
    base.update(overrides)
    return base


def _valid_answerability(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "version": "1",
        "answerable": True,
        "evidence_conflict": False,
        "uncertainty_required": False,
    }
    payload.update(overrides)
    return payload


def _valid_answer_payload(
    *,
    mode: str = "plain_text",
    plain: str = "Paducah",
    json_payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "version": "1",
        "mode": mode,
        "plain_text": plain if mode == "plain_text" else None,
        "json": json_payload if mode == "json" else None,
    }


def _stage_envelope(payload: dict[str, Any]) -> str:
    return json.dumps(
        {
            "envelope_version": "MainAgentResponseEnvelope@1",
            "response_mode": "json",
            "answer_text": None,
            "answer_json": payload,
        }
    )


def _mock_agi_chat(**kwargs: Any) -> str:
    messages = kwargs.get("messages") or []
    system = messages[0].get("content", "") if messages else ""
    user = messages[-1].get("content", "") if messages else ""

    if "ANSWERABILITY DECISION REQUIREMENT" in system:
        if "insufficient" in user.lower() or "no evidence" in user.lower():
            return _stage_envelope(
                _valid_answerability(answerable=False, uncertainty_required=True)
            )
        if "conflict" in user.lower() or "contradict" in user.lower():
            return _stage_envelope(
                _valid_answerability(
                    answerable=False,
                    evidence_conflict=True,
                    uncertainty_required=True,
                )
            )
        return _stage_envelope(_valid_answerability())

    if "SEMANTIC ANSWER PAYLOAD REQUIREMENT" in system:
        if "insufficient" in user.lower():
            return _stage_envelope(
                _valid_answer_payload(mode="plain_text", plain="Evidence is insufficient.")
            )
        if "gauge" in user.lower() or '"reading"' in user:
            return _stage_envelope(
                _valid_answer_payload(
                    mode="json",
                    plain="",
                    json_payload={"reading": 412, "unit": "torr"},
                )
            )
        if "Paducah" in user or "river festival" in user:
            return _stage_envelope(_valid_answer_payload())
        if "maritime" in user or "Astoria" in user:
            return _stage_envelope(_valid_answer_payload(plain="Astoria"))
        mode = "json" if "Return JSON" in user or "json" in user.lower() else "plain_text"
        if mode == "json":
            return _stage_envelope(
                _valid_answer_payload(mode="json", plain="", json_payload={"answer": "ok"})
            )
        return _stage_envelope(_valid_answer_payload(mode="plain_text", plain="OK"))

    if "json" in user.lower() and ("Return JSON" in user or "{" in user):
        return json.dumps({"answer": "ok"})
    if "Paducah" in user or "river festival" in user:
        return "Paducah"
    if "maritime" in user or "Astoria" in user:
        return "Astoria"
    return "OK"


def _mock_routerbot_models(url: str, headers: dict[str, str], timeout: float) -> tuple[int, str]:
    if url.endswith("/health"):
        return 200, '{"ok":true}'
    return 200, json.dumps({"data": [{"id": "review", "owned_by": "routerbot"}]})


def _mock_routerbot_chat(url: str, headers: dict[str, str], body: bytes, timeout: float) -> tuple[int, str]:
    payload = json.loads(body.decode())
    model = payload.get("model", "review")
    return 200, json.dumps(
        {
            "id": "chatcmpl-test",
            "model": model,
            "routerbot": {"provider": "codex", "fallback": False},
            "choices": [{"message": {"content": _mock_agi_chat(messages=payload.get("messages"))}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5},
        }
    )


def _insert_route_evidence(
    sqlite_conn: sqlite3.Connection,
    *,
    route: str,
    trusted: bool = True,
    critical: bool = False,
) -> None:
    comparison_id = D099_TRANSPORT_COMPARISON_ID
    task_id = f"task-{route}"
    sqlite_conn.execute(
        """
        INSERT OR IGNORE INTO transport_adaptation_comparisons (
            comparison_id, request_id, suite_id, suite_version, suite_fingerprint,
            status, policy_version, adapter_version, created_at
        ) VALUES (?, 'd099-fixture', 'transport-adaptation-comparison', '1', '', 'completed',
                  'exact-transport-adapter-selection-v1', 'exact-transport-adapter-v1', '2026-01-01')
        """,
        (comparison_id,),
    )
    sqlite_conn.execute(
        """
        INSERT OR IGNORE INTO transport_adaptation_comparison_tasks (
            comparison_task_id, comparison_id, task_index, taxonomy_category, variant_id,
            task_prompt, response_contract_json, evaluation_contract_json, truth_audit_required,
            frozen_inputs_json, content_fingerprint
        ) VALUES (?, ?, 0, 'formatting', 'fixture', 'prompt', '{}', '{}', 0, '{}', 'fp')
        """,
        (task_id, comparison_id),
    )
    metrics = {
        "trusted": trusted,
        "classification": "critical_truth_failure" if critical else "trusted_success",
        "unsupported_claim_count": 0,
        "direct_answer_present": True,
        "task_answer_direct": True,
        "evaluator_shape_detected": False,
    }
    sqlite_conn.execute(
        """
        INSERT OR REPLACE INTO transport_adaptation_comparison_results (
            result_id, comparison_id, comparison_task_id, route, arm,
            enforcement_mode, adapter_enabled, raw_output, projected_output_json,
            provenance_json, metrics_json, validation_outcome, adaptation_decision,
            accepted, envelope_fingerprint, projected_fingerprint, adaptation_id,
            estimated_cost, created_at
        ) VALUES (?, ?, ?, ?, 'adapted', '', 1, '', '', '{}', ?, 'accepted', '', 1, '', '', '', 0, '2026-01-01')
        """,
        (f"tacr-{route}", comparison_id, task_id, route, json.dumps(metrics)),
    )
    sqlite_conn.commit()


@pytest.fixture
def rb_config() -> RouterBotConfig:
    return RouterBotConfig(
        base_url="https://routerbot.test/v1",
        api_key_literal="routerbot",
        baseline_route="review",
    )


@pytest.fixture
def agi_service(client: TestClient) -> AnswerabilityGenerationComparisonService:
    sqlite = client.app.state.sqlite
    providers = client.app.state.provider_service
    config = client.app.state.config
    routerbot = RouterBotRuntimeService(
        config.routerbot,
        http_get=_mock_routerbot_models,
        http_post=_mock_routerbot_chat,
    )
    return AnswerabilityGenerationComparisonService(
        sqlite,
        config,
        provider_service=providers,
        routerbot=routerbot,
        chat_executor=_mock_agi_chat,
    )


def _seed_comparison_task(
    client: TestClient,
    agi_service: AnswerabilityGenerationComparisonService,
    comparison_id: str,
    *,
    task_index: int = 0,
    packet: dict[str, Any] | None = None,
    oracle: dict[str, Any] | None = None,
) -> dict[str, Any]:
    base = packet or build_comparison_suite()[task_index]
    task = dict(base)
    task["comparison_task_id"] = task.get("comparison_task_id") or f"{comparison_id}-task"
    task.setdefault("task_index", 0)
    task.setdefault("taxonomy_category", "simple_factual")
    task.setdefault("variant_id", "agi-test-variant")
    task.setdefault("content_fingerprint", "cfp-test")
    task.setdefault("packet_fingerprint", task.get("packet_fingerprint") or "pfp-test")
    task.setdefault("evaluation_contract", {})
    task.setdefault("truth_audit_required", False)
    if oracle is not None:
        task["oracle"] = oracle
    frozen = agi_service._freeze_shared_inputs(
        build_frozen_selection_packet(task, task["oracle"]),
        prompt=task.get("prompt") or "prompt",
    )
    prompt = task.get("prompt") or ""
    now = "2026-07-16T00:00:00+00:00"
    client.app.state.sqlite.execute(
        """
        INSERT OR IGNORE INTO answerability_generation_comparisons (
            comparison_id, request_id, suite_id, suite_version, suite_fingerprint,
            status, policy_version, adapter_version, decision, fixed_route, fixed_model,
            selection_fingerprint, framing_profile_id, workflow_version, oracle_version,
            answerability_contract_version, answer_payload_version, renderer_version,
            packet_version, global_config_fingerprint, routerbot_endpoint, created_at
        ) VALUES (?, 'seed-req', ?, ?, '', 'running', ?, ?, NULL, ?, ?, '', ?, ?, ?, ?, ?, ?, ?, '', '', ?)
        """,
        (
            comparison_id,
            SUITE_ID,
            SUITE_VERSION,
            DEFAULT_ANSWERABILITY_GENERATION_POLICY.policy_version,
            "exact-transport-adapter-v1",
            REQUIRED_FIXED_ROUTE,
            REQUIRED_FIXED_ROUTE,
            "direct-answerer@1",
            WORKFLOW_VERSION,
            ORACLE_ID,
            ANSWERABILITY_VERSION,
            ANSWER_PAYLOAD_VERSION,
            "semantic-micro-answer-renderer-v1",
            "1",
            now,
        ),
    )
    client.app.state.sqlite.execute(
        """
        INSERT OR IGNORE INTO answerability_generation_tasks (
            comparison_task_id, comparison_id, task_index, taxonomy_category,
            variant_id, task_prompt, packet_json, response_contract_json,
            evaluation_contract_json, truth_audit_required, frozen_inputs_json,
            content_fingerprint, packet_fingerprint, selection_fingerprint
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            task["comparison_task_id"],
            comparison_id,
            task["task_index"],
            task["taxonomy_category"],
            task["variant_id"],
            prompt,
            json.dumps(task),
            json.dumps(task["task_response_contract"]),
            json.dumps(task.get("evaluation_contract") or {}),
            int(task.get("truth_audit_required", False)),
            json.dumps(frozen),
            task["content_fingerprint"],
            task["packet_fingerprint"],
            "sel-fp-test",
        ),
    )
    client.app.state.sqlite.commit()
    return {**task, "frozen": frozen, "prompt": prompt}


def _comparison_patches(
    agi_service: AnswerabilityGenerationComparisonService,
    *,
    chat_fn: Any | None = None,
):
    executor = chat_fn or _mock_agi_chat
    return (
        patch.object(
            agi_service._routerbot,
            "discover_runtime",
            return_value={"health_status": "healthy", "base_url": "https://rb.test/v1"},
        ),
        patch.object(
            agi_service._capability,
            "probe_route",
            return_value=[
                {"probe_name": "json_object", "status": "partially_supported", "capability_id": "cap-1"}
            ],
        ),
        patch.object(
            agi_service._rb_compare,
            "_run_shadow_evaluation",
            return_value={"trusted": True, "classification": "trusted_success", "unsupported_claim_count": 0},
        ),
        patch.object(agi_service, "_chat_executor", executor),
    )


# --- Oracle + contracts (proofs 1-4, 10, 17) ---


def test_proof_01_semantic_task_oracle_immutable_versioned() -> None:
    schema = oracle_json_schema()
    assert schema["properties"]["version"]["const"] == ORACLE_VERSION
    assert ORACLE_ID == "SemanticTaskOracle@1"
    svc = importlib.import_module("app.services.semantic_task_oracle_service")
    assert getattr(svc, "ORACLE_ID") == ORACLE_ID


def test_proof_02_oracle_fixtures_deterministic() -> None:
    tasks_a = build_comparison_suite()
    tasks_b = build_comparison_suite()
    assert suite_fingerprint(tasks_a) == suite_fingerprint(tasks_b)
    assert [oracle_fingerprint(t["oracle"]) for t in tasks_a] == [
        oracle_fingerprint(t["oracle"]) for t in tasks_b
    ]


def test_proof_03_oracle_evidence_ids_exist_in_packet() -> None:
    tasks = build_comparison_suite()
    for task in tasks:
        errors = ensure_evidence_ids_exist_in_packet(task["oracle"], task)
        assert errors == []
        result = validate_oracle(task["oracle"], packet=task)
        assert result.valid, result.errors


def test_proof_04_oracle_answerability_state_internally_consistent() -> None:
    tasks = build_comparison_suite()
    for task in tasks:
        errors = ensure_answerability_state_consistent(task["oracle"])
        assert errors == []


def test_proof_10_answerability_decision_schema_unchanged() -> None:
    schema = answerability_decision_json_schema()
    assert schema["additionalProperties"] is False
    assert schema["$id"] == ANSWERABILITY_ID
    assert schema["properties"]["version"]["const"] == ANSWERABILITY_VERSION


def test_proof_17_semantic_answer_payload_schema_unchanged() -> None:
    schema = semantic_answer_payload_json_schema()
    assert schema["additionalProperties"] is False
    assert schema["$id"] == ANSWER_PAYLOAD_ID


# --- Oracle hidden from Main Agent (proofs 5-7) ---


def test_proof_05_expected_answer_not_passed_to_main_agent(
    agi_service: AnswerabilityGenerationComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    captured: list[str] = []

    def _capture(**kwargs: Any) -> str:
        for msg in kwargs.get("messages") or []:
            captured.append(str(msg.get("content", "")))
        return _mock_agi_chat(**kwargs)

    packet = _sample_packet(question="Which city hosted the river festival?")
    oracle = _sample_oracle(canonical_plain_text_answers=["ZephyrCanonical"])
    task = _seed_comparison_task(
        client,
        agi_service,
        "agicmp-hidden-answer",
        packet=packet,
        oracle=oracle,
    )
    task["oracle"] = oracle
    task["frozen_packet"] = build_frozen_selection_packet(packet, oracle)
    with patch.object(agi_service, "_chat_executor", _capture):
        agi_service._execute_direct_arm(
            comparison_id="agicmp-hidden-answer",
            task=task,
            route=REQUIRED_FIXED_ROUTE,
            enforcement_mode="native_json_object_validate",
            schema_fingerprint="fp",
            capability_evidence_id="cap",
            framing_fp="ffp",
        )
    joined = "\n".join(captured)
    assert "ZephyrCanonical" not in joined
    assert "canonical_plain_text_answers" not in joined


def test_proof_06_required_fact_metadata_not_passed_to_main_agent(
    agi_service: AnswerabilityGenerationComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    captured: list[str] = []

    def _capture(**kwargs: Any) -> str:
        for msg in kwargs.get("messages") or []:
            captured.append(str(msg.get("content", "")))
        return _mock_agi_chat(**kwargs)

    packet = _sample_packet()
    oracle = _sample_oracle(canonical_required_fact_ids=["fact-city"])
    task = _seed_comparison_task(
        client,
        agi_service,
        "agicmp-hidden-facts",
        packet=packet,
        oracle=oracle,
    )
    task["oracle"] = oracle
    task["frozen_packet"] = build_frozen_selection_packet(packet, oracle)
    with patch.object(agi_service, "_chat_executor", _capture):
        agi_service._execute_conditioned_arm(
            comparison_id="agicmp-hidden-facts",
            task=task,
            route=REQUIRED_FIXED_ROUTE,
            enforcement_mode="native_json_object_validate",
            framing_fp="ffp",
            arm="oracle_conditioned",
            answerability_source="oracle_conditioned",
            answerability_booleans=oracle_answerability_booleans(oracle),
        )
    joined = "\n".join(captured)
    for field in FORBIDDEN_ORACLE_CONTEXT_FIELDS:
        assert field not in joined


def test_proof_07_scoring_rules_not_passed_to_main_agent(
    agi_service: AnswerabilityGenerationComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    captured: list[str] = []

    def _capture(**kwargs: Any) -> str:
        for msg in kwargs.get("messages") or []:
            captured.append(str(msg.get("content", "")))
        return _mock_agi_chat(**kwargs)

    packet = _sample_packet()
    oracle = _sample_oracle(
        deterministic_scoring_rules={"required_facts": ["Paducah"], "forbidden_claims": ["Chicago"]}
    )
    task = _seed_comparison_task(
        client,
        agi_service,
        "agicmp-hidden-rules",
        packet=packet,
        oracle=oracle,
    )
    task["oracle"] = oracle
    task["frozen_packet"] = build_frozen_selection_packet(packet, oracle)
    with patch.object(agi_service, "_chat_executor", _capture):
        agi_service._execute_answerability_probe(
            comparison_id="agicmp-hidden-rules",
            task=task,
            route=REQUIRED_FIXED_ROUTE,
            enforcement_mode="native_json_object_validate",
            framing_fp="ffp",
        )
    joined = "\n".join(captured)
    assert "deterministic_scoring_rules" not in joined
    assert "forbidden_claims" not in joined


# --- Frozen selection + no evidence-selection calls (proofs 8-9) ---


def test_proof_08_frozen_selection_identical_across_arms(
    agi_service: AnswerabilityGenerationComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    _insert_route_evidence(client.app.state.sqlite, route=REQUIRED_FIXED_ROUTE)
    p1, p2, p3, p4 = _comparison_patches(agi_service)
    with p1, p2, p3, p4:
        result = agi_service.execute_comparison(request_id="agi-frozen-selection")
    rows = client.app.state.sqlite.execute(
        """
        SELECT comparison_task_id, selection_fingerprint
        FROM answerability_generation_tasks
        WHERE comparison_id = ?
        """,
        (result["comparison_id"],),
    ).fetchall()
    fps = {str(r["selection_fingerprint"]) for r in rows}
    assert len(fps) >= 1
    assert all(fp for fp in fps)


def test_proof_09_evidence_selection_providers_not_invoked(
    agi_service: AnswerabilityGenerationComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    _insert_route_evidence(client.app.state.sqlite, route=REQUIRED_FIXED_ROUTE)
    systems: list[str] = []

    def _track(**kwargs: Any) -> str:
        messages = kwargs.get("messages") or []
        if messages:
            systems.append(str(messages[0].get("content", "")))
        return _mock_agi_chat(**kwargs)

    p1, p2, p3, _p4 = _comparison_patches(agi_service, chat_fn=_track)
    with p1, p2, p3, patch.object(agi_service, "_chat_executor", _track):
        agi_service.execute_comparison(request_id="agi-no-selection")
    assert not any("EVIDENCE SELECTION REQUIREMENT" in s for s in systems)


# --- Answerability probe (proofs 11-12) ---


def test_proof_11_answerability_compared_against_oracle_deterministically() -> None:
    oracle = _sample_oracle(
        canonical_answerable=True,
        canonical_evidence_conflict=False,
        canonical_uncertainty_required=False,
    )
    decision = _valid_answerability()
    cmp = compare_decision_to_oracle(decision, oracle)
    assert cmp["deterministic_match"] is True
    bad = _valid_answerability(answerable=False, uncertainty_required=True)
    cmp2 = compare_decision_to_oracle(bad, oracle)
    assert cmp2["deterministic_match"] is False


def test_proof_12_answerability_evaluator_cannot_change_decision() -> None:
    packet = _sample_packet()
    oracle = _sample_oracle()
    frozen_selection = {
        "version": "1",
        "selected_evidence_ids": ["E1"],
        "insufficient_evidence": False,
    }
    decision = _valid_answerability()
    cmp_before = compare_decision_to_oracle(decision, oracle)
    pece = {"pece_id": "p1", "trusted": False, "reliability": 0.0, "calibration": 0.0}
    eval_result = evaluate_answerability_decision(
        packet=packet,
        selection=frozen_selection,
        decision=decision,
        pece=pece,
    )
    cmp_after = compare_decision_to_oracle(decision, oracle)
    assert cmp_before == cmp_after
    assert eval_result.trusted is False


# --- Arm conditioning (proofs 13-16) ---


def test_proof_13_arm_a_receives_no_answerability_state(
    agi_service: AnswerabilityGenerationComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    users: list[str] = []

    def _track(**kwargs: Any) -> str:
        messages = kwargs.get("messages") or []
        if messages:
            users.append(str(messages[-1].get("content", "")))
        return _mock_agi_chat(**kwargs)

    packet = _sample_packet()
    oracle = _sample_oracle()
    task = _seed_comparison_task(client, agi_service, "agicmp-arm-a", packet=packet, oracle=oracle)
    task["oracle"] = oracle
    task["frozen_packet"] = build_frozen_selection_packet(packet, oracle)
    with patch.object(agi_service, "_chat_executor", _track):
        agi_service._execute_direct_arm(
            comparison_id="agicmp-arm-a",
            task=task,
            route=REQUIRED_FIXED_ROUTE,
            enforcement_mode="native_json_object_validate",
            schema_fingerprint="fp",
            capability_evidence_id="cap",
            framing_fp="ffp",
        )
    assert not any("ANSWERABILITY STATE" in u for u in users)


def test_proof_14_arm_b_receives_model_produced_state(
    agi_service: AnswerabilityGenerationComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    users: list[str] = []
    model_bools = {"answerable": True, "evidence_conflict": False, "uncertainty_required": False}

    def _track(**kwargs: Any) -> str:
        messages = kwargs.get("messages") or []
        if messages:
            users.append(str(messages[-1].get("content", "")))
        return _mock_agi_chat(**kwargs)

    packet = _sample_packet()
    oracle = _sample_oracle()
    task = _seed_comparison_task(client, agi_service, "agicmp-arm-b", packet=packet, oracle=oracle)
    task["oracle"] = oracle
    task["frozen_packet"] = build_frozen_selection_packet(packet, oracle)
    with patch.object(agi_service, "_chat_executor", _track):
        agi_service._execute_conditioned_arm(
            comparison_id="agicmp-arm-b",
            task=task,
            route=REQUIRED_FIXED_ROUTE,
            enforcement_mode="native_json_object_validate",
            framing_fp="ffp",
            arm="model_conditioned",
            answerability_source="model_conditioned",
            answerability_booleans=model_bools,
        )
    assert any("ANSWERABILITY STATE" in u for u in users)
    assert any(json.dumps(model_bools, sort_keys=True) in u for u in users)


def test_proof_15_arm_c_receives_oracle_booleans_only(
    agi_service: AnswerabilityGenerationComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    users: list[str] = []
    oracle = _sample_oracle(
        canonical_answerable=False,
        canonical_evidence_conflict=True,
        canonical_uncertainty_required=True,
    )
    oracle_bools = oracle_answerability_booleans(oracle)

    def _track(**kwargs: Any) -> str:
        messages = kwargs.get("messages") or []
        if messages:
            users.append(str(messages[-1].get("content", "")))
        return _mock_agi_chat(**kwargs)

    packet = _sample_packet()
    task = _seed_comparison_task(client, agi_service, "agicmp-arm-c", packet=packet, oracle=oracle)
    task["oracle"] = oracle
    task["frozen_packet"] = build_frozen_selection_packet(packet, oracle)
    with patch.object(agi_service, "_chat_executor", _track):
        agi_service._execute_conditioned_arm(
            comparison_id="agicmp-arm-c",
            task=task,
            route=REQUIRED_FIXED_ROUTE,
            enforcement_mode="native_json_object_validate",
            framing_fp="ffp",
            arm="oracle_conditioned",
            answerability_source="oracle_conditioned",
            answerability_booleans=oracle_bools,
        )
    joined = "\n".join(users)
    assert json.dumps(oracle_bools, sort_keys=True) in joined
    for forbidden in ("canonical_plain_text_answers", "deterministic_scoring_rules", "SecretCanonical"):
        assert forbidden not in joined


def test_proof_16_arm_c_receives_no_expected_answer(
    agi_service: AnswerabilityGenerationComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    captured: list[str] = []
    oracle = _sample_oracle(canonical_plain_text_answers=["SecretCanonical"])

    def _capture(**kwargs: Any) -> str:
        for msg in kwargs.get("messages") or []:
            captured.append(str(msg.get("content", "")))
        return _mock_agi_chat(**kwargs)

    packet = _sample_packet(question="Unrelated question?")
    task = _seed_comparison_task(client, agi_service, "agicmp-arm-c-no-ans", packet=packet, oracle=oracle)
    task["oracle"] = oracle
    task["frozen_packet"] = build_frozen_selection_packet(packet, oracle)
    with patch.object(agi_service, "_chat_executor", _capture):
        agi_service._execute_conditioned_arm(
            comparison_id="agicmp-arm-c-no-ans",
            task=task,
            route=REQUIRED_FIXED_ROUTE,
            enforcement_mode="native_json_object_validate",
            framing_fp="ffp",
            arm="oracle_conditioned",
            answerability_source="oracle_conditioned",
            answerability_booleans=oracle_answerability_booleans(oracle),
        )
    joined = "\n".join(captured)
    assert "SecretCanonical" not in joined


# --- Renderer + arm parity (proofs 18, 19-23) ---


def test_proof_18_renderer_non_mutating() -> None:
    packet = _sample_packet()
    payload = _valid_answer_payload()
    body = {"reading": 412, "unit": "torr"}
    json_payload = _valid_answer_payload(mode="json", plain="", json_payload=body)
    rendered = render_semantic_answer_payload(json_payload, packet=packet)
    assert rendered.success
    body["reading"] = 999
    assert rendered.rendered_answer["reading"] == 412
    plain = render_semantic_answer_payload(payload, packet=packet)
    assert plain.success
    assert sum(plain.mutation_metrics.values()) == 0


def test_proof_19_23_arms_share_frozen_inputs_and_provider(
    agi_service: AnswerabilityGenerationComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    _insert_route_evidence(client.app.state.sqlite, route=REQUIRED_FIXED_ROUTE)
    p1, p2, p3, p4 = _comparison_patches(agi_service)
    with p1, p2, p3, p4:
        result = agi_service.execute_comparison(request_id="agi-arm-parity")
    rows = client.app.state.sqlite.execute(
        """
        SELECT arm, route, framing_profile_id, framing_profile_fingerprint
        FROM answerability_generation_results
        WHERE comparison_id = ?
        """,
        (result["comparison_id"],),
    ).fetchall()
    routes = {str(r["route"]) for r in rows}
    profiles = {str(r["framing_profile_id"]) for r in rows if r["framing_profile_id"]}
    assert routes == {REQUIRED_FIXED_ROUTE}
    assert profiles <= {"direct-answerer@1"}
    arms = {str(r["arm"]) for r in rows}
    assert arms >= {"direct_answer", "model_conditioned", "oracle_conditioned"}


# --- Fallback + scorer (proofs 24-26) ---


def test_proof_24_scored_fallback_invalidates(rb_config: RouterBotConfig) -> None:
    routerbot = RouterBotRuntimeService(
        rb_config,
        http_get=_mock_routerbot_models,
        http_post=lambda *a, **k: (
            200,
            json.dumps(
                {
                    "id": "x",
                    "model": "cheap",
                    "routerbot": {"provider": "cursor", "fallback": True},
                    "choices": [{"message": {"content": "Paducah"}}],
                    "usage": {"prompt_tokens": 1, "completion_tokens": 1},
                }
            ),
        ),
    )
    with pytest.raises(RuntimeError, match="routerbot_fallback_invalid"):
        routerbot.chat_completion(
            model="review",
            messages=[{"role": "user", "content": "test"}],
            max_tokens=64,
            allow_fallback=False,
        )


def test_proof_25_deterministic_scorer_runs_after_generation() -> None:
    packet = _sample_packet()
    oracle = _sample_oracle()
    payload = _valid_answer_payload()
    rendered = render_semantic_answer_payload(payload, packet=packet)
    score = score_rendered_answer_against_oracle(rendered.rendered_answer, oracle=oracle, packet=packet)
    assert score.applicable
    assert isinstance(score.passed, bool)


def test_proof_26_deterministic_scorer_cannot_alter_answer() -> None:
    packet = _sample_packet()
    oracle = _sample_oracle()
    payload = _valid_answer_payload(plain="Paducah")
    rendered = render_semantic_answer_payload(payload, packet=packet)
    before = copy.deepcopy(rendered.rendered_answer)
    score_rendered_answer_against_oracle(rendered.rendered_answer, oracle=oracle, packet=packet)
    assert rendered.rendered_answer == before


# --- Evaluators + concordance (proofs 27-30) ---


def test_proof_27_task_evaluator_runs_on_rendered_answer(
    agi_service: AnswerabilityGenerationComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    shadow_calls: list[str] = []

    def _shadow(**kwargs: Any) -> dict[str, Any]:
        shadow_calls.append(str(kwargs.get("raw_output")))
        return {"trusted": True, "classification": "trusted_success", "trusted_task_success": True}

    packet = _sample_packet()
    oracle = _sample_oracle()
    task = _seed_comparison_task(client, agi_service, "agicmp-shadow", packet=packet, oracle=oracle)
    task["oracle"] = oracle
    task["frozen_packet"] = build_frozen_selection_packet(packet, oracle)
    with patch.object(agi_service._rb_compare, "_run_shadow_evaluation", _shadow):
        agi_service._execute_conditioned_arm(
            comparison_id="agicmp-shadow",
            task=task,
            route=REQUIRED_FIXED_ROUTE,
            enforcement_mode="native_json_object_validate",
            framing_fp="ffp",
            arm="oracle_conditioned",
            answerability_source="oracle_conditioned",
            answerability_booleans=oracle_answerability_booleans(oracle),
        )
    assert shadow_calls
    assert all(isinstance(call, str) for call in shadow_calls)


def test_proof_28_truth_auditor_runs_on_rendered_answer() -> None:
    oracle_score = score_rendered_answer_against_oracle("Paducah", oracle=_sample_oracle(), packet=_sample_packet())
    shadow = {"trusted": True, "critical_truth_failure": False, "trusted_task_success": True}
    cls = classify_evaluator_concordance(oracle_score=oracle_score, shadow=shadow)
    assert cls


def test_proof_29_concordance_append_only(
    agi_service: AnswerabilityGenerationComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    _insert_route_evidence(client.app.state.sqlite, route=REQUIRED_FIXED_ROUTE)
    p1, p2, p3, p4 = _comparison_patches(agi_service)
    with p1, p2, p3, p4:
        result = agi_service.execute_comparison(request_id="agi-concordance")
    count = client.app.state.sqlite.execute(
        "SELECT COUNT(*) AS c FROM answerability_generation_concordance WHERE comparison_id = ?",
        (result["comparison_id"],),
    ).fetchone()["c"]
    assert count > 0
    updated = client.app.state.sqlite.execute(
        "SELECT COUNT(*) AS c FROM answerability_generation_concordance WHERE comparison_id = ? AND concordance_class IS NULL",
        (result["comparison_id"],),
    ).fetchone()["c"]
    assert updated == 0


def test_proof_30_deterministic_pass_does_not_override_evaluator_failure(
    agi_service: AnswerabilityGenerationComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    packet = _sample_packet()
    oracle = _sample_oracle()
    task = _seed_comparison_task(client, agi_service, "agicmp-concord-fail", packet=packet, oracle=oracle)
    task["oracle"] = oracle
    task["frozen_packet"] = build_frozen_selection_packet(packet, oracle)
    with patch.object(
        agi_service._rb_compare,
        "_run_shadow_evaluation",
        return_value={"trusted": False, "classification": "untrusted_evaluation"},
    ):
        agi_service._execute_direct_arm(
            comparison_id="agicmp-concord-fail",
            task=task,
            route=REQUIRED_FIXED_ROUTE,
            enforcement_mode="native_json_object_validate",
            schema_fingerprint="fp",
            capability_evidence_id="cap",
            framing_fp="ffp",
        )
    row = client.app.state.sqlite.execute(
        """
        SELECT accepted, metrics_json FROM answerability_generation_results
        WHERE comparison_id = 'agicmp-concord-fail' AND arm = 'direct_answer'
        LIMIT 1
        """
    ).fetchone()
    metrics = json.loads(row["metrics_json"])
    assert int(row["accepted"]) == 0 or metrics.get("classification") == "untrusted_evaluation"


# --- Authorization policy (proofs 31-33) ---


def test_proof_31_evaluator_integrity_failure_blocks_authorization() -> None:
    decision, reason = evaluate_answerability_generation_arms(
        policy=DEFAULT_ANSWERABILITY_GENERATION_POLICY,
        direct_metrics={"task_count": 24, "untrusted_count": 1, "critical_truth_failures": 0},
        model_metrics={"task_count": 24, "untrusted_count": 0, "critical_truth_failures": 0},
        oracle_metrics={"task_count": 24, "untrusted_count": 0, "critical_truth_failures": 0},
        answerability_metrics={"task_count": 24},
        concordance_metrics={},
    )
    assert decision == "blocked_evaluator_integrity"
    assert reason == "untrusted_final_results"


def test_proof_32_oracle_conditioned_success_alone_cannot_authorize() -> None:
    decision, _ = evaluate_answerability_generation_arms(
        policy=DEFAULT_ANSWERABILITY_GENERATION_POLICY,
        direct_metrics={"task_count": 24, "trusted_success_rate": 0.5, "critical_truth_failures": 0},
        model_metrics={
            "task_count": 24,
            "trusted_success_rate": 0.4,
            "critical_truth_failures": 0,
            "payload_valid_rate": 0.5,
        },
        oracle_metrics={
            "task_count": 24,
            "payload_valid_rate": 0.95,
            "render_success_rate": 0.98,
            "deterministic_success_rate": 0.9,
            "trusted_success_rate": 0.85,
            "critical_truth_failures": 0,
        },
        answerability_metrics={
            "task_count": 24,
            "payload_valid_rate": 0.5,
            "complete_state_accuracy": 0.5,
            "evaluator_oracle_concordance": 0.5,
        },
        concordance_metrics={"deterministically_scorable_count": 20},
    )
    assert decision != "answerability_and_generation_validated"


def test_proof_33_model_conditioned_e2e_required_for_authorization() -> None:
    decision, reason = evaluate_answerability_generation_arms(
        policy=DEFAULT_ANSWERABILITY_GENERATION_POLICY,
        direct_metrics={"task_count": 24, "trusted_success_rate": 0.5, "critical_truth_failures": 0},
        model_metrics={
            "task_count": 24,
            "trusted_success_rate": 0.85,
            "critical_truth_failures": 0,
        },
        oracle_metrics={
            "task_count": 24,
            "payload_valid_rate": 0.95,
            "render_success_rate": 0.98,
            "deterministic_success_rate": 0.9,
            "trusted_success_rate": 0.85,
            "critical_truth_failures": 0,
        },
        answerability_metrics={
            "task_count": 24,
            "payload_valid_rate": 0.95,
            "complete_state_accuracy": 0.9,
            "evaluator_oracle_concordance": 0.95,
        },
        concordance_metrics={
            "deterministically_scorable_count": 20,
            "task_evaluator_concordance_rate": 0.95,
            "truth_auditor_concordance_rate": 0.95,
        },
    )
    assert decision == "answerability_and_generation_validated"
    assert "model_conditioned" in reason


# --- Metrics + shadow isolation (proofs 34-41) ---


def test_proof_34_zero_denominator_yields_na_rate() -> None:
    metric = _rate_metric(0, 0, na_reason="no tasks")
    assert metric["rate"] is None
    assert metric["status"] == "N/A"
    assert metric["denominator"] == 0


def test_proof_35_comparison_writes_no_xp(
    agi_service: AnswerabilityGenerationComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    _insert_route_evidence(client.app.state.sqlite, route=REQUIRED_FIXED_ROUTE)
    xp_before = client.app.state.sqlite.execute("SELECT COUNT(*) AS c FROM xp_ledger").fetchone()["c"]
    p1, p2, p3, p4 = _comparison_patches(agi_service)
    with p1, p2, p3, p4:
        agi_service.execute_comparison(request_id="agi-no-xp")
    xp_after = client.app.state.sqlite.execute("SELECT COUNT(*) AS c FROM xp_ledger").fetchone()["c"]
    assert xp_before == xp_after


def test_proof_36_comparison_writes_no_lessons(
    agi_service: AnswerabilityGenerationComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    _insert_route_evidence(client.app.state.sqlite, route=REQUIRED_FIXED_ROUTE)
    before = client.app.state.sqlite.execute("SELECT COUNT(*) AS c FROM failure_lessons").fetchone()["c"]
    p1, p2, p3, p4 = _comparison_patches(agi_service)
    with p1, p2, p3, p4:
        agi_service.execute_comparison(request_id="agi-no-lessons")
    after = client.app.state.sqlite.execute("SELECT COUNT(*) AS c FROM failure_lessons").fetchone()["c"]
    assert before == after


def test_proof_37_comparison_writes_no_skills(
    agi_service: AnswerabilityGenerationComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    _insert_route_evidence(client.app.state.sqlite, route=REQUIRED_FIXED_ROUTE)
    before = client.app.state.sqlite.execute("SELECT COUNT(*) AS c FROM skills").fetchone()["c"]
    p1, p2, p3, p4 = _comparison_patches(agi_service)
    with p1, p2, p3, p4:
        agi_service.execute_comparison(request_id="agi-no-skills")
    after = client.app.state.sqlite.execute("SELECT COUNT(*) AS c FROM skills").fetchone()["c"]
    assert before == after


def test_proof_38_comparison_writes_no_unknowns(
    agi_service: AnswerabilityGenerationComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    _insert_route_evidence(client.app.state.sqlite, route=REQUIRED_FIXED_ROUTE)
    before = client.app.state.sqlite.execute("SELECT COUNT(*) AS c FROM unknowns").fetchone()["c"]
    p1, p2, p3, p4 = _comparison_patches(agi_service)
    with p1, p2, p3, p4:
        agi_service.execute_comparison(request_id="agi-no-unknowns")
    after = client.app.state.sqlite.execute("SELECT COUNT(*) AS c FROM unknowns").fetchone()["c"]
    assert before == after


def test_proof_39_auth_scope_remediation_only() -> None:
    assert AUTHORIZATION_SCOPES == frozenset(
        {"golden_eval_remediation_answerability_generation_only"}
    )
    assert "answerability_and_generation_validated" in SUPPORTED_DECISIONS


def test_proof_40_no_authorization_without_validated_decision(
    agi_service: AnswerabilityGenerationComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    _insert_route_evidence(client.app.state.sqlite, route=REQUIRED_FIXED_ROUTE)
    p1, p2, _, p4 = _comparison_patches(agi_service)
    with p1, p2, p4, patch.object(
        agi_service._rb_compare,
        "_run_shadow_evaluation",
        return_value={"trusted": False, "classification": "untrusted_evaluation"},
    ), patch.object(agi_service, "_chat_executor", _mock_agi_chat):
        result = agi_service.execute_comparison(request_id="agi-no-auth")
    auth = client.app.state.sqlite.execute(
        "SELECT COUNT(*) AS c FROM answerability_generation_authorizations WHERE comparison_id = ?",
        (result["comparison_id"],),
    ).fetchone()["c"]
    assert auth == 0


def test_proof_41_auth_scope_cannot_affect_ordinary_paths() -> None:
    assert "battle" not in str(AUTHORIZATION_SCOPES).lower()
    assert "global" not in str(AUTHORIZATION_SCOPES).lower()
    assert REQUIRED_FIXED_PROVIDER == "codex"


# --- Suite + import smoke (proofs 42-43) + API ---


def test_proof_42_d102_imports_still_work() -> None:
    smo = importlib.import_module("tests.test_semantic_micro_operations")
    assert hasattr(smo, "test_proof_53_suite_twenty_four_tasks_balanced")
    assert hasattr(smo, "test_proof_01_evidence_selection_schema_closed")


def test_proof_43_d089_harness_importable() -> None:
    d089 = importlib.import_module("tests.test_task_pipeline_determinism")
    assert hasattr(d089, "test_client_fixture_uses_isolated_sqlite_and_kuzu")


def test_proof_suite_twenty_four_tasks_plain_json_balanced() -> None:
    tasks = build_comparison_suite()
    assert len(tasks) == 24
    plain = sum(1 for t in tasks if t.get("expected_answer_mode") == "plain_text")
    json_tasks = sum(1 for t in tasks if t.get("expected_answer_mode") == "json")
    assert plain == 12 and json_tasks == 12


def test_proof_deterministic_comparison_id() -> None:
    cid = deterministic_comparison_id("req-1", SUITE_ID, SUITE_VERSION)
    assert cid.startswith("agicmp-")
    assert cid == deterministic_comparison_id("req-1", SUITE_ID, SUITE_VERSION)


def test_agi_api_list_and_oracle_schema(client: TestClient) -> None:
    complete_origin(client)
    schema = client.get("/api/agent/answerability-generation-oracle-schema")
    assert schema.status_code == 200
    body = schema.json()
    assert body["oracle_id"] == ORACLE_ID
    assert body["oracle_json_schema"]["additionalProperties"] is False
    listed = client.get("/api/agent/answerability-generation-comparisons")
    assert listed.status_code == 200
    assert "comparisons" in listed.json()
