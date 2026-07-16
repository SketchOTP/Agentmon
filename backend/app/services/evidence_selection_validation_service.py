"""Validate EvidenceSelection@1 against SemanticTaskPacket@1 (D-102E)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

from app.services.semantic_micro_operations import (
    EVIDENCE_SELECTION_VERSION,
    FORBIDDEN_MICRO_OPERATION_FIELDS,
    REQUIRED_EVIDENCE_SELECTION_FIELDS,
)
from app.services.semantic_task_packet_service import evidence_id_set

VALIDATION_RESULTS = frozenset(
    {
        "valid",
        "unknown_evidence_id",
        "duplicate_evidence_id",
        "empty_selection_not_allowed",
        "selection_present_while_insufficient",
        "missing_required_field",
        "unexpected_field",
        "invalid_boolean",
        "invalid_version",
        "malformed_payload",
    }
)


@dataclass
class EvidenceSelectionValidationResult:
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
) -> EvidenceSelectionValidationResult:
    return EvidenceSelectionValidationResult(
        result=code,
        valid=code == "valid",
        errors=list(errors or []),
        metrics=dict(metrics or {}),
    )


def validate_evidence_selection(
    selection: Mapping[str, Any] | None,
    *,
    packet: Mapping[str, Any],
    evidence_grounded: bool = True,
) -> EvidenceSelectionValidationResult:
    """Validate evidence selection schema and packet-relative integrity."""
    metrics: dict[str, Any] = {
        "selection_valid": False,
        "selected_count": 0,
        "unknown_id_count": 0,
        "duplicate_id_count": 0,
        "forbidden_field_count": 0,
    }

    if selection is None or not isinstance(selection, Mapping):
        return _result("malformed_payload", errors=["selection_missing"], metrics=metrics)

    keys = set(selection.keys())
    forbidden_present = sorted(keys & FORBIDDEN_MICRO_OPERATION_FIELDS)
    if forbidden_present:
        metrics["forbidden_field_count"] = len(forbidden_present)
        return _result(
            "unexpected_field",
            errors=[f"forbidden_fields:{','.join(forbidden_present)}"],
            metrics=metrics,
        )

    allowed = set(REQUIRED_EVIDENCE_SELECTION_FIELDS)
    unknown = sorted(keys - allowed)
    if unknown:
        return _result(
            "unexpected_field",
            errors=[f"unknown_fields:{','.join(unknown)}"],
            metrics=metrics,
        )

    for field_name in REQUIRED_EVIDENCE_SELECTION_FIELDS:
        if field_name not in selection:
            return _result(
                "missing_required_field",
                errors=[f"missing_field:{field_name}"],
                metrics=metrics,
            )

    if str(selection.get("version")) != EVIDENCE_SELECTION_VERSION:
        return _result("invalid_version", errors=["invalid_version"], metrics=metrics)

    insufficient_raw = selection.get("insufficient_evidence")
    if not isinstance(insufficient_raw, bool):
        return _result("invalid_boolean", errors=["invalid_insufficient_evidence"], metrics=metrics)
    insufficient = bool(insufficient_raw)

    ids_raw = selection.get("selected_evidence_ids")
    if not isinstance(ids_raw, list):
        return _result("malformed_payload", errors=["selected_evidence_ids_not_list"], metrics=metrics)

    selected = [str(item) for item in ids_raw]
    metrics["selected_count"] = len(selected)

    if len(selected) != len(set(selected)):
        metrics["duplicate_id_count"] = len(selected) - len(set(selected))
        return _result("duplicate_evidence_id", errors=["duplicate_evidence_ids"], metrics=metrics)

    allowed_ids = evidence_id_set(packet)
    unknown_ids = [item for item in selected if item not in allowed_ids]
    if unknown_ids:
        metrics["unknown_id_count"] = len(unknown_ids)
        return _result(
            "unknown_evidence_id",
            errors=[f"unknown_evidence_ids:{','.join(unknown_ids)}"],
            metrics=metrics,
        )

    if insufficient and selected:
        return _result(
            "selection_present_while_insufficient",
            errors=["selection_present_while_insufficient"],
            metrics=metrics,
        )

    if not insufficient and evidence_grounded and len(selected) < 1:
        return _result(
            "empty_selection_not_allowed",
            errors=["empty_selection_not_allowed"],
            metrics=metrics,
        )

    metrics["selection_valid"] = True
    return _result("valid", metrics=metrics)
