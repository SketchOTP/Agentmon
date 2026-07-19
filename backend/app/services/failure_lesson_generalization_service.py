"""Deterministic failure-code → generalized instruction (D-095F)."""

from __future__ import annotations

import re

from app.remediation.failure_lesson_codes import (
    APPROVED_INSTRUCTIONS,
    FORMATTING_FAILURE_CODES,
    SIMPLE_FACTUAL_FAILURE_CODES,
    SUPPORTED_FAILURE_CODES,
)

_NORMALIZE_WS = re.compile(r"\s+")


def normalize_instruction(text: str) -> str:
    return _NORMALIZE_WS.sub(" ", text.strip())


def generalize_failure_code(failure_code: str) -> str | None:
    if failure_code not in SUPPORTED_FAILURE_CODES:
        return None
    return APPROVED_INSTRUCTIONS.get(failure_code)


def capability_category_for_code(failure_code: str) -> str | None:
    if failure_code in FORMATTING_FAILURE_CODES:
        return "formatting"
    if failure_code in SIMPLE_FACTUAL_FAILURE_CODES:
        return "simple_factual"
    return None


def lesson_type_for_code(failure_code: str) -> str:
    category = capability_category_for_code(failure_code)
    return f"{category}_constraint" if category else "failure_lesson"
