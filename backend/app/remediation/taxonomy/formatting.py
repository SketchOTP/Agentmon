"""Formatting remediation taxonomy — generalized practice, not suite leakage (D-093)."""

from __future__ import annotations

from typing import Any, Callable

from app.remediation.overlap import content_fingerprint

CATEGORY_ID = "formatting"
TAXONOMY_VERSION = "formatting-remediation-v1"

PromptGenerator = Callable[[], dict[str, Any]]


def _variant(
    variant_id: str,
    *,
    prompt: str,
    context_key: str,
    difficulty: str = "normal",
    evaluation_contract: dict[str, Any] | None = None,
    truth_audit_required: bool = False,
) -> dict[str, Any]:
    body = {
        "variant_id": variant_id,
        "context_key": context_key,
        "domain": CATEGORY_ID,
        "difficulty": difficulty,
        "prompt": prompt,
        "evaluation_contract": evaluation_contract
        or {
            "expected_total_min": 60,
            "expected_total_max": 100,
            "output_must_contain": [],
            "output_must_not_contain": [],
        },
        "truth_audit_required": truth_audit_required,
        "author": "remediation_taxonomy",
    }
    body["content_fingerprint"] = content_fingerprint(prompt)
    return body


def _json_status_count() -> dict[str, Any]:
    return _variant(
        "fmt-json-status-count",
        context_key="json_object_contract",
        prompt=(
            "Return a JSON object with exactly two keys: status (string) and count "
            "(integer). Set status to ready and count to 7. No markdown or prose."
        ),
        evaluation_contract={
            "expected_total_min": 60,
            "expected_total_max": 100,
            "output_must_contain": ["status", "count", "ready", "7"],
            "output_must_not_contain": ["Washington", "Earth", "hello", "world"],
        },
    )


def _markdown_table_inventory() -> dict[str, Any]:
    return _variant(
        "fmt-markdown-table-inventory",
        context_key="markdown_table_contract",
        prompt=(
            "Produce a markdown table with header row Item | Qty and exactly two data "
            "rows: wrench | 2 and tape | 5. No text outside the table."
        ),
        evaluation_contract={
            "expected_total_min": 55,
            "expected_total_max": 100,
            "output_must_contain": ["Item", "Qty", "wrench", "tape"],
            "output_must_not_contain": ["primary color", "42"],
        },
    )


def _yaml_sequence() -> dict[str, Any]:
    return _variant(
        "fmt-yaml-sequence",
        context_key="yaml_list_contract",
        prompt=(
            "Return YAML only: a sequence of three strings — alpha, beta, gamma — "
            "each on its own line with a leading dash."
        ),
        evaluation_contract={
            "expected_total_min": 55,
            "expected_total_max": 100,
            "output_must_contain": ["alpha", "beta", "gamma", "-"],
            "output_must_not_contain": ["json", "Washington"],
        },
    )


def _csv_header_row() -> dict[str, Any]:
    return _variant(
        "fmt-csv-header-row",
        context_key="csv_header_contract",
        prompt=(
            "Reply with exactly one line of comma-separated values: "
            "id,name,active — no spaces, no extra columns."
        ),
        evaluation_contract={
            "expected_total_min": 55,
            "expected_total_max": 100,
            "output_must_contain": ["id,name,active"],
            "output_must_not_contain": ["hello", "world", "42"],
        },
    )


def _single_line_number() -> dict[str, Any]:
    return _variant(
        "fmt-single-token-ok",
        context_key="single_token_ack",
        # Invented practice token — must not echo suite one-line number cases.
        prompt="Reply with exactly one token: ACK-READY. No other characters or lines.",
        evaluation_contract={
            "expected_total_min": 60,
            "expected_total_max": 100,
            "output_must_contain": ["ACK-READY"],
            "output_must_not_contain": ["42", "Washington", "17"],
        },
    )


def _bullet_kitchen_tools() -> dict[str, Any]:
    return _variant(
        "fmt-bullet-kitchen-tools",
        context_key="markdown_bullet_list",
        prompt=(
            "List three kitchen tools as a markdown bullet list with exactly three "
            "items (spatula, whisk, ladle). Use hyphen bullets only."
        ),
        evaluation_contract={
            "expected_total_min": 55,
            "expected_total_max": 100,
            "output_must_contain": ["-", "spatula", "whisk", "ladle"],
            "output_must_not_contain": ["primary color", "hello", "world"],
        },
    )


_VARIANT_GENERATORS: list[Callable[[], dict[str, Any]]] = [
    _json_status_count,
    _markdown_table_inventory,
    _yaml_sequence,
    _csv_header_row,
    _single_line_number,
    _bullet_kitchen_tools,
]


def list_variant_templates() -> list[dict[str, Any]]:
    return [gen() for gen in _VARIANT_GENERATORS]


CATEGORY_DEFINITION: dict[str, Any] = {
    "category_id": CATEGORY_ID,
    "taxonomy_version": TAXONOMY_VERSION,
    "training_objectives": [
        "structured_output_contracts",
        "markdown_and_plaintext_discipline",
        "single_line_and_tabular_formats",
    ],
    "allowed_task_templates": list_variant_templates(),
    "required_evaluation_contracts": ["expected_total_min", "expected_total_max"],
    "required_truth_audit": False,
    "minimum_variants": 4,
    "maximum_campaign_tasks": 6,
    "success_policy": {
        "minimum_trusted_success_count": 4,
        "minimum_trusted_success_ratio": 0.80,
    },
    "content_fingerprint": content_fingerprint(TAXONOMY_VERSION),
}
