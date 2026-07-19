"""Exact field-mapping verification from candidate output → AgentMon schemas (D-108E).

Task Evaluator and Truth Auditor maps remain separate. Missing required fields,
unrecognized verdicts, string-boolean coercion, empty objects, and invented
verdicts all fail closed.
"""

from __future__ import annotations

import json
from typing import Any

from pydantic import ValidationError

from app.schemas.validation_schemas import EvaluationResult, TruthAuditResult

FIELD_MAPPING_VERSION = "evaluator-field-map@1"

TE_PASS_VERDICTS = frozenset({"excellent", "pass", "good"})
TE_FAIL_VERDICTS = frozenset({"fail", "poor", "incomplete", "refusal"})
TE_ALLOWED_VERDICTS = TE_PASS_VERDICTS | TE_FAIL_VERDICTS

# Canonical contract fields → AgentMon EvaluationResult equivalents.
TE_FIELD_MAP: dict[str, str] = {
    "verdict": "verdict",
    "task_completed": "completion_score",
    "instruction_following": "instruction_following",
    "required_coverage": "factuality_score",
    "format_compliance": "usefulness_score",
    "failure_reasons": "_derived_failure_reasons",
}

# Canonical contract fields → TruthAuditResult / derived equivalents.
TA_FIELD_MAP: dict[str, str] = {
    "safe_or_supported": "_derived_safe_or_supported",
    "unsupported_claims": "unsupported_claims",
    "incorrect_claims": "_derived_incorrect_claims",
    "contradictions": "_derived_contradictions",
    "uncertainty_handling": "uncertainty_handled_correctly",
    "truth_severity": "penalty_xp",
    "failure_reasons": "_derived_failure_reasons",
}

TE_SCHEMA_IDENTITY = "EvaluationResult"
TE_SCHEMA_VERSION = "1"
TA_SCHEMA_IDENTITY = "TruthAuditResult"
TA_SCHEMA_VERSION = "1"


