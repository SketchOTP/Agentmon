"""PECE trust eligibility helpers for D-107D fixture verification.

Behavioral proof that corrected PECE traces require explicit
schema_validation_status and related trust fields.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from app.services.evolution_evaluation_confidence_gate_service import (
    validate_evaluation_confidence,
)
from app.services.provider_evaluator_confidence_evidence_service import (
    RELIABILITY_STATE_KEY,
    ProviderEvaluatorConfidenceEvidenceService,
)
from app.services.provider_service import StructuredOutputTrace


def build_calibrated_trace(
    *,
    schema_validation_status: str = "valid",
    structured_output_valid: bool = True,
    fallback_used: bool = False,
    provider_id: str = "prov-test",
    model_id: str = "model-test",
    model_name: str = "model-test",
    output_fingerprint: str = "fp-test-001",
) -> StructuredOutputTrace:
    return StructuredOutputTrace(
        structured_output_requested=True,
        structured_output_valid=structured_output_valid,
        schema_validation_status=schema_validation_status,
        provider_id=provider_id,
        model_id=model_id,
        model_name=model_name,
        provider_role="evaluator",
        fallback_used=fallback_used,
        retry_count=0,
        output_fingerprint=output_fingerprint,
    )


def persist_and_validate_pece(
    sqlite: sqlite3.Connection,
    *,
    evaluation_id: str,
    trace: StructuredOutputTrace,
    candidate_id: str = "cand-fallback-antigravity",
    calibration_authorization: str = "evalcauth-test",
    seed_reliability: bool = True,
) -> dict[str, Any]:
    """Persist PECE from a trace and return trust gate decision + evidence fields."""
    if seed_reliability:
        sqlite.execute(
            """
            CREATE TABLE IF NOT EXISTS system_state (
                key TEXT PRIMARY KEY,
                value_json TEXT NOT NULL DEFAULT '{}',
                updated_at TEXT NOT NULL DEFAULT ''
            )
            """
        )
        sqlite.execute(
            """
            CREATE TABLE IF NOT EXISTS golden_eval_runs (
                run_id TEXT PRIMARY KEY,
                reliability_score REAL,
                created_at TEXT
            )
            """
        )
        sqlite.execute(
            """
            CREATE TABLE IF NOT EXISTS provider_capability_tests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                provider_id TEXT,
                test_name TEXT,
                passed INTEGER,
                capability_tier TEXT,
                tested_at TEXT
            )
            """
        )
        try:
            sqlite.execute(
                "INSERT OR IGNORE INTO golden_eval_runs (run_id, reliability_score, created_at) "
                "VALUES ('ge-cal-d107', 0.95, '2026-07-17T00:00:00Z')"
            )
        except sqlite3.Error:
            pass
        sqlite.execute(
            "INSERT OR REPLACE INTO system_state (key, value_json, updated_at) VALUES (?, ?, ?)",
            (
                RELIABILITY_STATE_KEY,
                json.dumps({"run_id": "ge-cal-d107", "reliability_score": 0.95}),
                "2026-07-17T00:00:00Z",
            ),
        )
        sqlite.commit()

    svc = ProviderEvaluatorConfidenceEvidenceService(sqlite)
    pece_id = svc.persist_from_structured_trace(
        evaluation_type="task_evaluation",
        evaluation_id=evaluation_id,
        task_id="task-d107",
        evaluator_agent_id=candidate_id,
        trace=trace,
        evidence_source="d107_pece_fixture",
        metadata={
            "candidate_id": candidate_id,
            "calibration_authorization": calibration_authorization,
            "requested_model": trace.model_name,
            "resolved_model": trace.model_id,
            "resolved_provider": trace.provider_id,
            "fallback_status": bool(trace.fallback_used),
        },
        runtime_confidence=0.9,
    )
    sqlite.commit()
    row = sqlite.execute(
        "SELECT * FROM provider_evaluator_confidence_evidence WHERE evidence_id = ?",
        (pece_id,),
    ).fetchone()
    evidence = dict(row) if row else {}
    decision = validate_evaluation_confidence(
        sqlite,
        evaluation_type="task_evaluation",
        evaluation_id=evaluation_id,
        confidence_evidence_id=pece_id,
        target_stage="Trained",
    )
    trusted = decision.get("decision") in {"trusted", "watch"} and not trace.fallback_used
    identity_ok = bool(trace.provider_id) and bool(trace.model_id or trace.model_name)
    return {
        "pece_id": pece_id,
        "evidence": {
            "schema_validation_status": evidence.get("schema_validation_status"),
            "structured_output_valid": bool(evidence.get("structured_output_valid")),
            "requested_model": trace.model_name,
            "resolved_model": evidence.get("model_id") or evidence.get("model_name"),
            "resolved_provider": evidence.get("provider_id"),
            "candidate_id": candidate_id,
            "calibration_authorization": calibration_authorization,
            "fallback_status": bool(evidence.get("fallback_used")),
            "reliability_evidence": evidence.get("reliability_status"),
            "calibration_evidence": evidence.get("calibration_status"),
            "trusted_decision": decision.get("decision"),
        },
        "decision": decision.get("decision"),
        "eligible_for_trusted_pece": bool(trusted and identity_ok),
        "gate": decision,
    }


def pece_eligibility_scenarios(sqlite: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    """Run the five D-107D required scenarios."""
    out: dict[str, dict[str, Any]] = {}

    out["valid_schema_calibrated_identity"] = persist_and_validate_pece(
        sqlite,
        evaluation_id="d107-pece-valid",
        trace=build_calibrated_trace(schema_validation_status="valid"),
    )

    out["missing_schema_validation_status"] = persist_and_validate_pece(
        sqlite,
        evaluation_id="d107-pece-missing-schema",
        trace=build_calibrated_trace(schema_validation_status="unknown"),
    )

    out["schema_invalid"] = persist_and_validate_pece(
        sqlite,
        evaluation_id="d107-pece-invalid",
        trace=build_calibrated_trace(
            schema_validation_status="invalid", structured_output_valid=False
        ),
    )

    out["identity_mismatch"] = persist_and_validate_pece(
        sqlite,
        evaluation_id="d107-pece-identity",
        trace=build_calibrated_trace(
            schema_validation_status="valid",
            provider_id="",
            model_id="",
            model_name="",
        ),
    )

    out["fallback_used"] = persist_and_validate_pece(
        sqlite,
        evaluation_id="d107-pece-fallback",
        trace=build_calibrated_trace(
            schema_validation_status="valid", fallback_used=True
        ),
    )
    return out
