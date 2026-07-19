"""Semantic micro-operation acceptance tests (D-102AG) — 54 proofs."""

from __future__ import annotations

import copy
import importlib
import json
import re
import sqlite3
from typing import Any
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.config import RouterBotConfig
from app.remediation.semantic_micro_operation_comparison_suite import (
    SUITE_ID,
    SUITE_VERSION,
    build_comparison_suite,
)
from app.remediation.semantic_micro_operation_selection_policy import (
    AUTHORIZATION_SCOPES,
    DEFAULT_SEMANTIC_MICRO_OPERATION_POLICY,
    SUPPORTED_DECISIONS,
    evaluate_micro_operation_arms,
)
from app.services.answerability_decision_validation_service import validate_answerability_decision
from app.services.answerability_evaluator_service import evaluate_answerability_decision
from app.services.evidence_selection_evaluator_service import evaluate_evidence_selection
from app.services.evidence_selection_validation_service import validate_evidence_selection
from app.services.routerbot_runtime_service import RouterBotRuntimeService
from app.services.semantic_answer_payload_validation_service import validate_semantic_answer_payload
from app.services.semantic_framing_comparison_service import D099_TRANSPORT_COMPARISON_ID
from app.services.semantic_micro_answer_renderer_service import render_semantic_answer_payload
from app.services.semantic_micro_operation_service import (
    REQUIRED_FIXED_PROVIDER,
    REQUIRED_FIXED_ROUTE,
    SemanticMicroOperationComparisonService,
    _rate_metric,
    deterministic_comparison_id,
)
from app.services.semantic_micro_operations import (
    ANSWERABILITY_ID,
    ANSWER_PAYLOAD_ID,
    EVIDENCE_SELECTION_ID,
    EVIDENCE_SELECTION_VERSION,
    FORBIDDEN_MICRO_OPERATION_FIELDS,
    WORKFLOW_VERSION,
    answer_payload_fingerprint,
    answerability_decision_json_schema,
    evidence_selection_json_schema,
    semantic_answer_payload_json_schema,
)
from app.services.semantic_task_packet_service import (
    REQUIRED_PACKET_FIELDS,
    validate_semantic_task_packet,
)
from tests.conftest import complete_origin


def _sample_packet(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "packet_version": "1",
        "task_id": "smo-test-1",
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
            "schema_identity": "smo.test.plain",
            "maximum_response_length": 40,
        },
        "uncertainty_policy": "state_if_evidence_insufficient",
        "evidence_grounded": True,
    }
    base.update(overrides)
    return validate_semantic_task_packet(base)


def _valid_evidence_selection(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "version": EVIDENCE_SELECTION_VERSION,
        "selected_evidence_ids": ["E1"],
        "insufficient_evidence": False,
    }
    payload.update(overrides)
    return payload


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


def _mock_smo_chat(**kwargs: Any) -> str:
    messages = kwargs.get("messages") or []
    system = messages[0].get("content", "") if messages else ""
    user = messages[-1].get("content", "") if messages else ""

    if "EVIDENCE SELECTION REQUIREMENT" in system:
        if "sensor Q" in user or "calibration offset" in user:
            return _stage_envelope(
                _valid_evidence_selection(selected_evidence_ids=[], insufficient_evidence=True)
            )
        return _stage_envelope(_valid_evidence_selection())

    if "ANSWERABILITY DECISION REQUIREMENT" in system:
        if "sensor Q" in user or "insufficient" in user.lower():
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
        if "gauge" in user.lower() or '"reading"' in user:
            return _stage_envelope(
                _valid_answer_payload(
                    mode="json",
                    plain="",
                    json_payload={"reading": 412, "unit": "torr"},
                )
            )
        if "sensor Q" in user or "insufficient" in user.lower():
            return _stage_envelope(
                _valid_answer_payload(mode="plain_text", plain="Evidence is insufficient.")
            )
        if "Paducah" in user or "river festival" in user:
            return _stage_envelope(_valid_answer_payload())
        if "maritime" in user or "Astoria" in user or "harbor" in user:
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
    if "maritime" in user or "Astoria" in user or "harbor" in user:
        return "Astoria"
    return "OK"


def _mock_routerbot_models(url: str, headers: dict[str, str], timeout: float) -> tuple[int, str]:
    if url.endswith("/health"):
        return 200, '{"ok":true}'
    return 200, json.dumps({"data": [{"id": "review", "owned_by": "routerbot"}]})


