"""Validate SemanticAnswerPayload@1 against SemanticTaskPacket@1 (D-102J)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

from app.services.semantic_micro_operations import (
    ALLOWED_PAYLOAD_MODES,
    ANSWER_PAYLOAD_VERSION,
    FORBIDDEN_MICRO_OPERATION_FIELDS,
    REQUIRED_ANSWER_PAYLOAD_FIELDS,
)

VALIDATION_RESULTS = frozenset(
    {
        "valid",
        "missing_required_field",
        "unexpected_field",
        "invalid_version",
        "invalid_payload_mode",
        "payload_mode_mismatch",
        "both_payloads_populated",
        "missing_payload",
        "plain_text_payload_invalid",
        "json_payload_invalid",
        "json_payload_type_invalid",
        "malformed_payload",
    }
)


@dataclass
class AnswerPayloadValidationResult:
    result: str
    valid: bool
    errors: list[str] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "result": self.result,
            "valid": self.valid,
            "errors": list(self.errors),
            "metrics": dict(self.metrics),
        }


def _result(
    code: str,
    *,
    errors: list[str] | None = None,
    metrics: dict[str, Any] | None = None,
) -> AnswerPayloadValidationResult:
    return AnswerPayloadValidationResult(
        result=code,
        valid=code == "valid",
        errors=list(errors or []),
        metrics=dict(metrics or {}),
    )


def validate_semantic_answer_payload(
    payload: Mapping[str, Any] | None,
    *,
    packet: Mapping[str, Any],
) -> AnswerPayloadValidationResult:
    """Validate answer payload schema and packet-relative mode integrity."""
    metrics: dict[str, Any] = {
        "payload_valid": False,
        "payload_mode_correct": False,
        "payload_schema_valid": False,
        "forbidden_field_count": 0,
    }

    if payload is None or not isinstance(payload, Mapping):
        return _result("malformed_payload", errors=["payload_missing"], metrics=metrics)

    keys = set(payload.keys())
    forbidden_present = sorted(keys & FORBIDDEN_MICRO_OPERATION_FIELDS)
    if forbidden_present:
        metrics["forbidden_field_count"] = len(forbidden_present)
        return _result(
            "unexpected_field",
            errors=[f"forbidden_fields:{','.join(forbidden_present)}"],
            metrics=metrics,
        )

    allowed = set(REQUIRED_ANSWER_PAYLOAD_FIELDS)
    unknown = sorted(keys - allowed)
    if unknown:
        return _result(
            "unexpected_field",
            errors=[f"unknown_fields:{','.join(unknown)}"],
            metrics=metrics,
        )

    for field_name in REQUIRED_ANSWER_PAYLOAD_FIELDS:
        if field_name not in payload:
            return _result(
                "missing_required_field",
                errors=[f"missing_field:{field_name}"],
                metrics=metrics,
            )

    if str(payload.get("version")) != ANSWER_PAYLOAD_VERSION:
        return _result("invalid_version", errors=["invalid_version"], metrics=metrics)

    mode = payload.get("mode")
    plain = payload.get("plain_text")
    json_payload = payload.get("json")
    expected_mode = str(packet.get("expected_answer_mode") or "")

    if mode not in ALLOWED_PAYLOAD_MODES:
        return _result("invalid_payload_mode", errors=["invalid_payload_mode"], metrics=metrics)
    if mode != expected_mode:
        return _result("payload_mode_mismatch", errors=["payload_mode_mismatch"], metrics=metrics)
    metrics["payload_mode_correct"] = True

    plain_populated = isinstance(plain, str) and plain != ""
    json_populated = json_payload is not None

    if plain_populated and json_populated:
        return _result("both_payloads_populated", errors=["both_payloads_populated"], metrics=metrics)
    if not plain_populated and not json_populated:
        return _result("missing_payload", errors=["missing_payload"], metrics=metrics)

    if mode == "plain_text":
        if not plain_populated or json_populated:
            return _result(
                "plain_text_payload_invalid",
                errors=["plain_text_payload_invalid"],
                metrics=metrics,
            )
        metrics["payload_schema_valid"] = True
    elif mode == "json":
        if not json_populated or plain_populated:
            return _result("json_payload_invalid", errors=["json_payload_invalid"], metrics=metrics)
        if not isinstance(json_payload, (dict, list)):
            return _result(
                "json_payload_type_invalid",
                errors=["json_payload_type_invalid"],
                metrics=metrics,
            )
        metrics["payload_schema_valid"] = True

    contract = packet.get("task_response_contract") or {}
    if metrics.get("payload_schema_valid") and mode == "json" and isinstance(json_payload, dict):
        required_fields = list(contract.get("required_fields") or [])
        missing = [field_name for field_name in required_fields if field_name not in json_payload]
        if missing:
            return _result(
                "json_payload_invalid",
                errors=[f"task_schema_missing_fields:{','.join(missing)}"],
                metrics=metrics,
            )
        forbidden = list(contract.get("forbidden_fields") or [])
        present_forbidden = [field_name for field_name in forbidden if field_name in json_payload]
        if present_forbidden:
            return _result(
                "json_payload_invalid",
                errors=[f"task_schema_forbidden_fields:{','.join(present_forbidden)}"],
                metrics=metrics,
            )

    metrics["payload_valid"] = True
    return _result("valid", metrics=metrics)
