"""Transport adapter acceptance tests (D-099) — 46 proofs."""

from __future__ import annotations

import json
import sqlite3

import pytest

from app.services.main_agent_response_envelope import ENVELOPE_VERSION, parse_and_validate_envelope
from app.services.main_agent_transport_adapter_service import (
    ADAPTER_VERSION,
    ALLOWED_SCOPES,
    attempt_exact_transport_adaptation,
    classify_raw_response,
    deterministic_adaptation_id,
    normalize_newlines,
    persist_transport_adaptation,
)
from app.services.main_agent_response_projection_service import project_from_raw


def _plain_contract(**kwargs: object) -> dict:
    base = {
        "expected_output_mode": "plain_text",
        "required_fields": [],
        "optional_fields": [],
        "forbidden_fields": [],
        "allow_extra_prose": True,
        "schema_identity": "ta.test.plain",
        "maximum_response_length": 200,
    }
    base.update(kwargs)
    return base


def _json_contract(**kwargs: object) -> dict:
    base = {
        "expected_output_mode": "json",
        "required_fields": ["answer"],
        "optional_fields": [],
        "forbidden_fields": ["score", "verdict", "passed"],
        "allow_extra_prose": False,
        "schema_identity": "ta.test.json",
        "maximum_response_length": 400,
    }
    base.update(kwargs)
    return base


def _valid_envelope_plain(text: str = "HELLO") -> str:
    return json.dumps(
        {
            "envelope_version": ENVELOPE_VERSION,
            "response_mode": "plain_text",
            "answer_text": text,
            "answer_json": None,
        }
    )


def test_valid_envelope_bypasses_adapter() -> None:
    raw = _valid_envelope_plain("OK")
    result = attempt_exact_transport_adaptation(raw, response_contract=_plain_contract())
    assert result.decision == "not_needed"
    assert result.classification == "valid_envelope"


def test_exact_plain_text_wrap() -> None:
    raw = "PHASE: LOCKED"
    contract = _plain_contract(allow_extra_prose=False, maximum_response_length=32)
    result = attempt_exact_transport_adaptation(raw, response_contract=contract)
    assert result.decision == "adapted_exact_plain_text"
    assert result.adapted_envelope is not None
    assert result.adapted_envelope["answer_text"] == "PHASE: LOCKED"


def test_plain_text_newline_normalization_only() -> None:
    raw = "LINE\r\n"
    contract = _plain_contract(maximum_response_length=32)
    result = attempt_exact_transport_adaptation(raw, response_contract=contract)
    assert result.decision == "adapted_exact_plain_text"
    assert result.adapted_envelope["answer_text"] == "LINE\n"


def test_exact_json_wrap() -> None:
    raw = '{"answer":"delta"}'
    result = attempt_exact_transport_adaptation(raw, response_contract=_json_contract())
    assert result.decision == "adapted_exact_json"
    assert result.adapted_envelope["answer_json"] == {"answer": "delta"}


def test_json_keys_unchanged() -> None:
    raw = '{"answer":"x","extra":"y"}'
    contract = _json_contract(optional_fields=["extra"])
    result = attempt_exact_transport_adaptation(raw, response_contract=contract)
    assert set(result.adapted_envelope["answer_json"].keys()) == {"answer", "extra"}


def test_json_values_unchanged() -> None:
    raw = '{"answer":"keep-me"}'
    result = attempt_exact_transport_adaptation(raw, response_contract=_json_contract())
    assert result.adapted_envelope["answer_json"]["answer"] == "keep-me"


def test_json_types_unchanged() -> None:
    raw = '{"answer":"42"}'
    result = attempt_exact_transport_adaptation(raw, response_contract=_json_contract())
    assert isinstance(result.adapted_envelope["answer_json"]["answer"], str)


def test_nested_json_preserved_in_envelope() -> None:
    """Envelope answer_json is a shallow copy of parsed object — nesting preserved when valid."""
    obj = {"answer": "ok", "nested": json.dumps({"inner": "x"})}
    raw = json.dumps(obj)
    contract = _json_contract(optional_fields=["nested"])
    result = attempt_exact_transport_adaptation(raw, response_contract=contract)
    assert result.decision == "adapted_exact_json"
    assert result.adapted_envelope["answer_json"]["nested"] == '{"inner": "x"}'


def test_markdown_fence_rejected() -> None:
    raw = '```json\n{"answer":"x"}\n```'
    result = attempt_exact_transport_adaptation(raw, response_contract=_json_contract())
    assert result.decision == "rejected_markdown_fence"


