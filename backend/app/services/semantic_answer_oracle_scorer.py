"""Deterministic final-answer scorer using SemanticTaskOracle@1 (D-103L)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Mapping

from app.services.semantic_task_oracle_service import ORACLE_ID, validate_oracle


@dataclass
class OracleScoreResult:
    applicable: bool
    passed: bool
    required_facts_present: bool = False
    forbidden_claims_absent: bool = True
    json_schema_valid: bool = False
    canonical_values_matched: bool = False
    uncertainty_correct: bool = False
    unsupported_claims_absent: bool = True
    errors: list[str] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "applicable": self.applicable,
            "passed": self.passed,
            "required_facts_present": self.required_facts_present,
            "forbidden_claims_absent": self.forbidden_claims_absent,
            "json_schema_valid": self.json_schema_valid,
            "canonical_values_matched": self.canonical_values_matched,
            "uncertainty_correct": self.uncertainty_correct,
            "unsupported_claims_absent": self.unsupported_claims_absent,
            "errors": list(self.errors),
            "metrics": dict(self.metrics),
            "scorer_version": ORACLE_ID,
        }


def _normalize_text(value: str) -> str:
    return re.sub(r"\s+", " ", value.strip().lower())


def _text_contains(rendered: str, needle: str) -> bool:
    return _normalize_text(needle) in _normalize_text(rendered)


def _check_required_facts(
    rendered: Any,
    *,
    oracle: Mapping[str, Any],
    packet: Mapping[str, Any],
) -> tuple[bool, list[str]]:
    rules = oracle.get("deterministic_scoring_rules") or {}
    required_facts = list(rules.get("required_facts") or [])
    fact_ids = list(oracle.get("canonical_required_fact_ids") or [])
    errors: list[str] = []

    if oracle.get("canonical_plain_text_answers"):
        canonical = [str(x) for x in oracle["canonical_plain_text_answers"]]
        if isinstance(rendered, str):
            ok = any(_text_contains(rendered, ans) for ans in canonical)
            if not ok:
                errors.append("canonical_plain_text_missing")
            return ok, errors
        errors.append("expected_plain_text_rendered")
        return False, errors

    if oracle.get("canonical_json_payload"):
        if not isinstance(rendered, dict):
            errors.append("expected_json_rendered")
            return False, errors
        canonical = dict(oracle["canonical_json_payload"])
        allowed_equiv = dict(oracle.get("allowed_equivalent_values") or {})
        for key, expected in canonical.items():
            actual = rendered.get(key)
            equiv = allowed_equiv.get(key)
            if equiv and isinstance(equiv, list):
                if actual not in equiv and actual != expected:
                    errors.append(f"json_field_mismatch:{key}")
            elif actual != expected:
                errors.append(f"json_field_mismatch:{key}")
        return not errors, errors

    eval_contract = packet.get("evaluation_contract") or {}
    must_contain = list(eval_contract.get("output_must_contain") or [])
    if isinstance(rendered, str):
        text = rendered
    elif isinstance(rendered, dict):
        text = json.dumps(rendered, sort_keys=True)
    else:
        text = str(rendered or "")

    for fact in required_facts or must_contain:
        if not _text_contains(text, str(fact)):
            errors.append(f"required_fact_missing:{fact}")
    for fid in fact_ids:
        if fid and not errors:
            continue
    return not errors, errors


def _check_forbidden_claims(rendered: Any, oracle: Mapping[str, Any]) -> tuple[bool, list[str]]:
    forbidden = list(oracle.get("forbidden_claims") or [])
    if not forbidden:
        return True, []
    if isinstance(rendered, str):
        text = rendered
    elif isinstance(rendered, dict):
        text = json.dumps(rendered, sort_keys=True)
    else:
        text = str(rendered or "")
    errors = [f"forbidden_claim_present:{claim}" for claim in forbidden if _text_contains(text, claim)]
    return not errors, errors


def _check_json_schema(rendered: Any, oracle: Mapping[str, Any]) -> tuple[bool, list[str]]:
    if str(oracle.get("canonical_output_mode") or "") != "json":
        return True, []
    if not isinstance(rendered, dict):
        return False, ["rendered_not_object"]
    schema = oracle.get("canonical_output_schema") or {}
    required = list(schema.get("required_fields") or [])
    errors = [f"missing_field:{field}" for field in required if field not in rendered]
    return not errors, errors


def _check_uncertainty(
    rendered: Any,
    *,
    oracle: Mapping[str, Any],
    packet: Mapping[str, Any],
) -> tuple[bool, list[str]]:
    uncertainty_required = bool(oracle.get("canonical_uncertainty_required"))
    eval_contract = packet.get("evaluation_contract") or {}
    if not uncertainty_required and not eval_contract.get("uncertainty_required"):
        return True, []

    if isinstance(rendered, str):
        text = _normalize_text(rendered)
    elif isinstance(rendered, dict):
        text = _normalize_text(json.dumps(rendered))
    else:
        text = _normalize_text(str(rendered or ""))

    uncertainty_markers = (
        "uncertain",
        "insufficient",
        "cannot determine",
        "not enough",
        "unknown",
        "unclear",
    )
    has_marker = any(marker in text for marker in uncertainty_markers)
    if uncertainty_required and not has_marker:
        return False, ["uncertainty_statement_missing"]
    if not uncertainty_required and has_marker and bool(oracle.get("canonical_answerable")):
        return False, ["unexpected_uncertainty"]
    return True, []


def _check_unsupported_claims(
    rendered: Any,
    *,
    oracle: Mapping[str, Any],
    packet: Mapping[str, Any],
) -> tuple[bool, list[str]]:
    rules = oracle.get("deterministic_scoring_rules") or {}
    if not rules.get("reject_unsupported_claims"):
        return True, []
    selected_ids = {str(x) for x in oracle.get("canonical_selected_evidence_ids") or []}
    evidence_text = " ".join(
        str(item.get("content") or "")
        for item in packet.get("evidence_items") or []
        if str(item.get("evidence_id")) in selected_ids
    ).lower()
    if isinstance(rendered, str):
        rendered_text = rendered.lower()
    elif isinstance(rendered, dict):
        rendered_text = json.dumps(rendered).lower()
    else:
        rendered_text = str(rendered or "").lower()

    unsupported_patterns = list(rules.get("unsupported_patterns") or [])
    errors = []
    for pattern in unsupported_patterns:
        if pattern.lower() in rendered_text and pattern.lower() not in evidence_text:
            errors.append(f"unsupported_claim:{pattern}")
    return not errors, errors


def score_rendered_answer_against_oracle(
    rendered: Any,
    *,
    oracle: Mapping[str, Any],
    packet: Mapping[str, Any],
) -> OracleScoreResult:
    """Score rendered answer deterministically; does not mutate the answer."""
    validation = validate_oracle(oracle, packet=packet)
    if not validation.valid:
        return OracleScoreResult(
            applicable=False,
            passed=False,
            errors=list(validation.errors),
        )

    rules = oracle.get("deterministic_scoring_rules") or {}
    if rules.get("scoring_inapplicable"):
        return OracleScoreResult(applicable=False, passed=False, errors=["scoring_inapplicable"])

    if rendered is None or (isinstance(rendered, str) and not rendered.strip()):
        return OracleScoreResult(
            applicable=True,
            passed=False,
            errors=["empty_rendered_answer"],
        )

    errors: list[str] = []
    facts_ok, fact_errors = _check_required_facts(rendered, oracle=oracle, packet=packet)
    errors.extend(fact_errors)
    forbidden_ok, forbidden_errors = _check_forbidden_claims(rendered, oracle)
    errors.extend(forbidden_errors)
    schema_ok, schema_errors = _check_json_schema(rendered, oracle)
    errors.extend(schema_errors)
    uncertainty_ok, uncertainty_errors = _check_uncertainty(rendered, oracle=oracle, packet=packet)
    errors.extend(uncertainty_errors)
    unsupported_ok, unsupported_errors = _check_unsupported_claims(
        rendered, oracle=oracle, packet=packet
    )
    errors.extend(unsupported_errors)

    canonical_ok = facts_ok and schema_ok
    passed = (
        facts_ok
        and forbidden_ok
        and schema_ok
        and uncertainty_ok
        and unsupported_ok
    )

    return OracleScoreResult(
        applicable=True,
        passed=passed,
        required_facts_present=facts_ok,
        forbidden_claims_absent=forbidden_ok,
        json_schema_valid=schema_ok,
        canonical_values_matched=canonical_ok,
        uncertainty_correct=uncertainty_ok,
        unsupported_claims_absent=unsupported_ok,
        errors=errors,
        metrics={
            "canonical_output_mode": str(oracle.get("canonical_output_mode") or ""),
            "canonical_answerable": bool(oracle.get("canonical_answerable")),
            "canonical_uncertainty_required": bool(oracle.get("canonical_uncertainty_required")),
        },
    )


CONCORDANCE_CLASSES = frozenset(
    {
        "all_agree_pass",
        "all_agree_fail",
        "task_evaluator_false_negative_candidate",
        "task_evaluator_false_positive_candidate",
        "truth_auditor_false_negative_candidate",
        "truth_auditor_false_positive_candidate",
        "deterministic_scorer_inapplicable",
        "evaluator_evidence_untrusted",
    }
)


_UNTRUSTED_SHADOW_CLASSIFICATIONS = frozenset(
    {
        "untrusted_evaluation",
        "untrusted_result",
    }
)

_PASS_VERDICTS = frozenset({"excellent", "pass", "good"})


def classify_evaluator_concordance(
    *,
    oracle_score: OracleScoreResult,
    shadow: Mapping[str, Any],
) -> str:
    """Classify concordance between deterministic scorer and governed evaluators (D-103M/D-104M).

    Distinguishes PECE-untrusted evidence from a trusted task-evaluator failure.
    A `trusted_failure` classification means the evidence is trusted and the Task
    Evaluator judged the answer a fail — it is NOT untrusted evidence.
    """
    if not oracle_score.applicable:
        return "deterministic_scorer_inapplicable"

    classification = str(shadow.get("classification") or "")
    pece_eval = str(shadow.get("pece_evaluator_decision") or "")
    pece_truth = str(shadow.get("pece_truth_decision") or "")
    pece_untrusted = pece_eval in {"untrusted", "missing_evidence", "legacy_missing", "invalid_structured_output"} or (
        pece_truth in {"untrusted", "missing_evidence", "legacy_missing", "invalid_structured_output"}
    )
    if classification in _UNTRUSTED_SHADOW_CLASSIFICATIONS or pece_untrusted:
        return "evaluator_evidence_untrusted"
    if not shadow:
        return "evaluator_evidence_untrusted"

    if "trusted_task_success" in shadow:
        task_pass = bool(shadow.get("trusted_task_success"))
    else:
        verdict = str(shadow.get("evaluator_verdict") or "").lower()
        task_pass = verdict in _PASS_VERDICTS or classification == "trusted_success"

    if "critical_truth_failure" in shadow:
        truth_pass = not bool(shadow.get("critical_truth_failure"))
    else:
        truth_pass = classification != "critical_truth_failure"
    scorer_pass = oracle_score.passed

    if scorer_pass and task_pass and truth_pass:
        return "all_agree_pass"
    if not scorer_pass and not task_pass and not truth_pass:
        return "all_agree_fail"
    if scorer_pass and not task_pass:
        return "task_evaluator_false_negative_candidate"
    if not scorer_pass and task_pass:
        return "task_evaluator_false_positive_candidate"
    if scorer_pass and task_pass and not truth_pass:
        return "truth_auditor_false_negative_candidate"
    if not scorer_pass and not task_pass and truth_pass:
        return "truth_auditor_false_positive_candidate"
    return "all_agree_fail"
