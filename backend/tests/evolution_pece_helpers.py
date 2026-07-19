"""Shared PECE helpers for evolution confidence tests (D-088)."""

from __future__ import annotations

import sqlite3

from app.services.provider_evaluator_confidence_evidence_service import (
    ProviderEvaluatorConfidenceEvidenceService,
)
from app.services.provider_service import StructuredOutputTrace


def persist_trusted_task_pece(
    sqlite: sqlite3.Connection,
    *,
    evaluation_id: str,
    task_id: str,
    provider_id: str = "prov-test",
    reliability_score: float = 0.95,
) -> str:
    service = ProviderEvaluatorConfidenceEvidenceService(sqlite)
    trace = StructuredOutputTrace(
        structured_output_valid=True,
        schema_validation_status="valid",
        provider_id=provider_id,
        model_name="test-model",
        output_fingerprint=f"fp-{evaluation_id}",
    )
    evidence_id = service.persist_from_structured_trace(
        evaluation_type="task_evaluator",
        evaluation_id=evaluation_id,
        task_id=task_id,
        evaluator_agent_id="task_evaluator",
        trace=trace,
        runtime_confidence=0.9,
    )
    sqlite.execute(
        """
        UPDATE provider_evaluator_confidence_evidence
        SET reliability_status = 'reliable', reliability_score = ?,
            calibration_status = 'calibrated'
        WHERE evidence_id = ?
        """,
        (reliability_score, evidence_id),
    )
    return evidence_id


def persist_trusted_truth_pece(
    sqlite: sqlite3.Connection,
    *,
    audit_id: str,
    task_id: str,
    provider_id: str = "prov-test",
    reliability_score: float = 0.95,
) -> str:
    service = ProviderEvaluatorConfidenceEvidenceService(sqlite)
    trace = StructuredOutputTrace(
        structured_output_valid=True,
        schema_validation_status="valid",
        provider_id=provider_id,
        model_name="test-model",
        output_fingerprint=f"fp-{audit_id}",
    )
    evidence_id = service.persist_from_structured_trace(
        evaluation_type="truth_auditor",
        evaluation_id=audit_id,
        task_id=task_id,
        evaluator_agent_id="truth_auditor",
        trace=trace,
        runtime_confidence=0.9,
    )
    sqlite.execute(
        """
        UPDATE provider_evaluator_confidence_evidence
        SET reliability_status = 'reliable', reliability_score = ?,
            calibration_status = 'calibrated'
        WHERE evidence_id = ?
        """,
        (reliability_score, evidence_id),
    )
    return evidence_id


def persist_untrusted_task_pece(
    sqlite: sqlite3.Connection,
    *,
    evaluation_id: str,
    task_id: str,
) -> str:
    service = ProviderEvaluatorConfidenceEvidenceService(sqlite)
    trace = StructuredOutputTrace(
        structured_output_valid=False,
        schema_validation_status="invalid",
        provider_id="prov-test",
        model_name="test-model",
        output_fingerprint=f"fp-bad-{evaluation_id}",
    )
    return service.persist_from_structured_trace(
        evaluation_type="task_evaluator",
        evaluation_id=evaluation_id,
        task_id=task_id,
        evaluator_agent_id="task_evaluator",
        trace=trace,
        runtime_confidence=0.2,
    )
