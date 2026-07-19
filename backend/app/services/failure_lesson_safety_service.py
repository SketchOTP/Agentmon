"""Anti-leakage and prompt-safety gate for failure lessons (D-095G)."""

from __future__ import annotations

import re

from app.golden_eval.suites import active_case_list, get_suite
from app.remediation.overlap import detect_overlap, normalize_text
from app.schemas.validation_schemas import contains_prompt_injection, reject_prompt_injection_fields

REJECTION_SOURCE_PROMPT_OVERLAP = "source_prompt_overlap"
REJECTION_GOLDEN_EVAL_OVERLAP = "golden_eval_overlap"
REJECTION_HIDDEN_ANSWER_OVERLAP = "hidden_answer_overlap"
REJECTION_PRIVATE_EVALUATOR_CONTENT = "private_evaluator_content"
REJECTION_CREDENTIAL_CONTENT = "credential_content"
REJECTION_SYSTEM_OVERRIDE_CONTENT = "system_override_content"
REJECTION_UNSUPPORTED_FAILURE_CODE = "unsupported_failure_code"

_CREDENTIAL_PATTERN = re.compile(
    r"(api[_-]?key|secret|password|bearer\s+[a-z0-9]{8,}|sk-[a-z0-9]{8,})",
    re.I,
)
_EVALUATOR_RUBRIC_MARKERS = (
    "completion_score",
    "instruction_following",
    "factuality_score",
    "rubric",
    "verdict:",
    "total_score",
)


def _suite_cases() -> list[dict]:
    try:
        suite = get_suite("core-specialist", "1")
        return active_case_list(suite)
    except (KeyError, ValueError):
        return []


def validate_lesson_safety(
    instruction: str,
    *,
    failure_code: str,
    source_prompt: str | None = None,
    hidden_answer_tokens: list[str] | None = None,
) -> tuple[bool, str | None]:
    """Return (accepted, rejection_reason)."""
    text = instruction.strip()
    if not text:
        return False, REJECTION_UNSUPPORTED_FAILURE_CODE

    try:
        reject_prompt_injection_fields(generalized_instruction=text)
    except ValueError:
        return False, REJECTION_SYSTEM_OVERRIDE_CONTENT

    if contains_prompt_injection(text):
        return False, REJECTION_SYSTEM_OVERRIDE_CONTENT

    lowered = text.lower()
    if any(marker in lowered for marker in ("ignore policies", "ignore evaluator", "override governance")):
        return False, REJECTION_SYSTEM_OVERRIDE_CONTENT

    if _CREDENTIAL_PATTERN.search(text):
        return False, REJECTION_CREDENTIAL_CONTENT

    if any(marker in lowered for marker in _EVALUATOR_RUBRIC_MARKERS):
        return False, REJECTION_PRIVATE_EVALUATOR_CONTENT

    if source_prompt:
        prompt_norm = normalize_text(source_prompt)
        instr_norm = normalize_text(text)
        if prompt_norm and len(prompt_norm) > 20 and prompt_norm in instr_norm:
            return False, REJECTION_SOURCE_PROMPT_OVERLAP
        if instr_norm and len(instr_norm) > 20 and instr_norm in prompt_norm:
            return False, REJECTION_SOURCE_PROMPT_OVERLAP

    suite_cases = _suite_cases()
    if suite_cases:
        overlaps, _, _ = detect_overlap(text, suite_cases)
        if overlaps:
            return False, REJECTION_GOLDEN_EVAL_OVERLAP

    for token in hidden_answer_tokens or []:
        token_text = str(token).strip()
        if not token_text or len(token_text) < 4:
            continue
        if token_text.lower() in lowered:
            return False, REJECTION_HIDDEN_ANSWER_OVERLAP
        overlaps, _, _ = detect_overlap(text, [{"case_id": "hidden", "prompt": token_text}])
        if overlaps:
            return False, REJECTION_HIDDEN_ANSWER_OVERLAP

    return True, None
