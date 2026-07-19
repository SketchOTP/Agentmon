"""Deterministic envelope → task answer projection (D-098)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any

from app.services.contract_validation_outcomes import ContractValidationOutcome
from app.services.main_agent_response_envelope import (
    EnvelopeValidationError,
    MainAgentResponseEnvelope,
    envelope_fingerprint,
    parse_and_validate_envelope,
    validate_envelope,
)
from app.services.main_agent_response_contract_service import (
    MainAgentResponseContract,
    ResponseContractValidationError,
    compile_main_agent_response_contract,
)


@dataclass(frozen=True)
class ProjectionResult:
    outcome: ContractValidationOutcome
    projected_answer: str | dict[str, Any] | None
    envelope: MainAgentResponseEnvelope | None
    raw_fingerprint: str
    envelope_fingerprint: str
    projected_fingerprint: str
    failure_reason: str = ""


def _stable_digest(payload: object) -> str:
    encoded = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


def raw_response_fingerprint(raw: str) -> str:
    return _stable_digest(raw)[:32]


def projected_fingerprint(projected: str | dict[str, Any] | None) -> str:
    return _stable_digest(projected)[:32]


def _validate_task_payload(
    payload: dict[str, Any],
    contract: MainAgentResponseContract,
) -> str | None:
    required = set(contract.required_fields)
    optional = set(contract.optional_fields)
    forbidden = set(contract.forbidden_fields)
    permitted = required | optional

    keys = set(payload)
    missing = required - keys
    if missing:
        return f"missing required fields: {sorted(missing)}"

    extra = keys - permitted
    if extra:
        return f"unexpected fields: {sorted(extra)}"

    forbidden_present = keys & forbidden
    if forbidden_present:
        return f"forbidden fields present: {sorted(forbidden_present)}"

    for key, value in payload.items():
        if not isinstance(value, str):
            return f"field {key!r} must be string"
        if len(value) > contract.maximum_response_length:
            return f"field {key!r} exceeds maximum_response_length"

    return None


def project_from_envelope(
    envelope: MainAgentResponseEnvelope,
    *,
    response_contract: dict[str, Any],
    raw_fingerprint: str,
) -> ProjectionResult:
    """Project validated envelope to task answer without semantic rewrite."""
    try:
        compiled = compile_main_agent_response_contract(response_contract)
    except ResponseContractValidationError as exc:
        return ProjectionResult(
            outcome=ContractValidationOutcome.PROJECTION_FAILED,
            projected_answer=None,
            envelope=envelope,
            raw_fingerprint=raw_fingerprint,
            envelope_fingerprint=envelope_fingerprint(envelope),
            projected_fingerprint="",
            failure_reason=str(exc),
        )

    contract = compiled.contract
    env_fp = envelope_fingerprint(envelope)

    if envelope.response_mode == "plain_text":
        if contract.expected_output_mode != "plain_text":
            return ProjectionResult(
                outcome=ContractValidationOutcome.PROJECTION_FAILED,
                projected_answer=None,
                envelope=envelope,
                raw_fingerprint=raw_fingerprint,
                envelope_fingerprint=env_fp,
                projected_fingerprint="",
                failure_reason="response_mode mismatch: envelope plain_text vs contract",
            )
        answer = envelope.answer_text or ""
        if len(answer) > contract.maximum_response_length:
            return ProjectionResult(
                outcome=ContractValidationOutcome.PROVIDER_RETURNED_INVALID_TASK_PAYLOAD,
                projected_answer=None,
                envelope=envelope,
                raw_fingerprint=raw_fingerprint,
                envelope_fingerprint=env_fp,
                projected_fingerprint="",
                failure_reason="answer_text exceeds maximum_response_length",
            )
        return ProjectionResult(
            outcome=ContractValidationOutcome.ACCEPTED,
            projected_answer=answer,
            envelope=envelope,
            raw_fingerprint=raw_fingerprint,
            envelope_fingerprint=env_fp,
            projected_fingerprint=projected_fingerprint(answer),
        )

    if contract.expected_output_mode != "json":
        return ProjectionResult(
            outcome=ContractValidationOutcome.PROJECTION_FAILED,
            projected_answer=None,
            envelope=envelope,
            raw_fingerprint=raw_fingerprint,
            envelope_fingerprint=env_fp,
            projected_fingerprint="",
            failure_reason="response_mode mismatch: envelope json vs contract",
        )

    payload = envelope.answer_json or {}
    err = _validate_task_payload(payload, contract)
    if err:
        return ProjectionResult(
            outcome=ContractValidationOutcome.PROVIDER_RETURNED_INVALID_TASK_PAYLOAD,
            projected_answer=None,
            envelope=envelope,
            raw_fingerprint=raw_fingerprint,
            envelope_fingerprint=env_fp,
            projected_fingerprint="",
            failure_reason=err,
        )

    return ProjectionResult(
        outcome=ContractValidationOutcome.ACCEPTED,
        projected_answer=dict(payload),
        envelope=envelope,
        raw_fingerprint=raw_fingerprint,
        envelope_fingerprint=env_fp,
        projected_fingerprint=projected_fingerprint(payload),
    )


def project_from_raw(
    raw: str,
    *,
    response_contract: dict[str, Any],
) -> ProjectionResult:
    """Parse raw provider text as envelope and project."""
    raw_fp = raw_response_fingerprint(raw)
    try:
        envelope = parse_and_validate_envelope(raw)
    except EnvelopeValidationError as exc:
        return ProjectionResult(
            outcome=ContractValidationOutcome.PROVIDER_RETURNED_INVALID_ENVELOPE,
            projected_answer=None,
            envelope=None,
            raw_fingerprint=raw_fp,
            envelope_fingerprint="",
            projected_fingerprint="",
            failure_reason=str(exc),
        )
    return project_from_envelope(
        envelope,
        response_contract=response_contract,
        raw_fingerprint=raw_fp,
    )


def project_from_tool_arguments(
    arguments: dict[str, Any],
    *,
    response_contract: dict[str, Any],
    raw_fingerprint: str,
) -> ProjectionResult:
    """Project tool-call arguments as envelope payload."""
    try:
        envelope = validate_envelope(arguments)
    except EnvelopeValidationError as exc:
        return ProjectionResult(
            outcome=ContractValidationOutcome.TOOL_ARGUMENTS_INVALID,
            projected_answer=None,
            envelope=None,
            raw_fingerprint=raw_fingerprint,
            envelope_fingerprint="",
            projected_fingerprint="",
            failure_reason=str(exc),
        )
    return project_from_envelope(
        envelope,
        response_contract=response_contract,
        raw_fingerprint=raw_fingerprint,
    )