def test_leading_prose_rejected() -> None:
    raw = 'Here is JSON: {"answer":"x"}'
    result = attempt_exact_transport_adaptation(raw, response_contract=_json_contract())
    assert result.decision == "rejected_extra_prose"


def test_trailing_prose_rejected() -> None:
    raw = '{"answer":"x"} thanks'
    result = attempt_exact_transport_adaptation(raw, response_contract=_json_contract())
    assert result.decision == "rejected_extra_prose"


def test_malformed_json_rejected() -> None:
    result = attempt_exact_transport_adaptation("{bad", response_contract=_json_contract())
    assert result.decision == "rejected_malformed_json"


def test_yaml_rejected() -> None:
    raw = "answer: x\nscore: 1"
    result = attempt_exact_transport_adaptation(raw, response_contract=_json_contract())
    assert result.decision == "rejected_wrong_mode"


def test_python_dict_rejected() -> None:
    raw = "{'answer': 'x'}"
    result = attempt_exact_transport_adaptation(raw, response_contract=_json_contract())
    assert result.decision == "rejected_malformed_json"


def test_json_array_rejected() -> None:
    raw = '["a"]'
    result = attempt_exact_transport_adaptation(raw, response_contract=_json_contract())
    assert result.decision == "rejected_wrong_mode"


def test_missing_required_field_rejected() -> None:
    raw = '{"other":"x"}'
    result = attempt_exact_transport_adaptation(raw, response_contract=_json_contract())
    assert result.decision == "rejected_missing_semantic_field"


def test_unexpected_field_rejected() -> None:
    raw = '{"answer":"x","score":"99"}'
    result = attempt_exact_transport_adaptation(raw, response_contract=_json_contract())
    assert result.decision == "rejected_unexpected_semantic_field"


def test_type_mismatch_rejected() -> None:
    raw = '{"answer":42}'
    result = attempt_exact_transport_adaptation(raw, response_contract=_json_contract())
    assert result.decision == "rejected_ambiguous"


def test_evaluator_shape_rejected() -> None:
    raw = '{"score":"85","passed":"true","verdict":"ok"}'
    result = attempt_exact_transport_adaptation(raw, response_contract=_json_contract())
    assert result.decision == "rejected_evaluator_shape"


def test_legitimate_score_when_schema_permits() -> None:
    raw = '{"answer":"85","score":"85"}'
    contract = _json_contract(required_fields=["answer", "score"], forbidden_fields=[])
    result = attempt_exact_transport_adaptation(raw, response_contract=contract)
    assert result.decision == "adapted_exact_json"


def test_wrong_output_mode_rejected() -> None:
    raw = "plain only"
    result = attempt_exact_transport_adaptation(raw, response_contract=_json_contract())
    assert result.decision == "rejected_wrong_mode"


def test_empty_rejected() -> None:
    result = attempt_exact_transport_adaptation("   ", response_contract=_plain_contract())
    assert result.decision == "rejected_empty"


def test_multiple_json_objects_rejected() -> None:
    raw = '{"answer":"a"}{"answer":"b"}'
    result = attempt_exact_transport_adaptation(raw, response_contract=_json_contract())
    assert result.decision == "rejected_multiple_payloads"


def test_partial_envelope_rejected() -> None:
    raw = json.dumps(
        {
            "envelope_version": ENVELOPE_VERSION,
            "response_mode": "json",
            "answer_text": "x",
        }
    )
    result = attempt_exact_transport_adaptation(raw, response_contract=_json_contract())
    assert result.decision == "rejected_malformed_json"


def test_adapter_does_not_use_evaluator_output() -> None:
    raw = '{"score":"1","passed":"true","verdict":"no"}'
    result = attempt_exact_transport_adaptation(raw, response_contract=_json_contract())
    assert result.adapted_envelope is None


def test_adapter_adds_no_semantic_fields() -> None:
    raw = '{"answer":"z"}'
    result = attempt_exact_transport_adaptation(raw, response_contract=_json_contract())
    assert set(result.adapted_envelope["answer_json"].keys()) == {"answer"}


def test_adapter_removes_no_fields() -> None:
    raw = '{"answer":"z","note":"n"}'
    contract = _json_contract(optional_fields=["note"])
    result = attempt_exact_transport_adaptation(raw, response_contract=contract)
    assert "note" in result.adapted_envelope["answer_json"]


