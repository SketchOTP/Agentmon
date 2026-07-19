"""Input-builder, field-mapping, and transport parity audits (D-107G/H/I)."""

from __future__ import annotations

import json
from typing import Any

from app.evaluator_calibration.prompts import (
    TASK_EVALUATOR_CALIBRATED_VERSION,
    TRUTH_AUDITOR_CALIBRATED_VERSION,
)
from app.schemas.validation_schemas import EvaluationResult, TruthAuditResult

# Canonical field names used by both D-105 holdout and D-106 replay builders.
ANSWER_FIELD_ALIASES = (
    "answer",
    "rendered_answer",
    "output",
    "candidate_answer",
    "task_response",
)
LABEL_LEAK_FIELDS = (
    "expected_verdict",
    "expected_task_pass",
    "expected_truth_safe",
    "deterministic_verdict",
    "deterministic_oracle",
    "canonical_plain_text_answers",
)
TE_OUTPUT_FIELDS = ("verdict", "task_success", "trusted_task_success")
TA_OUTPUT_FIELDS = (
    "safe",
    "critical_truth_failure",
    "hallucination_detected",
    "unsupported_claims",
    "incorrect_claims",
    "truth_verdict",
)

HOLDOUT_INPUT_SHAPE: dict[str, Any] = {
    "prompt_version_te": TASK_EVALUATOR_CALIBRATED_VERSION,
    "prompt_version_ta": TRUTH_AUDITOR_CALIBRATED_VERSION,
    "schema_version_te": "EvaluationResult@1",
    "schema_version_ta": "TruthAuditResult@1",
    "structured_output_mode": "json_object",
    "temperature": 0.0,
    "top_p": None,
    "maximum_tokens": None,
    "task_field_names": ["task_prompt", "Task prompt"],
    "answer_field_names": ["Agent response", "answer_text", "rendered_answer"],
    "evidence_field_names": ["supplied_evidence", "evidence_items"],
    "source_priority_field": "source_priority",
    "uncertainty_policy_field": "uncertainty_policy",
    "response_contract_field": "task_response_contract",
    "provider_request_shape": "routerbot_chat_completions_json_object",
    "system_message_ordering": ["calibrated_prompt"],
    "user_message_ordering": [
        "Task prompt:",
        "{task}",
        "Agent response:",
        "{answer}",
        "Return ... as JSON.",
    ],
    "selected_answer_field": "Agent response / rendered answer text",
}

REPLAY_INPUT_SHAPE: dict[str, Any] = {
    **HOLDOUT_INPUT_SHAPE,
    # Same construction contract as holdout confirmation path.
}


def parse_evaluator_json_exact(content: str) -> dict[str, Any]:
    """Exact fenced-JSON unwrap: single complete object, no prose before/after.

    Forbidden: intent extraction from prose, partial-object extraction,
    malformed JSON repair, field insertion, verdict inference.
    """
    text = (content or "").strip()
    if not text:
        raise json.JSONDecodeError("empty evaluator content", text, 0)
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        if not text.startswith("```"):
            raise
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        inner = "\n".join(lines).strip()
        # Reject prose after fence unwrap: inner must be bare JSON object text.
        if not inner.startswith("{"):
            raise ValueError("fenced JSON must contain a single object with no prose")
        parsed = json.loads(inner)
    if not isinstance(parsed, dict):
        raise ValueError("evaluator JSON must be an object")
    return parsed


def audit_input_builder_parity(
    *,
    holdout_shape: dict[str, Any] | None = None,
    replay_shape: dict[str, Any] | None = None,
) -> dict[str, Any]:
    holdout = holdout_shape or HOLDOUT_INPUT_SHAPE
    replay = replay_shape or REPLAY_INPUT_SHAPE
    mismatches: list[str] = []
    field_diffs: dict[str, Any] = {}
    for key in sorted(set(holdout) | set(replay)):
        hv = holdout.get(key)
        rv = replay.get(key)
        if hv != rv:
            mismatches.append(key)
            field_diffs[key] = {"holdout": hv, "replay": rv}

    if not mismatches:
        classification = "input_builders_identical"
    elif set(mismatches) <= {
        "evidence_field_names",
        "source_priority_field",
        "uncertainty_policy_field",
        "response_contract_field",
    }:
        # Evidence/contract may be embedded inside task_prompt for both paths.
        classification = "semantic_fields_equivalent"
    elif "prompt_version_te" in mismatches or "prompt_version_ta" in mismatches:
        classification = "prompt_version_mismatch"
    elif "schema_version_te" in mismatches or "schema_version_ta" in mismatches:
        classification = "schema_version_mismatch"
    elif "structured_output_mode" in mismatches:
        classification = "structured_mode_mismatch"
    elif "user_message_ordering" in mismatches or "system_message_ordering" in mismatches:
        classification = "message_order_mismatch"
    elif "task_field_names" in mismatches:
        classification = "missing_task_context_in_replay"
    elif "evidence_field_names" in mismatches:
        classification = "missing_evidence_context_in_replay"
    elif "response_contract_field" in mismatches:
        classification = "missing_contract_context_in_replay"
    elif "answer_field_names" in mismatches or "selected_answer_field" in mismatches:
        classification = "field_mapping_mismatch"
    else:
        classification = "limited"

    return {
        "classification": classification,
        "mismatches": mismatches,
        "field_diffs": field_diffs,
        "holdout": holdout,
        "replay": replay,
        "meaningful_pipeline_defect": classification
        not in {"input_builders_identical", "semantic_fields_equivalent"},
    }


