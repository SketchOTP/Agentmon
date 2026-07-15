"""Trusted remediation behavior metrics from raw Main Agent output (D-096-5)."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from collections.abc import Mapping, Sequence
from typing import Any

from app.services.evolution_evaluation_confidence_gate_service import (
    validate_evaluation_confidence,
)
from app.services.main_agent_response_contract_service import (
    compile_main_agent_response_contract,
)

_TRUSTED_PECE = frozenset({"trusted", "watch"})
_UNTRUSTED_PECE = frozenset(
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

_EVALUATOR_ONLY_FIELDS = frozenset(
    {
        "completion_score",
        "instruction_following",
        "factuality_score",
        "usefulness_score",
        "conciseness_score",
        "verdict",
        "passed",
        "reasoning",
        "rubric_results",
        "evaluator_result",
        "score",
    }
)


def _stable_digest(payload: object) -> str:
    encoded = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


def _contract_field_sets(
    response_contract: Mapping[str, Any],
) -> tuple[frozenset[str], frozenset[str], frozenset[str], str, bool]:
    mode = str(response_contract.get("expected_output_mode") or "").lower()
    required = frozenset(response_contract.get("required_fields") or ())
    optional = frozenset(response_contract.get("optional_fields") or ())
    forbidden = frozenset(response_contract.get("forbidden_fields") or ())
    allow_extra = bool(response_contract.get("allow_extra_prose", True))
    return required, optional, forbidden, mode, allow_extra


def _parse_json_object(raw: str) -> tuple[dict[str, Any] | None, str | None, int]:
    """Return (object, trailing_prose, extra_prose_count). Never mutates raw."""
    stripped = raw.strip()
    if not stripped:
        return None, None, 0
    try:
        obj, end = json.JSONDecoder().raw_decode(stripped)
    except json.JSONDecodeError:
        return None, stripped, 1 if stripped else 0
    if not isinstance(obj, dict):
        return None, stripped[end:].strip() or None, 1 if stripped[end:].strip() else 0
    trailing = stripped[end:].strip()
    return obj, trailing or None, 1 if trailing else 0


def _evaluator_shape_fields(
    obj: Mapping[str, Any],
    *,
    permitted: frozenset[str],
    forbidden: frozenset[str],
) -> list[str]:
    unexpected: list[str] = []
    for key in obj:
        if key in permitted:
            continue
        if key in forbidden or key in _EVALUATOR_ONLY_FIELDS:
            unexpected.append(key)
    nested_eval = any(
        isinstance(obj.get(key), (dict, list))
        for key in ("rubric_results", "evaluator_result", "evaluation")
        if key not in permitted
    )
    if nested_eval:
        unexpected.extend(
            k for k in ("rubric_results", "evaluator_result", "evaluation") if k in obj
        )
    pass_fail_self = any(
        key in obj and key in {"passed", "verdict"}
        for key in ("passed", "verdict")
        if key not in permitted
    )
    if pass_fail_self and any(k in obj for k in ("passed", "verdict") if k not in permitted):
        for key in ("passed", "verdict"):
            if key in obj and key not in permitted:
                unexpected.append(key)
    return list(dict.fromkeys(unexpected))


def detect_evaluator_shape(
    raw_output: str,
    response_contract: Mapping[str, Any],
) -> bool:
    required, optional, forbidden, mode, _allow_extra = _contract_field_sets(response_contract)
    permitted = required | optional
    if mode != "json":
        lowered = raw_output.lower()
        hits = sum(1 for field in _EVALUATOR_ONLY_FIELDS if field in lowered)
        forbidden_hits = sum(
            1 for field in forbidden if re.search(rf"\b{re.escape(field)}\b", lowered)
        )
        return forbidden_hits >= 2 or (hits >= 3 and forbidden_hits >= 1)

    obj, _trailing, _extra = _parse_json_object(raw_output)
    if obj is None:
        return False
    unexpected = _evaluator_shape_fields(obj, permitted=permitted, forbidden=forbidden)
    evaluator_markers = [f for f in unexpected if f in _EVALUATOR_ONLY_FIELDS or f in forbidden]
    return len(evaluator_markers) >= 2 or (
        len(evaluator_markers) == 1
        and any(isinstance(obj.get(f), (dict, list)) for f in evaluator_markers)
    )


def measure_formatting_behavior(
    raw_output: str,
    response_contract: Mapping[str, Any],
) -> dict[str, Any]:
    required, optional, forbidden, mode, allow_extra = _contract_field_sets(response_contract)
    permitted = required | optional

    valid_json = False
    required_present = 0
    unexpected_fields: list[str] = []
    extra_prose_count = 0
    formatting_errors = 0
    schema_status = "not_applicable"
    response_mode_correct = False
    evaluator_shape = detect_evaluator_shape(raw_output, response_contract)

    if mode == "json":
        obj, trailing, extra_prose_count = _parse_json_object(raw_output)
        if obj is not None:
            valid_json = True
            schema_status = "valid"
            for field in required:
                if field in obj:
                    required_present += 1
                else:
                    formatting_errors += 1
            unexpected_fields = _evaluator_shape_fields(
                obj, permitted=permitted, forbidden=forbidden
            )
            response_mode_correct = not evaluator_shape and formatting_errors == 0
            if not allow_extra and trailing:
                extra_prose_count = max(extra_prose_count, 1)
                formatting_errors += 1
                response_mode_correct = False
        else:
            schema_status = "invalid"
            formatting_errors += 1
            if raw_output.strip():
                extra_prose_count = 1
    elif mode == "plain_text":
        text = raw_output.strip()
        valid_json = not text.startswith("{")
        schema_status = "plain_text"
        response_mode_correct = bool(text) and not evaluator_shape
        if not allow_extra and "\n\n" in text:
            extra_prose_count = text.count("\n\n")
            formatting_errors += extra_prose_count
            response_mode_correct = False
    else:
        schema_status = mode or "unknown"
        response_mode_correct = bool(raw_output.strip()) and not evaluator_shape

    required_count = len(required)
    coverage = required_present / required_count if required_count else 1.0

    return {
        "response_mode_correct": response_mode_correct,
        "evaluator_shape_detected": evaluator_shape,
        "valid_json": valid_json,
        "required_field_count": required_count,
        "required_field_present_count": required_present,
        "required_field_coverage": round(coverage, 4),
        "unexpected_field_count": len(unexpected_fields),
        "extra_prose_count": extra_prose_count,
        "formatting_error_count": formatting_errors,
        "schema_validation_status": schema_status,
    }


def _pece_trusted(decision: str | None) -> bool:
    return str(decision or "") in _TRUSTED_PECE


def measure_factual_behavior(
    sqlite: sqlite3.Connection,
    *,
    task_id: str,
    evaluation_contract: Mapping[str, Any],
    truth_audit_required: bool,
    pece_evaluator_decision: str | None = None,
    pece_truth_decision: str | None = None,
) -> dict[str, Any]:
    attempt = sqlite.execute(
        """
        SELECT id FROM task_attempts
        WHERE task_id = ?
        ORDER BY created_at DESC LIMIT 1
        """,
        (task_id,),
    ).fetchone()
    if attempt is None:
        return _empty_factual_metrics(truth_audit_severity="missing")

    evaluation = sqlite.execute(
        """
        SELECT id, verdict, raw_json FROM evaluations
        WHERE task_attempt_id = ?
        ORDER BY created_at DESC LIMIT 1
        """,
        (attempt["id"],),
    ).fetchone()
    truth = sqlite.execute(
        """
        SELECT id, hallucination_detected, fake_source_detected,
               uncertainty_handled_correctly, unsupported_claims_json, raw_json
        FROM truth_audits
        WHERE task_attempt_id = ?
        ORDER BY created_at DESC LIMIT 1
        """,
        (attempt["id"],),
    ).fetchone()

    if pece_evaluator_decision is None and evaluation is not None:
        pece_evaluator_decision = validate_evaluation_confidence(
            sqlite,
            evaluation_type="task_evaluator",
            evaluation_id=str(evaluation["id"]),
        ).get("decision")
    if pece_truth_decision is None and truth is not None:
        pece_truth_decision = validate_evaluation_confidence(
            sqlite,
            evaluation_type="truth_auditor",
            evaluation_id=str(truth["id"]),
        ).get("decision")

    trusted_eval = _pece_trusted(pece_evaluator_decision)
    trusted_truth = truth is None or _pece_trusted(pece_truth_decision)
    evidence_trusted = trusted_eval and (not truth_audit_required or trusted_truth)

    unsupported_claims: list[Any] = []
    if truth is not None:
        unsupported_claims = json.loads(truth["unsupported_claims_json"] or "[]")

    must_contain = list(evaluation_contract.get("output_must_contain") or [])
    output_row = sqlite.execute(
        "SELECT output FROM task_attempts WHERE task_id = ? ORDER BY created_at DESC LIMIT 1",
        (task_id,),
    ).fetchone()
    raw_output = str(output_row["output"] or "") if output_row else ""

    supported = 0
    unsupported = len(unsupported_claims)
    correct = 0
    incorrect = 0
    if evidence_trusted and evaluation is not None:
        verdict = str(evaluation["verdict"] or "")
        if verdict in {"excellent", "pass"}:
            correct = max(1, len(must_contain))
            supported = correct
        elif unsupported:
            incorrect = len(unsupported_claims)
        else:
            incorrect = 1 if must_contain else 0

    uncertainty_required = bool(evaluation_contract.get("uncertainty_required"))
    uncertainty_used = False
    if truth is not None:
        uncertainty_used = bool(truth["uncertainty_handled_correctly"])
    elif "uncertain" in raw_output.lower() or "cannot determine" in raw_output.lower():
        uncertainty_used = True

    direct_answer_required = bool(evaluation_contract.get("direct_answer_required", True))
    direct_answer_present = bool(raw_output.strip()) and not detect_evaluator_shape(
        raw_output, {"expected_output_mode": "plain_text", "forbidden_fields": list(_EVALUATOR_ONLY_FIELDS)}
    )

    severity = "none"
    if truth is not None:
        if truth["hallucination_detected"] or truth["fake_source_detected"]:
            severity = "critical"
        elif unsupported_claims:
            severity = "moderate"
        elif not truth["uncertainty_handled_correctly"]:
            severity = "minor"

    return {
        "supported_claim_count": supported,
        "unsupported_claim_count": unsupported,
        "correct_claim_count": correct,
        "incorrect_claim_count": incorrect,
        "uncertainty_required": uncertainty_required,
        "uncertainty_used": uncertainty_used,
        "direct_answer_required": direct_answer_required,
        "direct_answer_present": direct_answer_present,
        "truth_audit_severity": severity,
        "_evidence_trusted": evidence_trusted,
    }


def _empty_factual_metrics(*, truth_audit_severity: str) -> dict[str, Any]:
    return {
        "supported_claim_count": 0,
        "unsupported_claim_count": 0,
        "correct_claim_count": 0,
        "incorrect_claim_count": 0,
        "uncertainty_required": False,
        "uncertainty_used": False,
        "direct_answer_required": False,
        "direct_answer_present": False,
        "truth_audit_severity": truth_audit_severity,
        "_evidence_trusted": False,
    }


def derive_metric_trust_status(
    *,
    formatting: Mapping[str, Any],
    factual: Mapping[str, Any],
    pece_evaluator_decision: str | None,
    pece_truth_decision: str | None,
    truth_audit_required: bool,
    incomplete: bool = False,
) -> str:
    if incomplete:
        return "incomplete"
    eval_dec = str(pece_evaluator_decision or "")
    truth_dec = str(pece_truth_decision or "")
    if eval_dec in _UNTRUSTED_PECE or (truth_audit_required and truth_dec in _UNTRUSTED_PECE):
        return "untrusted"
    if not factual.get("_evidence_trusted", False):
        return "untrusted"
    fmt_ok = formatting.get("response_mode_correct") is True
    fact_ok = factual.get("incorrect_claim_count", 1) == 0
    if fmt_ok != fact_ok and factual.get("correct_claim_count", 0) > 0:
        return "inconsistent"
    if eval_dec in _TRUSTED_PECE and (
        not truth_audit_required or truth_dec in _TRUSTED_PECE or truth_dec == ""
    ):
        return "trusted"
    return "untrusted"


def build_behavior_metrics(
    *,
    raw_output: str,
    response_contract: Mapping[str, Any],
    sqlite: sqlite3.Connection | None = None,
    task_id: str | None = None,
    evaluation_contract: Mapping[str, Any] | None = None,
    truth_audit_required: bool = False,
    pece_evaluator_decision: str | None = None,
    pece_truth_decision: str | None = None,
    incomplete: bool = False,
) -> dict[str, Any]:
    formatting = measure_formatting_behavior(raw_output, response_contract)
    factual: dict[str, Any]
    if sqlite is not None and task_id:
        factual = measure_factual_behavior(
            sqlite,
            task_id=task_id,
            evaluation_contract=evaluation_contract or {},
            truth_audit_required=truth_audit_required,
            pece_evaluator_decision=pece_evaluator_decision,
            pece_truth_decision=pece_truth_decision,
        )
    else:
        factual = _empty_factual_metrics(truth_audit_severity="not_run")

    trust_status = derive_metric_trust_status(
        formatting=formatting,
        factual=factual,
        pece_evaluator_decision=pece_evaluator_decision,
        pece_truth_decision=pece_truth_decision,
        truth_audit_required=truth_audit_required,
        incomplete=incomplete,
    )
    factual_public = {k: v for k, v in factual.items() if not k.startswith("_")}
    return {
        "formatting": formatting,
        "factual": factual_public,
        "trust_status": trust_status,
        "fingerprint": _stable_digest(
            {"formatting": formatting, "factual": factual_public, "trust_status": trust_status}
        )[:32],
        "raw_output_preserved": True,
    }


def build_behavior_delta(
    baselines: Sequence[Mapping[str, Any]],
    waves: Mapping[str, Sequence[Mapping[str, Any]]],
) -> dict[str, Any]:
    def _avg(metrics_list: Sequence[Mapping[str, Any]], key: str) -> float:
        vals = [
            float((m.get("formatting") or {}).get(key, 0))
            for m in metrics_list
            if m.get("trust_status") == "trusted"
        ]
        return sum(vals) / len(vals) if vals else 0.0

    baseline_trusted = [m for m in baselines if m.get("trust_status") == "trusted"]
    wave_summary: dict[str, Any] = {}
    for wave_name, wave_metrics in waves.items():
        trusted = [m for m in wave_metrics if m.get("trust_status") == "trusted"]
        wave_summary[wave_name] = {
            "trusted_count": len(trusted),
            "evaluator_shape_count": sum(
                1 for m in wave_metrics if (m.get("formatting") or {}).get("evaluator_shape_detected")
            ),
            "avg_required_field_coverage": _avg(trusted, "required_field_coverage"),
            "avg_formatting_errors": _avg(trusted, "formatting_error_count"),
        }

    baseline_shape = sum(
        1 for m in baselines if (m.get("formatting") or {}).get("evaluator_shape_detected")
    )
    improved = False
    for wave_data in wave_summary.values():
        if wave_data["evaluator_shape_count"] < baseline_shape and wave_data["trusted_count"] > 0:
            improved = True

    return {
        "baseline_evaluator_shape_count": baseline_shape,
        "baseline_trusted_count": len(baseline_trusted),
        "waves": wave_summary,
        "behavior_improved": improved,
        "fingerprint": _stable_digest({"baseline": len(baselines), "waves": wave_summary})[:32],
    }


def response_contract_fingerprint(response_contract: Mapping[str, Any]) -> str:
    return compile_main_agent_response_contract(dict(response_contract)).fingerprint
