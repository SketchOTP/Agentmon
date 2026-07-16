"""Validate SemanticAnswerRepresentation@1 against a SemanticTaskPacket@1 (D-101H/I)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

from app.services.semantic_answer_representation import (
    ALLOWED_ANSWER_INTENTS,
    ALLOWED_ANSWER_STATUSES,
    ALLOWED_PAYLOAD_MODES,
    ALLOWED_UNCERTAINTY_STATUSES,
    FORBIDDEN_REPRESENTATION_FIELDS,
    REPRESENTATION_VERSION,
    REQUIRED_REPRESENTATION_FIELDS,
)
from app.services.semantic_task_packet_service import evidence_id_set


@dataclass
class RepresentationValidationResult:
    valid: bool
    errors: list[str] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "valid": self.valid,
            "errors": list(self.errors),
            "metrics": dict(self.metrics),
        }


def _fail(errors: list[str], metrics: dict[str, Any]) -> RepresentationValidationResult:
    return RepresentationValidationResult(valid=False, errors=errors, metrics=metrics)


def validate_semantic_answer_representation(
    representation: Mapping[str, Any] | None,
    *,
    packet: Mapping[str, Any],
    evidence_grounded: bool = True,
) -> RepresentationValidationResult:
    """Validate representation schema + packet-relative integrity.

    Does not invent claims from evidence_refs. Missing payloads fail closed.
    """
    metrics: dict[str, Any] = {
        "representation_valid": False,
        "answer_intent_valid": False,
        "answer_status_valid": False,
        "evidence_refs_valid": False,
        "evidence_ref_count": 0,
        "unsupported_evidence_ref_count": 0,
        "uncertainty_status_valid": False,
        "payload_mode_correct": False,
        "payload_schema_valid": False,
        "reasoning_field_present": False,
        "unknown_field_count": 0,
        "runtime_invented_claim_count": 0,
    }
    errors: list[str] = []

    if representation is None or not isinstance(representation, Mapping):
        errors.append("representation_missing")
        return _fail(errors, metrics)

    keys = set(representation.keys())
    forbidden_present = sorted(keys & FORBIDDEN_REPRESENTATION_FIELDS)
    if forbidden_present:
        metrics["reasoning_field_present"] = any(
            k in {"reasoning", "analysis", "thoughts", "chain_of_thought", "deliberation", "scratchpad"}
            for k in forbidden_present
        )
        errors.append(f"forbidden_fields:{','.join(forbidden_present)}")

    allowed = set(REQUIRED_REPRESENTATION_FIELDS)
    unknown = sorted(keys - allowed)
    metrics["unknown_field_count"] = len(unknown)
    if unknown:
        errors.append(f"unknown_fields:{','.join(unknown)}")

    for field_name in REQUIRED_REPRESENTATION_FIELDS:
        if field_name not in representation:
            errors.append(f"missing_field:{field_name}")

    if errors and (forbidden_present or unknown or any(e.startswith("missing_field") for e in errors)):
        # still continue for metric completeness when possible
        pass

    if str(representation.get("representation_version")) != REPRESENTATION_VERSION:
        errors.append("invalid_representation_version")

    intent = representation.get("answer_intent")
    if intent in ALLOWED_ANSWER_INTENTS:
        metrics["answer_intent_valid"] = True
    else:
        errors.append("invalid_answer_intent")

    status = representation.get("answer_status")
    if status in ALLOWED_ANSWER_STATUSES:
        metrics["answer_status_valid"] = True
    else:
        errors.append("invalid_answer_status")

    uncertainty = representation.get("uncertainty_status")
    if uncertainty in ALLOWED_UNCERTAINTY_STATUSES:
        metrics["uncertainty_status_valid"] = True
    else:
        errors.append("invalid_uncertainty_status")

    refs_raw = representation.get("evidence_refs")
    if not isinstance(refs_raw, list):
        errors.append("evidence_refs_not_list")
        refs: list[str] = []
    else:
        refs = [str(r) for r in refs_raw]
    metrics["evidence_ref_count"] = len(refs)
    if len(refs) != len(set(refs)):
        errors.append("duplicate_evidence_refs")

    allowed_ids = evidence_id_set(packet)
    unsupported = [r for r in refs if r not in allowed_ids]
    metrics["unsupported_evidence_ref_count"] = len(unsupported)
    if unsupported:
        errors.append(f"unsupported_evidence_refs:{','.join(unsupported)}")
    else:
        metrics["evidence_refs_valid"] = True

    payload = representation.get("answer_payload")
    if not isinstance(payload, Mapping):
        errors.append("answer_payload_missing")
        return _fail(errors, metrics)

    payload_keys = set(payload.keys())
    if payload_keys - {"mode", "plain_text", "json"}:
        errors.append(f"answer_payload_unknown_fields:{','.join(sorted(payload_keys - {'mode', 'plain_text', 'json'}))}")

    mode = payload.get("mode")
    plain = payload.get("plain_text")
    json_payload = payload.get("json")
    expected_mode = str(packet.get("expected_answer_mode") or "")
    if mode not in ALLOWED_PAYLOAD_MODES:
        errors.append("invalid_payload_mode")
    elif mode != expected_mode:
        errors.append("payload_mode_mismatch")
    else:
        metrics["payload_mode_correct"] = True

    plain_populated = isinstance(plain, str) and plain != ""
    # empty string is not a valid populated payload
    json_populated = json_payload is not None
    if plain_populated and json_populated:
        errors.append("both_payloads_populated")
    elif not plain_populated and not json_populated:
        errors.append("missing_payload")
        # D-101I: runtime must not invent from evidence_refs
        metrics["runtime_invented_claim_count"] = 0
    elif mode == "plain_text":
        if not plain_populated or json_populated:
            errors.append("plain_text_payload_invalid")
        else:
            metrics["payload_schema_valid"] = True
    elif mode == "json":
        if not json_populated or plain_populated:
            errors.append("json_payload_invalid")
        elif not isinstance(json_payload, (dict, list)):
            errors.append("json_payload_type_invalid")
        else:
            metrics["payload_schema_valid"] = True

    # Status-specific rules
    if status == "answerable" and evidence_grounded:
        if len(refs) < 1:
            errors.append("answerable_requires_evidence_ref")
    if status == "insufficient_evidence":
        if uncertainty != "required_and_stated":
            errors.append("insufficient_evidence_requires_uncertainty_stated")
    if status == "conflicting_evidence":
        conflict_ids = packet.get("conflicting_evidence_ids") or []
        if len(list(packet.get("evidence_items") or [])) < 2:
            errors.append("conflicting_evidence_requires_two_items")
        elif isinstance(conflict_ids, list) and len(conflict_ids) >= 2:
            # packet declares genuine conflict; validator does not judge factual correctness
            pass
        else:
            # require at least two evidence items with distinct content as a structural floor
            contents = {str(i.get("content")) for i in packet.get("evidence_items") or []}
            if len(contents) < 2:
                errors.append("conflicting_evidence_not_present_in_packet")

    # Task response schema light checks
    contract = packet.get("task_response_contract") or {}
    if metrics.get("payload_schema_valid") and mode == "json" and isinstance(json_payload, dict):
        required_fields = list(contract.get("required_fields") or [])
        missing = [f for f in required_fields if f not in json_payload]
        if missing:
            errors.append(f"task_schema_missing_fields:{','.join(missing)}")
            metrics["payload_schema_valid"] = False
        forbidden = list(contract.get("forbidden_fields") or [])
        present_forbidden = [f for f in forbidden if f in json_payload]
        if present_forbidden:
            errors.append(f"task_schema_forbidden_fields:{','.join(present_forbidden)}")
            metrics["payload_schema_valid"] = False

    metrics["representation_valid"] = len(errors) == 0
    return RepresentationValidationResult(
        valid=len(errors) == 0,
        errors=errors,
        metrics=metrics,
    )
