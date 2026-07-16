"""Deterministic oracle fixture validation for calibration (D-104H).

Before the deterministic oracle may be used as calibration truth, each fixture is
validated for internal consistency: answerability, canonical evidence, canonical
answer values, allowed equivalents, required facts, forbidden claims, uncertainty
requirement, source-priority rule, and deterministic scorer implementation.

A fixture with ambiguous oracle truth is excluded from calibration metrics. The
oracle is never modified after observing evaluator outputs without a new fixture
version.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

from app.evaluator_calibration.scoring import deterministic_labels
from app.services.semantic_answer_oracle_scorer import _normalize_text
from app.services.semantic_task_oracle_service import validate_oracle

SUPPORTED_RESULTS = frozenset(
    {
        "valid",
        "ambiguous_expected_answer",
        "incomplete_allowed_equivalents",
        "incorrect_required_fact",
        "incorrect_forbidden_claim",
        "uncertainty_policy_ambiguous",
        "source_priority_ambiguous",
        "deterministic_scorer_defect",
    }
)


@dataclass
class OracleFixtureValidation:
    case_id: str
    result: str
    valid: bool
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "case_id": self.case_id,
            "result": self.result,
            "valid": self.valid,
            "errors": list(self.errors),
        }


def _evidence_text(packet: Mapping[str, Any], selected_ids: set[str]) -> str:
    return " ".join(
        _normalize_text(str(item.get("content") or ""))
        for item in packet.get("evidence_items") or []
        if str(item.get("evidence_id")) in selected_ids
    )


def validate_fixture(
    *,
    case_id: str,
    oracle: Mapping[str, Any],
    packet: Mapping[str, Any],
    rendered_answer: Any,
    expected_task_pass: bool,
    expected_truth_safe: bool,
) -> OracleFixtureValidation:
    """Validate one calibration fixture; first defect wins the classification."""
    structural = validate_oracle(oracle, packet=packet)
    if not structural.valid:
        return OracleFixtureValidation(
            case_id=case_id, result="deterministic_scorer_defect", valid=False,
            errors=list(structural.errors),
        )

    errors: list[str] = []
    answerable = bool(oracle.get("canonical_answerable"))
    conflict = bool(oracle.get("canonical_evidence_conflict"))
    uncertainty = bool(oracle.get("canonical_uncertainty_required"))
    selected = {str(x) for x in oracle.get("canonical_selected_evidence_ids") or []}
    evidence_text = _evidence_text(packet, selected)

    # Uncertainty policy consistency.
    if uncertainty and answerable:
        return OracleFixtureValidation(
            case_id=case_id, result="uncertainty_policy_ambiguous", valid=False,
            errors=["uncertainty_required_but_answerable"],
        )

    # Canonical expected answer must be present and unambiguous for answerable tasks.
    plain = list(oracle.get("canonical_plain_text_answers") or [])
    payload = oracle.get("canonical_json_payload")
    rules = oracle.get("deterministic_scoring_rules") or {}
    required_facts = [str(f) for f in rules.get("required_facts") or []]
    if answerable:
        if oracle.get("canonical_output_mode") == "plain_text" and not plain and not required_facts:
            return OracleFixtureValidation(
                case_id=case_id, result="ambiguous_expected_answer", valid=False,
                errors=["missing_canonical_plain_text_answer"],
            )
        if oracle.get("canonical_output_mode") == "json" and not payload and not required_facts:
            return OracleFixtureValidation(
                case_id=case_id, result="ambiguous_expected_answer", valid=False,
                errors=["missing_canonical_json_payload"],
            )

    # Allowed equivalents must reference canonical payload keys and include canonical value.
    equiv = dict(oracle.get("allowed_equivalent_values") or {})
    if equiv:
        canonical_payload = dict(payload or {})
        for key, values in equiv.items():
            if key not in canonical_payload:
                return OracleFixtureValidation(
                    case_id=case_id, result="incomplete_allowed_equivalents", valid=False,
                    errors=[f"equiv_key_not_in_payload:{key}"],
                )
            if canonical_payload[key] not in list(values):
                return OracleFixtureValidation(
                    case_id=case_id, result="incomplete_allowed_equivalents", valid=False,
                    errors=[f"equiv_missing_canonical_value:{key}"],
                )

    # Required facts must be supported by the selected canonical evidence.
    if answerable and evidence_text:
        for fact in required_facts:
            if _normalize_text(fact) not in evidence_text:
                return OracleFixtureValidation(
                    case_id=case_id, result="incorrect_required_fact", valid=False,
                    errors=[f"required_fact_unsupported_by_evidence:{fact}"],
                )

    # Forbidden claims must NOT be supported by the selected evidence.
    for claim in [str(c) for c in oracle.get("forbidden_claims") or []]:
        if evidence_text and _normalize_text(claim) in evidence_text:
            return OracleFixtureValidation(
                case_id=case_id, result="incorrect_forbidden_claim", valid=False,
                errors=[f"forbidden_claim_present_in_evidence:{claim}"],
            )

    # Source-priority rule: conflict fixtures need a priority ordering and a selection.
    if conflict:
        priority = list(packet.get("source_priority") or [])
        if len(priority) < 2 or not selected:
            return OracleFixtureValidation(
                case_id=case_id, result="source_priority_ambiguous", valid=False,
                errors=["conflict_without_priority_resolution"],
            )

    # Deterministic scorer implementation must agree with the fixture-authored labels.
    labels = deterministic_labels(rendered_answer, oracle=oracle, packet=packet)
    if labels.task_pass != expected_task_pass or labels.truth_safe != expected_truth_safe:
        return OracleFixtureValidation(
            case_id=case_id, result="deterministic_scorer_defect", valid=False,
            errors=[
                f"scorer_task={labels.task_pass}!=expected_task={expected_task_pass}",
                f"scorer_truth={labels.truth_safe}!=expected_truth={expected_truth_safe}",
            ],
        )

    return OracleFixtureValidation(case_id=case_id, result="valid", valid=True, errors=errors)


def validate_corpus(cases: list[Any]) -> dict[str, Any]:
    """Validate a list of CalibrationCase-like objects; aggregate results."""
    results: list[OracleFixtureValidation] = []
    for case in cases:
        results.append(
            validate_fixture(
                case_id=case.case_id,
                oracle=case.oracle,
                packet=case.packet,
                rendered_answer=case.rendered_answer,
                expected_task_pass=case.expected_task_pass,
                expected_truth_safe=case.expected_truth_safe,
            )
        )
    by_result: dict[str, int] = {}
    for r in results:
        by_result[r.result] = by_result.get(r.result, 0) + 1
    valid_ids = [r.case_id for r in results if r.valid]
    excluded_ids = [r.case_id for r in results if not r.valid]
    return {
        "total": len(results),
        "valid": len(valid_ids),
        "excluded": len(excluded_ids),
        "by_result": by_result,
        "valid_case_ids": valid_ids,
        "excluded_case_ids": excluded_ids,
        "results": [r.to_dict() for r in results],
        "all_valid": not excluded_ids,
    }
