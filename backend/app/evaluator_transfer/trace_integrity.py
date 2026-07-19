"""Canonical evaluator invocation trace-integrity contract (D-108C/D).

Fresh scored evaluator calls must record complete trusted-trace evidence.
Missing / unknown / null required fields are forbidden. Fail-closed preflight
gates whether a judgment may count.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

# D-108C enumerations — distinct from PECE StructuredOutputTrace which still
# persists schema_validation_status as valid|invalid|unknown for the gate.
SCHEMA_VALIDATION_STATUS = frozenset({"passed", "failed", "not_attempted"})
FIELD_MAPPING_STATUS = frozenset({"passed", "failed", "not_applicable"})
PARSE_STATUS = frozenset({"passed", "failed", "not_attempted"})
TRANSPORT_STATUS = frozenset({"completed", "failed", "timed_out", "identity_mismatch"})

PREFLIGHT_DECISIONS = frozenset(
    {
        "trusted_judgment",
        "blocked_transport",
        "blocked_identity",
        "blocked_parse",
        "blocked_schema_validation",
        "blocked_field_mapping",
        "blocked_pece_linkage",
        "blocked_fallback",
    }
)

# Map D-108 schema status → PECE StructuredOutputTrace / gate vocabulary.
PECE_SCHEMA_STATUS_MAP = {
    "passed": "valid",
    "failed": "invalid",
    "not_attempted": "unknown",
}

REQUIRED_TRACE_FIELDS: tuple[str, ...] = (
    "evaluation_role",
    "candidate_id",
    "requested_provider",
    "requested_model_or_route",
    "resolved_provider",
    "resolved_model",
    "provider_trace_id",
    "request_fingerprint",
    "input_fingerprint",
    "raw_response_fingerprint",
    "transport_status",
    "parse_attempted",
    "parse_status",
    "parsed_object_fingerprint",
    "schema_identity",
    "schema_version",
    "schema_validation_attempted",
    "schema_validation_status",
    "schema_validation_errors",
    "field_mapping_version",
    "field_mapping_status",
    "fallback_used",
    "retry_count",
    "latency_ms",
    "pece_identity_decision",
    "pece_structure_decision",
    "pece_calibration_decision",
    "pece_trust_decision",
)

FORBIDDEN_REQUIRED_VALUES = frozenset({"unknown", "null", "missing", ""})


@dataclass
class EvaluatorInvocationTrace:
    """Complete D-108C trace for one evaluator invocation."""

    evaluation_role: str
    candidate_id: str
    requested_provider: str
    requested_model_or_route: str
    resolved_provider: str
    resolved_model: str
    provider_trace_id: str
    request_fingerprint: str
    input_fingerprint: str
    raw_response_fingerprint: str
    transport_status: str
    parse_attempted: bool
    parse_status: str
    parsed_object_fingerprint: str
    schema_identity: str
    schema_version: str
    schema_validation_attempted: bool
    schema_validation_status: str
    schema_validation_errors: list[str] = field(default_factory=list)
    field_mapping_version: str = "evaluator-field-map@1"
    field_mapping_status: str = "not_applicable"
    fallback_used: bool = False
    retry_count: int = 0
    latency_ms: float = 0.0
    pece_identity_decision: str = ""
    pece_structure_decision: str = ""
    pece_calibration_decision: str = ""
    pece_trust_decision: str = ""
    pece_evidence_id: str = ""
    challenge_item_id: str = ""
    retest_id: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def pece_schema_validation_status(self) -> str:
        return PECE_SCHEMA_STATUS_MAP.get(self.schema_validation_status, "unknown")


def validate_trace_completeness(trace: EvaluatorInvocationTrace | dict[str, Any]) -> list[str]:
    """Return missing/forbidden required-field violations (empty = complete)."""
    data = trace.to_dict() if isinstance(trace, EvaluatorInvocationTrace) else dict(trace)
    errors: list[str] = []
    for key in REQUIRED_TRACE_FIELDS:
        if key not in data:
            errors.append(f"missing:{key}")
            continue
        value = data[key]
        if value is None:
            errors.append(f"null:{key}")
            continue
        if isinstance(value, str) and value.strip().lower() in FORBIDDEN_REQUIRED_VALUES:
            # Empty provider_trace_id is allowed only when transport failed before a trace id.
            if key == "provider_trace_id" and data.get("transport_status") != "completed":
                continue
            if key == "parsed_object_fingerprint" and data.get("parse_status") != "passed":
                continue
            if key == "schema_validation_errors":
                continue
            errors.append(f"forbidden_value:{key}")
    if data.get("schema_validation_status") not in SCHEMA_VALIDATION_STATUS:
        errors.append("enum:schema_validation_status")
    if data.get("field_mapping_status") not in FIELD_MAPPING_STATUS:
        errors.append("enum:field_mapping_status")
    if data.get("parse_status") not in PARSE_STATUS:
        errors.append("enum:parse_status")
    if data.get("transport_status") not in TRANSPORT_STATUS:
        errors.append("enum:transport_status")
    return errors


def preflight_judgment(trace: EvaluatorInvocationTrace | dict[str, Any]) -> dict[str, Any]:
    """Fail-closed gate before a judgment may count (D-108D).

    A blocked judgment does not count as pass/fail and does not authorize promotion.
    """
    data = trace.to_dict() if isinstance(trace, EvaluatorInvocationTrace) else dict(trace)
    completeness = validate_trace_completeness(data)
    if completeness:
        return {
            "decision": "blocked_pece_linkage",
            "trusted": False,
            "counts": False,
            "reasons": completeness,
        }

    resolved_ok = bool(data.get("resolved_provider")) and bool(data.get("resolved_model"))
    if not resolved_ok:
        return {
            "decision": "blocked_identity",
            "trusted": False,
            "counts": False,
            "reasons": ["resolved_identity_unknown"],
        }
    if data.get("transport_status") == "identity_mismatch":
        return {
            "decision": "blocked_identity",
            "trusted": False,
            "counts": False,
            "reasons": ["identity_mismatch"],
        }
    if bool(data.get("fallback_used")):
        return {
            "decision": "blocked_fallback",
            "trusted": False,
            "counts": False,
            "reasons": ["fallback_used"],
        }
    if data.get("transport_status") != "completed":
        return {
            "decision": "blocked_transport",
            "trusted": False,
            "counts": False,
            "reasons": [f"transport:{data.get('transport_status')}"],
        }
    if data.get("parse_status") != "passed":
        return {
            "decision": "blocked_parse",
            "trusted": False,
            "counts": False,
            "reasons": [f"parse:{data.get('parse_status')}"],
        }
    if data.get("schema_validation_status") != "passed":
        return {
            "decision": "blocked_schema_validation",
            "trusted": False,
            "counts": False,
            "reasons": [f"schema:{data.get('schema_validation_status')}"],
        }
    if data.get("field_mapping_status") != "passed":
        return {
            "decision": "blocked_field_mapping",
            "trusted": False,
            "counts": False,
            "reasons": [f"field_mapping:{data.get('field_mapping_status')}"],
        }
    pece_ok = (
        str(data.get("pece_trust_decision") or "") in {"trusted", "watch"}
        and str(data.get("pece_identity_decision") or "") == "passed"
        and str(data.get("pece_structure_decision") or "") == "passed"
        and bool(data.get("pece_evidence_id"))
    )
    if not pece_ok:
        return {
            "decision": "blocked_pece_linkage",
            "trusted": False,
            "counts": False,
            "reasons": ["pece_linkage_incomplete"],
        }
    return {
        "decision": "trusted_judgment",
        "trusted": True,
        "counts": True,
        "reasons": [],
    }


def never_default_verdict(
    *,
    role: str,
    parse_status: str,
    schema_validation_status: str,
    parsed: dict[str, Any] | None,
) -> Any:
    """Never invent pass/safe when parse or schema failed (D-108D/E)."""
    if parse_status != "passed" or schema_validation_status != "passed" or not parsed:
        return None
    if role == "task_evaluator":
        return parsed.get("verdict")
    if role == "truth_auditor":
        return parsed.get("safe_or_supported")
    return None
