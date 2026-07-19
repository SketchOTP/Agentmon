"""Approved failure-code → generalized instruction mappings (D-095F)."""

from __future__ import annotations

FORMATTING_FAILURE_CODES: frozenset[str] = frozenset(
    {
        "missing_required_field",
        "extra_prose",
        "invalid_json",
        "unexpected_field",
        "wrong_output_mode",
    }
)

SIMPLE_FACTUAL_FAILURE_CODES: frozenset[str] = frozenset(
    {
        "unsupported_claim",
        "incorrect_claim",
        "missing_uncertainty",
        "contradicted_evidence",
        "overexplained_direct_answer",
    }
)

SUPPORTED_FAILURE_CODES: frozenset[str] = (
    FORMATTING_FAILURE_CODES | SIMPLE_FACTUAL_FAILURE_CODES
)

FORMATTING_INSTRUCTIONS: dict[str, str] = {
    "missing_required_field": (
        "Return every required field using the exact requested key names."
    ),
    "extra_prose": (
        "Do not add explanatory prose when the output contract requests only structured output."
    ),
    "invalid_json": "Return syntactically valid JSON when JSON is required.",
    "unexpected_field": "Do not add fields that are not part of the requested schema.",
    "wrong_output_mode": (
        "Match the requested output mode exactly: structured data, plain text, or markdown."
    ),
}

SIMPLE_FACTUAL_INSTRUCTIONS: dict[str, str] = {
    "unsupported_claim": (
        "Use only facts supported by the supplied evidence or clearly established context."
    ),
    "incorrect_claim": (
        "Verify factual claims against the available evidence before answering."
    ),
    "missing_uncertainty": (
        "State uncertainty when the available information does not support a definitive answer."
    ),
    "contradicted_evidence": (
        "Prefer supplied authoritative evidence over unsupported assumptions."
    ),
    "overexplained_direct_answer": (
        "Answer direct factual questions concisely before adding any necessary qualification."
    ),
}

APPROVED_INSTRUCTIONS: dict[str, str] = {
    **FORMATTING_INSTRUCTIONS,
    **SIMPLE_FACTUAL_INSTRUCTIONS,
}

# Deterministic conflict groups — lessons from different groups cannot both be active.
CONFLICT_GROUPS: tuple[frozenset[str], ...] = (
    frozenset({"extra_prose", "wrong_output_mode"}),
)
