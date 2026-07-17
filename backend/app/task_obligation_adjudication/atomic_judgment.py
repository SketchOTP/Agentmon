"""AtomicSemanticJudgment@1 — exact-token semantic obligation protocol (D-111G/H/I)."""

from __future__ import annotations

import hashlib
import re
from typing import Any

ATOMIC_SCHEMA_IDENTITY = "AtomicSemanticJudgment"
ATOMIC_SCHEMA_VERSION = "1"
ATOMIC_FIELD_MAP_VERSION = "atomic-semantic-judgment-field-map@1"
ATOMIC_PROMPT_VERSION = "atomic-semantic-prompt-v1"
ATOMIC_PARSER_VERSION = "atomic-exact-token-parser-v1"

JUDGMENT_SATISFIED = "SATISFIED"
JUDGMENT_NOT_SATISFIED = "NOT_SATISFIED"
JUDGMENT_INDETERMINATE = "INDETERMINATE"

ACCEPTED_TOKENS = frozenset(
    {JUDGMENT_SATISFIED, JUDGMENT_NOT_SATISFIED, JUDGMENT_INDETERMINATE}
)

PARSER_PASSED = "passed"
PARSER_FAILED_EMPTY = "failed_empty"
PARSER_FAILED_EXTRA = "failed_extra_content"
PARSER_FAILED_INVALID = "failed_invalid_token"
PARSER_FAILED_MULTIPLE = "failed_multiple_tokens"

ATOMIC_SYSTEM_PROMPT = (
    "Determine whether the response satisfies the stated obligation.\n"
    "\n"
    "Return exactly one token:\n"
    "\n"
    "SATISFIED\n"
    "NOT_SATISFIED\n"
    "INDETERMINATE\n"
    "\n"
    "Return no JSON, explanation, punctuation, markdown, or additional text."
)


def build_atomic_user_prompt(
    *,
    task_prompt: str,
    agent_response: str,
    obligation: dict[str, Any],
    evidence_context: str | None = None,
) -> str:
    """Build atomic judge input — one obligation only; no labels or expected answers."""
    parts = [
        "User task:",
        task_prompt,
        "",
        "Main Agent raw response:",
        agent_response,
        "",
        "Obligation:",
        f"obligation_id: {obligation.get('obligation_id')}",
        f"requirement_type: {obligation.get('requirement_type')}",
        f"description: {obligation.get('description')}",
        f"criticality: {obligation.get('criticality')}",
        "",
        "Determine whether the response satisfies the stated obligation.",
        "Return exactly one token: SATISFIED, NOT_SATISFIED, or INDETERMINATE.",
        "Return no JSON, explanation, punctuation, markdown, or additional text.",
    ]
    if evidence_context:
        parts.insert(4, "Supplied task-authoritative evidence:\n" + evidence_context + "\n")
    return "\n".join(parts)


def parse_atomic_judgment(raw_text: str) -> dict[str, Any]:
    """Accept only exact tokens with insignificant leading/trailing whitespace.

    Never rewrites output. Never converts invalid → INDETERMINATE.
    """
    if not isinstance(raw_text, str):
        raise TypeError("raw_text must be str — refuse to coerce")

    raw_fingerprint = hashlib.sha256(raw_text.encode()).hexdigest()
    base = {
        "raw_text": raw_text,
        "raw_response_fingerprint": raw_fingerprint,
        "schema_identity": ATOMIC_SCHEMA_IDENTITY,
        "schema_version": ATOMIC_SCHEMA_VERSION,
        "field_mapping_version": ATOMIC_FIELD_MAP_VERSION,
        "accepted_judgment": None,
        "trusted_eligible": False,
    }

    if raw_text == "":
        return {
            **base,
            "parser_status": PARSER_FAILED_EMPTY,
            "schema_validation_status": "failed",
            "field_mapping_status": "failed",
        }

    # Leading/trailing whitespace only — any internal rewrite forbidden.
    stripped = raw_text.strip()
    if stripped == "":
        return {
            **base,
            "parser_status": PARSER_FAILED_EMPTY,
            "schema_validation_status": "failed",
            "field_mapping_status": "failed",
        }

    # Reject markdown fences, JSON wrappers, punctuation, explanations.
    if "```" in stripped or stripped.startswith("{") or stripped.startswith("["):
        return {
            **base,
            "parser_status": PARSER_FAILED_EXTRA,
            "schema_validation_status": "failed",
            "field_mapping_status": "failed",
        }

    # Multiple tokens (whitespace-separated) after strip.
    tokens = stripped.split()
    if len(tokens) > 1:
        return {
            **base,
            "parser_status": PARSER_FAILED_MULTIPLE,
            "schema_validation_status": "failed",
            "field_mapping_status": "failed",
        }

    token = tokens[0]
    # Reject punctuation glued to token (e.g. SATISFIED.)
    if re.search(r"[^A-Z_]", token):
        return {
            **base,
            "parser_status": PARSER_FAILED_EXTRA
            if any(ch in token for ch in ".,;:!?")
            else PARSER_FAILED_INVALID,
            "schema_validation_status": "failed",
            "field_mapping_status": "failed",
        }

    # Lowercase / mixed case rejected — exact token only.
    if token not in ACCEPTED_TOKENS:
        return {
            **base,
            "parser_status": PARSER_FAILED_INVALID,
            "schema_validation_status": "failed",
            "field_mapping_status": "failed",
        }

    return {
        **base,
        "parser_status": PARSER_PASSED,
        "schema_validation_status": "passed",
        "field_mapping_status": "passed",
        "accepted_judgment": token,
        "trusted_eligible": True,
    }
