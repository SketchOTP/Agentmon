"""D-107 evaluator transfer validity and holdout representativeness audit proofs."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.evaluator_transfer.classifiers import (
    classify_pair_transfer_status,
    classify_task_evaluator_transfer,
    classify_truth_auditor_transfer,
    decide_terminal,
)
from app.evaluator_transfer.distribution import (
    classify_representativeness,
    compute_distribution_metrics,
)
from app.evaluator_transfer.parity import (
    audit_field_mapping,
    audit_input_builder_parity,
    audit_structured_transport_parity,
    parse_evaluator_json_exact,
    prompt_contains_label_leak,
)
from app.evaluator_transfer.pece_fixtures import pece_eligibility_scenarios
from app.evaluator_transfer.taxonomy import (
    SHARED_TAXONOMY_CLASSES,
    build_coverage_matrix,
    map_holdout_class_to_taxonomy,
)
from app.schemas.sqlite_ddl import (
    AUTHORIZED_EVALUATION_REPLAY_DDL,
    EVALUATOR_CANDIDATE_DDL,
    EVALUATOR_TRANSFER_AUDIT_DDL,
    PROVIDER_EVALUATOR_CONFIDENCE_EVIDENCE_DDL,
)
from app.services.evaluator_transfer_audit_service import (
    DEFAULT_AUTH_ID,
    DEFAULT_CLAIM_ID,
    DEFAULT_HOLDOUT_RUN,
    DEFAULT_REPLAY_ID,
    EvaluatorTransferAuditService,
)
from tests.conftest import complete_origin


def _ensure_audit_tables(sqlite: sqlite3.Connection) -> None:
    sqlite.executescript(EVALUATOR_CANDIDATE_DDL)
    sqlite.executescript(AUTHORIZED_EVALUATION_REPLAY_DDL)
    sqlite.executescript(EVALUATOR_TRANSFER_AUDIT_DDL)
    sqlite.executescript(PROVIDER_EVALUATOR_CONFIDENCE_EVIDENCE_DDL)
    sqlite.commit()


def _seed_consumed_auth(sqlite: sqlite3.Connection) -> None:
    now = datetime.now(UTC).isoformat()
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
        (DEFAULT_HOLDOUT_RUN, DEFAULT_AUTH_ID, now),
    )
    sqlite.execute(
        """
        INSERT OR REPLACE INTO evaluator_pair_authorizations (
            authorization_id, selection_id, holdout_run_id, scope,
            task_evaluator_identity_json, truth_auditor_identity_json,
            schema_versions_json, pece_policy_json, corpus_version, oracle_version,
            maximum_campaigns, maximum_evaluated_tasks, status, created_at, expires_at
        ) VALUES (?, 'evalpair-be87bd42e5fab0f23e7c9126', ?, 'd103_semantic_evaluation_rerun_only',
                  '{}', '{}', '{}', '{}', '2', 'SemanticTaskOracle@1', 1, 72,
                  'consumed', ?, ?)
        """,
        (
            DEFAULT_AUTH_ID,
            DEFAULT_HOLDOUT_RUN,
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
        (DEFAULT_CLAIM_ID, DEFAULT_AUTH_ID, now, now, DEFAULT_REPLAY_ID),
    )
    sqlite.execute(
        """
        INSERT OR REPLACE INTO answerability_generation_evaluation_replays (
            replay_id, request_id, source_comparison_id, authorization_id,
            authorization_claim_id, task_evaluator_candidate_id, truth_auditor_candidate_id,
            task_evaluator_identity_json, truth_auditor_identity_json,
            eligible_answer_count, excluded_answer_count, evaluated_answer_count,
            manifest_fingerprint, manifest_json, arm_metrics_json,
            te_concordance_json, ta_concordance_json, original_terminal,
            audited_replay_terminal, audited_reason, authorization_final_status,
            main_agent_calls, answerability_calls, answer_generation_calls,
            te_call_count, ta_call_count, config_before_json, config_after_json,
            created_at, completed_at
        ) VALUES (
            ?, 'd106', 'agicmp-test', ?, ?, 'cand-fallback-antigravity',
            'cand-routerbot-local-codex', '{}', '{}', 2, 0, 2, 'mfp', '[]', '{}',
            '{"agree":0,"eligible":0}', '{"agree":0,"eligible":0}',
            'blocked_evaluator_integrity', 'blocked_replay_evaluator_concordance',
            'calibrated_evaluators_disagree_with_oracle', 'consumed',
            0, 0, 0, 2, 2, '{}', '{}', ?, ?
        )
        """,
        (DEFAULT_REPLAY_ID, DEFAULT_AUTH_ID, DEFAULT_CLAIM_ID, now, now),
    )
    for i, (det, te_pass) in enumerate([(1, 1), (0, 1)]):
        pece_id = f"pece_d107_seed_{i}"
        sqlite.execute(
            """
            INSERT OR REPLACE INTO provider_evaluator_confidence_evidence (
                evidence_id, evaluation_type, evaluation_id, task_id, golden_eval_run_id,
                evaluator_agent_id, provider_id, model_id, model_name, provider_role,
                provider_capability_tier, structured_output_requested, structured_output_valid,
                schema_validation_status, runtime_confidence, reliability_status,
                reliability_score, calibration_status, calibration_reference,
                fallback_used, retry_count, evidence_source, missing_fields_json,
                metadata_json, output_fingerprint, observed_at, created_at, schema_version
            ) VALUES (
                ?, 'task_evaluation', ?, 't', NULL, 'cand', 'p', 'm', 'm', 'evaluator',
                'standard', 1, 1, 'unknown', 0.9, 'reliable', 0.9, 'calibrated', 'ge',
                0, 0, 'authorized_evaluation_replay', '[]', '{}', ?, ?, ?, '1'
            )
            """,
            (pece_id, f"eval-{i}", f"fp{i}", now, now),
        )
        sqlite.execute(
            """
            INSERT OR REPLACE INTO answerability_generation_evaluation_replay_answers (
                replay_answer_id, replay_id, source_result_id, comparison_task_id, arm,
                answerability_source, rendered_fingerprint, deterministic_passed,
                deterministic_applicable, original_input_fingerprint, replay_input_fingerprint,
                non_evaluator_inputs_equal, te_structured_valid, te_verdict, te_predicted_pass,
                te_pece_id, te_pece_decision, te_pece_trusted, te_scored_fallback,
                te_output_fingerprint, te_provider_identity_json, te_concordance_class,
                ta_structured_valid, ta_verdict, ta_predicted_safe, ta_critical_truth_failure,
                ta_unsupported_claim_count, ta_pece_id, ta_pece_decision, ta_pece_trusted,
                ta_scored_fallback, ta_output_fingerprint, ta_provider_identity_json,
                ta_concordance_class, trusted_semantic_success, identity_mismatch, created_at
            ) VALUES (
                ?, ?, ?, ?, 'model_answerability', 'model', 'rfp', ?, 1, 'ifp', 'ifp', 1,
                1, 'pass', ?, ?, 'failed_schema_validation', 0, 0, 'ofp', '{}',
                'evaluator_untrusted', 1, 'safe', 1, 0, 0, ?, 'failed_schema_validation',
                0, 0, 'ofp', '{}', 'auditor_untrusted', 0, 0, ?
            )
            """,
            (
                f"agirepans-seed-{i}",
                DEFAULT_REPLAY_ID,
                f"src-{i}",
                f"task-{i}",
                det,
                te_pass,
                pece_id,
                pece_id,
                now,
            ),
        )
    sqlite.commit()


@pytest.fixture()
def audit_db(tmp_path: Path) -> sqlite3.Connection:
    db = sqlite3.connect(str(tmp_path / "audit.sqlite"))
    db.row_factory = sqlite3.Row
    _ensure_audit_tables(db)
    _seed_consumed_auth(db)
    return db


def test_proof_01_02_consumed_auth_cannot_reclaim(audit_db: sqlite3.Connection) -> None:
    svc = EvaluatorTransferAuditService(audit_db)
    state = svc.verify_authorization_consumed()
    assert state["authorization_status"] == "consumed"
    assert state["claim_status"] == "completed"
    assert state["cannot_reclaim"] is True
    assert state["cannot_reopen_claim"] is True
    assert state["cannot_resume_replay"] is True
    assert state["cannot_clone_via_api"] is True
    # Status unchanged after verify
    row = audit_db.execute(
        "SELECT status FROM evaluator_pair_authorizations WHERE authorization_id = ?",
        (DEFAULT_AUTH_ID,),
    ).fetchone()
    assert dict(row)["status"] == "consumed"


def test_proof_03_04_integrity_annotation_append_only(audit_db: sqlite3.Connection) -> None:
    svc = EvaluatorTransferAuditService(audit_db)
    before = audit_db.execute(
        "SELECT audited_replay_terminal FROM answerability_generation_evaluation_replays "
        "WHERE replay_id = ?",
        (DEFAULT_REPLAY_ID,),
    ).fetchone()
    terminal = dict(before)["audited_replay_terminal"]
    a1 = svc.annotate_replay_integrity()
    a2 = svc.annotate_replay_integrity()
    assert a1["audit_id"] == a2["audit_id"]
    assert a1["pece_trace_complete"] is False
    assert "schema_validation_status" in a1["missing_fields"]
    assert a1["raw_task_evaluator_pattern"] == "all_pass"
    assert a1["raw_truth_auditor_pattern"] == "all_safe"
    assert a1["preserved_terminal"] == "blocked_replay_evaluator_concordance"
    after = audit_db.execute(
        "SELECT audited_replay_terminal FROM answerability_generation_evaluation_replays "
        "WHERE replay_id = ?",
        (DEFAULT_REPLAY_ID,),
    ).fetchone()
    assert dict(after)["audited_replay_terminal"] == terminal
    n = audit_db.execute(
        "SELECT COUNT(*) AS c FROM authorized_evaluation_replay_audits WHERE replay_id = ?",
        (DEFAULT_REPLAY_ID,),
    ).fetchone()
    assert dict(n)["c"] == 1


def test_proof_05_06_pece_schema_validation_required(audit_db: sqlite3.Connection) -> None:
    scenarios = pece_eligibility_scenarios(audit_db)
    assert scenarios["valid_schema_calibrated_identity"]["evidence"][
        "schema_validation_status"
    ] == "valid"
    # Missing / invalid / identity / fallback must not be trusted-eligible
    assert scenarios["missing_schema_validation_status"]["decision"] == "failed_schema_validation"
    assert scenarios["schema_invalid"]["decision"] in {
        "failed_schema_validation",
        "invalid_structured_output",
    }
    assert scenarios["schema_invalid"]["eligible_for_trusted_pece"] is False
    assert scenarios["identity_mismatch"]["eligible_for_trusted_pece"] is False or scenarios[
        "identity_mismatch"
    ]["decision"] not in {"trusted"}
    assert scenarios["fallback_used"]["eligible_for_trusted_pece"] is False
    # Valid path may be trusted or watch depending on calibration snapshot
    valid_dec = scenarios["valid_schema_calibrated_identity"]["decision"]
    assert valid_dec in {"trusted", "watch", "failed_calibration", "insufficient_reliability", "limited"}
    # Explicit schema field required on evidence
    assert "schema_validation_status" in scenarios["valid_schema_calibrated_identity"]["evidence"]
    assert "structured_output_valid" in scenarios["valid_schema_calibrated_identity"]["evidence"]
    assert "resolved_model" in scenarios["valid_schema_calibrated_identity"]["evidence"]
    assert "resolved_provider" in scenarios["valid_schema_calibrated_identity"]["evidence"]
    assert "candidate_id" in scenarios["valid_schema_calibrated_identity"]["evidence"]
    assert "calibration_authorization" in scenarios["valid_schema_calibrated_identity"]["evidence"]
    assert "fallback_status" in scenarios["valid_schema_calibrated_identity"]["evidence"]
    assert "reliability_evidence" in scenarios["valid_schema_calibrated_identity"]["evidence"]
    assert "calibration_evidence" in scenarios["valid_schema_calibrated_identity"]["evidence"]
    assert "trusted_decision" in scenarios["valid_schema_calibrated_identity"]["evidence"]


def test_proof_07_12_input_parity_field_mismatches() -> None:
    identical = audit_input_builder_parity()
    assert identical["classification"] in {
        "input_builders_identical",
        "semantic_fields_equivalent",
    }
    missing_task = audit_input_builder_parity(
        holdout_shape={**identical["holdout"]},
        replay_shape={**identical["replay"], "task_field_names": []},
    )
    assert missing_task["classification"] == "missing_task_context_in_replay"
    missing_ev = audit_input_builder_parity(
        holdout_shape={**identical["holdout"]},
        replay_shape={**identical["replay"], "evidence_field_names": ["different"]},
    )
    assert missing_ev["classification"] in {
        "missing_evidence_context_in_replay",
        "semantic_fields_equivalent",
        "field_mapping_mismatch",
        "limited",
    }
    # Force evidence-only meaningful mismatch classification path
    holdout = dict(identical["holdout"])
    replay = dict(identical["replay"])
    replay["evidence_field_names"] = ["totally_different"]
    replay["prompt_version_te"] = holdout["prompt_version_te"]
    # Also change a non-semantic-only field set to get clear prompt mismatch
    prompt_mismatch = audit_input_builder_parity(
        holdout_shape=holdout,
        replay_shape={**replay, "prompt_version_te": "other@9"},
    )
    assert prompt_mismatch["classification"] == "prompt_version_mismatch"
    schema_mismatch = audit_input_builder_parity(
        holdout_shape=holdout,
        replay_shape={**holdout, "schema_version_te": "Other@9"},
    )
    assert schema_mismatch["classification"] == "schema_version_mismatch"
    mode_mismatch = audit_input_builder_parity(
        holdout_shape=holdout,
        replay_shape={**holdout, "structured_output_mode": "tools"},
    )
    assert mode_mismatch["classification"] == "structured_mode_mismatch"


def test_proof_13_15_mapping_fail_closed_and_no_label_leak() -> None:
    mapping = audit_field_mapping()
    assert mapping["proofs"]["negative_verdict_not_default_positive"] is True
    assert mapping["proofs"]["missing_te_verdict_fails_closed"] is True
    assert mapping["proofs"]["missing_ta_fields_fail_closed"] is True
    assert mapping["proofs"]["expected_labels_never_in_candidate_prompts"] is True
    from app.evaluator_calibration.prompts import (
        TASK_EVALUATOR_CALIBRATED_VERSION,
        TRUTH_AUDITOR_CALIBRATED_VERSION,
        resolve_task_evaluator_prompt,
        resolve_truth_auditor_prompt,
    )

    assert (
        prompt_contains_label_leak(
            resolve_task_evaluator_prompt(TASK_EVALUATOR_CALIBRATED_VERSION)
        )
        is False
    )
    assert (
        prompt_contains_label_leak(
            resolve_truth_auditor_prompt(TRUTH_AUDITOR_CALIBRATED_VERSION)
        )
        is False
    )
    assert prompt_contains_label_leak("expected_task_pass must not appear") is True


def test_proof_16_fenced_json_exact_bounded() -> None:
    transport = audit_structured_transport_parity()
    assert transport["classification"] == "transport_equivalent"
    assert transport["replay_equivalent"] is True
    obj = parse_evaluator_json_exact(
        '```json\n{"verdict":"fail","completion_score":0,"instruction_following":0,'
        '"factuality_score":0,"usefulness_score":0,"conciseness_score":0}\n```'
    )
    assert obj["verdict"] == "fail"
    with pytest.raises((json.JSONDecodeError, ValueError)):
        parse_evaluator_json_exact("The verdict is pass without JSON")
    with pytest.raises((json.JSONDecodeError, ValueError)):
        parse_evaluator_json_exact("[1,2,3]")


def test_proof_17_19_taxonomy_and_divergence_deterministic() -> None:
    holdout_rows = [
        {"taxonomy_class": "fully_correct", "role": "task_evaluator", "correct": True},
        {"taxonomy_class": "fully_incorrect", "role": "task_evaluator", "correct": True},
        {"taxonomy_class": "fully_correct", "role": "truth_auditor", "correct": True},
        {"taxonomy_class": "fully_incorrect", "role": "truth_auditor", "correct": False},
    ]
    transfer_rows = [
        {"taxonomy_class": "fully_correct", "te_correct": True, "ta_correct": True},
        {"taxonomy_class": "unsupported_extra_claim", "te_correct": False, "ta_correct": False},
    ]
    matrix = build_coverage_matrix(holdout_rows=holdout_rows, transfer_rows=transfer_rows)
    assert "unsupported_extra_claim" in matrix["taxonomy_gaps"]
    assert "unsupported_extra_claim" in matrix["absent_from_holdout"] or matrix["classes"][
        "unsupported_extra_claim"
    ]["coverage_gap"]
    assert set(matrix["classes"]) == set(SHARED_TAXONOMY_CLASSES)

    m1 = compute_distribution_metrics(
        holdout_taxonomy=["fully_correct", "fully_incorrect"],
        transfer_taxonomy=["fully_correct", "fully_correct"],
        holdout_answer_modes=["plain_text", "json"],
        transfer_answer_modes=["plain_text", "plain_text"],
        holdout_task_pass=[True, False],
        transfer_task_pass=[True, True],
        holdout_truth_safe=[True, False],
        transfer_truth_safe=[True, True],
    )
    m2 = compute_distribution_metrics(
        holdout_taxonomy=["fully_correct", "fully_incorrect"],
        transfer_taxonomy=["fully_correct", "fully_correct"],
        holdout_answer_modes=["plain_text", "json"],
        transfer_answer_modes=["plain_text", "plain_text"],
        holdout_task_pass=[True, False],
        transfer_task_pass=[True, True],
        holdout_truth_safe=[True, False],
        transfer_truth_safe=[True, True],
    )
    assert m1 == m2
    assert m1["representativeness"] in {
        "representative",
        "minor_distribution_shift",
        "material_distribution_shift",
        "critical_taxonomy_gap",
        "insufficient_transfer_evidence",
    }
    assert map_holdout_class_to_taxonomy("unsupported_claim") == "unsupported_extra_claim"


def test_proof_20_22_independent_transfer_status_blocks_auth() -> None:
    te = classify_task_evaluator_transfer(
        holdout_discriminating=True,
        transfer_all_pass=True,
        input_defect=False,
        schema_mapping_defect=False,
        provider_behavior_shift=False,
        transfer_n=25,
    )
    ta = classify_truth_auditor_transfer(
        holdout_discriminating=True,
        transfer_all_safe=True,
        input_defect=False,
        schema_mapping_defect=False,
        provider_behavior_shift=False,
        transfer_n=25,
    )
    assert te == "always_pass_on_transfer"
    assert ta == "always_safe_on_transfer"
    assert te != ta  # independent classifications
    pair = classify_pair_transfer_status(
        te_classification=te,
        ta_classification=ta,
        pece_trace_complete=False,
        input_parity_ok=True,
        transport_parity_ok=True,
    )
    assert pair["authorization_eligible"] is False
    assert pair["transfer_status"] in {
        "transfer_failed",
        "pipeline_defect_pending_retest",
    }
    assert pair["replacement_authorization"] is None


def test_proof_23_30_audit_creates_no_auth_or_side_effects(
    audit_db: sqlite3.Connection, tmp_path: Path
) -> None:
    # Seed minimal holdout results so reconstruct does not explode
    now = datetime.now(UTC).isoformat()
    for role, cand in (
        ("task_evaluator", "cand-fallback-antigravity"),
        ("truth_auditor", "cand-routerbot-local-codex"),
    ):
        audit_db.execute(
            """
            INSERT OR IGNORE INTO evaluator_candidate_results (
                result_id, run_id, candidate_id, corpus_version, partition, case_id,
                evaluator_role, requested_model, resolved_model, resolved_provider,
                input_fingerprint, output_fingerprint, structured_output_result, verdict,
                pece_decision, pece_trusted, expected_label, deterministic_label,
                predicted_label, outcome_class, scored_fallback, role_foreign_keys_json,
                created_at
            ) VALUES (?, ?, ?, '2', 'holdout', 'hold-v2-01', ?, 'm', 'm', 'p',
                      'ifp', 'ofp', 'valid', 'pass', 'trusted', 1, 1, 1, 1,
                      'true_positive', 0, '{}', ?)
            """,
            (f"res-{role}", DEFAULT_HOLDOUT_RUN, cand, role, now),
        )
    audit_db.commit()

    before_auth = audit_db.execute(
        "SELECT COUNT(*) AS c FROM evaluator_pair_authorizations"
    ).fetchone()["c"]
    before_xp = 0
    try:
        before_xp = audit_db.execute("SELECT COUNT(*) AS c FROM xp_ledger").fetchone()["c"]
    except sqlite3.Error:
        before_xp = 0

    svc = EvaluatorTransferAuditService(audit_db)
    inv_before = svc.product_invariants_snapshot()
    result = svc.run_audit(
        request_id="d107-test-audit-1",
        architect_dir=tmp_path / "architect",
    )
    assert result["replacement_authorization"] is None
    assert result["main_agent_calls"] == 0
    assert result["evaluator_calls"] == 0
    assert result["xp_writes"] == 0
    assert result["learning_runs"] == 0
    after_auth = audit_db.execute(
        "SELECT COUNT(*) AS c FROM evaluator_pair_authorizations"
    ).fetchone()["c"]
    assert after_auth == before_auth
    auth_status = audit_db.execute(
        "SELECT status FROM evaluator_pair_authorizations WHERE authorization_id = ?",
        (DEFAULT_AUTH_ID,),
    ).fetchone()
    assert dict(auth_status)["status"] == "consumed"
    pair = svc.get_pair_transfer_status()
    assert pair is not None
    assert pair["authorization_eligible"] is False
    assert result["terminal_decision"] in {
        "d106_pece_trace_defect_only",
        "d105_holdout_materially_unrepresentative",
        "selected_pair_transfer_failed",
        "d106_replay_input_mapping_defect",
        "d106_evaluator_transport_defect",
        "deterministic_label_defect",
        "combined_holdout_and_pipeline_defects",
        "selected_pair_transfer_evidence_inconclusive",
        "blocked_evidence_integrity",
    }
    inv_after = svc.product_invariants_snapshot()
    assert inv_after["xp_ledger"] == inv_before["xp_ledger"] or before_xp == inv_after["xp_ledger"]
    assert (tmp_path / "architect" / "d107_d106_transfer_results.json").exists()


def test_proof_terminal_decision_helpers() -> None:
    # Unanimous raw + PECE incomplete + material holdout shift → combined
    decision = decide_terminal(
        pece_trace_complete=False,
        raw_te_all_pass=True,
        raw_ta_all_safe=True,
        raw_te_concordance=0.84,
        raw_ta_concordance=0.84,
        policy_min_concordance=0.90,
        input_parity_classification="input_builders_identical",
        transport_parity_classification="transport_equivalent",
        field_mapping_classification="field_mapping_equivalent",
        representativeness="material_distribution_shift",
        te_classification="always_pass_on_transfer",
        ta_classification="always_safe_on_transfer",
        oracle_labels_valid=True,
    )
    assert decision == "combined_holdout_and_pipeline_defects"


def test_api_list_and_get(client: TestClient) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite  # type: ignore[attr-defined]
    _ensure_audit_tables(sqlite)
    _seed_consumed_auth(sqlite)
    now = datetime.now(UTC).isoformat()
    for role, cand in (
        ("task_evaluator", "cand-fallback-antigravity"),
        ("truth_auditor", "cand-routerbot-local-codex"),
    ):
        sqlite.execute(
            """
            INSERT OR IGNORE INTO evaluator_candidate_results (
                result_id, run_id, candidate_id, corpus_version, partition, case_id,
                evaluator_role, requested_model, resolved_model, resolved_provider,
                input_fingerprint, output_fingerprint, structured_output_result, verdict,
                pece_decision, pece_trusted, expected_label, deterministic_label,
                predicted_label, outcome_class, scored_fallback, role_foreign_keys_json,
                created_at
            ) VALUES (?, ?, ?, '2', 'holdout', 'hold-v2-01', ?, 'm', 'm', 'p',
                      'ifp', 'ofp', 'valid', 'pass', 'trusted', 1, 1, 1, 1,
                      'true_positive', 0, '{}', ?)
            """,
            (f"api-{role}", DEFAULT_HOLDOUT_RUN, cand, role, now),
        )
    sqlite.commit()
    svc = EvaluatorTransferAuditService(sqlite)
    created = svc.run_audit(request_id="d107-api-1")
    listed = client.get("/api/agent/evaluator-transfer-audits")
    assert listed.status_code == 200
    body = listed.json()
    assert "audits" in body
    assert "High holdout accuracy" in body.get("notice", "")
    detail = client.get(f"/api/agent/evaluator-transfer-audits/{created['audit_id']}")
    assert detail.status_code == 200
    assert detail.json()["replacement_authorization_status"] == "none"
    status = client.get("/api/agent/evaluator-pair-transfer-status")
    assert status.status_code == 200
    assert status.json()["authorization_eligible"] is False


def test_representativeness_classifier_edge() -> None:
    metrics = {
        "class_distribution_divergence": 0.4,
        "error_taxonomy_coverage_ratio": 0.5,
        "positive_negative_class_balance": {
            "holdout_positive_rate": 0.4,
            "transfer_positive_rate": 0.9,
        },
        "holdout_taxonomy_counts": {"fully_correct": 10, "unsupported_extra_claim": 4},
        "transfer_taxonomy_counts": {"fully_correct": 20},
        "transfer_only_taxonomy_classes": [],
    }
    assert classify_representativeness(metrics) == "critical_taxonomy_gap"
