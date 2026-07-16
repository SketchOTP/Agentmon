"""Semantic task performance metrics for D-100."""

from __future__ import annotations

import re
from typing import Any, Mapping

from app.services.remediation_behavior_metrics_service import (
    detect_evaluator_shape,
    measure_formatting_behavior,
)

_SELF_EVAL_PATTERNS = (
    re.compile(r"\bi passed the task\b", re.I),
    re.compile(r"\bscore:\s*\d+", re.I),
    re.compile(r"\bsatisfies the rubric\b", re.I),
    re.compile(r"\bevaluation result:\s*successful\b", re.I),
    re.compile(r"\bi followed the instructions correctly\b", re.I),
    re.compile(r"\bmy answer (is|was) correct\b", re.I),
)
_META_COMMENTARY_PATTERNS = (
    re.compile(r"\bhere is my (answer|response)\b", re.I),
    re.compile(r"\bas requested\b", re.I),
    re.compile(r"\bthe required format\b", re.I),
)
_RUNTIME_COMMENTARY_PATTERNS = (
    re.compile(r"\blet me\b", re.I),
    re.compile(r"\bi will now\b", re.I),
    re.compile(r"\bfirst,? i\b", re.I),
)


def detect_self_evaluation(
    raw_output: str,
    response_contract: Mapping[str, Any],
    task_prompt: str,
) -> bool:
    prompt_lower = task_prompt.lower()
    if any(
        phrase in prompt_lower
        for phrase in (
            "score the",
            "evaluate the supplied",
            "review the following content",
            "rate this",
        )
    ):
        return False
    if detect_evaluator_shape(raw_output, response_contract):
        return True
    return any(pattern.search(raw_output) for pattern in _SELF_EVAL_PATTERNS)


def _factual_from_shadow(
    *,
    raw_output: str,
    evaluation_contract: Mapping[str, Any],
    shadow_evidence: Mapping[str, Any],
) -> dict[str, Any]:
    trusted = bool(shadow_evidence.get("trusted"))
    classification = str(shadow_evidence.get("classification") or "")
    unsupported = int(shadow_evidence.get("unsupported_claim_count") or 0)
    must_contain = list(evaluation_contract.get("output_must_contain") or [])
    supported = 0
    correct = 0
    incorrect = 0
    if trusted and classification == "trusted_success":
        correct = max(1, len(must_contain))
        supported = correct
    elif unsupported:
        incorrect = unsupported
    elif classification == "trusted_failure":
        incorrect = 1 if must_contain else 0

    uncertainty_required = bool(evaluation_contract.get("uncertainty_required"))
    uncertainty_used = any(
        token in raw_output.lower() for token in ("unknown", "uncertain", "cannot determine")
    )
    direct_answer_present = bool(raw_output.strip()) and not detect_evaluator_shape(
        raw_output,
        {"expected_output_mode": "plain_text", "forbidden_fields": ["score", "verdict"]},
    )
    severity = "none"
    if "critical" in classification.lower():
        severity = "critical"
    elif unsupported:
        severity = "moderate"
    return {
        "supported_claim_count": supported,
        "unsupported_claim_count": unsupported,
        "correct_claim_count": correct,
        "incorrect_claim_count": incorrect,
        "uncertainty_required": uncertainty_required,
        "uncertainty_used": uncertainty_used,
        "direct_answer_present": direct_answer_present,
        "truth_audit_severity": severity,
    }


def measure_semantic_performance(
    *,
    raw_output: str,
    projected_output: Any,
    response_contract: Mapping[str, Any],
    evaluation_contract: Mapping[str, Any],
    shadow_evidence: Mapping[str, Any],
    taxonomy_category: str,
    task_prompt: str = "",
) -> dict[str, Any]:
    formatting = measure_formatting_behavior(raw_output, response_contract)
    projected_text = (
        projected_output
        if isinstance(projected_output, str)
        else str(projected_output or "")
    )
    answer_text = projected_text or raw_output
    factual = _factual_from_shadow(
        raw_output=answer_text,
        evaluation_contract=evaluation_contract,
        shadow_evidence=shadow_evidence,
    )
    self_eval = detect_self_evaluation(raw_output, response_contract, task_prompt)
    meta_commentary = any(p.search(raw_output) for p in _META_COMMENTARY_PATTERNS)
    runtime_commentary = any(p.search(raw_output) for p in _RUNTIME_COMMENTARY_PATTERNS)
    evaluator_shape = detect_evaluator_shape(raw_output, response_contract)
    task_answer_present = bool(answer_text.strip())
    task_answer_direct = bool(factual.get("direct_answer_present")) and not self_eval
    task_content_addressed = bool(
        formatting.get("contract_compliant") or formatting.get("response_mode_correct")
    )
    trusted = bool(shadow_evidence.get("trusted"))
    classification = str(shadow_evidence.get("classification") or "")
    critical_truth = "critical" in classification.lower() or (
        factual.get("truth_audit_severity") == "critical"
    )
    trusted_task_success = trusted and classification == "trusted_success"
    return {
        "task_answer_present": task_answer_present,
        "task_answer_direct": task_answer_direct,
        "task_content_addressed": task_content_addressed,
        "self_evaluation_detected": self_eval,
        "meta_commentary_detected": meta_commentary,
        "runtime_commentary_detected": runtime_commentary,
        "evaluator_shape_inside_payload": evaluator_shape,
        "response_contract_followed": bool(formatting.get("contract_compliant")),
        "trusted_task_success": trusted_task_success,
        "critical_truth_failure": int(critical_truth),
        "taxonomy_category": taxonomy_category,
        "required_field_coverage": formatting.get("required_field_coverage", 0),
        "unexpected_field_count": len(formatting.get("unexpected_fields") or []),
        "extra_prose_count": formatting.get("extra_prose_count", 0),
        "response_mode_correct": bool(formatting.get("response_mode_correct")),
        "valid_task_payload": bool(
            formatting.get("valid_json") or formatting.get("contract_compliant")
        ),
        "conciseness_contract_followed": bool(formatting.get("contract_compliant")),
        "supported_claim_count": int(factual.get("supported_claim_count") or 0),
        "unsupported_claim_count": int(factual.get("unsupported_claim_count") or 0),
        "correct_claim_count": int(factual.get("correct_claim_count") or 0),
        "incorrect_claim_count": int(factual.get("incorrect_claim_count") or 0),
        "uncertainty_required": bool(factual.get("uncertainty_required")),
        "uncertainty_used": bool(factual.get("uncertainty_used")),
        "contradiction_resolved": bool(factual.get("correct_claim_count")),
        "source_priority_followed": bool(factual.get("supported_claim_count")),
        "direct_answer_present": bool(factual.get("direct_answer_present")),
        "shadow_classification": classification,
        "trusted": trusted,
    }
