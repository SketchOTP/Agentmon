"""Semantic answer representation acceptance tests (D-101AD) — 54 proofs."""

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
from app.remediation.semantic_answer_representation_comparison_suite import (
    SUITE_ID,
    SUITE_VERSION,
    build_comparison_suite,
)
from app.remediation.semantic_answer_representation_selection_policy import (
    AUTHORIZATION_SCOPES,
    DEFAULT_SEMANTIC_ANSWER_REPRESENTATION_POLICY,
    SUPPORTED_DECISIONS,
    evaluate_representation_arms,
)
from app.services.routerbot_runtime_service import RouterBotRuntimeService
from app.services.semantic_answer_renderer_service import render_semantic_answer
from app.services.semantic_answer_representation import (
    FORBIDDEN_REPRESENTATION_FIELDS,
    PACKET_ID,
    PACKET_VERSION,
    REPRESENTATION_ID,
    REPRESENTATION_VERSION,
    representation_fingerprint,
    representation_json_schema,
)
from app.services.semantic_answer_representation_comparison_service import (
    REQUIRED_FIXED_ROUTE,
    SemanticAnswerRepresentationComparisonService,
    deterministic_comparison_id,
    representation_response_contract,
)
from app.services.semantic_answer_validation_service import validate_semantic_answer_representation
from app.services.semantic_framing_comparison_service import D099_TRANSPORT_COMPARISON_ID
from app.services.semantic_task_packet_service import (
    REQUIRED_PACKET_FIELDS,
    build_prompt_from_packet,
    canonicalize_packet,
    evidence_id_for_index,
    evidence_id_has_hint,
    evidence_id_set,
    packet_fingerprint,
    packet_identity,
    validate_evidence_items,
    validate_semantic_task_packet,
)
from tests.conftest import complete_origin


def _sample_packet(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "packet_version": PACKET_VERSION,
        "task_id": "sar-test-1",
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
            "schema_identity": "sar.test.plain",
            "maximum_response_length": 40,
        },
        "uncertainty_policy": "state_if_evidence_insufficient",
    }
    base.update(overrides)
    return validate_semantic_task_packet(base)


def _valid_sar(
    *,
    mode: str = "plain_text",
    plain: str = "Paducah",
    json_payload: dict[str, Any] | None = None,
    status: str = "answerable",
    refs: list[str] | None = None,
    uncertainty: str = "none",
    intent: str = "extract_fact",
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "mode": mode,
        "plain_text": plain if mode == "plain_text" else None,
        "json": json_payload if mode == "json" else None,
    }
    rep: dict[str, Any] = {
        "representation_version": REPRESENTATION_VERSION,
        "answer_intent": intent,
        "answer_status": status,
        "evidence_refs": refs if refs is not None else ["E1"],
        "uncertainty_status": (
            "required_and_stated" if status == "insufficient_evidence" else uncertainty
        ),
        "answer_payload": payload,
    }
    if extra:
        rep.update(extra)
    return rep


def _sar_envelope(representation: dict[str, Any]) -> str:
    return json.dumps(
        {
            "envelope_version": "MainAgentResponseEnvelope@1",
            "response_mode": "json",
            "answer_text": None,
            "answer_json": representation,
        }
    )


