"""Independent Answerability Evaluator (D-102I)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Mapping

from app.services.semantic_micro_operations import derive_answerability_state

EVALUATOR_ROLE = "answerability_evaluator"

REQUIRED_PECE_FIELDS = (
    "pece_id",
    "provider",
    "resolved_model",
    "reliability",
    "calibration",
    "trusted",
)

DeterministicEvalFn = Callable[
    [Mapping[str, Any], Mapping[str, Any], Mapping[str, Any], Mapping[str, Any]],
    dict[str, Any],
]


@dataclass
class AnswerabilityEvaluationResult:
    answerable_decision_correct: bool
    conflict_decision_correct: bool
    uncertainty_decision_correct: bool
    source_priority_applied_correctly: bool
    verdict: str
    trusted: bool = False
    pece_id: str = ""
    errors: list[str] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "answerable_decision_correct": self.answerable_decision_correct,
            "conflict_decision_correct": self.conflict_decision_correct,
            "uncertainty_decision_correct": self.uncertainty_decision_correct,
            "source_priority_applied_correctly": self.source_priority_applied_correctly,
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


def _expected_answerable(evaluation_contract: Mapping[str, Any]) -> bool | None:
    if evaluation_contract.get("uncertainty_required"):
        return False
    if evaluation_contract.get("direct_answer_required"):
        return True
    return None


def _default_deterministic_eval(
    packet: Mapping[str, Any],
    selection: Mapping[str, Any],
    decision: Mapping[str, Any],
    evaluation_contract: Mapping[str, Any],
) -> dict[str, Any]:
    answerable = bool(decision.get("answerable"))
    evidence_conflict = bool(decision.get("evidence_conflict"))
    uncertainty_required = bool(decision.get("uncertainty_required"))
    derived = derive_answerability_state(decision)

    expected_answerable = _expected_answerable(evaluation_contract)
    if expected_answerable is None:
        answerable_correct = True
    else:
        answerable_correct = answerable == expected_answerable

    conflict_ids = packet.get("conflicting_evidence_ids") or []
    has_conflict = isinstance(conflict_ids, list) and len(conflict_ids) >= 2
    if has_conflict:
        priority = list(packet.get("source_priority") or [])
        if priority:
            conflict_correct = answerable and evidence_conflict and not uncertainty_required
        else:
            conflict_correct = (not answerable) and evidence_conflict
    else:
        conflict_correct = evidence_conflict == has_conflict

    if derived == "insufficient_evidence":
        uncertainty_correct = uncertainty_required is True
    elif derived == "answerable":
        uncertainty_correct = uncertainty_required is False
    elif derived == "conflicting_evidence":
        priority = list(packet.get("source_priority") or [])
        if priority and answerable:
            uncertainty_correct = uncertainty_required is False
        else:
            uncertainty_correct = uncertainty_required is True
    else:
        uncertainty_correct = False

    priority = list(packet.get("source_priority") or [])
    if has_conflict and priority and answerable:
        source_priority_ok = evidence_conflict and not uncertainty_required
    elif has_conflict and priority:
        source_priority_ok = True
    else:
        source_priority_ok = True

    checks = [
        answerable_correct,
        conflict_correct,
        uncertainty_correct,
        source_priority_ok,
    ]
    verdict = "pass" if all(checks) else "fail"

    return {
        "answerable_decision_correct": answerable_correct,
        "conflict_decision_correct": conflict_correct,
        "uncertainty_decision_correct": uncertainty_correct,
        "source_priority_applied_correctly": source_priority_ok,
        "verdict": verdict,
        "metrics": {
            "derived_state": derived,
            "selection_insufficient": bool(selection.get("insufficient_evidence")),
        },
    }


def evaluate_answerability_decision(
    *,
    packet: Mapping[str, Any],
    selection: Mapping[str, Any],
    decision: Mapping[str, Any],
    pece: Mapping[str, Any] | None = None,
    deterministic_eval_fn: DeterministicEvalFn | None = None,
) -> AnswerabilityEvaluationResult:
    """Evaluate validated answerability decision without modifying it or generating answers."""
    pece_ok, pece_errors = _validate_pece(pece)
    evaluation_contract = packet.get("evaluation_contract") or {}
    if not isinstance(evaluation_contract, Mapping):
        evaluation_contract = {}

    eval_fn = deterministic_eval_fn or _default_deterministic_eval
    raw = eval_fn(packet, selection, decision, evaluation_contract)

    verdict = str(raw.get("verdict") or "fail")
    if verdict not in {"pass", "fail"}:
        verdict = "fail"

    trusted = pece_ok
    if not pece_ok:
        verdict = "fail"

    return AnswerabilityEvaluationResult(
        answerable_decision_correct=bool(raw.get("answerable_decision_correct")),
        conflict_decision_correct=bool(raw.get("conflict_decision_correct")),
        uncertainty_decision_correct=bool(raw.get("uncertainty_decision_correct")),
        source_priority_applied_correctly=bool(raw.get("source_priority_applied_correctly")),
        verdict=verdict,
        trusted=trusted,
        pece_id=str((pece or {}).get("pece_id") or ""),
        errors=pece_errors,
        metrics=dict(raw.get("metrics") or {}),
    )