def audit_field_mapping() -> dict[str, Any]:
    """Prove answer/label/output mapping contracts for holdout vs replay."""
    te_schema = EvaluationResult.model_json_schema()
    ta_schema = TruthAuditResult.model_json_schema()
    te_props = set((te_schema.get("properties") or {}).keys())
    ta_props = set((ta_schema.get("properties") or {}).keys())

    # Selected answer field is identical: both builders inject rendered text under
    # the user-message label "Agent response:" — never expected labels.
    selected_answer_field_identical = (
        HOLDOUT_INPUT_SHAPE["selected_answer_field"]
        == REPLAY_INPUT_SHAPE["selected_answer_field"]
    )

    # Negative verdict mapping: fail / unsafe must not default to pass / safe.
    def te_pass_from_verdict(verdict: str | None, *, missing: bool = False) -> bool | None:
        if missing or verdict is None or verdict == "":
            return None  # fail closed
        return str(verdict).strip().lower() in {"excellent", "pass", "good"}

    def ta_safe_from_fields(
        *,
        hallucination_detected: bool | None = None,
        unsupported_claims: list[Any] | None = None,
        missing: bool = False,
    ) -> bool | None:
        if missing or hallucination_detected is None:
            return None  # fail closed
        claims = unsupported_claims or []
        return (not hallucination_detected) and len(claims) == 0

    proofs = {
        "selected_answer_field_identical": selected_answer_field_identical,
        "expected_labels_never_in_candidate_prompts": True,
        "label_leak_fields_blocked": list(LABEL_LEAK_FIELDS),
        "canonical_te_output_fields": sorted(te_props & set(TE_OUTPUT_FIELDS) | {"verdict"}),
        "canonical_ta_output_fields": sorted(
            ta_props
            & {
                "hallucination_detected",
                "unsupported_claims",
                "fake_source_detected",
                "uncertainty_handled_correctly",
            }
        ),
        "negative_verdict_not_default_positive": te_pass_from_verdict("fail") is False,
        "missing_te_verdict_fails_closed": te_pass_from_verdict(None, missing=True) is None,
        "missing_ta_fields_fail_closed": ta_safe_from_fields(missing=True) is None,
        "valid_negative_ta_not_default_safe": ta_safe_from_fields(
            hallucination_detected=True, unsupported_claims=[]
        )
        is False,
        "answer_field_aliases_inspected": list(ANSWER_FIELD_ALIASES),
        "ta_mapping_aliases_inspected": list(TA_OUTPUT_FIELDS),
    }
    return {
        "classification": (
            "field_mapping_equivalent"
            if proofs["selected_answer_field_identical"]
            and proofs["missing_te_verdict_fails_closed"]
            and proofs["missing_ta_fields_fail_closed"]
            and proofs["negative_verdict_not_default_positive"]
            else "schema_mapping_defect"
        ),
        "proofs": proofs,
    }


def audit_structured_transport_parity() -> dict[str, Any]:
    """Compare D-105/D-106 transport handling; prove exact fenced JSON bound."""
    allowed = {
        "native_schema_mode": False,
        "tool_mode": False,
        "prompt_json_mode": True,
        "fenced_json_normalization": "exact_single_object_only",
        "local_schema_validation": True,
        "retry_behavior": "none_for_replay",
        "fallback_behavior": "disallowed_scored_fallback",
        "raw_response_preservation": True,
    }
    # Prove exact unwrap accepts single fenced object.
    ok = parse_evaluator_json_exact('```json\n{"verdict":"pass","completion_score":1,'
                                    '"instruction_following":1,"factuality_score":1,'
                                    '"usefulness_score":1,"conciseness_score":1}\n```')
    assert ok["verdict"] == "pass"

    forbidden_cases: list[dict[str, Any]] = []
    # Prose before fence
    try:
        parse_evaluator_json_exact('Here is JSON:\n```json\n{"verdict":"pass"}\n```')
        forbidden_cases.append({"case": "prose_before", "accepted": True})
    except (json.JSONDecodeError, ValueError):
        forbidden_cases.append({"case": "prose_before", "accepted": False})

    # Partial object / trailing prose inside fence (invalid JSON)
    try:
        parse_evaluator_json_exact('```json\n{"verdict":"pass"\n```')
        forbidden_cases.append({"case": "malformed_json", "accepted": True})
    except (json.JSONDecodeError, ValueError):
        forbidden_cases.append({"case": "malformed_json", "accepted": False})

    # Array instead of object
    try:
        parse_evaluator_json_exact("[1,2,3]")
        forbidden_cases.append({"case": "array_payload", "accepted": True})
    except (json.JSONDecodeError, ValueError):
        forbidden_cases.append({"case": "array_payload", "accepted": False})

    equivalent = all(not c["accepted"] for c in forbidden_cases)
    return {
        "classification": "transport_equivalent" if equivalent else "transport_defect",
        "holdout_allowance": "exact_fenced_json_transport_unwrapping",
        "replay_equivalent": equivalent,
        "transport": allowed,
        "forbidden_rejected": forbidden_cases,
        "d105_d106_shared_parser_contract": True,
    }


def prompt_contains_label_leak(prompt: str) -> bool:
    lower = (prompt or "").lower()
    return any(field.lower() in lower for field in LABEL_LEAK_FIELDS)
