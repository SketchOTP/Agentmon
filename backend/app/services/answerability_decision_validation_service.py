"""Validate AnswerabilityDecision@1 with prior evidence selection (D-102H)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

from app.services.semantic_micro_operations import (
    ANSWERABILITY_VERSION,
    FORBIDDEN_MICRO_OPERATION_FIELDS,
    REQUIRED_ANSWERABILITY_FIELDS,
    derive_answerability_state,
)
from app.services.evidence_selection_validation_service import (
    EvidenceSelectionValidationResult,
)

VALIDATION_RESULTS = frozenset(
    {
        "valid",
        "invalid_state_combination",
        "missing_evidence_selection",
        "source_priority_required",
        "uncertainty_inconsistent",
        "missing_required_field",
        "unexpected_field",
        "invalid_boolean",
        "invalid_version",
        "malformed_payload",
    }
)


@dataclass
class AnswerabilityValidationResult:
    result: str
    valid: bool
    errors: list[str] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)
    derived_state: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "result": self.result,
            "valid": self.valid,
            "errors": list(self.errors),
            "metrics": dict(self.metrics),
            "derived_state": self.derived_state,
        }


def _result(
    code: str,
    *,
    errors: list[str] | None = None,
    metrics: dict[str, Any] | None = None,
    derived_state: str = "",
) -> AnswerabilityValidationResult:
    return AnswerabilityValidationResult(
        result=code,
        valid=code == "valid",
        errors=list(errors or []),
        metrics=dict(metrics or {}),
        derived_state=derived_state,
    )


def _has_source_priority_rule(packet: Mapping[str, Any]) -> bool:
    priority = packet.get("source_priority") or []
    return isinstance(priority, list) and len(priority) > 0


def validate_answerability_decision(
    decision: Mapping[str, Any] | None,
    *,
    packet: Mapping[str, Any],
    evidence_selection: EvidenceSelectionValidationResult | None = None,
) -> AnswerabilityValidationResult:
    """Validate answerability schema, boolean types, and logical consistency."""
    metrics: dict[str, Any] = {
        "decision_valid": False,
        "derived_state": "",
        "source_priority_rule_present": _has_source_priority_rule(packet),
    }

    if evidence_selection is None or not evidence_selection.valid:
        return _result(
            "missing_evidence_selection",
            errors=["prior_evidence_selection_not_valid"],
            metrics=metrics,
        )

    if decision is None or not isinstance(decision, Mapping):
        return _result("malformed_payload", errors=["decision_missing"], metrics=metrics)

    keys = set(decision.keys())
    forbidden_present = sorted(keys & FORBIDDEN_MICRO_OPERATION_FIELDS)
    if forbidden_present:
        return _result(
            "unexpected_field",
            errors=[f"forbidden_fields:{','.join(forbidden_present)}"],
            metrics=metrics,
        )

    allowed = set(REQUIRED_ANSWERABILITY_FIELDS)
    unknown = sorted(keys - allowed)
    if unknown:
        return _result(
            "unexpected_field",
            errors=[f"unknown_fields:{','.join(unknown)}"],
            metrics=metrics,
        )

    for field_name in REQUIRED_ANSWERABILITY_FIELDS:
        if field_name not in decision:
            return _result(
                "missing_required_field",
                errors=[f"missing_field:{field_name}"],
                metrics=metrics,
            )

    if str(decision.get("version")) != ANSWERABILITY_VERSION:
        return _result("invalid_version", errors=["invalid_version"], metrics=metrics)

    bool_fields = ("answerable", "evidence_conflict", "uncertainty_required")
    parsed: dict[str, bool] = {}
    for name in bool_fields:
        raw = decision.get(name)
        if not isinstance(raw, bool):
            return _result("invalid_boolean", errors=[f"invalid_boolean:{name}"], metrics=metrics)
        parsed[name] = bool(raw)

    answerable = parsed["answerable"]
    evidence_conflict = parsed["evidence_conflict"]
    uncertainty_required = parsed["uncertainty_required"]
    derived = derive_answerability_state(decision)
    metrics["derived_state"] = derived

    has_priority = _has_source_priority_rule(packet)

    if answerable and evidence_conflict:
        if not has_priority:
            return _result(
                "source_priority_required",
                errors=["answerable_with_conflict_requires_source_priority"],
                metrics=metrics,
                derived_state=derived,
            )
        if uncertainty_required:
            return _result(
                "invalid_state_combination",
                errors=["resolved_conflict_requires_uncertainty_false"],
                metrics=metrics,
                derived_state=derived,
            )

    if answerable and uncertainty_required:
        return _result(
            "uncertainty_inconsistent",
            errors=["answerable_requires_uncertainty_false"],
            metrics=metrics,
            derived_state=derived,
        )

    if derived == "insufficient_evidence" and not uncertainty_required:
        return _result(
            "uncertainty_inconsistent",
            errors=["insufficient_evidence_requires_uncertainty"],
            metrics=metrics,
            derived_state=derived,
        )

    if derived == "conflicting_evidence" and not has_priority and not uncertainty_required:
        return _result(
            "uncertainty_inconsistent",
            errors=["unresolved_conflict_requires_uncertainty"],
            metrics=metrics,
            derived_state=derived,
        )

    if not answerable and not evidence_conflict and uncertainty_required is False:
        # insufficient path without uncertainty flag
        if evidence_selection.metrics.get("selected_count", 0) == 0:
            return _result(
                "uncertainty_inconsistent",
                errors=["insufficient_path_requires_uncertainty_true"],
                metrics=metrics,
                derived_state=derived,
            )

    metrics["decision_valid"] = True
    return _result("valid", metrics=metrics, derived_state=derived)
