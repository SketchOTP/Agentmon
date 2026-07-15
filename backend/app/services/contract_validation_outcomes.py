"""Deterministic validation failure semantics for contract enforcement (D-098)."""

from __future__ import annotations

from enum import Enum


class ContractValidationOutcome(str, Enum):
    ACCEPTED = "accepted"
    PROVIDER_REJECTED_SCHEMA = "provider_rejected_schema"
    PROVIDER_RETURNED_INVALID_ENVELOPE = "provider_returned_invalid_envelope"
    PROVIDER_RETURNED_INVALID_TASK_PAYLOAD = "provider_returned_invalid_task_payload"
    TOOL_CALL_MISSING = "tool_call_missing"
    TOOL_CALL_MULTIPLE = "tool_call_multiple"
    TOOL_ARGUMENTS_INVALID = "tool_arguments_invalid"
    PROJECTION_FAILED = "projection_failed"
    PROVIDER_IDENTITY_MISMATCH = "provider_identity_mismatch"
    UNSUPPORTED_ENFORCEMENT_MODE = "unsupported_enforcement_mode"
    TRANSPORT_FAILED = "transport_failed"


def is_accepted(outcome: ContractValidationOutcome | str) -> bool:
    return str(outcome) == ContractValidationOutcome.ACCEPTED.value


def blocks_xp_and_learning(outcome: ContractValidationOutcome | str) -> bool:
    """Invalid outcomes must not grant XP, learning, or evolution credit."""
    return not is_accepted(outcome)
