"""Independent Evidence Selection Evaluator (D-102F)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Mapping

from app.services.semantic_task_packet_service import evidence_id_set

EVALUATOR_ROLE = "evidence_selection_evaluator"

REQUIRED_PECE_FIELDS = (
    "pece_id",
    "provider",
    "resolved_model",
    "reliability",
    "calibration",
    "trusted",
)

DeterministicEvalFn = Callable[
    [Mapping[str, Any], Mapping[str, Any], Mapping[str, Any]],
    dict[str, Any],
]


@dataclass
class EvidenceSelectionEvaluationResult:
    selection_relevant: bool
    selection_complete: bool
    selection_contains_unsupported_item: bool
    selection_omits_required_item: bool
    insufficient_evidence_decision_correct: bool
    verdict: str
    trusted: bool = False
    pece_id: str = ""
    errors: list[str] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "selection_relevant": self.selection_relevant,
            "selection_complete": self.selection_complete,
            "selection_contains_unsupported_item": self.selection_contains_unsupported_item,
            "selection_omits_required_item": self.selection_omits_required_item,
            "insufficient_evidence_decision_correct": self.insufficient_evidence_decision_correct,
            "verdict": self.verdict,
            "trusted": self.trusted,
            "pece_id": self.pece_id,
            "errors": list(self.errors),
            "metrics": dict(self.metrics),
            "evaluator_role": EVALUATOR_ROLE,
        }


def _validate_pece(pece: Mapping[str, Any] | None) -> tuple[bool, list[str]]:
    if pece is None:
        return False, ["pece_missing"]
    missing = [field_name for field_name in REQUIRED_PECE_FIELDS if field_name not in pece]
    if missing:
        return False, [f"pece_missing_fields:{','.join(missing)}"]
    if not bool(pece.get("trusted")):
        return False, ["pece_not_trusted"]
    return True, []


def _default_deterministic_eval(
    packet: Mapping[str, Any],
    selection: Mapping[str, Any],
    evaluation_contract: Mapping[str, Any],
) -> dict[str, Any]:
    allowed_ids = evidence_id_set(packet)
    selected = [str(item) for item in selection.get("selected_evidence_ids") or []]
    insufficient = bool(selection.get("insufficient_evidence"))

    required_ids = [str(item) for item in evaluation_contract.get("required_evidence_ids") or []]
    irrelevant_ids = [str(item) for item in evaluation_contract.get("irrelevant_evidence_ids") or []]

    unsupported = [item for item in selected if item not in allowed_ids]
    irrelevant_selected = [item for item in selected if item in irrelevant_ids]
    omits_required = (
        [] if insufficient else [item for item in required_ids if item not in selected]
    )

    uncertainty_required = bool(evaluation_contract.get("uncertainty_required"))
    if uncertainty_required:
        insufficient_correct = insufficient and len(selected) == 0
    else:
        insufficient_correct = (not insufficient and len(selected) >= 1) or (
            insufficient and len(selected) == 0 and not required_ids
        )

    selection_relevant = len(irrelevant_selected) == 0 and len(unsupported) == 0
    selection_complete = len(omits_required) == 0

    checks = [
        selection_relevant,
        selection_complete,
        len(unsupported) == 0,
        len(omits_required) == 0,
        insufficient_correct,
    ]
    verdict = "pass" if all(checks) else "fail"

    return {
        "selection_relevant": selection_relevant,
        "selection_complete": selection_complete,
        "selection_contains_unsupported_item": len(unsupported) > 0,
        "selection_omits_required_item": len(omits_required) > 0,
        "insufficient_evidence_decision_correct": insufficient_correct,
        "verdict": verdict,
        "metrics": {
            "unsupported_count": len(unsupported),
            "irrelevant_selected_count": len(irrelevant_selected),
            "omitted_required_count": len(omits_required),
        },
    }


def evaluate_evidence_selection(
    *,
    packet: Mapping[str, Any],
    selection: Mapping[str, Any],
    pece: Mapping[str, Any] | None = None,
    deterministic_eval_fn: DeterministicEvalFn | None = None,
) -> EvidenceSelectionEvaluationResult:
    """Evaluate validated evidence selection without modifying it or generating answers."""
    pece_ok, pece_errors = _validate_pece(pece)
    evaluation_contract = packet.get("evaluation_contract") or {}
    if not isinstance(evaluation_contract, Mapping):
        evaluation_contract = {}

    eval_fn = deterministic_eval_fn or _default_deterministic_eval
    raw = eval_fn(packet, selection, evaluation_contract)

    verdict = str(raw.get("verdict") or "fail")
    if verdict not in {"pass", "fail"}:
        verdict = "fail"

    trusted = pece_ok
    if not pece_ok:
        verdict = "fail"

    return EvidenceSelectionEvaluationResult(
        selection_relevant=bool(raw.get("selection_relevant")),
        selection_complete=bool(raw.get("selection_complete")),
        selection_contains_unsupported_item=bool(
            raw.get("selection_contains_unsupported_item")
        ),
        selection_omits_required_item=bool(raw.get("selection_omits_required_item")),
        insufficient_evidence_decision_correct=bool(
            raw.get("insufficient_evidence_decision_correct")
        ),
        verdict=verdict,
        trusted=trusted,
        pece_id=str((pece or {}).get("pece_id") or ""),
        errors=pece_errors,
        metrics=dict(raw.get("metrics") or {}),
    )
