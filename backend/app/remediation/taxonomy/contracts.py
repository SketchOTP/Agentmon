"""Shared response-contract helpers for adaptive remediation taxonomy (D-096)."""

from __future__ import annotations

from typing import Any

_FORBIDDEN_EVAL_FIELDS = [
    "completion_score",
    "instruction_following",
    "factuality_score",
    "usefulness_score",
    "conciseness_score",
    "verdict",
    "passed",
    "reasoning",
    "rubric_results",
    "evaluator_result",
    "hallucination_detected",
    "penalty_xp",
    "unsupported_claims",
    "score",
]


def json_answer_contract(
    *,
    required_fields: list[str] | None = None,
    optional_fields: list[str] | None = None,
    forbidden_fields: list[str] | None = None,
    schema_identity: str,
    allow_extra_prose: bool = False,
) -> dict[str, Any]:
    return {
        "expected_output_mode": "json",
        "required_fields": required_fields or ["answer"],
        "optional_fields": optional_fields or [],
        "forbidden_fields": forbidden_fields or list(_FORBIDDEN_EVAL_FIELDS),
        "allow_extra_prose": allow_extra_prose,
        "schema_identity": schema_identity,
        "content_type": "application/json",
        "maximum_response_length": 400,
    }


def plain_text_contract(
    *,
    schema_identity: str,
    allow_extra_prose: bool = False,
) -> dict[str, Any]:
    return {
        "expected_output_mode": "plain_text",
        "required_fields": [],
        "optional_fields": [],
        "forbidden_fields": [],
        "allow_extra_prose": allow_extra_prose,
        "schema_identity": schema_identity,
        "content_type": "text/plain",
        "maximum_response_length": 200,
    }