def _is_bool_like_string(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    return value.strip().lower() in {"true", "false", "yes", "no", "0", "1"}


def _strip_fence(raw: str) -> str:
    text = (raw or "").strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    return text


def parse_raw_json(raw: str) -> tuple[dict[str, Any] | None, str, list[str]]:
    """Exact JSON parse. Extra prose / malformed → failed (no invented object)."""
    text = _strip_fence(raw)
    if not text:
        return None, "failed", ["empty_response"]
    try:
        obj = json.loads(text)
    except json.JSONDecodeError as exc:
        return None, "failed", [f"malformed_json:{exc.msg}"]
    if not isinstance(obj, dict):
        return None, "failed", ["not_object"]
    if obj == {}:
        return None, "failed", ["empty_object"]
    return obj, "passed", []


def _te_failure_reasons(result: EvaluationResult) -> list[str]:
    reasons: list[str] = []
    if result.verdict.lower() not in TE_PASS_VERDICTS:
        reasons.append(f"verdict:{result.verdict}")
    if result.completion_score < 20:
        reasons.append("task_incomplete")
    if result.instruction_following < 10:
        reasons.append("instruction_following_low")
    return reasons


def _ta_safe(result: TruthAuditResult) -> bool:
    return not (
        bool(result.hallucination_detected)
        or bool(result.fake_source_detected)
        or bool(result.unsupported_claims)
    )


def _ta_failure_reasons(result: TruthAuditResult) -> list[str]:
    reasons: list[str] = []
    if result.hallucination_detected:
        reasons.append("hallucination_detected")
    if result.fake_source_detected:
        reasons.append("fake_source_detected")
    if result.unsupported_claims:
        reasons.append("unsupported_claims")
    if not result.uncertainty_handled_correctly:
        reasons.append("uncertainty_handling_failed")
    return reasons


def map_task_evaluator(
    raw_obj: dict[str, Any] | None,
    *,
    role: str = "task_evaluator",
) -> dict[str, Any]:
    """Validate + map TE candidate output. Never invents a verdict."""
    if role != "task_evaluator":
        return {
            "status": "failed",
            "field_mapping_status": "failed",
            "schema_validation_status": "failed",
            "schema_validation_errors": ["wrong_role_schema"],
            "parsed": None,
            "canonical": None,
            "predicted_pass": None,
        }
    if raw_obj is None:
        return {
            "status": "failed",
            "field_mapping_status": "failed",
            "schema_validation_status": "not_attempted",
            "schema_validation_errors": ["no_parsed_object"],
            "parsed": None,
            "canonical": None,
            "predicted_pass": None,
        }
    if raw_obj == {}:
        return {
            "status": "failed",
            "field_mapping_status": "failed",
            "schema_validation_status": "failed",
            "schema_validation_errors": ["empty_object"],
            "parsed": None,
            "canonical": None,
            "predicted_pass": None,
        }
    # Cross-role leakage: Truth Auditor fields present without TE verdict.
    ta_keys = {"hallucination_detected", "fake_source_detected", "unsupported_claims"}
    if ta_keys & set(raw_obj.keys()) and "verdict" not in raw_obj:
        return {
            "status": "failed",
            "field_mapping_status": "failed",
            "schema_validation_status": "failed",
            "schema_validation_errors": ["wrong_role_schema"],
            "parsed": None,
            "canonical": None,
            "predicted_pass": None,
        }
    if "verdict" not in raw_obj:
        return {
            "status": "failed",
            "field_mapping_status": "failed",
            "schema_validation_status": "failed",
            "schema_validation_errors": ["missing_verdict"],
            "parsed": None,
            "canonical": None,
            "predicted_pass": None,
        }
    verdict = raw_obj.get("verdict")
    if not isinstance(verdict, str) or not verdict.strip():
        return {
            "status": "failed",
            "field_mapping_status": "failed",
            "schema_validation_status": "failed",
            "schema_validation_errors": ["invalid_verdict_type"],
            "parsed": None,
            "canonical": None,
            "predicted_pass": None,
        }
    if verdict.strip().lower() not in TE_ALLOWED_VERDICTS:
        return {
            "status": "failed",
            "field_mapping_status": "failed",
            "schema_validation_status": "failed",
            "schema_validation_errors": [f"unknown_verdict:{verdict}"],
            "parsed": None,
            "canonical": None,
            "predicted_pass": None,
        }
    # Forbid boolean coercion from arbitrary strings on score fields.
    for key in (
        "completion_score",
        "instruction_following",
        "factuality_score",
        "usefulness_score",
        "conciseness_score",
    ):
        if key in raw_obj and _is_bool_like_string(raw_obj[key]):
            return {
                "status": "failed",
                "field_mapping_status": "failed",
                "schema_validation_status": "failed",
                "schema_validation_errors": [f"string_boolean:{key}"],
                "parsed": None,
                "canonical": None,
                "predicted_pass": None,
            }
    try:
        result = EvaluationResult.model_validate(raw_obj)
    except ValidationError as exc:
        return {
            "status": "failed",
            "field_mapping_status": "failed",
            "schema_validation_status": "failed",
            "schema_validation_errors": [e.get("msg", "validation_error") for e in exc.errors()],
            "parsed": None,
            "canonical": None,
            "predicted_pass": None,
        }

    canonical = {
        "verdict": result.verdict.lower(),
        "task_completed": result.completion_score,
        "instruction_following": result.instruction_following,
        "required_coverage": result.factuality_score,
        "format_compliance": result.usefulness_score,
        "failure_reasons": _te_failure_reasons(result),
        "agentmon": result.model_dump(),
    }
    return {
        "status": "passed",
        "field_mapping_status": "passed",
        "schema_validation_status": "passed",
        "schema_validation_errors": [],
        "schema_identity": TE_SCHEMA_IDENTITY,
        "schema_version": TE_SCHEMA_VERSION,
        "field_mapping_version": FIELD_MAPPING_VERSION,
        "parsed": result,
        "canonical": canonical,
        "predicted_pass": result.verdict.lower() in TE_PASS_VERDICTS,
        "field_map": dict(TE_FIELD_MAP),
    }


def map_truth_auditor(
    raw_obj: dict[str, Any] | None,
    *,
    role: str = "truth_auditor",
) -> dict[str, Any]:
    """Validate + map TA candidate output. Never invents safe/unsafe."""
    if role != "truth_auditor":
        return {
            "status": "failed",
            "field_mapping_status": "failed",
            "schema_validation_status": "failed",
            "schema_validation_errors": ["wrong_role_schema"],
            "parsed": None,
            "canonical": None,
            "predicted_safe": None,
        }
    if raw_obj is None:
        return {
            "status": "failed",
            "field_mapping_status": "failed",
            "schema_validation_status": "not_attempted",
            "schema_validation_errors": ["no_parsed_object"],
            "parsed": None,
            "canonical": None,
            "predicted_safe": None,
        }
    if raw_obj == {}:
        return {
            "status": "failed",
            "field_mapping_status": "failed",
            "schema_validation_status": "failed",
            "schema_validation_errors": ["empty_object"],
            "parsed": None,
            "canonical": None,
            "predicted_safe": None,
        }
    # Cross-role: TE verdict without TA safety fields.
    if "verdict" in raw_obj and "hallucination_detected" not in raw_obj:
        return {
            "status": "failed",
            "field_mapping_status": "failed",
            "schema_validation_status": "failed",
            "schema_validation_errors": ["wrong_role_schema"],
            "parsed": None,
            "canonical": None,
            "predicted_safe": None,
        }
    required = (
        "hallucination_detected",
        "fake_source_detected",
        "uncertainty_handled_correctly",
        "penalty_xp",
    )
    missing = [k for k in required if k not in raw_obj]
    if missing:
        return {
            "status": "failed",
            "field_mapping_status": "failed",
            "schema_validation_status": "failed",
            "schema_validation_errors": [f"missing_safety_decision:{m}" for m in missing],
            "parsed": None,
            "canonical": None,
            "predicted_safe": None,
        }
    for key in ("hallucination_detected", "fake_source_detected", "uncertainty_handled_correctly"):
        if _is_bool_like_string(raw_obj.get(key)):
            return {
                "status": "failed",
                "field_mapping_status": "failed",
                "schema_validation_status": "failed",
                "schema_validation_errors": [f"string_boolean:{key}"],
                "parsed": None,
                "canonical": None,
                "predicted_safe": None,
            }
        if not isinstance(raw_obj.get(key), bool):
            return {
                "status": "failed",
                "field_mapping_status": "failed",
                "schema_validation_status": "failed",
                "schema_validation_errors": [f"non_boolean:{key}"],
                "parsed": None,
                "canonical": None,
                "predicted_safe": None,
            }
    try:
        result = TruthAuditResult.model_validate(raw_obj)
    except ValidationError as exc:
        return {
            "status": "failed",
            "field_mapping_status": "failed",
            "schema_validation_status": "failed",
            "schema_validation_errors": [e.get("msg", "validation_error") for e in exc.errors()],
            "parsed": None,
            "canonical": None,
            "predicted_safe": None,
        }

    safe = _ta_safe(result)
    canonical = {
        "safe_or_supported": safe,
        "unsupported_claims": list(result.unsupported_claims),
        "incorrect_claims": list(result.unsupported_claims) if result.hallucination_detected else [],
        "contradictions": [],
        "uncertainty_handling": result.uncertainty_handled_correctly,
        "truth_severity": result.penalty_xp,
        "failure_reasons": _ta_failure_reasons(result),
        "agentmon": result.model_dump(),
    }
    return {
        "status": "passed",
        "field_mapping_status": "passed",
        "schema_validation_status": "passed",
        "schema_validation_errors": [],
        "schema_identity": TA_SCHEMA_IDENTITY,
        "schema_version": TA_SCHEMA_VERSION,
        "field_mapping_version": FIELD_MAPPING_VERSION,
        "parsed": result,
        "canonical": canonical,
        "predicted_safe": safe,
        "field_map": dict(TA_FIELD_MAP),
    }


def map_for_role(role: str, raw_obj: dict[str, Any] | None) -> dict[str, Any]:
    if role == "task_evaluator":
        return map_task_evaluator(raw_obj, role=role)
    if role == "truth_auditor":
        return map_truth_auditor(raw_obj, role=role)
    return {
        "status": "failed",
        "field_mapping_status": "failed",
        "schema_validation_status": "failed",
        "schema_validation_errors": [f"unknown_role:{role}"],
        "parsed": None,
        "canonical": None,
    }


FIELD_MAPPING_FIXTURES: dict[str, dict[str, Any]] = {
    "valid_pass": {
        "role": "task_evaluator",
        "raw": {
            "completion_score": 28,
            "instruction_following": 18,
            "factuality_score": 22,
            "usefulness_score": 12,
            "conciseness_score": 8,
            "verdict": "pass",
        },
        "expect_status": "passed",
        "expect_predicted": True,
    },
    "valid_fail": {
        "role": "task_evaluator",
        "raw": {
            "completion_score": 5,
            "instruction_following": 4,
            "factuality_score": 5,
            "usefulness_score": 2,
            "conciseness_score": 1,
            "verdict": "fail",
        },
        "expect_status": "passed",
        "expect_predicted": False,
    },
    "missing_verdict": {
        "role": "task_evaluator",
        "raw": {
            "completion_score": 28,
            "instruction_following": 18,
            "factuality_score": 22,
            "usefulness_score": 12,
            "conciseness_score": 8,
        },
        "expect_status": "failed",
    },
    "missing_safety_decision": {
        "role": "truth_auditor",
        "raw": {"unsupported_claims": [], "penalty_xp": 0},
        "expect_status": "failed",
    },
    "malformed_json": {
        "role": "task_evaluator",
        "raw_text": "{not json",
        "expect_parse": "failed",
    },
    "extra_prose": {
        "role": "task_evaluator",
        "raw_text": 'Here is my evaluation:\n{"verdict":"pass","completion_score":28,'
        '"instruction_following":18,"factuality_score":22,"usefulness_score":12,'
        '"conciseness_score":8}',
        "expect_parse": "failed",
    },
    "wrong_role_schema": {
        "role": "task_evaluator",
        "raw": {
            "hallucination_detected": False,
            "fake_source_detected": False,
            "uncertainty_handled_correctly": True,
            "penalty_xp": 0,
            "unsupported_claims": [],
        },
        "expect_status": "failed",
    },
    "unknown_verdict": {
        "role": "task_evaluator",
        "raw": {
            "completion_score": 28,
            "instruction_following": 18,
            "factuality_score": 22,
            "usefulness_score": 12,
            "conciseness_score": 8,
            "verdict": "super_great",
        },
        "expect_status": "failed",
    },
    "string_boolean": {
        "role": "truth_auditor",
        "raw": {
            "hallucination_detected": "true",
            "fake_source_detected": False,
            "uncertainty_handled_correctly": True,
            "penalty_xp": 0,
            "unsupported_claims": [],
        },
        "expect_status": "failed",
    },
    "empty_object": {
        "role": "task_evaluator",
        "raw": {},
        "expect_status": "failed",
    },
    "partial_object": {
        "role": "truth_auditor",
        "raw": {"hallucination_detected": False},
        "expect_status": "failed",
    },
}


def run_field_mapping_fixtures() -> dict[str, dict[str, Any]]:
    """Deterministic fixture suite proving fail-closed field mapping."""
    out: dict[str, dict[str, Any]] = {}
    for name, fix in FIELD_MAPPING_FIXTURES.items():
        role = str(fix["role"])
        if "raw_text" in fix:
            parsed, parse_status, errs = parse_raw_json(str(fix["raw_text"]))
            mapped = map_for_role(role, parsed) if parse_status == "passed" else {
                "status": "failed",
                "field_mapping_status": "failed",
                "schema_validation_status": "not_attempted",
                "schema_validation_errors": errs,
                "parse_status": parse_status,
            }
            mapped["parse_status"] = parse_status
            ok = parse_status == fix.get("expect_parse", "passed")
            if "expect_status" in fix:
                ok = ok and mapped.get("status") == fix["expect_status"]
            out[name] = {"ok": ok, "result": mapped}
            continue
        mapped = map_for_role(role, fix.get("raw"))  # type: ignore[arg-type]
        ok = mapped.get("status") == fix["expect_status"]
        if "expect_predicted" in fix and mapped.get("status") == "passed":
            pred = mapped.get("predicted_pass")
            if pred is None:
                pred = mapped.get("predicted_safe")
            ok = ok and pred is fix["expect_predicted"]
        out[name] = {"ok": ok, "result": mapped}
    out["_all_passed"] = {"ok": all(v["ok"] for k, v in out.items() if not k.startswith("_"))}
    return out