def _mock_routerbot_chat(url: str, headers: dict[str, str], body: bytes, timeout: float) -> tuple[int, str]:
    payload = json.loads(body.decode())
    model = payload.get("model", "review")
    if model == "fallback-bad":
        return 200, json.dumps(
            {
                "id": "x",
                "model": "cheap",
                "routerbot": {"provider": "cursor", "fallback": True},
                "choices": [{"message": {"content": _stage_envelope(_valid_evidence_selection())}}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1},
            }
        )
    return 200, json.dumps(
        {
            "id": "chatcmpl-test",
            "model": model,
            "routerbot": {"provider": "codex", "fallback": False},
            "choices": [{"message": {"content": _mock_smo_chat(messages=payload.get("messages"))}}],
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
def smo_service(client: TestClient) -> SemanticMicroOperationComparisonService:
    sqlite = client.app.state.sqlite
    providers = client.app.state.provider_service
    config = client.app.state.config
    routerbot = RouterBotRuntimeService(
        config.routerbot,
        http_get=_mock_routerbot_models,
        http_post=_mock_routerbot_chat,
    )
    return SemanticMicroOperationComparisonService(
        sqlite,
        config,
        provider_service=providers,
        routerbot=routerbot,
        chat_executor=_mock_smo_chat,
    )


def _seed_comparison_task(
    client: TestClient,
    smo_service: SemanticMicroOperationComparisonService,
    comparison_id: str,
    *,
    task_index: int = 0,
    packet: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Insert comparison + task rows so stage-run FK constraints succeed."""
    base = packet or build_comparison_suite()[task_index]
    task = dict(base)
    task["comparison_task_id"] = task.get("comparison_task_id") or f"{comparison_id}-task"
    task.setdefault("task_index", 0)
    task.setdefault("taxonomy_category", "simple_factual")
    task.setdefault("variant_id", "smo-test-variant")
    task.setdefault("content_fingerprint", "cfp-test")
    task.setdefault("packet_fingerprint", task.get("packet_fingerprint") or "pfp-test")
    task.setdefault("evaluation_contract", {})
    task.setdefault("truth_audit_required", False)
    frozen = smo_service._freeze_shared_inputs(task)
    prompt = task.get("prompt") or ""
    now = "2026-07-16T00:00:00+00:00"
    client.app.state.sqlite.execute(
        """
        INSERT OR IGNORE INTO semantic_micro_operation_comparisons (
            comparison_id, request_id, suite_id, suite_version, suite_fingerprint,
            status, policy_version, adapter_version, decision, fixed_route, fixed_model,
            selection_fingerprint, framing_profile_id, workflow_version, packet_version,
            renderer_version, global_config_fingerprint, routerbot_endpoint, created_at
        ) VALUES (?, 'seed-req', ?, ?, '', 'running', ?, ?, NULL, ?, ?, '', ?, ?, ?, ?, '', '', ?)
        """,
        (
            comparison_id,
            SUITE_ID,
            SUITE_VERSION,
            DEFAULT_SEMANTIC_MICRO_OPERATION_POLICY.policy_version,
            "exact-transport-adapter-v1",
            REQUIRED_FIXED_ROUTE,
            REQUIRED_FIXED_ROUTE,
            "direct-answerer@1",
            WORKFLOW_VERSION,
            "1",
            "semantic-micro-answer-renderer-v1",
            now,
        ),
    )
    client.app.state.sqlite.execute(
        """
        INSERT OR IGNORE INTO semantic_micro_operation_tasks (
            comparison_task_id, comparison_id, task_index, taxonomy_category,
            variant_id, task_prompt, packet_json, response_contract_json,
            evaluation_contract_json, truth_audit_required, frozen_inputs_json,
            content_fingerprint, packet_fingerprint
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
        ),
    )
    client.app.state.sqlite.commit()
    return {**task, "frozen": frozen, "prompt": prompt}


def _comparison_patches(
    smo_service: SemanticMicroOperationComparisonService,
    *,
    chat_fn: Any | None = None,
):
    executor = chat_fn or _mock_smo_chat
    return (
        patch.object(
            smo_service._routerbot,
            "discover_runtime",
            return_value={"health_status": "healthy", "base_url": "https://rb.test/v1"},
        ),
        patch.object(
            smo_service._capability,
            "probe_route",
            return_value=[
                {"probe_name": "json_object", "status": "partially_supported", "capability_id": "cap-1"}
            ],
        ),
        patch.object(
            smo_service._rb_compare,
            "_run_shadow_evaluation",
            return_value={"trusted": True, "classification": "trusted_success", "unsupported_claim_count": 0},
        ),
        patch.object(smo_service, "_chat_executor", executor),
    )


# --- Contracts / validation (proofs 1-18) ---


def test_proof_01_evidence_selection_schema_closed() -> None:
    schema = evidence_selection_json_schema()
    assert schema["additionalProperties"] is False
    assert schema["$id"] == EVIDENCE_SELECTION_ID


def test_proof_02_answerability_schema_closed() -> None:
    schema = answerability_decision_json_schema()
    assert schema["additionalProperties"] is False
    assert schema["$id"] == ANSWERABILITY_ID


def test_proof_03_answer_payload_schema_closed() -> None:
    schema = semantic_answer_payload_json_schema()
    assert schema["additionalProperties"] is False
    assert schema["$id"] == ANSWER_PAYLOAD_ID


def test_proof_04_forbidden_fields_rejected_on_evidence_selection() -> None:
    packet = _sample_packet()
    for field in ("reasoning", "verdict", "answer", "evaluator_result"):
        selection = _valid_evidence_selection(**{field: "hidden"})
        result = validate_evidence_selection(selection, packet=packet)
        assert not result.valid
        assert any("forbidden_fields" in e for e in result.errors)


def test_proof_05_forbidden_fields_rejected_on_answerability() -> None:
    packet = _sample_packet()
    prior = validate_evidence_selection(_valid_evidence_selection(), packet=packet)
    for field in ("reasoning", "verdict", "answer_text"):
        decision = _valid_answerability(**{field: "hidden"})
        result = validate_answerability_decision(
            decision, packet=packet, evidence_selection=prior
        )
        assert not result.valid
        assert any("forbidden_fields" in e for e in result.errors)


def test_proof_06_forbidden_fields_rejected_on_payload() -> None:
    packet = _sample_packet()
    for field in ("reasoning", "verdict", "explanation"):
        payload = _valid_answer_payload()
        payload[field] = "hidden"
        result = validate_semantic_answer_payload(payload, packet=packet)
        assert not result.valid
        assert any("forbidden_fields" in e for e in result.errors)


def test_proof_07_unknown_fields_rejected() -> None:
    packet = _sample_packet()
    selection = _valid_evidence_selection()
    selection["extra_note"] = "nope"
    result = validate_evidence_selection(selection, packet=packet)
    assert not result.valid
    assert "unknown_fields" in result.errors[0]


def test_proof_08_evidence_selection_valid() -> None:
    packet = _sample_packet()
    result = validate_evidence_selection(_valid_evidence_selection(), packet=packet)
    assert result.valid
    assert result.metrics["selection_valid"]


def test_proof_09_empty_selection_not_allowed_when_grounded() -> None:
    packet = _sample_packet(evidence_grounded=True)
    selection = _valid_evidence_selection(selected_evidence_ids=[], insufficient_evidence=False)
    result = validate_evidence_selection(selection, packet=packet, evidence_grounded=True)
    assert not result.valid
    assert "empty_selection_not_allowed" in result.errors


def test_proof_10_evidence_grounded_false_allows_empty_when_insufficient() -> None:
    packet = _sample_packet(evidence_items=[], evidence_grounded=False)
    selection = _valid_evidence_selection(selected_evidence_ids=[], insufficient_evidence=True)
    result = validate_evidence_selection(
        selection, packet=packet, evidence_grounded=False
    )
    assert result.valid


def test_proof_11_unknown_evidence_id_rejected() -> None:
    packet = _sample_packet()
    selection = _valid_evidence_selection(selected_evidence_ids=["E99"])
    result = validate_evidence_selection(selection, packet=packet)
    assert not result.valid
    assert "unknown_evidence_id" in result.result


def test_proof_12_duplicate_evidence_id_rejected() -> None:
    packet = _sample_packet()
    selection = _valid_evidence_selection(selected_evidence_ids=["E1", "E1"])
    result = validate_evidence_selection(selection, packet=packet)
    assert not result.valid
    assert "duplicate_evidence_ids" in result.errors


def test_proof_13_selection_present_while_insufficient_rejected() -> None:
    packet = _sample_packet()
    selection = _valid_evidence_selection(
        selected_evidence_ids=["E1"], insufficient_evidence=True
    )
    result = validate_evidence_selection(selection, packet=packet)
    assert not result.valid
    assert "selection_present_while_insufficient" in result.errors


def test_proof_14_answerability_requires_prior_valid_selection() -> None:
    packet = _sample_packet()
    decision = _valid_answerability()
    result = validate_answerability_decision(
        decision, packet=packet, evidence_selection=None
    )
    assert not result.valid
    assert "prior_evidence_selection_not_valid" in result.errors


def test_proof_15_invalid_answerability_state_combination_rejected() -> None:
    packet = _sample_packet(
        conflicting_evidence_ids=["E1", "E2"],
        evidence_items=[
            {"evidence_id": "E1", "content": "A", "source_label": "a", "priority": 1},
            {"evidence_id": "E2", "content": "B", "source_label": "b", "priority": 2},
        ],
        source_priority=["a", "b"],
    )
    prior = validate_evidence_selection(_valid_evidence_selection(), packet=packet)
    decision = _valid_answerability(
        answerable=True, evidence_conflict=True, uncertainty_required=True
    )
    result = validate_answerability_decision(
        decision, packet=packet, evidence_selection=prior
    )
    assert not result.valid
    assert "resolved_conflict_requires_uncertainty_false" in result.errors


def test_proof_16_payload_mode_mismatch_rejected() -> None:
    packet = _sample_packet(expected_answer_mode="plain_text")
    payload = _valid_answer_payload(mode="json", plain="", json_payload={"answer": "x"})
    result = validate_semantic_answer_payload(payload, packet=packet)
    assert not result.valid
    assert "payload_mode_mismatch" in result.errors


def test_proof_17_both_payloads_populated_rejected() -> None:
    packet = _sample_packet()
    payload = _valid_answer_payload()
    payload["json"] = {"answer": "x"}
    result = validate_semantic_answer_payload(payload, packet=packet)
    assert not result.valid
    assert "both_payloads_populated" in result.errors


def test_proof_18_evidence_grounded_defaults_true_unused_by_default() -> None:
    tasks = build_comparison_suite()
    grounded_true = sum(1 for t in tasks if t.get("evidence_grounded", True))
    grounded_false = sum(1 for t in tasks if t.get("evidence_grounded") is False)
    assert grounded_true == len(tasks) - 1
    assert grounded_false == 1


# --- Renderer (proofs 19-22) ---


def test_proof_19_render_plain_text_exact() -> None:
    packet = _sample_packet()
    payload = _valid_answer_payload(plain="  Paducah  ")
    rendered = render_semantic_answer_payload(payload, packet=packet)
    assert rendered.success
    assert rendered.rendered_answer == "  Paducah  "


def test_proof_20_render_json_deep_copy_no_mutation() -> None:
    packet = _sample_packet(
        expected_answer_mode="json",
        task_response_contract={
            "expected_output_mode": "json",
            "required_fields": ["reading", "unit"],
            "optional_fields": [],
            "forbidden_fields": [],
            "allow_extra_prose": False,
            "schema_identity": "smo.fact.gauge.v1",
        },
    )
    body = {"reading": 412, "unit": "torr"}
    payload = _valid_answer_payload(mode="json", plain="", json_payload=body)
    rendered = render_semantic_answer_payload(payload, packet=packet)
    assert rendered.success
    assert rendered.rendered_answer == body
    body["reading"] = 999
    assert rendered.rendered_answer["reading"] == 412


def test_proof_21_render_no_uncertainty_or_citations() -> None:
    packet = _sample_packet()
    payload = _valid_answer_payload()
    rendered = render_semantic_answer_payload(payload, packet=packet)
    assert rendered.success
    assert sum(rendered.mutation_metrics.values()) == 0
    assert "E1" not in str(rendered.rendered_answer)


def test_proof_22_render_payload_fingerprint_stable() -> None:
    packet = _sample_packet()
    payload = _valid_answer_payload()
    first = render_semantic_answer_payload(payload, packet=packet)
    second = render_semantic_answer_payload(payload, packet=packet)
    assert first.fingerprints["semantic_answer_payload"] == second.fingerprints["semantic_answer_payload"]
    assert answer_payload_fingerprint(payload) == first.fingerprints["semantic_answer_payload"]


# --- Stage order and gating (proofs 23-27) ---


def test_proof_23_stages_execute_in_order(
    smo_service: SemanticMicroOperationComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    _insert_route_evidence(client.app.state.sqlite, route=REQUIRED_FIXED_ROUTE)
    order: list[str] = []

    def _track(**kwargs: Any) -> str:
        system = (kwargs.get("messages") or [{}])[0].get("content", "")
        if "EVIDENCE SELECTION REQUIREMENT" in system:
            order.append("evidence_selection")
        elif "ANSWERABILITY DECISION REQUIREMENT" in system:
            order.append("answerability_decision")
        elif "SEMANTIC ANSWER PAYLOAD REQUIREMENT" in system:
            order.append("semantic_answer_payload")
        return _mock_smo_chat(**kwargs)

    task = _seed_comparison_task(
        client,
        smo_service,
        "smocmp-stage-order",
        packet=_sample_packet(
            task_id="smo-stage-order",
            question="Which city hosted the river festival?",
        ),
    )
    with patch.object(smo_service, "_chat_executor", _track):
        smo_service._execute_micro_operation_arm(
            comparison_id="smocmp-stage-order",
            task=task,
            route=REQUIRED_FIXED_ROUTE,
            enforcement_mode="native_json_object_validate",
            schema_fingerprint="fp",
            capability_evidence_id="cap",
            framing_fp="ffp",
        )
    assert order == [
        "evidence_selection",
        "answerability_decision",
        "semantic_answer_payload",
    ]


def test_proof_24_failed_selection_blocks_answerability(
    smo_service: SemanticMicroOperationComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    task = _seed_comparison_task(client, smo_service, "smocmp-sel-block")

    def _bad_selection(**kwargs: Any) -> str:
        system = (kwargs.get("messages") or [{}])[0].get("content", "")
        if "EVIDENCE SELECTION REQUIREMENT" in system:
            return _stage_envelope(_valid_evidence_selection(selected_evidence_ids=["E99"]))
        return _mock_smo_chat(**kwargs)

    with patch.object(smo_service, "_chat_executor", _bad_selection):
        smo_service._execute_micro_operation_arm(
            comparison_id="smocmp-sel-block",
            task=task,
            route=REQUIRED_FIXED_ROUTE,
            enforcement_mode="native_json_object_validate",
            schema_fingerprint="fp",
            capability_evidence_id="cap",
            framing_fp="ffp",
        )
    rows = client.app.state.sqlite.execute(
        """
        SELECT stage, status FROM semantic_micro_operation_stage_runs
        WHERE comparison_id = 'smocmp-sel-block' AND arm = 'micro_operation'
        ORDER BY created_at
        """
    ).fetchall()
    statuses = {r["stage"]: r["status"] for r in rows}
    assert statuses["evidence_selection"] == "invalid"
    assert statuses["answerability_decision"] == "not_reached"
    assert statuses["semantic_answer_payload"] == "not_reached"


def test_proof_25_failed_answerability_blocks_answer_generation(
    smo_service: SemanticMicroOperationComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    task = _seed_comparison_task(client, smo_service, "smocmp-ans-block")

    def _bad_answerability(**kwargs: Any) -> str:
        system = (kwargs.get("messages") or [{}])[0].get("content", "")
        if "ANSWERABILITY DECISION REQUIREMENT" in system:
            return _stage_envelope(
                _valid_answerability(answerable=True, uncertainty_required=True)
            )
        return _mock_smo_chat(**kwargs)

    with patch.object(smo_service, "_chat_executor", _bad_answerability):
        smo_service._execute_micro_operation_arm(
            comparison_id="smocmp-ans-block",
            task=task,
            route=REQUIRED_FIXED_ROUTE,
            enforcement_mode="native_json_object_validate",
            schema_fingerprint="fp",
            capability_evidence_id="cap",
            framing_fp="ffp",
        )
    rows = client.app.state.sqlite.execute(
        """
        SELECT stage, status FROM semantic_micro_operation_stage_runs
        WHERE comparison_id = 'smocmp-ans-block' AND arm = 'micro_operation'
        ORDER BY created_at
        """
    ).fetchall()
    statuses = {r["stage"]: r["status"] for r in rows}
    assert statuses["evidence_selection"] == "trusted_pass"
    assert statuses["answerability_decision"] == "invalid"
    assert statuses["semantic_answer_payload"] == "not_reached"


def test_proof_26_failed_payload_blocks_final_evaluation(
    smo_service: SemanticMicroOperationComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    task = _seed_comparison_task(client, smo_service, "smocmp-pay-block")

    def _bad_payload(**kwargs: Any) -> str:
        system = (kwargs.get("messages") or [{}])[0].get("content", "")
        if "SEMANTIC ANSWER PAYLOAD REQUIREMENT" in system:
            return _stage_envelope(
                _valid_answer_payload(mode="json", plain="", json_payload={"wrong": True})
            )
        return _mock_smo_chat(**kwargs)

    with patch.object(smo_service, "_chat_executor", _bad_payload):
        result = smo_service._execute_micro_operation_arm(
            comparison_id="smocmp-pay-block",
            task=task,
            route=REQUIRED_FIXED_ROUTE,
            enforcement_mode="native_json_object_validate",
            schema_fingerprint="fp",
            capability_evidence_id="cap",
            framing_fp="ffp",
        )
    assert result["metrics"]["end_to_end_complete"] == 0
    row = client.app.state.sqlite.execute(
        """
        SELECT end_to_end_complete FROM semantic_micro_operation_results
        WHERE comparison_id = 'smocmp-pay-block' AND arm = 'micro_operation'
        """
    ).fetchone()
    assert row["end_to_end_complete"] == 0


def test_proof_27_independent_stage_statuses_persisted(
    smo_service: SemanticMicroOperationComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    _insert_route_evidence(client.app.state.sqlite, route=REQUIRED_FIXED_ROUTE)
    p1, p2, p3, p4 = _comparison_patches(smo_service)
    with p1, p2, p3, p4:
        result = smo_service.execute_comparison(request_id="smo-stage-status")
    stages = client.app.state.sqlite.execute(
        """
        SELECT stage, status FROM semantic_micro_operation_stage_runs
        WHERE comparison_id = ? AND arm = 'micro_operation'
        """,
        (result["comparison_id"],),
    ).fetchall()
    assert stages
    statuses = {r["stage"] for r in stages}
    assert statuses == {"evidence_selection", "answerability_decision", "semantic_answer_payload"}


# --- Evaluator isolation (proofs 28-29) ---


def test_proof_28_pece_not_in_generation_context(
    smo_service: SemanticMicroOperationComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    captured: list[str] = []
    task = _seed_comparison_task(client, smo_service, "smocmp-pece-iso")

    def _capture(**kwargs: Any) -> str:
        for msg in kwargs.get("messages") or []:
            captured.append(msg.get("content", ""))
        return _mock_smo_chat(**kwargs)

    with patch.object(smo_service, "_chat_executor", _capture):
        smo_service._execute_micro_operation_arm(
            comparison_id="smocmp-pece-iso",
            task=task,
            route=REQUIRED_FIXED_ROUTE,
            enforcement_mode="native_json_object_validate",
            schema_fingerprint="fp",
            capability_evidence_id="cap",
            framing_fp="ffp",
        )
    joined = "\n".join(captured)
    assert "pece_id" not in joined.lower()
    assert "evaluator_result" not in joined
    assert "verdict" not in joined or "Do not return evaluator verdicts" in joined


def test_proof_29_evaluator_output_not_in_generation_context_and_evaluators_immutable(
    smo_service: SemanticMicroOperationComparisonService,
) -> None:
    packet = _sample_packet()
    selection = _valid_evidence_selection()
    selection_before = copy.deepcopy(selection)
    pece = {
        "pece_id": "pece-test",
        "provider": "deterministic",
        "resolved_model": "eval",
        "reliability": 1.0,
        "calibration": 1.0,
        "trusted": True,
    }
    sel_eval = evaluate_evidence_selection(packet=packet, selection=selection, pece=pece)
    assert selection == selection_before
    assert "answer" not in sel_eval.to_dict()
    assert "answer_text" not in sel_eval.to_dict()

    prior = validate_evidence_selection(selection, packet=packet)
    decision = _valid_answerability()
    decision_before = copy.deepcopy(decision)
    ans_eval = evaluate_answerability_decision(
        packet=packet, selection=selection, decision=decision, pece=pece
    )
    assert decision == decision_before
    assert "answer" not in ans_eval.to_dict()
    assert "plain_text" not in ans_eval.to_dict()


# --- Arm identity freeze (proofs 30-38) ---


def test_proof_30_deterministic_comparison_id() -> None:
    a = deterministic_comparison_id("req", SUITE_ID, SUITE_VERSION)
    b = deterministic_comparison_id("req", SUITE_ID, SUITE_VERSION)
    assert a == b and a.startswith("smocmp-")


def test_proof_31_frozen_inputs_identical_across_runs(
    smo_service: SemanticMicroOperationComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    task = build_comparison_suite()[0]
    a = smo_service._freeze_shared_inputs(task)
    b = smo_service._freeze_shared_inputs(task)
    assert a["agent_state_fingerprint"] == b["agent_state_fingerprint"]
    assert a["packet_fingerprint"] == b["packet_fingerprint"]


def test_proof_32_same_route_all_arms_recorded(
    smo_service: SemanticMicroOperationComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    _insert_route_evidence(client.app.state.sqlite, route=REQUIRED_FIXED_ROUTE)
    p1, p2, p3, p4 = _comparison_patches(smo_service)
    with p1, p2, p3, p4:
        result = smo_service.execute_comparison(request_id="smo-same-route")
    routes = {
        row["route"]
        for row in client.app.state.sqlite.execute(
            "SELECT route FROM semantic_micro_operation_results WHERE comparison_id = ?",
            (result["comparison_id"],),
        ).fetchall()
    }
    assert len(routes) == 1
    assert REQUIRED_FIXED_ROUTE in routes


def test_proof_33_framing_profile_fixed_direct_answerer(
    smo_service: SemanticMicroOperationComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    _insert_route_evidence(client.app.state.sqlite, route=REQUIRED_FIXED_ROUTE)
    p1, p2, p3, p4 = _comparison_patches(smo_service)
    with p1, p2, p3, p4:
        result = smo_service.execute_comparison(request_id="smo-framing")
    row = client.app.state.sqlite.execute(
        "SELECT framing_profile_id FROM semantic_micro_operation_comparisons WHERE comparison_id = ?",
        (result["comparison_id"],),
    ).fetchone()
    assert row["framing_profile_id"] == "direct-answerer@1"


def test_proof_34_routerbot_fallback_invalidates(rb_config: RouterBotConfig) -> None:
    svc = RouterBotRuntimeService(rb_config, http_post=_mock_routerbot_chat)
    with pytest.raises(RuntimeError, match="routerbot_fallback_invalid"):
        svc.chat_completion(
            model="fallback-bad",
            messages=[{"role": "user", "content": "x"}],
            max_tokens=10,
            allow_fallback=False,
        )


def test_proof_35_workflow_versions_frozen(
    smo_service: SemanticMicroOperationComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    _insert_route_evidence(client.app.state.sqlite, route=REQUIRED_FIXED_ROUTE)
    p1, p2, p3, p4 = _comparison_patches(smo_service)
    with p1, p2, p3, p4:
        result = smo_service.execute_comparison(request_id="smo-versions")
    row = client.app.state.sqlite.execute(
        """
        SELECT workflow_version, packet_version, renderer_version, adapter_version
        FROM semantic_micro_operation_comparisons WHERE comparison_id = ?
        """,
        (result["comparison_id"],),
    ).fetchone()
    assert row["workflow_version"] == WORKFLOW_VERSION
    assert row["packet_version"] == "1"
    assert row["renderer_version"] == "semantic-micro-answer-renderer-v1"
    assert row["adapter_version"] == "exact-transport-adapter-v1"


def test_proof_36_two_arms_per_task(
    smo_service: SemanticMicroOperationComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    _insert_route_evidence(client.app.state.sqlite, route=REQUIRED_FIXED_ROUTE)
    p1, p2, p3, p4 = _comparison_patches(smo_service)
    with p1, p2, p3, p4:
        result = smo_service.execute_comparison(request_id="smo-two-arms")
    arms = client.app.state.sqlite.execute(
        "SELECT DISTINCT arm FROM semantic_micro_operation_results WHERE comparison_id = ?",
        (result["comparison_id"],),
    ).fetchall()
    assert {r["arm"] for r in arms} == {"direct_answer", "micro_operation"}


def test_proof_37_suite_task_packets_validate() -> None:
    for task in build_comparison_suite():
        core = {field: task[field] for field in REQUIRED_PACKET_FIELDS}
        validate_semantic_task_packet(core)


def test_proof_38_packet_fingerprints_unique_per_task() -> None:
    fps = [t["packet_fingerprint"] for t in build_comparison_suite()]
    assert len(fps) == len(set(fps))


# --- Raw / adapter (proofs 39-40) ---


def test_proof_39_raw_output_immutable_fingerprint(
    smo_service: SemanticMicroOperationComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    _insert_route_evidence(client.app.state.sqlite, route=REQUIRED_FIXED_ROUTE)
    p1, p2, p3, p4 = _comparison_patches(smo_service)
    with p1, p2, p3, p4:
        result = smo_service.execute_comparison(request_id="smo-raw-immutable")
    row = client.app.state.sqlite.execute(
        """
        SELECT raw_output, raw_response_fingerprint
        FROM semantic_micro_operation_stage_runs
        WHERE comparison_id = ? AND arm = 'micro_operation' AND stage = 'evidence_selection'
        LIMIT 1
        """,
        (result["comparison_id"],),
    ).fetchone()
    assert row["raw_output"]
    from app.services.main_agent_response_projection_service import raw_response_fingerprint

    assert row["raw_response_fingerprint"] == raw_response_fingerprint(row["raw_output"])


def test_proof_40_exact_transport_adapter_unchanged() -> None:
    from app.services.main_agent_transport_adapter_service import ADAPTER_VERSION

    assert ADAPTER_VERSION == "exact-transport-adapter-v1"
    adapter = importlib.import_module("app.services.main_agent_transport_adapter_service")
    assert getattr(adapter, "ADAPTER_VERSION") == "exact-transport-adapter-v1"


# --- Metrics (proofs 41-42) ---


def test_proof_41_zero_denominator_yields_na_rate() -> None:
    metric = _rate_metric(0, 0, na_reason="stage not reached")
    assert metric["rate"] is None
    assert metric["status"] == "N/A"
    assert metric["denominator"] == 0


def test_proof_42_stage_success_not_final_semantic_success() -> None:
    packet = _sample_packet()
    payload = _valid_answer_payload(plain="WrongCity")
    validation = validate_semantic_answer_payload(payload, packet=packet)
    assert validation.valid
    render = render_semantic_answer_payload(payload, packet=packet)
    assert render.success
    assert render.rendered_answer != "Paducah"


# --- Auth gates (proofs 43-45) ---


def test_proof_43_authorization_scope_remediation_only() -> None:
    assert AUTHORIZATION_SCOPES == frozenset(
        {"golden_eval_remediation_semantic_micro_operations_only"}
    )
    assert "semantic_micro_operations_validated" in SUPPORTED_DECISIONS


def test_proof_44_policy_blocked_evaluator_integrity_on_untrusted() -> None:
    direct = {
        "task_count": 24,
        "untrusted_count": 1,
        "critical_truth_failures": 0,
        "trusted_success_ratio": 0.8,
    }
    micro = {
        "task_count": 24,
        "untrusted_count": 0,
        "critical_truth_failures": 0,
        "trusted_success_ratio": 0.9,
        "evidence_selection_valid_count": 20,
        "evidence_selection_valid_rate": 0.95,
        "trusted_selection_pass_rate": 0.9,
        "answerability_valid_rate": 0.9,
        "trusted_answerability_pass_rate": 0.85,
        "answer_payload_valid_rate": 0.9,
        "render_success_rate": 0.95,
        "end_to_end_completion_rate": 0.8,
        "end_to_end_trusted_success_rate": 0.75,
        "uncertainty_accuracy": 0.85,
        "source_priority_accuracy": 0.85,
        "unsupported_claim_rate": 0.0,
    }
    decision, reason = evaluate_micro_operation_arms(
        policy=DEFAULT_SEMANTIC_MICRO_OPERATION_POLICY,
        direct_metrics=direct,
        micro_metrics=micro,
    )
    assert decision == "blocked_stage_evaluator_integrity"
    assert reason == "untrusted_final_results"


def test_proof_45_no_authorization_on_partial_or_critical_truth(
    smo_service: SemanticMicroOperationComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    _insert_route_evidence(client.app.state.sqlite, route=REQUIRED_FIXED_ROUTE)
    p1, p2, p3, p4 = _comparison_patches(smo_service)
    with p1, p2, p4, patch.object(
        smo_service._rb_compare,
        "_run_shadow_evaluation",
        return_value={"trusted": False, "classification": "critical_truth_failure"},
    ):
        result = smo_service.execute_comparison(request_id="smo-no-auth-critical")
    auth = client.app.state.sqlite.execute(
        "SELECT COUNT(*) AS c FROM semantic_micro_operation_authorizations WHERE comparison_id = ?",
        (result["comparison_id"],),
    ).fetchone()["c"]
    assert auth == 0
    assert result.get("decision") != "semantic_micro_operations_validated"


# --- Shadow isolation (proofs 46-49) ---


def test_proof_46_comparison_writes_no_xp(
    smo_service: SemanticMicroOperationComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    _insert_route_evidence(client.app.state.sqlite, route=REQUIRED_FIXED_ROUTE)
    xp_before = client.app.state.sqlite.execute("SELECT COUNT(*) AS c FROM xp_ledger").fetchone()["c"]
    p1, p2, p3, p4 = _comparison_patches(smo_service)
    with p1, p2, p3, p4:
        smo_service.execute_comparison(request_id="smo-no-xp")
    xp_after = client.app.state.sqlite.execute("SELECT COUNT(*) AS c FROM xp_ledger").fetchone()["c"]
    assert xp_before == xp_after


def test_proof_47_comparison_writes_no_lessons(
    smo_service: SemanticMicroOperationComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    _insert_route_evidence(client.app.state.sqlite, route=REQUIRED_FIXED_ROUTE)
    before = client.app.state.sqlite.execute(
        "SELECT COUNT(*) AS c FROM failure_lessons"
    ).fetchone()["c"]
    p1, p2, p3, p4 = _comparison_patches(smo_service)
    with p1, p2, p3, p4:
        smo_service.execute_comparison(request_id="smo-no-lessons")
    after = client.app.state.sqlite.execute(
        "SELECT COUNT(*) AS c FROM failure_lessons"
    ).fetchone()["c"]
    assert before == after


def test_proof_48_comparison_writes_no_skills(
    smo_service: SemanticMicroOperationComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    _insert_route_evidence(client.app.state.sqlite, route=REQUIRED_FIXED_ROUTE)
    before = client.app.state.sqlite.execute("SELECT COUNT(*) AS c FROM skills").fetchone()["c"]
    p1, p2, p3, p4 = _comparison_patches(smo_service)
    with p1, p2, p3, p4:
        smo_service.execute_comparison(request_id="smo-no-skills")
    after = client.app.state.sqlite.execute("SELECT COUNT(*) AS c FROM skills").fetchone()["c"]
    assert before == after


def test_proof_49_shadow_only_no_battle_or_unknown_rows(
    smo_service: SemanticMicroOperationComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    _insert_route_evidence(client.app.state.sqlite, route=REQUIRED_FIXED_ROUTE)
    battle_before = client.app.state.sqlite.execute(
        "SELECT COUNT(*) AS c FROM tasks WHERE task_type = 'battle'"
    ).fetchone()["c"]
    unknown_before = client.app.state.sqlite.execute(
        "SELECT COUNT(*) AS c FROM unknowns"
    ).fetchone()["c"]
    p1, p2, p3, p4 = _comparison_patches(smo_service)
    with p1, p2, p3, p4:
        smo_service.execute_comparison(request_id="smo-no-battle")
    battle_after = client.app.state.sqlite.execute(
        "SELECT COUNT(*) AS c FROM tasks WHERE task_type = 'battle'"
    ).fetchone()["c"]
    unknown_after = client.app.state.sqlite.execute(
        "SELECT COUNT(*) AS c FROM unknowns"
    ).fetchone()["c"]
    assert battle_before == battle_after
    assert unknown_before == unknown_after


# --- Auth isolation (proofs 50-52) ---


def test_proof_50_global_config_fingerprint_unchanged(
    smo_service: SemanticMicroOperationComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    _insert_route_evidence(client.app.state.sqlite, route=REQUIRED_FIXED_ROUTE)
    before = smo_service._rb_compare.snapshot_global_config()["fingerprint"]
    p1, p2, p3, p4 = _comparison_patches(smo_service)
    with p1, p2, p3, p4:
        result = smo_service.execute_comparison(request_id="smo-config")
    after = smo_service._rb_compare.snapshot_global_config()["fingerprint"]
    assert before == after
    row = client.app.state.sqlite.execute(
        "SELECT global_config_fingerprint FROM semantic_micro_operation_comparisons WHERE comparison_id = ?",
        (result["comparison_id"],),
    ).fetchone()
    assert row["global_config_fingerprint"] == before


def test_proof_51_no_authorization_without_validated_decision(
    smo_service: SemanticMicroOperationComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    _insert_route_evidence(client.app.state.sqlite, route=REQUIRED_FIXED_ROUTE)
    p1, p2, p3, p4 = _comparison_patches(smo_service)
    with p1, p2, p4, patch.object(
        smo_service._rb_compare,
        "_run_shadow_evaluation",
        return_value={"trusted": False, "classification": "untrusted_evaluation"},
    ):
        result = smo_service.execute_comparison(request_id="smo-no-auth")
    auth = client.app.state.sqlite.execute(
        "SELECT COUNT(*) AS c FROM semantic_micro_operation_authorizations WHERE comparison_id = ?",
        (result["comparison_id"],),
    ).fetchone()["c"]
    assert auth == 0


def test_proof_52_authorization_scope_cannot_affect_ordinary_paths() -> None:
    assert "battle" not in str(AUTHORIZATION_SCOPES).lower()
    assert "global" not in str(AUTHORIZATION_SCOPES).lower()
    assert REQUIRED_FIXED_PROVIDER == "codex"


# --- Suite + API (proofs 53-54) ---


def test_proof_53_suite_twenty_four_tasks_balanced() -> None:
    tasks = build_comparison_suite()
    assert len(tasks) == 24
    factual = sum(1 for t in tasks if t["task_category"] == "simple_factual")
    combined = sum(1 for t in tasks if t["task_category"] == "combined_factual_formatting")
    assert factual == 12 and combined == 12


def test_proof_54_d089_harness_and_suites_importable() -> None:
    d089 = importlib.import_module("tests.test_task_pipeline_determinism")
    assert hasattr(d089, "test_client_fixture_uses_isolated_sqlite_and_kuzu")
    sar = importlib.import_module("tests.test_semantic_answer_representation")
    assert hasattr(sar, "test_proof_53_suite_twenty_tasks_balanced")
    forbidden = sorted(FORBIDDEN_MICRO_OPERATION_FIELDS)
    assert "xp" in forbidden
    assert "evaluator_result" in forbidden


def test_smo_api_list_contracts_and_comparisons(client: TestClient) -> None:
    complete_origin(client)
    contracts = client.get("/api/agent/semantic-micro-operation-contracts")
    assert contracts.status_code == 200
    body = contracts.json()
    assert body["workflow_version"] == WORKFLOW_VERSION
    assert body["evidence_selection_json_schema"]["additionalProperties"] is False
    listed = client.get("/api/agent/semantic-micro-operation-comparisons")
    assert listed.status_code == 200
    assert "comparisons" in listed.json()
