"""Read-only provider/evaluator confidence validation for evolution gates (D-087).

Loads persisted PECE records and evaluates trust against stage policy.
No writes, provider calls, evaluations, or reliability mutation.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from typing import Any

from app.services.provider_evaluator_confidence_evidence_service import (
    ProviderEvaluatorConfidenceEvidenceService,
    SCHEMA_VERSION,
)

ConfidenceDecision = str

_SUPPORTED_SCHEMA_VERSIONS: frozenset[str] = frozenset({SCHEMA_VERSION})

_BLOCKING_DECISIONS: frozenset[str] = frozenset(
    {
        "untrusted",
        "missing_evidence",
        "legacy_missing",
        "invalid_structured_output",
        "failed_schema_validation",
        "failed_calibration",
        "insufficient_reliability",
        "inconsistent_linkage",
        "limited",
    }
)

_DEFAULT_TRUST_POLICY: dict[str, Any] = {
    "required": True,
    "minimum_reliability_status": "reliable",
    "minimum_reliability_score": 0.8,
    "required_calibration_status": "calibrated",
    "structured_output_required": True,
    "schema_validation_required": True,
    "provider_identity_required": True,
    "model_identity_required": True,
    "evaluator_identity_required": False,
    "fallback_allowed": True,
    "maximum_retry_count": 3,
    "watch_allowed": False,
}

_STAGE_CONFIDENCE_TRUST_POLICY: dict[str, dict[str, Any]] = {
    "Hatchling": {
        "required": False,
        "watch_allowed": True,
        "minimum_reliability_status": "watch",
        "minimum_reliability_score": 0.6,
        "required_calibration_status": "missing",
        "structured_output_required": False,
        "schema_validation_required": False,
        "provider_identity_required": False,
        "model_identity_required": False,
        "evaluator_identity_required": False,
    },
    "Trained": {
        "required": True,
        "watch_allowed": True,
        "minimum_reliability_status": "watch",
        "minimum_reliability_score": 0.6,
        "required_calibration_status": "calibrated",
        "structured_output_required": True,
        "schema_validation_required": True,
        "provider_identity_required": True,
        "model_identity_required": True,
        "evaluator_identity_required": False,
    },
    "Specialist": {
        "required": True,
        "watch_allowed": False,
        "minimum_reliability_status": "reliable",
        "minimum_reliability_score": 0.8,
        "required_calibration_status": "calibrated",
        "structured_output_required": True,
        "schema_validation_required": True,
        "provider_identity_required": True,
        "model_identity_required": True,
        "evaluator_identity_required": True,
    },
    "Veteran": {
        "required": True,
        "watch_allowed": False,
        "minimum_reliability_status": "reliable",
        "minimum_reliability_score": 0.8,
        "required_calibration_status": "calibrated",
        "structured_output_required": True,
        "schema_validation_required": True,
        "provider_identity_required": True,
        "model_identity_required": True,
        "evaluator_identity_required": True,
    },
    "Elite": {
        "required": True,
        "watch_allowed": False,
        "minimum_reliability_status": "reliable",
        "minimum_reliability_score": 0.85,
        "required_calibration_status": "calibrated",
        "structured_output_required": True,
        "schema_validation_required": True,
        "provider_identity_required": True,
        "model_identity_required": True,
        "evaluator_identity_required": True,
        "fallback_allowed": False,
    },
}


_STAGE_TASK_TRUTH_COVERAGE_POLICY: dict[str, dict[str, Any]] = {
    "Hatchling": {
        "minimum_trusted_task_evaluation_count": 0,
        "minimum_task_confidence_coverage_ratio": 0.0,
        "minimum_trusted_truth_audit_count": 0,
        "minimum_truth_confidence_coverage_ratio": 0.0,
        "maximum_untrusted_critical_claims": 999,
    },
    "Trained": {
        "minimum_trusted_task_evaluation_count": 10,
        "minimum_task_confidence_coverage_ratio": 0.9,
        "minimum_trusted_truth_audit_count": 10,
        "minimum_truth_confidence_coverage_ratio": 0.9,
        "maximum_untrusted_critical_claims": 0,
    },
    "Specialist": {
        "minimum_trusted_task_evaluation_count": 10,
        "minimum_task_confidence_coverage_ratio": 0.95,
        "minimum_trusted_truth_audit_count": 10,
        "minimum_truth_confidence_coverage_ratio": 0.95,
        "maximum_untrusted_critical_claims": 0,
    },
    "Veteran": {
        "minimum_trusted_task_evaluation_count": 15,
        "minimum_task_confidence_coverage_ratio": 0.95,
        "minimum_trusted_truth_audit_count": 15,
        "minimum_truth_confidence_coverage_ratio": 0.95,
        "maximum_untrusted_critical_claims": 0,
    },
    "Elite": {
        "minimum_trusted_task_evaluation_count": 20,
        "minimum_task_confidence_coverage_ratio": 1.0,
        "minimum_trusted_truth_audit_count": 20,
        "minimum_truth_confidence_coverage_ratio": 1.0,
        "maximum_untrusted_critical_claims": 0,
    },
}


def stage_task_truth_coverage_policy(target_stage: str | None) -> dict[str, Any]:
    stage_key = target_stage or "Trained"
    base = dict(_STAGE_TASK_TRUTH_COVERAGE_POLICY.get("Trained"))
    stage = _STAGE_TASK_TRUTH_COVERAGE_POLICY.get(stage_key)
    if stage is None:
        return {"configured": False, **base}
    merged = dict(base)
    merged.update(stage)
    merged["configured"] = True
    trust = stage_confidence_trust_policy(stage_key)
    merged.update(trust)
    return merged


def stage_confidence_trust_policy(target_stage: str | None) -> dict[str, Any]:
    stage_key = target_stage or "Trained"
    stage = _STAGE_CONFIDENCE_TRUST_POLICY.get(
        stage_key, _STAGE_CONFIDENCE_TRUST_POLICY["Trained"]
    )
    merged = dict(_DEFAULT_TRUST_POLICY)
    merged.update(stage)
    return merged


def _stable_digest(payload: object) -> str:
    encoded = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()[:16]


def _reliability_rank(status: str | None) -> int:
    order = {"untrusted": 0, "missing": 1, "watch": 2, "degraded": 2, "reliable": 3}
    return order.get(str(status or "missing"), 0)


def _calibration_blocking(status: str | None) -> bool:
    return str(status or "missing").lower() in {
        "missing",
        "unknown",
        "failed",
        "rejected",
        "incompatible",
        "expired",
    }


def _load_run(sqlite: sqlite3.Connection, run_id: str) -> sqlite3.Row | None:
    return sqlite.execute(
        """
        SELECT id, status, provider_id, model_name, confidence_evidence_id,
               fixtures_passed, fixtures_total, reliability_score, completed_at
        FROM golden_eval_runs
        WHERE id = ?
        """,
        (run_id,),
    ).fetchone()


def _pece_exists_for_evaluation_type(
    sqlite: sqlite3.Connection, evaluation_type: str
) -> bool:
    row = sqlite.execute(
        """
        SELECT 1 FROM provider_evaluator_confidence_evidence
        WHERE evaluation_type = ?
        LIMIT 1
        """,
        (evaluation_type,),
    ).fetchone()
    return row is not None


def _pece_exists_for_golden_eval(sqlite: sqlite3.Connection) -> bool:
    return _pece_exists_for_evaluation_type(sqlite, "golden_eval")


def _resolve_evidence(
    sqlite: sqlite3.Connection,
    *,
    evaluation_type: str,
    evaluation_id: str,
    confidence_evidence_id: str | None,
) -> tuple[dict[str, Any] | None, str | None]:
    service = ProviderEvaluatorConfidenceEvidenceService(sqlite)
    if confidence_evidence_id:
        record = service.get_by_id(confidence_evidence_id)
        if record is None:
            return None, "missing_evidence"
        return record, None

    rows = sqlite.execute(
        """
        SELECT * FROM provider_evaluator_confidence_evidence
        WHERE evaluation_type = ? AND evaluation_id = ?
        ORDER BY observed_at DESC, evidence_id ASC
        LIMIT 1
        """,
        (evaluation_type, evaluation_id),
    ).fetchall()
    if rows:
        return service._row_to_record(rows[0]), None

    rows = sqlite.execute(
        """
        SELECT * FROM provider_evaluator_confidence_evidence
        WHERE golden_eval_run_id = ?
        ORDER BY observed_at DESC, evidence_id ASC
        LIMIT 1
        """,
        (evaluation_id,),
    ).fetchall()
    if rows:
        return service._row_to_record(rows[0]), None

    if evaluation_type == "golden_eval" and _pece_exists_for_golden_eval(sqlite):
        return None, "missing_evidence"
    if evaluation_type == "task_evaluator" and _pece_exists_for_evaluation_type(
        sqlite, "task_evaluator"
    ):
        return None, "missing_evidence"
    if evaluation_type == "truth_auditor" and _pece_exists_for_evaluation_type(
        sqlite, "truth_auditor"
    ):
        return None, "missing_evidence"
    return None, "legacy_missing"


def _verify_linkage(
    *,
    run: sqlite3.Row,
    evidence: dict[str, Any],
    evaluation_type: str,
    evaluation_id: str,
) -> tuple[bool, list[str]]:
    blocking: list[str] = []
    run_link = str(run["confidence_evidence_id"] or "")
    evidence_id = str(evidence.get("evidence_id") or "")

    if run_link and evidence_id and run_link != evidence_id:
        blocking.append("run.confidence_evidence_id conflicts with resolved evidence_id")
    if str(evidence.get("evaluation_type") or "") != evaluation_type:
        blocking.append("evidence.evaluation_type mismatch")
    if str(evidence.get("evaluation_id") or "") != evaluation_id:
        blocking.append("evidence.evaluation_id mismatch")
    if evaluation_type == "golden_eval":
        golden_link = str(evidence.get("golden_eval_run_id") or "")
        if golden_link and golden_link != evaluation_id:
            blocking.append("evidence.golden_eval_run_id mismatch")

    schema_version = str(evidence.get("schema_version") or "")
    if schema_version and schema_version not in _SUPPORTED_SCHEMA_VERSIONS:
        blocking.append(f"unsupported schema_version={schema_version}")

    return len(blocking) == 0, blocking


def _evaluate_trust(
    evidence: dict[str, Any],
    *,
    policy: dict[str, Any],
) -> tuple[ConfidenceDecision, bool, list[str], list[str], list[str]]:
    missing_fields: list[str] = list(evidence.get("missing_fields") or [])
    blocking_reasons: list[str] = []
    warnings: list[str] = []

    if evidence.get("legacy_status") == "legacy_missing":
        return "legacy_missing", False, missing_fields, ["Legacy evaluation lacks trust evidence."], warnings

    if not evidence.get("structured_output_valid", False):
        if policy.get("structured_output_required"):
            return (
                "invalid_structured_output",
                False,
                missing_fields,
                ["Structured output validity required but evidence reports invalid output."],
                warnings,
            )
        warnings.append("Structured output invalid; not required at this stage.")

    schema_status = str(evidence.get("schema_validation_status") or "unknown").lower()
    if schema_status in {"invalid", "failed"}:
        if policy.get("schema_validation_required"):
            return (
                "failed_schema_validation",
                False,
                missing_fields,
                [f"Schema validation status is {schema_status}."],
                warnings,
            )
    elif schema_status in {"missing", "unknown"}:
        if policy.get("schema_validation_required"):
            missing_fields = list(dict.fromkeys([*missing_fields, "schema_validation_status"]))
            return (
                "failed_schema_validation",
                False,
                missing_fields,
                ["Schema validation evidence is missing."],
                warnings,
            )

    cal_status = str(evidence.get("calibration_status") or "missing").lower()
    required_cal = str(policy.get("required_calibration_status") or "calibrated").lower()
    if required_cal not in {"", "missing"} and _calibration_blocking(cal_status):
        return (
            "failed_calibration",
            False,
            missing_fields,
            [f"Calibration status {cal_status} does not satisfy policy."],
            warnings,
        )

    rel_status = str(evidence.get("reliability_status") or "missing")
    min_rel_status = str(policy.get("minimum_reliability_status") or "reliable")
    if _reliability_rank(rel_status) < _reliability_rank(min_rel_status):
        if rel_status == "watch" and policy.get("watch_allowed"):
            warnings.append("Reliability is watch-level; permitted by stage policy.")
        else:
            return (
                "insufficient_reliability",
                False,
                missing_fields,
                [f"Reliability status {rel_status} below policy minimum {min_rel_status}."],
                warnings,
            )

    rel_score = evidence.get("reliability_score")
    min_score = policy.get("minimum_reliability_score")
    if min_score is not None and rel_score is not None:
        if float(rel_score) < float(min_score):
            if rel_status == "watch" and policy.get("watch_allowed"):
                warnings.append("Reliability score below minimum but watch allowed.")
            else:
                return (
                    "insufficient_reliability",
                    False,
                    missing_fields,
                    [
                        f"Reliability score {float(rel_score):.2f} "
                        f"below policy minimum {float(min_score):.2f}."
                    ],
                    warnings,
                )

    if policy.get("provider_identity_required") and not evidence.get("provider_id"):
        missing_fields = list(dict.fromkeys([*missing_fields, "provider_id"]))
        return (
            "untrusted",
            False,
            missing_fields,
            ["Provider identity is required but missing from evidence."],
            warnings,
        )

    if policy.get("model_identity_required") and not (
        evidence.get("model_id") or evidence.get("model_name")
    ):
        missing_fields = list(dict.fromkeys([*missing_fields, "model_id"]))
        return (
            "untrusted",
            False,
            missing_fields,
            ["Model identity is required but missing from evidence."],
            warnings,
        )

    if policy.get("evaluator_identity_required") and not evidence.get("evaluator_agent_id"):
        missing_fields = list(dict.fromkeys([*missing_fields, "evaluator_agent_id"]))
        return (
            "untrusted",
            False,
            missing_fields,
            ["Evaluator identity is required but missing from evidence."],
            warnings,
        )

    if evidence.get("fallback_used") and not policy.get("fallback_allowed", True):
        return (
            "untrusted",
            False,
            missing_fields,
            ["Fallback provider was used but is not permitted at this stage."],
            warnings,
        )

    max_retry = int(policy.get("maximum_retry_count") or 3)
    retry_count = int(evidence.get("retry_count") or 0)
    if retry_count > max_retry:
        return (
            "untrusted",
            False,
            missing_fields,
            [f"Retry count {retry_count} exceeds policy maximum {max_retry}."],
            warnings,
        )

    if warnings and policy.get("watch_allowed"):
        return "watch", True, missing_fields, [], warnings
    if rel_status == "watch" and policy.get("watch_allowed"):
        return "watch", True, missing_fields, [], warnings
    return "trusted", True, missing_fields, [], warnings


def validate_evaluation_confidence(
    sqlite: sqlite3.Connection,
    *,
    evaluation_type: str,
    evaluation_id: str,
    confidence_evidence_id: str | None = None,
    target_stage: str | None = None,
    trust_policy: dict[str, Any] | None = None,
    output_fingerprint: str | None = None,
) -> dict[str, Any]:
    """Validate persisted PECE evidence for an evaluation (read-only)."""
    policy = trust_policy or stage_confidence_trust_policy(target_stage)
    empty = {
        "decision": "missing_evidence",
        "satisfied": False if policy.get("required", True) else True,
        "evidence_id": None,
        "provider_id": None,
        "model_id": None,
        "model_name": None,
        "evaluator_agent_id": None,
        "reliability_status": None,
        "reliability_score": None,
        "calibration_status": None,
        "structured_output_valid": False,
        "schema_validation_status": "missing",
        "fallback_used": False,
        "retry_count": 0,
        "missing_fields": [],
        "blocking_reasons": [],
        "warnings": [],
        "source_fingerprint": _stable_digest(
            {
                "evaluation_type": evaluation_type,
                "evaluation_id": evaluation_id,
                "decision": "missing_evidence",
            }
        ),
        "policy": policy,
    }

    if evaluation_type == "golden_eval":
        run = _load_run(sqlite, evaluation_id)
        if run is None:
            empty["decision"] = "missing_evidence"
            empty["blocking_reasons"] = ["Golden Eval run not found for confidence validation."]
            empty["satisfied"] = False
            return empty
        if str(run["status"] or "") != "completed":
            empty["decision"] = "limited"
            empty["blocking_reasons"] = ["Golden Eval run is not completed."]
            empty["satisfied"] = False
            return empty
        link_id = confidence_evidence_id or (
            str(run["confidence_evidence_id"]) if run["confidence_evidence_id"] else None
        )
    else:
        run = None
        link_id = confidence_evidence_id

    evidence, missing_decision = _resolve_evidence(
        sqlite,
        evaluation_type=evaluation_type,
        evaluation_id=evaluation_id,
        confidence_evidence_id=link_id,
    )

    if evidence is None:
        decision = missing_decision or "missing_evidence"
        required = bool(policy.get("required", True))
        blocking = []
        if decision == "legacy_missing":
            blocking.append("Legacy evaluation lacks trust evidence.")
        elif decision == "missing_evidence":
            blocking.append("Evaluation is missing required confidence evidence.")
        else:
            blocking.append(f"Confidence evidence unavailable ({decision}).")
        return {
            **empty,
            "decision": decision,
            "satisfied": not required,
            "blocking_reasons": blocking if required else [],
        }

    if run is not None:
        linked, linkage_issues = _verify_linkage(
            run=run,
            evidence=evidence,
            evaluation_type=evaluation_type,
            evaluation_id=evaluation_id,
        )
        if not linked:
            return {
                **empty,
                "decision": "inconsistent_linkage",
                "satisfied": False,
                "evidence_id": evidence.get("evidence_id"),
                "provider_id": evidence.get("provider_id"),
                "model_id": evidence.get("model_id"),
                "model_name": evidence.get("model_name"),
                "evaluator_agent_id": evidence.get("evaluator_agent_id"),
                "reliability_status": evidence.get("reliability_status"),
                "reliability_score": evidence.get("reliability_score"),
                "calibration_status": evidence.get("calibration_status"),
                "structured_output_valid": bool(evidence.get("structured_output_valid")),
                "schema_validation_status": evidence.get("schema_validation_status"),
                "fallback_used": bool(evidence.get("fallback_used")),
                "retry_count": int(evidence.get("retry_count") or 0),
                "missing_fields": list(evidence.get("missing_fields") or []),
                "blocking_reasons": linkage_issues,
                "policy": policy,
                "source_fingerprint": _stable_digest(
                    {
                        "evaluation_type": evaluation_type,
                        "evaluation_id": evaluation_id,
                        "evidence_id": evidence.get("evidence_id"),
                        "decision": "inconsistent_linkage",
                    }
                ),
            }

    if output_fingerprint and evidence.get("output_fingerprint"):
        if str(evidence["output_fingerprint"]) != output_fingerprint:
            return {
                **empty,
                "decision": "inconsistent_linkage",
                "satisfied": False,
                "evidence_id": evidence.get("evidence_id"),
                "provider_id": evidence.get("provider_id"),
                "model_id": evidence.get("model_id"),
                "model_name": evidence.get("model_name"),
                "evaluator_agent_id": evidence.get("evaluator_agent_id"),
                "reliability_status": evidence.get("reliability_status"),
                "reliability_score": evidence.get("reliability_score"),
                "calibration_status": evidence.get("calibration_status"),
                "structured_output_valid": bool(evidence.get("structured_output_valid")),
                "schema_validation_status": evidence.get("schema_validation_status"),
                "fallback_used": bool(evidence.get("fallback_used")),
                "retry_count": int(evidence.get("retry_count") or 0),
                "missing_fields": list(evidence.get("missing_fields") or []),
                "blocking_reasons": ["output_fingerprint does not match accepted run output."],
                "policy": policy,
                "source_fingerprint": _stable_digest(
                    {
                        "evaluation_type": evaluation_type,
                        "evaluation_id": evaluation_id,
                        "evidence_id": evidence.get("evidence_id"),
                        "decision": "inconsistent_linkage",
                    }
                ),
            }

    decision, satisfied, missing_fields, blocking_reasons, warnings = _evaluate_trust(
        evidence, policy=policy
    )
    if not policy.get("required", True):
        satisfied = True if decision in {"trusted", "watch"} else satisfied

    fingerprint_payload = {
        "evaluation_type": evaluation_type,
        "evaluation_id": evaluation_id,
        "evidence_id": evidence.get("evidence_id"),
        "decision": decision,
        "provider_id": evidence.get("provider_id"),
        "model_id": evidence.get("model_id"),
        "reliability_status": evidence.get("reliability_status"),
        "calibration_status": evidence.get("calibration_status"),
        "schema_validation_status": evidence.get("schema_validation_status"),
        "structured_output_valid": evidence.get("structured_output_valid"),
    }

    return {
        "decision": decision,
        "satisfied": satisfied and decision not in _BLOCKING_DECISIONS,
        "evidence_id": evidence.get("evidence_id"),
        "provider_id": evidence.get("provider_id"),
        "model_id": evidence.get("model_id"),
        "model_name": evidence.get("model_name"),
        "evaluator_agent_id": evidence.get("evaluator_agent_id"),
        "reliability_status": evidence.get("reliability_status"),
        "reliability_score": evidence.get("reliability_score"),
        "calibration_status": evidence.get("calibration_status"),
        "structured_output_valid": bool(evidence.get("structured_output_valid")),
        "schema_validation_status": evidence.get("schema_validation_status"),
        "fallback_used": bool(evidence.get("fallback_used")),
        "retry_count": int(evidence.get("retry_count") or 0),
        "missing_fields": missing_fields,
        "blocking_reasons": blocking_reasons,
        "warnings": warnings,
        "source_fingerprint": _stable_digest(fingerprint_payload),
        "policy": policy,
    }


def confidence_blocks_gate(confidence: dict[str, Any], *, policy: dict[str, Any] | None = None) -> bool:
    active_policy = policy or confidence.get("policy") or _DEFAULT_TRUST_POLICY
    if not active_policy.get("required", True):
        return False
    decision = str(confidence.get("decision") or "")
    if decision in _BLOCKING_DECISIONS:
        return True
    if decision == "watch" and active_policy.get("watch_allowed"):
        return False
    return not bool(confidence.get("satisfied"))