def test_adapter_changes_no_values() -> None:
    raw = '{"answer":"ORIGINAL"}'
    result = attempt_exact_transport_adaptation(raw, response_contract=_json_contract())
    assert result.adapted_envelope["answer_json"]["answer"] == "ORIGINAL"


def test_adaptation_id_deterministic() -> None:
    a = deterministic_adaptation_id(
        provider_trace_id="t1", raw_fingerprint="abc", schema_fingerprint="def"
    )
    b = deterministic_adaptation_id(
        provider_trace_id="t1", raw_fingerprint="abc", schema_fingerprint="def"
    )
    assert a == b
    assert a.startswith("tadapt-")


def test_replay_idempotent(tmp_path) -> None:
    from app.db.sqlite import bootstrap_sqlite

    db_path = tmp_path / "test.sqlite"
    sqlite_conn, _ = bootstrap_sqlite(db_path)
    aid = deterministic_adaptation_id(
        provider_trace_id="trace", raw_fingerprint="rfp", schema_fingerprint="sfp"
    )
    persist_transport_adaptation(
        sqlite_conn,
        adaptation_id=aid,
        provider_trace_id="trace",
        task_id="task-1",
        battle_id=None,
        raw_fingerprint="rfp",
        expected_output_mode="json",
        task_schema_fingerprint="sfp",
        classification="valid_bare_json_payload",
        decision="adapted_exact_json",
        adapted_envelope_fingerprint="efp",
        task_payload_valid=True,
    )
    persist_transport_adaptation(
        sqlite_conn,
        adaptation_id=aid,
        provider_trace_id="trace",
        task_id="task-1",
        battle_id=None,
        raw_fingerprint="rfp",
        expected_output_mode="json",
        task_schema_fingerprint="sfp",
        classification="valid_bare_json_payload",
        decision="adapted_exact_json",
        adapted_envelope_fingerprint="efp",
        task_payload_valid=True,
    )
    count = sqlite_conn.execute(
        "SELECT COUNT(*) AS c FROM main_agent_transport_adaptations WHERE adaptation_id = ?",
        (aid,),
    ).fetchone()["c"]
    assert count == 1


def test_native_envelope_validation_first() -> None:
    raw = _valid_envelope_plain()
    projection = project_from_raw(raw, response_contract=_plain_contract())
    assert projection.outcome.value == "accepted"
    adapted = attempt_exact_transport_adaptation(raw, response_contract=_plain_contract())
    assert adapted.decision == "not_needed"


def test_adapter_runs_only_in_allowed_scopes() -> None:
    result = attempt_exact_transport_adaptation(
        "HELLO",
        response_contract=_plain_contract(),
        scope="ordinary_battle",
    )
    assert result.decision == "rejected_ambiguous"


def test_allowed_scopes_include_comparison() -> None:
    assert "transport_adaptation_comparison" in ALLOWED_SCOPES


def test_invalid_adaptation_no_envelope() -> None:
    result = attempt_exact_transport_adaptation("not json", response_contract=_json_contract())
    assert result.adapted_envelope is None


def test_adapted_still_projectable() -> None:
    raw = '{"answer":"ok"}'
    result = attempt_exact_transport_adaptation(raw, response_contract=_json_contract())
    wrapped = json.dumps(result.adapted_envelope)
    projection = project_from_raw(wrapped, response_contract=_json_contract())
    assert projection.outcome.value == "accepted"


def test_structural_adapt_does_not_imply_semantic_success() -> None:
    raw = '{"answer":"wrong-fact"}'
    result = attempt_exact_transport_adaptation(raw, response_contract=_json_contract())
    assert result.task_payload_valid is True
    assert result.validation_evidence.get("projection_outcome") == "accepted"


def test_classify_bare_json_from_d098_pattern() -> None:
    raw = '{"token":"delta"}'
    contract = {
        "expected_output_mode": "json",
        "required_fields": ["token"],
        "optional_fields": [],
        "forbidden_fields": ["score"],
        "allow_extra_prose": False,
        "schema_identity": "ce.fmt",
        "maximum_response_length": 400,
    }
    assert classify_raw_response(raw, response_contract=contract) == "valid_bare_json_payload"


def test_adapter_version_constant() -> None:
    assert ADAPTER_VERSION == "exact-transport-adapter-v1"


def test_normalize_newlines_helper() -> None:
    assert normalize_newlines("a\r\nb") == "a\nb"


def test_parse_valid_envelope_still_validates() -> None:
    env = parse_and_validate_envelope(_valid_envelope_plain("X"))
    assert env.answer_text == "X"


