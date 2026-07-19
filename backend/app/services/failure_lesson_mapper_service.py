"""Deterministic failure-code inference from trusted battle evidence (D-095E/F)."""

from __future__ import annotations

import json
import re
from typing import Any

from app.remediation.failure_lesson_codes import SUPPORTED_FAILURE_CODES

_PASS_VERDICTS = frozenset({"excellent", "pass"})


def _parse_json_dict(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _parse_json_list(raw: str | None) -> list[str]:
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return []
    if not isinstance(parsed, list):
        return []
    return [str(item) for item in parsed]


def _is_valid_json(text: str) -> bool:
    text = text.strip()
    if not text:
        return False
    try:
        json.loads(text)
        return True
    except (json.JSONDecodeError, ValueError):
        return False


def _prompt_requires_json(prompt: str) -> bool:
    lowered = prompt.lower()
    return "json" in lowered


def _prompt_requires_markdown(prompt: str) -> bool:
    lowered = prompt.lower()
    return "markdown" in lowered or "table" in lowered


def _prompt_requires_yaml(prompt: str) -> bool:
    return "yaml" in prompt.lower()


def _output_has_extra_prose(output: str, *, requires_json: bool) -> bool:
    stripped = output.strip()
    if not requires_json:
        return False
    if stripped.startswith("```"):
        return True
    if not _is_valid_json(stripped):
        return False
    # JSON with leading/trailing non-json text
    try:
        decoder = json.JSONDecoder()
        _, end = decoder.raw_decode(stripped)
        return end < len(stripped.strip())
    except json.JSONDecodeError:
        return True


def _missing_required_tokens(output: str, contract: dict[str, Any]) -> bool:
    must_contain = [str(t) for t in contract.get("output_must_contain") or []]
    if not must_contain:
        return False
    lowered = output.lower()
    return any(token.lower() not in lowered for token in must_contain)


def _unexpected_json_fields(output: str, contract: dict[str, Any]) -> bool:
    if not _is_valid_json(output):
        return False
    must_contain = [str(t) for t in contract.get("output_must_contain") or []]
    key_like = [t for t in must_contain if re.fullmatch(r"[A-Za-z_][\w]*", t)]
    if not key_like:
        return False
    try:
        parsed = json.loads(output.strip())
    except json.JSONDecodeError:
        return False
    if not isinstance(parsed, dict):
        return False
    allowed = {k.lower() for k in key_like}
    return any(str(k).lower() not in allowed for k in parsed.keys())


def _wrong_output_mode(prompt: str, output: str) -> bool:
    stripped = output.strip()
    if _prompt_requires_json(prompt) and not _is_valid_json(stripped):
        return True
    if _prompt_requires_markdown(prompt) and "|" not in stripped and not stripped.startswith("#"):
        return True
    if _prompt_requires_yaml(prompt) and not stripped.startswith("-") and ":" not in stripped:
        return True
    return False


def infer_failure_codes(
    *,
    capability_category: str,
    prompt: str,
    output: str,
    evaluation_verdict: str,
    schema_validation_status: str | None,
    structured_output_valid: bool,
    unsupported_claims: list[str] | None = None,
    hallucination_detected: bool = False,
    uncertainty_handled_correctly: bool = True,
    evaluation_contract: dict[str, Any] | None = None,
    conciseness_score: int | None = None,
) -> list[str]:
    """Infer supported failure codes from structured evidence only."""
    if evaluation_verdict in _PASS_VERDICTS:
        return []

    contract = evaluation_contract or {}
    codes: list[str] = []
    category = capability_category or "general"

    if category == "formatting":
        requires_json = _prompt_requires_json(prompt)
        schema_invalid = schema_validation_status in {"invalid", "failed"} or not structured_output_valid
        if schema_invalid or (requires_json and not _is_valid_json(output)):
            codes.append("invalid_json")
        if _output_has_extra_prose(output, requires_json=requires_json):
            codes.append("extra_prose")
        if _missing_required_tokens(output, contract):
            codes.append("missing_required_field")
        if _unexpected_json_fields(output, contract):
            codes.append("unexpected_field")
        if _wrong_output_mode(prompt, output):
            codes.append("wrong_output_mode")
    elif category == "simple_factual":
        claims = unsupported_claims or []
        if claims:
            codes.append("unsupported_claim")
        if hallucination_detected:
            codes.append("incorrect_claim")
        if not uncertainty_handled_correctly:
            codes.append("missing_uncertainty")
        if claims and prompt.strip():
            codes.append("contradicted_evidence")
        if conciseness_score is not None and conciseness_score < 5:
            codes.append("overexplained_direct_answer")
        # Trusted failures often omit required evidence tokens without populating
        # truth unsupported_claims (e.g. evaluator-shaped JSON instead of an answer).
        if _missing_required_tokens(output, contract):
            codes.append("incorrect_claim")
            lowered_prompt = prompt.lower()
            if "evidence" in lowered_prompt or "snippet" in lowered_prompt:
                codes.append("unsupported_claim")

    # Stable order, dedupe, supported only
    seen: set[str] = set()
    ordered: list[str] = []
    for code in codes:
        if code in SUPPORTED_FAILURE_CODES and code not in seen:
            seen.add(code)
            ordered.append(code)
    return ordered