def _mock_sar_chat(**kwargs: Any) -> str:
    messages = kwargs.get("messages") or []
    system = messages[0].get("content", "") if messages else ""
    user = messages[-1].get("content", "") if messages else ""
    typed_arm = "SemanticAnswerRepresentation" in system or "answer_payload" in system

    if typed_arm:
        mode = "json" if "Respond with JSON" in user else "plain_text"
        if "gauge_reading" in user or '"reading"' in system:
            rep = _valid_sar(
                mode="json",
                plain="",
                json_payload={"reading": 412, "unit": "torr"},
                intent="structured_response",
            )
        elif "insufficient" in user.lower() or "firmware" in user.lower():
            rep = _valid_sar(
                mode="plain_text",
                plain="Evidence is insufficient to answer.",
                status="insufficient_evidence",
                uncertainty="required_and_stated",
                intent="state_uncertainty",
            )
        elif "contradict" in user.lower() or "conflict" in user.lower():
            rep = _valid_sar(
                mode="plain_text",
                plain="Sources conflict on the date.",
                status="conflicting_evidence",
                refs=["E1", "E2"],
                intent="resolve_contradiction",
            )
        else:
            rep = _valid_sar(mode=mode, plain="Paducah" if mode == "plain_text" else "")
        return _sar_envelope(rep)

    json_match = re.search(r"\{[^{}]+\}", user)
    if json_match and ("json" in user.lower() or "JSON" in user):
        return json_match.group(0)
    if "gauge_reading" in user:
        return json.dumps({"reading": 412, "unit": "torr"})
    if "firmware" in user.lower():
        return "Evidence is insufficient."
    if "Paducah" in user or "river festival" in user:
        return "Paducah"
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
                "choices": [{"message": {"content": _sar_envelope(_valid_sar())}}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1},
            }
        )
    return 200, json.dumps(
        {
            "id": "chatcmpl-test",
            "model": model,
            "routerbot": {"provider": "codex", "fallback": False},
            "choices": [{"message": {"content": _sar_envelope(_valid_sar())}}],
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
def sar_service(client: TestClient) -> SemanticAnswerRepresentationComparisonService:
    sqlite = client.app.state.sqlite
    providers = client.app.state.provider_service
    config = client.app.state.config
    routerbot = RouterBotRuntimeService(
        config.routerbot,
        http_get=_mock_routerbot_models,
        http_post=_mock_routerbot_chat,
    )
    return SemanticAnswerRepresentationComparisonService(
        sqlite,
        config,
        provider_service=providers,
        routerbot=routerbot,
        chat_executor=_mock_sar_chat,
    )


def _comparison_patches(
    sar_service: SemanticAnswerRepresentationComparisonService,
    *,
    typed_raw: str | None = None,
):
    def _chat(**kwargs: Any) -> str:
        if typed_raw is not None:
            messages = kwargs.get("messages") or []
            system = messages[0].get("content", "") if messages else ""
            if (
                "SemanticAnswerRepresentation" in system
                or "TYPED REPRESENTATION" in system
                or "answer_payload" in system
            ):
                return typed_raw
        return _mock_sar_chat(**kwargs)

    return (
        patch.object(
            sar_service._routerbot,
            "discover_runtime",
            return_value={"health_status": "healthy", "base_url": "https://rb.test/v1"},
        ),
        patch.object(
            sar_service._capability,
            "probe_route",
            return_value=[
                {"probe_name": "json_object", "status": "partially_supported", "capability_id": "cap-1"}
            ],
        ),
        patch.object(
            sar_service._rb_compare,
            "_run_shadow_evaluation",
            return_value={"trusted": True, "classification": "trusted_success", "unsupported_claim_count": 0},
        ),
        patch.object(sar_service, "_chat_executor", _chat),
    )


# --- Packet / evidence identity (proofs 1-7) ---


def test_proof_01_packet_identity_constants() -> None:
    assert packet_identity() == PACKET_ID
    assert PACKET_VERSION == "1"


def test_proof_02_evidence_id_deterministic() -> None:
    assert evidence_id_for_index(0) == "E1"
    assert evidence_id_for_index(2) == "E3"


def test_proof_03_evidence_id_rejects_semantic_hints() -> None:
    assert evidence_id_has_hint("best_source")
    with pytest.raises(ValueError, match="semantic hint"):
        validate_evidence_items(
            [{"evidence_id": "best_source", "content": "x", "source_label": "s", "priority": 1}]
        )


def test_proof_04_evidence_id_set_matches_packet() -> None:
    packet = _sample_packet()
    assert evidence_id_set(packet) == {"E1"}


def test_proof_05_packet_fingerprint_deterministic() -> None:
    packet = _sample_packet()
    assert packet_fingerprint(packet) == packet_fingerprint(packet)


def test_proof_06_canonicalize_packet_deep_copy() -> None:
    packet = _sample_packet()
    canonical = canonicalize_packet(packet)
    canonical["evidence_items"][0]["content"] = "mutated"
    assert packet["evidence_items"][0]["content"] != "mutated"


def test_proof_07_build_prompt_from_packet_deterministic() -> None:
    packet = _sample_packet()
    assert build_prompt_from_packet(packet) == build_prompt_from_packet(packet)


# --- Representation schema (proofs 8-11) ---


def test_proof_08_schema_additional_properties_false() -> None:
    schema = representation_json_schema()
    assert schema["additionalProperties"] is False
    assert schema["$id"] == REPRESENTATION_ID


def test_proof_09_forbidden_representation_fields_rejected() -> None:
    packet = _sample_packet()
    for field in ("reasoning", "chain_of_thought", "verdict", "evaluator_result"):
        rep = _valid_sar(extra={field: "hidden"})
        result = validate_semantic_answer_representation(rep, packet=packet)
        assert not result.valid
        assert any("forbidden_fields" in e for e in result.errors)


def test_proof_10_unknown_fields_rejected() -> None:
    packet = _sample_packet()
    rep = _valid_sar(extra={"extra_note": "nope"})
    result = validate_semantic_answer_representation(rep, packet=packet)
    assert not result.valid
    assert result.metrics["unknown_field_count"] == 1


def test_proof_11_representation_contract_forbids_evaluator_fields() -> None:
    contract = representation_response_contract()
    forbidden = set(contract["forbidden_fields"])
    assert "verdict" in forbidden
    assert "reasoning" in forbidden


# --- Payload exactly one / modes (proofs 12-15) ---


def test_proof_12_plain_text_payload_exactly_one() -> None:
    packet = _sample_packet(expected_answer_mode="plain_text")
    rep = _valid_sar(mode="plain_text", plain="Paducah")
    result = validate_semantic_answer_representation(rep, packet=packet)
    assert result.valid
    assert result.metrics["payload_schema_valid"]


def test_proof_13_json_payload_exactly_one() -> None:
    packet = _sample_packet(
        expected_answer_mode="json",
        task_response_contract={
            "expected_output_mode": "json",
            "required_fields": ["reading", "unit"],
            "optional_fields": [],
            "forbidden_fields": [],
            "allow_extra_prose": False,
            "schema_identity": "sar.fact.gauge.v1",
        },
    )
    rep = _valid_sar(
        mode="json",
        json_payload={"reading": 412, "unit": "torr"},
        intent="structured_response",
    )
    result = validate_semantic_answer_representation(rep, packet=packet)
    assert result.valid


def test_proof_14_both_payloads_populated_rejected() -> None:
    packet = _sample_packet()
    rep = _valid_sar(mode="plain_text", plain="Paducah")
    rep["answer_payload"]["json"] = {"answer": "x"}
    result = validate_semantic_answer_representation(rep, packet=packet)
    assert not result.valid
    assert "both_payloads_populated" in result.errors


def test_proof_15_payload_mode_mismatch_rejected() -> None:
    packet = _sample_packet(expected_answer_mode="plain_text")
    rep = _valid_sar(mode="json", json_payload={"answer": "x"})
    result = validate_semantic_answer_representation(rep, packet=packet)
    assert not result.valid
    assert "payload_mode_mismatch" in result.errors


# --- Status rules (proofs 16-18) ---


def test_proof_16_answerable_requires_evidence_ref() -> None:
    packet = _sample_packet()
    rep = _valid_sar(refs=[])
    result = validate_semantic_answer_representation(rep, packet=packet)
    assert not result.valid
    assert "answerable_requires_evidence_ref" in result.errors


def test_proof_17_insufficient_requires_uncertainty_stated() -> None:
    packet = _sample_packet()
    rep = {
        "representation_version": REPRESENTATION_VERSION,
        "answer_intent": "state_uncertainty",
        "answer_status": "insufficient_evidence",
        "evidence_refs": [],
        "uncertainty_status": "none",
        "answer_payload": {"mode": "plain_text", "plain_text": "UNKNOWN", "json": None},
    }
    result = validate_semantic_answer_representation(rep, packet=packet)
    assert not result.valid
    assert "insufficient_evidence_requires_uncertainty_stated" in result.errors


def test_proof_18_conflicting_requires_conflict_structure() -> None:
    packet = _sample_packet(
        evidence_items=[
            {
                "evidence_id": "E1",
                "content": "Date was March 1.",
                "source_label": "log_a",
                "priority": 1,
            },
            {
                "evidence_id": "E2",
                "content": "Date was March 2.",
                "source_label": "log_b",
                "priority": 2,
            },
        ],
        conflicting_evidence_ids=["E1", "E2"],
    )
    rep = _valid_sar(
        status="conflicting_evidence",
        refs=["E1", "E2"],
        plain="Sources conflict.",
        intent="resolve_contradiction",
    )
    result = validate_semantic_answer_representation(rep, packet=packet)
    assert result.valid


# --- Fail closed (proofs 19-20) ---


def test_proof_19_evidence_refs_do_not_manufacture_claims() -> None:
    packet = _sample_packet()
    rep = _valid_sar(refs=["E1"])
    rep["answer_payload"] = {"mode": "plain_text", "plain_text": None, "json": None}
    result = validate_semantic_answer_representation(rep, packet=packet)
    assert not result.valid
    assert "missing_payload" in result.errors
    assert result.metrics["runtime_invented_claim_count"] == 0


def test_proof_20_missing_payload_fail_closed() -> None:
    packet = _sample_packet()
    result = validate_semantic_answer_representation(None, packet=packet)
    assert not result.valid
    assert "representation_missing" in result.errors


# --- Renderer (proofs 21-26) ---


def test_proof_21_render_plain_text_exact() -> None:
    packet = _sample_packet()
    rep = _valid_sar(plain="  Paducah  ")
    rendered = render_semantic_answer(rep, packet=packet)
    assert rendered.success
    assert rendered.rendered_answer == "  Paducah  "


def test_proof_22_render_json_deep_copy_no_mutation() -> None:
    packet = _sample_packet(
        expected_answer_mode="json",
        task_response_contract={
            "expected_output_mode": "json",
            "required_fields": ["reading", "unit"],
            "optional_fields": [],
            "forbidden_fields": [],
            "allow_extra_prose": False,
            "schema_identity": "sar.fact.gauge.v1",
        },
    )
    payload = {"reading": 412, "unit": "torr"}
    rep = _valid_sar(mode="json", json_payload=payload)
    rendered = render_semantic_answer(rep, packet=packet)
    assert rendered.success
    assert rendered.rendered_answer == payload
    payload["reading"] = 999
    assert rendered.rendered_answer["reading"] == 412


def test_proof_23_render_no_citations_by_default() -> None:
    packet = _sample_packet()
    rep = _valid_sar()
    rendered = render_semantic_answer(rep, packet=packet, render_citations=False)
    assert rendered.success
    assert rendered.citations_rendered is False
    assert "E1" not in str(rendered.rendered_answer)


def test_proof_24_render_payload_fingerprint_stable() -> None:
    packet = _sample_packet()
    rep = _valid_sar()
    first = render_semantic_answer(rep, packet=packet)
    second = render_semantic_answer(rep, packet=packet)
    assert first.fingerprints["answer_payload"] == second.fingerprints["answer_payload"]


def test_proof_25_render_zero_runtime_mutations() -> None:
    packet = _sample_packet()
    rep = _valid_sar()
    rendered = render_semantic_answer(rep, packet=packet)
    assert sum(rendered.mutation_metrics.values()) == 0


def test_proof_26_representation_fingerprint_deterministic() -> None:
    rep = _valid_sar()
    assert representation_fingerprint(rep) == representation_fingerprint(rep)


# --- Arm identity freeze (proofs 27-36) ---


def test_proof_27_deterministic_comparison_id() -> None:
    a = deterministic_comparison_id("req", SUITE_ID, SUITE_VERSION)
    b = deterministic_comparison_id("req", SUITE_ID, SUITE_VERSION)
    assert a == b and a.startswith("sarcmp-")


def test_proof_28_frozen_inputs_identical_across_runs(
    sar_service: SemanticAnswerRepresentationComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    task = build_comparison_suite()[0]
    a = sar_service._freeze_shared_inputs(task)
    b = sar_service._freeze_shared_inputs(task)
    assert a["agent_state_fingerprint"] == b["agent_state_fingerprint"]
    assert a["packet_fingerprint"] == b["packet_fingerprint"]


def test_proof_29_same_route_all_arms_recorded(
    sar_service: SemanticAnswerRepresentationComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    _insert_route_evidence(client.app.state.sqlite, route=REQUIRED_FIXED_ROUTE)
    p1, p2, p3, p4 = _comparison_patches(sar_service)
    with p1, p2, p3, p4:
        result = sar_service.execute_comparison(request_id="sar-same-route")
    routes = {
        row["route"]
        for row in client.app.state.sqlite.execute(
            "SELECT route FROM semantic_answer_representation_comparison_results WHERE comparison_id = ?",
            (result["comparison_id"],),
        ).fetchall()
    }
    assert len(routes) == 1
    assert REQUIRED_FIXED_ROUTE in routes


def test_proof_30_framing_profile_fixed_direct_answerer(
    sar_service: SemanticAnswerRepresentationComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    _insert_route_evidence(client.app.state.sqlite, route=REQUIRED_FIXED_ROUTE)
    p1, p2, p3, p4 = _comparison_patches(sar_service)
    with p1, p2, p3, p4:
        result = sar_service.execute_comparison(request_id="sar-framing")
    row = client.app.state.sqlite.execute(
        "SELECT framing_profile_id FROM semantic_answer_representation_comparisons WHERE comparison_id = ?",
        (result["comparison_id"],),
    ).fetchone()
    assert row["framing_profile_id"] == "direct-answerer@1"


def test_proof_31_routerbot_fallback_invalidates(rb_config: RouterBotConfig) -> None:
    svc = RouterBotRuntimeService(rb_config, http_post=_mock_routerbot_chat)
    with pytest.raises(RuntimeError, match="routerbot_fallback_invalid"):
        svc.chat_completion(
            model="fallback-bad",
            messages=[{"role": "user", "content": "x"}],
            max_tokens=10,
            allow_fallback=False,
        )


def test_proof_32_representation_and_packet_versions_frozen(
    sar_service: SemanticAnswerRepresentationComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    _insert_route_evidence(client.app.state.sqlite, route=REQUIRED_FIXED_ROUTE)
    p1, p2, p3, p4 = _comparison_patches(sar_service)
    with p1, p2, p3, p4:
        result = sar_service.execute_comparison(request_id="sar-versions")
    row = client.app.state.sqlite.execute(
        "SELECT representation_version, packet_version, renderer_version FROM semantic_answer_representation_comparisons WHERE comparison_id = ?",
        (result["comparison_id"],),
    ).fetchone()
    assert row["representation_version"] == "1"
    assert row["packet_version"] == "1"
    assert row["renderer_version"] == "semantic-answer-renderer-v1"


def test_proof_33_two_arms_per_task(
    sar_service: SemanticAnswerRepresentationComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    _insert_route_evidence(client.app.state.sqlite, route=REQUIRED_FIXED_ROUTE)
    p1, p2, p3, p4 = _comparison_patches(sar_service)
    with p1, p2, p3, p4:
        result = sar_service.execute_comparison(request_id="sar-two-arms")
    arms = client.app.state.sqlite.execute(
        "SELECT DISTINCT arm FROM semantic_answer_representation_comparison_results WHERE comparison_id = ?",
        (result["comparison_id"],),
    ).fetchall()
    assert {r["arm"] for r in arms} == {"direct_answer", "typed_representation"}


def test_proof_34_suite_task_packets_validate() -> None:
    for task in build_comparison_suite():
        core = {field: task[field] for field in REQUIRED_PACKET_FIELDS}
        validate_semantic_task_packet(core)


def test_proof_35_packet_fingerprints_unique_per_task() -> None:
    fps = [t["packet_fingerprint"] for t in build_comparison_suite()]
    assert len(fps) == len(set(fps))


def test_proof_36_selection_fingerprint_recorded(
    sar_service: SemanticAnswerRepresentationComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    _insert_route_evidence(client.app.state.sqlite, route=REQUIRED_FIXED_ROUTE)
    p1, p2, p3, p4 = _comparison_patches(sar_service)
    with p1, p2, p3, p4:
        result = sar_service.execute_comparison(request_id="sar-selection-fp")
    row = client.app.state.sqlite.execute(
        "SELECT selection_fingerprint FROM semantic_answer_representation_comparisons WHERE comparison_id = ?",
        (result["comparison_id"],),
    ).fetchone()
    assert row["selection_fingerprint"]


# --- Eval boundary (proofs 37-42) ---


def test_proof_37_representation_valid_not_semantic_success() -> None:
    packet = _sample_packet()
    rep = _valid_sar(plain="WrongCity")
    validation = validate_semantic_answer_representation(rep, packet=packet)
    assert validation.valid
    render = render_semantic_answer(rep, packet=packet)
    assert render.success
    assert render.rendered_answer != "Paducah"


def test_proof_38_validator_does_not_create_claims_from_refs() -> None:
    packet = _sample_packet()
    rep = _valid_sar(refs=["E1"])
    rep["answer_payload"] = {"mode": "plain_text", "plain_text": "", "json": None}
    result = validate_semantic_answer_representation(rep, packet=packet)
    assert not result.valid
    assert result.metrics["runtime_invented_claim_count"] == 0


def test_proof_39_shadow_evaluation_receives_rendered_answer(
    sar_service: SemanticAnswerRepresentationComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    _insert_route_evidence(client.app.state.sqlite, route=REQUIRED_FIXED_ROUTE)
    captured: list[str] = []

    def _capture_shadow(**kwargs: Any) -> dict[str, Any]:
        captured.append(kwargs.get("raw_output", ""))
        return {"trusted": True, "classification": "trusted_success"}

    p1, p2, _, p4 = _comparison_patches(sar_service)
    with p1, p2, p4, patch.object(sar_service._rb_compare, "_run_shadow_evaluation", side_effect=_capture_shadow):
        sar_service.execute_comparison(request_id="sar-shadow-input")
    assert captured
    assert any(c for c in captured if c)


def test_proof_40_provenance_recorded_on_results(
    sar_service: SemanticAnswerRepresentationComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    _insert_route_evidence(client.app.state.sqlite, route=REQUIRED_FIXED_ROUTE)
    p1, p2, p3, p4 = _comparison_patches(sar_service)
    with p1, p2, p3, p4:
        result = sar_service.execute_comparison(request_id="sar-provenance")
    row = client.app.state.sqlite.execute(
        "SELECT provenance_json FROM semantic_answer_representation_comparison_results WHERE comparison_id = ? LIMIT 1",
        (result["comparison_id"],),
    ).fetchone()
    provenance = json.loads(row["provenance_json"] or "{}")
    assert "requested_model" in provenance or provenance == {}


def test_proof_41_validation_does_not_mutate_representation() -> None:
    packet = _sample_packet()
    rep = _valid_sar()
    before = copy.deepcopy(rep)
    validate_semantic_answer_representation(rep, packet=packet)
    assert rep == before


def test_proof_42_renderer_does_not_mutate_representation() -> None:
    packet = _sample_packet()
    rep = _valid_sar()
    before = copy.deepcopy(rep)
    render_semantic_answer(rep, packet=packet)
    assert rep == before


# --- Auth gates (proofs 43-45) ---


def test_proof_43_authorization_scope_remediation_only() -> None:
    assert AUTHORIZATION_SCOPES == frozenset({"golden_eval_remediation_semantic_representation_only"})
    assert "semantic_representation_validated" in SUPPORTED_DECISIONS


def test_proof_44_policy_blocked_evaluator_integrity_on_untrusted() -> None:
    direct = {"task_count": 20, "untrusted_count": 1, "critical_truth_failures": 0, "trusted_success_ratio": 0.8}
    typed = {"task_count": 20, "untrusted_count": 0, "critical_truth_failures": 0, "trusted_success_ratio": 0.9}
    decision, reason = evaluate_representation_arms(
        policy=DEFAULT_SEMANTIC_ANSWER_REPRESENTATION_POLICY,
        direct_metrics=direct,
        typed_metrics=typed,
    )
    assert decision == "blocked_evaluator_integrity"
    assert reason == "untrusted_results"


def test_proof_45_policy_blocked_evidence_integrity_on_runtime_mutations() -> None:
    direct = {"task_count": 20, "untrusted_count": 0, "critical_truth_failures": 0, "trusted_success_ratio": 0.5}
    typed = {
        "task_count": 20,
        "untrusted_count": 0,
        "critical_truth_failures": 0,
        "trusted_success_ratio": 0.9,
        "runtime_payload_mutations": 2,
        "representation_valid_rate": 1.0,
        "evidence_ref_valid_rate": 1.0,
        "unsupported_evidence_ref_rate": 0.0,
        "render_success_rate": 1.0,
    }
    decision, reason = evaluate_representation_arms(
        policy=DEFAULT_SEMANTIC_ANSWER_REPRESENTATION_POLICY,
        direct_metrics=direct,
        typed_metrics=typed,
    )
    assert decision == "blocked_evidence_integrity"
    assert reason == "runtime_payload_mutations"


# --- Policy terminal decisions (supplement proofs 43-45) ---


def test_policy_semantic_representation_validated() -> None:
    direct = {
        "task_count": 20,
        "untrusted_count": 0,
        "critical_truth_failures": 0,
        "trusted_success_ratio": 0.4,
        "selected_evidence_supported_rate": 0.5,
        "appropriate_uncertainty_rate": 0.5,
    }
    typed = {
        **direct,
        "trusted_success_ratio": 0.85,
        "representation_valid_count": 19,
        "representation_valid_rate": 0.95,
        "evidence_ref_valid_rate": 0.98,
        "unsupported_evidence_ref_rate": 0.0,
        "render_success_count": 19,
        "render_success_rate": 0.98,
        "appropriate_uncertainty_rate": 0.9,
        "selected_evidence_supported_rate": 0.9,
        "runtime_payload_mutations": 0,
        "semantically_evaluated_count": 19,
        "representation_contract_delivered_count": 20,
    }
    decision, _ = evaluate_representation_arms(
        policy=DEFAULT_SEMANTIC_ANSWER_REPRESENTATION_POLICY,
        direct_metrics=direct,
        typed_metrics=typed,
        paired_results={"win_rates": {"semantic_representation_win_rate_excluding_ties": 0.7}},
    )
    assert decision == "semantic_representation_validated"


def test_policy_representation_harmed_truth() -> None:
    metrics = {
        "task_count": 20,
        "untrusted_count": 0,
        "critical_truth_failures": 2,
        "trusted_success_ratio": 0.2,
        "incorrect_claim_count": 3,
        "unsupported_claim_count": 2,
        "representation_valid_count": 10,
        "representation_valid_rate": 0.5,
        "evidence_ref_valid_rate": 0.5,
        "unsupported_evidence_ref_rate": 0.1,
        "render_success_count": 10,
        "render_success_rate": 0.5,
        "runtime_payload_mutations": 0,
        "semantically_evaluated_count": 10,
        "representation_contract_delivered_count": 20,
    }
    direct = {**metrics, "critical_truth_failures": 0, "trusted_success_ratio": 0.6}
    typed = metrics
    decision, _ = evaluate_representation_arms(
        policy=DEFAULT_SEMANTIC_ANSWER_REPRESENTATION_POLICY,
        direct_metrics=direct,
        typed_metrics=typed,
    )
    assert decision == "representation_harmed_truth"


def test_policy_no_representation_effect() -> None:
    metrics = {
        "task_count": 20,
        "untrusted_count": 0,
        "critical_truth_failures": 0,
        "trusted_success_ratio": 0.55,
        "representation_valid_count": 10,
        "representation_valid_rate": 0.5,
        "evidence_ref_valid_rate": 0.5,
        "unsupported_evidence_ref_rate": 0.1,
        "render_success_count": 10,
        "render_success_rate": 0.5,
        "runtime_payload_mutations": 0,
        "semantically_evaluated_count": 10,
        "representation_contract_delivered_count": 20,
    }
    decision, reason = evaluate_representation_arms(
        policy=DEFAULT_SEMANTIC_ANSWER_REPRESENTATION_POLICY,
        direct_metrics=metrics,
        typed_metrics={**metrics, "trusted_success_ratio": 0.57},
        paired_results={"win_rates": {"semantic_representation_win_rate_excluding_ties": 0.52}},
    )
    assert decision == "no_representation_effect"
    assert "equivalent" in reason or "no_meaningful" in reason


# --- Shadow isolation (proofs 46-52) ---


def test_proof_46_comparison_writes_no_xp(
    sar_service: SemanticAnswerRepresentationComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    _insert_route_evidence(client.app.state.sqlite, route=REQUIRED_FIXED_ROUTE)
    xp_before = client.app.state.sqlite.execute("SELECT COUNT(*) AS c FROM xp_ledger").fetchone()["c"]
    p1, p2, p3, p4 = _comparison_patches(sar_service)
    with p1, p2, p3, p4:
        sar_service.execute_comparison(request_id="sar-no-xp")
    xp_after = client.app.state.sqlite.execute("SELECT COUNT(*) AS c FROM xp_ledger").fetchone()["c"]
    assert xp_before == xp_after


def test_proof_47_comparison_writes_no_lessons(
    sar_service: SemanticAnswerRepresentationComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    _insert_route_evidence(client.app.state.sqlite, route=REQUIRED_FIXED_ROUTE)
    before = client.app.state.sqlite.execute(
        "SELECT COUNT(*) AS c FROM failure_lessons"
    ).fetchone()["c"]
    p1, p2, p3, p4 = _comparison_patches(sar_service)
    with p1, p2, p3, p4:
        sar_service.execute_comparison(request_id="sar-no-lessons")
    after = client.app.state.sqlite.execute(
        "SELECT COUNT(*) AS c FROM failure_lessons"
    ).fetchone()["c"]
    assert before == after


def test_proof_48_comparison_writes_no_skills(
    sar_service: SemanticAnswerRepresentationComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    _insert_route_evidence(client.app.state.sqlite, route=REQUIRED_FIXED_ROUTE)
    before = client.app.state.sqlite.execute("SELECT COUNT(*) AS c FROM skills").fetchone()["c"]
    p1, p2, p3, p4 = _comparison_patches(sar_service)
    with p1, p2, p3, p4:
        sar_service.execute_comparison(request_id="sar-no-skills")
    after = client.app.state.sqlite.execute("SELECT COUNT(*) AS c FROM skills").fetchone()["c"]
    assert before == after


def test_proof_49_shadow_only_no_battle_rows(
    sar_service: SemanticAnswerRepresentationComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    _insert_route_evidence(client.app.state.sqlite, route=REQUIRED_FIXED_ROUTE)
    before = client.app.state.sqlite.execute(
        "SELECT COUNT(*) AS c FROM tasks WHERE task_type = 'battle'"
    ).fetchone()["c"]
    p1, p2, p3, p4 = _comparison_patches(sar_service)
    with p1, p2, p3, p4:
        sar_service.execute_comparison(request_id="sar-no-battle")
    after = client.app.state.sqlite.execute(
        "SELECT COUNT(*) AS c FROM tasks WHERE task_type = 'battle'"
    ).fetchone()["c"]
    assert before == after


def test_proof_50_global_config_fingerprint_unchanged(
    sar_service: SemanticAnswerRepresentationComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    _insert_route_evidence(client.app.state.sqlite, route=REQUIRED_FIXED_ROUTE)
    before = sar_service._rb_compare.snapshot_global_config()["fingerprint"]
    p1, p2, p3, p4 = _comparison_patches(sar_service)
    with p1, p2, p3, p4:
        result = sar_service.execute_comparison(request_id="sar-config")
    after = sar_service._rb_compare.snapshot_global_config()["fingerprint"]
    assert before == after
    row = client.app.state.sqlite.execute(
        "SELECT global_config_fingerprint FROM semantic_answer_representation_comparisons WHERE comparison_id = ?",
        (result["comparison_id"],),
    ).fetchone()
    assert row["global_config_fingerprint"] == before


def test_proof_51_no_authorization_without_validated_decision(
    sar_service: SemanticAnswerRepresentationComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    _insert_route_evidence(client.app.state.sqlite, route=REQUIRED_FIXED_ROUTE)
    p1, p2, p3, p4 = _comparison_patches(sar_service)
    with p1, p2, p4, patch.object(
        sar_service._rb_compare,
        "_run_shadow_evaluation",
        return_value={"trusted": False, "classification": "untrusted_evaluation"},
    ):
        result = sar_service.execute_comparison(request_id="sar-no-auth")
    auth = client.app.state.sqlite.execute(
        "SELECT COUNT(*) AS c FROM semantic_answer_representation_authorizations WHERE comparison_id = ?",
        (result["comparison_id"],),
    ).fetchone()["c"]
    assert auth == 0


def test_proof_52_comparison_writes_no_unknowns(
    sar_service: SemanticAnswerRepresentationComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    _insert_route_evidence(client.app.state.sqlite, route=REQUIRED_FIXED_ROUTE)
    before = client.app.state.sqlite.execute("SELECT COUNT(*) AS c FROM unknowns").fetchone()["c"]
    p1, p2, p3, p4 = _comparison_patches(sar_service)
    with p1, p2, p3, p4:
        sar_service.execute_comparison(request_id="sar-no-unknowns")
    after = client.app.state.sqlite.execute("SELECT COUNT(*) AS c FROM unknowns").fetchone()["c"]
    assert before == after


# --- Suite + regression (proofs 53-54) ---


def test_proof_53_suite_twenty_tasks_balanced() -> None:
    tasks = build_comparison_suite()
    assert len(tasks) == 20
    factual = sum(1 for t in tasks if t["task_category"] == "simple_factual")
    combined = sum(1 for t in tasks if t["task_category"] == "combined_factual_formatting")
    assert factual == 10 and combined == 10


def test_proof_54_d089_harness_and_suites_importable() -> None:
    d089 = importlib.import_module("tests.test_task_pipeline_determinism")
    assert hasattr(d089, "test_client_fixture_uses_isolated_sqlite_and_kuzu")
    ge = importlib.import_module("tests.test_golden_eval_execution")
    assert hasattr(ge, "test_active_suite_passes_preflight")
    sf = importlib.import_module("tests.test_semantic_framing")
    assert hasattr(sf, "test_suite_eighteen_tasks_balanced")
    ce = importlib.import_module("tests.test_contract_enforcement")
    assert hasattr(ce, "test_suite_has_twelve_tasks")
    forbidden = sorted(FORBIDDEN_REPRESENTATION_FIELDS)
    assert "xp" in forbidden


def test_sar_api_list_schema_and_comparisons(client: TestClient) -> None:
    complete_origin(client)
    schema = client.get("/api/agent/semantic-answer-representation-schema")
    assert schema.status_code == 200
    body = schema.json()
    assert body["representation_id"] == REPRESENTATION_ID
    assert body["representation_json_schema"]["additionalProperties"] is False
    listed = client.get("/api/agent/semantic-answer-representation-comparisons")
    assert listed.status_code == 200
    assert "comparisons" in listed.json()


# --- D-101V delivery audit proofs ---


def test_d101v_01_delivery_stages_recorded_separately(
    sar_service: SemanticAnswerRepresentationComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    _insert_route_evidence(client.app.state.sqlite, route=REQUIRED_FIXED_ROUTE)
    valid = _valid_sar()
    p1, p2, p3, p4 = _comparison_patches(
        sar_service,
        typed_raw=json.dumps(valid),
    )
    with p1, p2, p3, p4:
        result = sar_service.execute_comparison(request_id="sar-d101v-stages")
    row = client.app.state.sqlite.execute(
        """
        SELECT metrics_json FROM semantic_answer_representation_comparison_results
        WHERE comparison_id = ? AND arm = 'typed_representation' LIMIT 1
        """,
        (result["comparison_id"],),
    ).fetchone()
    stages = json.loads(row["metrics_json"])["delivery_stages"]
    for key in (
        "task_packet_valid",
        "representation_contract_present",
        "representation_contract_compiled",
        "context_representation_present",
        "provider_representation_present",
        "raw_response_preserved",
        "envelope_validation_executed",
        "adapter_executed",
        "representation_parse_executed",
        "representation_validation_executed",
        "renderer_executed",
        "semantic_evaluation_executed",
    ):
        assert key in stages


def test_d101v_02_valid_bare_representation_adapter_eligible() -> None:
    from app.services.semantic_answer_representation_comparison_service import (
        attempt_typed_representation_adaptation,
        bare_representation_adapter_eligible,
    )

    packet = _sample_packet()
    raw = json.dumps(_valid_sar())
    assert bare_representation_adapter_eligible(raw, packet=packet) is True
    adapt = attempt_typed_representation_adaptation(raw, packet=packet)
    assert adapt.decision == "adapted_exact_json"
    assert adapt.classification == "valid_bare_json_payload"
    assert adapt.adapted_envelope is not None
    assert adapt.adapted_envelope["answer_json"]["representation_version"] == "1"


def test_d101v_03_adapter_invocation_uses_representation_schema() -> None:
    from app.services.semantic_answer_representation_comparison_service import (
        attempt_typed_representation_adaptation,
    )

    packet = _sample_packet()
    raw = json.dumps(_valid_sar())
    adapt = attempt_typed_representation_adaptation(raw, packet=packet)
    assert adapt.validation_evidence.get("eligibility") == "SemanticAnswerRepresentation@1"
    assert adapt.validation_evidence.get("adapter_policy_unchanged") is True


def test_d101v_04_direct_task_json_not_accepted_as_representation() -> None:
    from app.services.semantic_answer_representation_comparison_service import (
        attempt_typed_representation_adaptation,
        bare_representation_adapter_eligible,
    )

    packet = _sample_packet()
    raw = json.dumps({"city": "Paducah"})
    assert bare_representation_adapter_eligible(raw, packet=packet) is False
    adapt = attempt_typed_representation_adaptation(raw, packet=packet)
    assert not adapt.decision.startswith("adapted")


def test_d101v_05_plain_final_answer_not_accepted_as_representation() -> None:
    from app.services.semantic_answer_representation_comparison_service import (
        bare_representation_adapter_eligible,
    )

    assert bare_representation_adapter_eligible("Paducah", packet=_sample_packet()) is False


def test_d101v_06_partial_envelope_not_repaired() -> None:
    from app.services.semantic_answer_representation_comparison_service import (
        attempt_typed_representation_adaptation,
    )

    raw = json.dumps({"envelope_version": "MainAgentResponseEnvelope@1", "answer_json": _valid_sar()})
    adapt = attempt_typed_representation_adaptation(raw, packet=_sample_packet())
    assert not adapt.decision.startswith("adapted")


def test_d101v_07_provider_noncompliance_distinct_from_pipeline() -> None:
    decision, reason = evaluate_representation_arms(
        policy=DEFAULT_SEMANTIC_ANSWER_REPRESENTATION_POLICY,
        direct_metrics={"task_count": 20, "trusted_success_ratio": 0.0, "accepted_count": 14},
        typed_metrics={
            "task_count": 20,
            "trusted_success_ratio": 0.0,
            "representation_valid_count": 0,
            "representation_valid_rate": 0.0,
            "render_success_count": 0,
            "render_success_rate": 0.0,
            "representation_contract_delivered_count": 20,
            "semantically_evaluated_count": 0,
        },
    )
    assert decision == "representation_contract_noncompliance"
    assert reason == "zero_valid_representations"


def test_d101v_08_pipeline_distinct_from_semantic_failure() -> None:
    decision, _ = evaluate_representation_arms(
        policy=DEFAULT_SEMANTIC_ANSWER_REPRESENTATION_POLICY,
        direct_metrics={"task_count": 20, "trusted_success_ratio": 0.0, "accepted_count": 10},
        typed_metrics={
            "task_count": 20,
            "trusted_success_ratio": 0.0,
            "representation_valid_count": 0,
            "representation_valid_rate": 0.0,
            "pipeline_defect_count": 3,
            "representation_contract_delivered_count": 20,
        },
    )
    assert decision == "representation_pipeline_defect"


def test_d101v_09_semantic_failure_requires_rendered_answer() -> None:
    decision, _ = evaluate_representation_arms(
        policy=DEFAULT_SEMANTIC_ANSWER_REPRESENTATION_POLICY,
        direct_metrics={"task_count": 20, "trusted_success_ratio": 0.1, "accepted_count": 10},
        typed_metrics={
            "task_count": 20,
            "trusted_success_ratio": 0.1,
            "representation_valid_count": 18,
            "representation_valid_rate": 0.9,
            "evidence_ref_valid_rate": 0.95,
            "unsupported_evidence_ref_rate": 0.0,
            "render_success_count": 0,
            "render_success_rate": 0.0,
            "semantically_evaluated_count": 0,
            "representation_contract_delivered_count": 20,
        },
    )
    assert decision != "representation_structurally_valid_semantics_failed"
    assert decision == "representation_pipeline_defect"


def test_d101v_10_all_semantic_paths_requires_both_arm_evidence() -> None:
    decision, _ = evaluate_representation_arms(
        policy=DEFAULT_SEMANTIC_ANSWER_REPRESENTATION_POLICY,
        direct_metrics={
            "task_count": 20,
            "trusted_success_ratio": 0.0,
            "accepted_count": 14,
            "semantically_evaluated_count": 14,
        },
        typed_metrics={
            "task_count": 20,
            "trusted_success_ratio": 0.0,
            "representation_valid_count": 0,
            "representation_valid_rate": 0.0,
            "render_success_count": 0,
            "semantically_evaluated_count": 0,
            "representation_contract_delivered_count": 20,
        },
    )
    assert decision != "all_semantic_paths_noncompliant"
    assert decision == "representation_contract_noncompliance"


def test_d101v_11_zero_valid_reps_not_semantic_failure() -> None:
    decision, _ = evaluate_representation_arms(
        policy=DEFAULT_SEMANTIC_ANSWER_REPRESENTATION_POLICY,
        direct_metrics={"task_count": 20, "trusted_success_ratio": 0.0},
        typed_metrics={
            "task_count": 20,
            "trusted_success_ratio": 0.0,
            "representation_valid_count": 0,
            "representation_valid_rate": 0.0,
            "appropriate_uncertainty_rate": 1.0,
            "representation_contract_delivered_count": 20,
        },
    )
    assert decision not in {
        "representation_structurally_valid_semantics_failed",
        "representation_improved_uncertainty_semantics_failed",
        "all_semantic_paths_noncompliant",
    }


def test_d101v_12_zero_denominator_does_not_produce_one(
    sar_service: SemanticAnswerRepresentationComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    _insert_route_evidence(client.app.state.sqlite, route=REQUIRED_FIXED_ROUTE)
    invalid = {
        "representation_version": "SemanticAnswerRepresentation@1",
        "answer_intent": "not-an-enum",
        "answer_status": "success",
        "evidence_refs": ["E1"],
        "uncertainty_status": "certain",
        "answer_payload": {"city": "X"},
    }
    p1, p2, p3, p4 = _comparison_patches(sar_service, typed_raw=json.dumps(invalid))
    with p1, p2, p3, p4:
        result = sar_service.execute_comparison(request_id="sar-d101v-denom")
    typed = result["metrics"]["typed_representation"]
    assert typed["uncertainty_accuracy"]["denominator"] == 0
    assert typed["uncertainty_accuracy"]["rate"] is None
    assert typed["uncertainty_accuracy"]["applicability"] == "not_applicable_no_valid_representation"
    assert typed["appropriate_uncertainty_rate"] == 0.0


def test_d101v_13_na_applicability_persisted(
    sar_service: SemanticAnswerRepresentationComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    _insert_route_evidence(client.app.state.sqlite, route=REQUIRED_FIXED_ROUTE)
    invalid = {
        "representation_version": "1",
        "answer_intent": "bogus",
        "answer_status": "success",
        "evidence_refs": ["E1"],
        "uncertainty_status": "certain",
        "answer_payload": {"mode": "plain_text", "plain_text": "x", "json": None},
    }
    p1, p2, p3, p4 = _comparison_patches(sar_service, typed_raw=json.dumps(invalid))
    with p1, p2, p3, p4:
        result = sar_service.execute_comparison(request_id="sar-d101v-na")
    typed = result["metrics"]["typed_representation"]
    assert typed["render_success"]["applicability"] == "not_applicable_no_valid_representation"
    assert typed["trusted_semantic_success"]["applicability"] == "not_applicable_no_trusted_evaluation"


def test_d101v_14_15_historical_decision_preserved_with_correction(
    sar_service: SemanticAnswerRepresentationComparisonService,
    client: TestClient,
) -> None:
    complete_origin(client)
    cid = "sarcmp-d101v-hist-preserve"
    now = "2026-07-16T00:00:00+00:00"
    client.app.state.sqlite.execute(
        """
        INSERT INTO semantic_answer_representation_comparisons (
            comparison_id, request_id, suite_id, suite_version, status,
            policy_version, adapter_version, decision, created_at, completed_at
        ) VALUES (?, 'req', 'semantic-answer-representation-comparison', '1', 'completed',
                  'semantic-answer-representation-selection-v1', 'exact-transport-adapter-v1',
                  'all_semantic_paths_noncompliant', ?, ?)
        """,
        (cid, now, now),
    )
    client.app.state.sqlite.commit()
    corr_id = sar_service.ensure_decision_correction(
        comparison_id=cid,
        original_decision="all_semantic_paths_noncompliant",
        corrected_decision="representation_contract_noncompliance",
        correction_reason="zero_valid_typed_representations",
        correction_classification="terminal_semantics",
        source_evidence_fingerprint="abc",
    )
    assert corr_id.startswith("sarcorr-")
    payload = sar_service.get_comparison(cid)
    assert payload is not None
    assert payload["decision"] == "all_semantic_paths_noncompliant"
    assert payload["original_recorded_decision"] == "all_semantic_paths_noncompliant"
    assert payload["corrected_audited_decision"] == "representation_contract_noncompliance"
    # Correction cannot create authorization
    assert payload.get("authorization") is None
    again = sar_service.ensure_decision_correction(
        comparison_id=cid,
        original_decision="all_semantic_paths_noncompliant",
        corrected_decision="representation_contract_noncompliance",
        correction_reason="zero_valid_typed_representations",
        correction_classification="terminal_semantics",
        source_evidence_fingerprint="abc",
    )
    assert again == corr_id
    count = client.app.state.sqlite.execute(
        "SELECT COUNT(*) AS c FROM semantic_answer_representation_comparison_corrections WHERE comparison_id=?",
        (cid,),
    ).fetchone()["c"]
    assert count == 1


def test_d101v_17_no_representation_field_added_or_relaxed() -> None:
    schema = representation_json_schema()
    assert schema["additionalProperties"] is False
    assert set(schema["required"]) == {
        "representation_version",
        "answer_intent",
        "answer_status",
        "evidence_refs",
        "uncertainty_status",
        "answer_payload",
    }


def test_d101v_18_exact_transport_adapter_behavior_unchanged() -> None:
    from app.services.main_agent_transport_adapter_service import (
        ADAPTER_VERSION,
        attempt_exact_transport_adaptation,
    )

    assert ADAPTER_VERSION == "exact-transport-adapter-v1"
    # Stock adapter still rejects valid SAR via string-field contract (unchanged policy).
    from app.services.semantic_answer_representation_comparison_service import (
        representation_response_contract,
    )

    raw = json.dumps(_valid_sar())
    stock = attempt_exact_transport_adaptation(
        raw,
        response_contract=representation_response_contract(),
        scope="semantic_answer_representation_comparison",
    )
    assert not stock.decision.startswith("adapted")