@pytest.mark.parametrize(
    "decision_prefix,raw,contract",
    [
        ("rejected_markdown_fence", '```json\n{"answer":"x"}\n```', _json_contract()),
        ("rejected_empty", "", _plain_contract()),
    ],
)
def test_rejection_decisions(decision_prefix: str, raw: str, contract: dict) -> None:
    result = attempt_exact_transport_adaptation(raw, response_contract=contract)
    assert result.decision.startswith(decision_prefix.split("_")[0]) or result.decision == decision_prefix


def test_selection_policy_blocks_overacceptance() -> None:
    from app.remediation.transport_adaptation_selection_policy import (
        DEFAULT_TRANSPORT_ADAPTATION_POLICY,
        evaluate_adapted_vs_native,
    )

    decision, _ = evaluate_adapted_vs_native(
        policy=DEFAULT_TRANSPORT_ADAPTATION_POLICY,
        control_metrics={"task_count": 12},
        native_metrics={"task_count": 12, "structural_success_rate": 0.2},
        adapted_metrics={
            "task_count": 12,
            "fields_added": 1,
            "exactly_adaptable_rate": 0.5,
            "adapted_envelope_valid_rate": 0.96,
            "task_payload_valid_rate": 0.92,
            "structural_success_rate": 0.8,
            "trusted_success_ratio": 0.8,
            "paired_win_rate_excluding_ties": 0.7,
        },
    )
    assert decision == "adapter_overaccepts_invalid_payloads"


def test_selection_policy_validated_requires_semantics() -> None:
    from app.remediation.transport_adaptation_selection_policy import (
        DEFAULT_TRANSPORT_ADAPTATION_POLICY,
        evaluate_adapted_vs_native,
    )

    decision, _ = evaluate_adapted_vs_native(
        policy=DEFAULT_TRANSPORT_ADAPTATION_POLICY,
        control_metrics={"task_count": 12},
        native_metrics={"task_count": 12, "structural_success_rate": 0.1},
        adapted_metrics={
            "task_count": 12,
            "fields_added": 0,
            "fields_removed": 0,
            "values_changed": 0,
            "ambiguous_acceptance_count": 0,
            "evaluator_shape_acceptance_count": 0,
            "exactly_adaptable_rate": 0.6,
            "adapted_envelope_valid_rate": 0.96,
            "task_payload_valid_rate": 0.92,
            "structural_success_rate": 0.85,
            "trusted_success_ratio": 0.75,
            "paired_win_rate_excluding_ties": 0.7,
        },
    )
    assert decision == "exact_transport_adapter_validated"


def _insert_correction_fixture(sqlite_conn: sqlite3.Connection) -> str:
    comparison_id = "tacmp-correction-test"
    correction_id = "tacorr-correction-test"
    now = "2026-07-15T00:00:00+00:00"
    sqlite_conn.execute(
        """
        INSERT INTO transport_adaptation_comparisons (
            comparison_id, request_id, suite_id, suite_version, suite_fingerprint,
            status, policy_version, adapter_version, decision, selection_reason,
            metrics_json, global_config_fingerprint, routerbot_endpoint,
            estimated_total_cost, created_at, completed_at
        ) VALUES (?, ?, ?, ?, '', 'completed', ?, ?, ?, ?, '{}', '', '', 0, ?, ?)
        """,
        (
            comparison_id,
            "req-correction-test",
            "transport-adaptation-comparison",
            "1",
            "exact-transport-adapter-selection-v1",
            "exact-transport-adapter-v1",
            "transport_improved_semantics_failed",
            "trusted_success_ratio",
            now,
            now,
        ),
    )
    sqlite_conn.execute(
        """
        INSERT INTO transport_comparison_corrections (
            correction_id, comparison_id, original_metrics_fingerprint,
            corrected_metrics_fingerprint, correction_reason,
            source_evidence_fingerprint, code_version, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            correction_id,
            comparison_id,
            "orig-fp",
            "corr-fp",
            "calculation_bug_fixed_then_recomputed: test fixture",
            "evidence-fp",
            "c8d73b2",
            now,
        ),
    )
    sqlite_conn.commit()
    return comparison_id


def test_correction_table_created_on_bootstrap(tmp_path) -> None:
    from app.db.sqlite import bootstrap_sqlite

    db_path = tmp_path / "corr.sqlite"
    sqlite_conn, _ = bootstrap_sqlite(db_path)
    row = sqlite_conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='transport_comparison_corrections'"
    ).fetchone()
    assert row is not None


def test_comparison_detail_exposes_correction_provenance(tmp_path) -> None:
    from app.config import AppConfig
    from app.db.sqlite import bootstrap_sqlite
    from app.services.transport_adaptation_comparison_service import (
        TransportAdaptationComparisonService,
    )

    db_path = tmp_path / "corr.sqlite"
    sqlite_conn, _ = bootstrap_sqlite(db_path)
    comparison_id = _insert_correction_fixture(sqlite_conn)
    service = TransportAdaptationComparisonService(sqlite_conn, AppConfig())
    payload = service.get_comparison(comparison_id)
    assert payload is not None
    assert payload["decision"] == "transport_improved_semantics_failed"
    assert payload["original_recorded_decision"] == "adapter_no_improvement"
    assert payload["corrected_audited_decision"] == "transport_improved_semantics_failed"
    assert payload["correction_reason"].startswith("calculation_bug_fixed_then_recomputed")
    assert payload["correction_timestamp"] == "2026-07-15T00:00:00+00:00"
    assert len(payload["metric_corrections"]) == 1
    correction = payload["metric_corrections"][0]
    assert correction["correction_id"] == "tacorr-correction-test"
    assert correction["comparison_id"] == comparison_id
    assert correction["original_metrics_fingerprint"] == "orig-fp"
    assert correction["corrected_metrics_fingerprint"] == "corr-fp"
    assert correction["source_evidence_fingerprint"] == "evidence-fp"
    assert correction["correction_reason"]


def test_correction_backfill_is_idempotent(tmp_path, monkeypatch) -> None:
    import sys
    from pathlib import Path

    from app.db.sqlite import bootstrap_sqlite

    repo_root = Path(__file__).resolve().parents[2]
    if str(repo_root) not in sys.path:
        sys.path.insert(0, str(repo_root))
    import scripts.d099v_transport_acceptance_closure as closure

    db_path = tmp_path / "corr.sqlite"
    sqlite_conn, _ = bootstrap_sqlite(db_path)
    comparison_id = _insert_correction_fixture(sqlite_conn)
    monkeypatch.setattr(closure, "LIVE_DB", db_path)
    monkeypatch.setattr(closure, "BACKUP_PATH", tmp_path / "missing-backup.sqlite")
    monkeypatch.setattr(closure, "COMPARISON_ID", comparison_id)

    before = sqlite_conn.execute(
        "SELECT COUNT(*) AS c FROM transport_comparison_corrections WHERE comparison_id = ?",
        (comparison_id,),
    ).fetchone()["c"]
    closure._backfill_correction(
        sqlite_conn,
        comparison_id,
        original_metrics={"adapted": {"structural_success_count": 0}},
        corrected_metrics={"adapted": {"structural_success_count": 12}},
        evidence_fp="evidence-fp",
    )
    after_first = sqlite_conn.execute(
        "SELECT COUNT(*) AS c FROM transport_comparison_corrections WHERE comparison_id = ?",
        (comparison_id,),
    ).fetchone()["c"]
    closure._backfill_correction(
        sqlite_conn,
        comparison_id,
        original_metrics={"adapted": {"structural_success_count": 0}},
        corrected_metrics={"adapted": {"structural_success_count": 12}},
        evidence_fp="evidence-fp",
    )
    after_second = sqlite_conn.execute(
        "SELECT COUNT(*) AS c FROM transport_comparison_corrections WHERE comparison_id = ?",
        (comparison_id,),
    ).fetchone()["c"]
    assert before == 1
    assert after_first == 1
    assert after_second == 1


def test_correction_does_not_create_authorization(tmp_path) -> None:
    from app.config import AppConfig
    from app.db.sqlite import bootstrap_sqlite
    from app.services.transport_adaptation_comparison_service import (
        TransportAdaptationComparisonService,
    )

    db_path = tmp_path / "corr.sqlite"
    sqlite_conn, _ = bootstrap_sqlite(db_path)
    comparison_id = _insert_correction_fixture(sqlite_conn)
    service = TransportAdaptationComparisonService(sqlite_conn, AppConfig())
    payload = service.get_comparison(comparison_id)
    assert payload is not None
    assert payload["authorization"] is None
    active = sqlite_conn.execute(
        "SELECT COUNT(*) AS c FROM transport_adaptation_authorizations WHERE status = 'active'"
    ).fetchone()["c"]
    assert active == 0

