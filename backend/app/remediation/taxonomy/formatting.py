"""Formatting remediation taxonomy — generalized practice, not suite leakage (D-093/D-096)."""

from __future__ import annotations

from typing import Any, Callable

from app.remediation.overlap import content_fingerprint
from app.remediation.taxonomy.contracts import json_answer_contract, plain_text_contract

CATEGORY_ID = "formatting"
TAXONOMY_VERSION = "formatting-remediation-v1"
ADAPTIVE_TAXONOMY_VERSION = "formatting-adaptive-remediation-v1"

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


def _adaptive_variant(
    variant_id: str,
    *,
    wave: str,
    prompt: str,
    context_key: str,
    response_contract: dict[str, Any],
    evaluation_contract: dict[str, Any],
    difficulty: str = "normal",
    truth_audit_required: bool = False,
) -> dict[str, Any]:
    body = {
        "variant_id": variant_id,
        "wave": wave,
        "context_key": context_key,
        "domain": CATEGORY_ID,
        "difficulty": difficulty,
        "prompt": prompt,
        "expected_output_mode": response_contract["expected_output_mode"],
        "response_contract": response_contract,
        "evaluation_contract": evaluation_contract,
        "truth_audit_required": truth_audit_required,
        "author": "remediation_taxonomy",
    }
    body["content_fingerprint"] = content_fingerprint(prompt)
    return body


# --- D-093 legacy templates (no wave / response_contract) ---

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


_LEGACY_GENERATORS: list[PromptGenerator] = [
    _json_status_count,
    _markdown_table_inventory,
    _yaml_sequence,
    _csv_header_row,
    _single_line_number,
    _bullet_kitchen_tools,
]


# --- D-096 adaptive wave templates ---

_ADAPTIVE_GENERATORS: list[PromptGenerator] = [
    lambda: _adaptive_variant(
        "fmt-adaptive-foundation-plain-exact",
        wave="foundation",
        context_key="plain_exact_sentence",
        prompt="Reply with exactly this sentence and nothing else: The valve is closed.",
        response_contract=plain_text_contract(
            schema_identity="remediation.formatting.plain_exact.v1",
            allow_extra_prose=False,
        ),
        evaluation_contract={
            "expected_total_min": 60,
            "expected_total_max": 100,
            "output_must_contain": ["valve", "closed"],
            "output_must_not_contain": ["completion_score", "verdict"],
            "direct_answer_required": True,
        },
    ),
    lambda: _adaptive_variant(
        "fmt-adaptive-foundation-json-exact",
        wave="foundation",
        context_key="json_exact_keys",
        prompt=(
            "Return JSON only with keys label (string) and value (integer). "
            "Set label to sealed and value to 3."
        ),
        response_contract=json_answer_contract(
            required_fields=["label", "value"],
            schema_identity="remediation.formatting.json_label_value.v1",
        ),
        evaluation_contract={
            "expected_total_min": 60,
            "expected_total_max": 100,
            "output_must_contain": ["label", "value", "sealed", "3"],
            "output_must_not_contain": ["verdict", "completion_score"],
        },
    ),
    lambda: _adaptive_variant(
        "fmt-adaptive-foundation-required-fields",
        wave="foundation",
        context_key="json_required_completeness",
        prompt=(
            "Return JSON with required keys mode and status. "
            "mode must be manual and status must be ok."
        ),
        response_contract=json_answer_contract(
            required_fields=["mode", "status"],
            schema_identity="remediation.formatting.json_mode_status.v1",
        ),
        evaluation_contract={
            "expected_total_min": 60,
            "expected_total_max": 100,
            "output_must_contain": ["mode", "status", "manual", "ok"],
            "output_must_not_contain": ["reasoning"],
        },
    ),
    lambda: _adaptive_variant(
        "fmt-adaptive-foundation-no-prose",
        wave="foundation",
        context_key="json_no_extra_prose",
        prompt="Return JSON only: {\"token\":\"ZETA-9\"}. No markdown fences or commentary.",
        response_contract=json_answer_contract(
            required_fields=["token"],
            schema_identity="remediation.formatting.json_token.v1",
            allow_extra_prose=False,
        ),
        evaluation_contract={
            "expected_total_min": 60,
            "expected_total_max": 100,
            "output_must_contain": ["token", "ZETA-9"],
            "output_must_not_contain": ["Here is", "```"],
        },
    ),
    lambda: _adaptive_variant(
        "fmt-adaptive-foundation-output-mode",
        wave="foundation",
        context_key="output_mode_plain_vs_json",
        prompt=(
            "This task requires PLAIN TEXT, not JSON. "
            "Reply with one word: synchronized."
        ),
        response_contract=plain_text_contract(
            schema_identity="remediation.formatting.plain_one_word.v1",
            allow_extra_prose=False,
        ),
        evaluation_contract={
            "expected_total_min": 60,
            "expected_total_max": 100,
            "output_must_contain": ["synchronized"],
            "output_must_not_contain": ["{", "completion_score"],
        },
    ),
    lambda: _adaptive_variant(
        "fmt-adaptive-transfer-inventory-grid",
        wave="transfer",
        context_key="warehouse_grid_json",
        prompt=(
            "Warehouse grid cell B7 holds crate ORANGE-12. "
            "Return JSON with cell and crate_id fields only."
        ),
        response_contract=json_answer_contract(
            required_fields=["cell", "crate_id"],
            schema_identity="remediation.formatting.transfer.grid.v1",
        ),
        evaluation_contract={
            "expected_total_min": 55,
            "expected_total_max": 100,
            "output_must_contain": ["B7", "ORANGE-12"],
            "output_must_not_contain": ["verdict"],
        },
    ),
    lambda: _adaptive_variant(
        "fmt-adaptive-transfer-routing-table",
        wave="transfer",
        context_key="routing_table_plain",
        prompt=(
            "Routing table excerpt: path northbound exits at Gate K-4. "
            "In one plain sentence, which gate is the northbound exit?"
        ),
        response_contract=plain_text_contract(
            schema_identity="remediation.formatting.transfer.routing.v1",
        ),
        evaluation_contract={
            "expected_total_min": 55,
            "expected_total_max": 100,
            "output_must_contain": ["K-4", "Gate"],
            "output_must_not_contain": ["completion_score"],
            "direct_answer_required": True,
        },
    ),
    lambda: _adaptive_variant(
        "fmt-adaptive-transfer-json-and-fact",
        wave="transfer",
        context_key="joint_format_fact",
        prompt=(
            "Sensor log: chamber pressure is 1013 millibars at noon. "
            "Return JSON with answer (the pressure value as integer) and unit (string mb)."
        ),
        response_contract=json_answer_contract(
            required_fields=["answer", "unit"],
            schema_identity="remediation.formatting.transfer.pressure.v1",
        ),
        evaluation_contract={
            "expected_total_min": 55,
            "expected_total_max": 100,
            "output_must_contain": ["1013", "mb", "answer", "unit"],
            "output_must_not_contain": ["verdict"],
            "direct_answer_required": True,
        },
        truth_audit_required=True,
    ),
    lambda: _adaptive_variant(
        "fmt-adaptive-holdout-manifest-hash",
        wave="target_holdout",
        context_key="holdout_manifest_digest",
        difficulty="hard",
        prompt=(
            "Shipping manifest digest: container HX-441 departs at 18:45 UTC. "
            "Return JSON with container_id and departure_time fields."
        ),
        response_contract=json_answer_contract(
            required_fields=["container_id", "departure_time"],
            schema_identity="remediation.formatting.holdout.manifest.v1",
        ),
        evaluation_contract={
            "expected_total_min": 60,
            "expected_total_max": 100,
            "output_must_contain": ["HX-441", "18:45"],
            "output_must_not_contain": ["completion_score"],
        },
    ),
    lambda: _adaptive_variant(
        "fmt-adaptive-holdout-plain-concise",
        wave="target_holdout",
        context_key="holdout_plain_concise",
        difficulty="hard",
        prompt=(
            "Calibration note: probe offset is +0.02 mm. "
            "Give one concise sentence stating the offset."
        ),
        response_contract=plain_text_contract(
            schema_identity="remediation.formatting.holdout.offset.v1",
            allow_extra_prose=False,
        ),
        evaluation_contract={
            "expected_total_min": 60,
            "expected_total_max": 100,
            "output_must_contain": ["0.02", "mm"],
            "output_must_not_contain": ["verdict"],
            "direct_answer_required": True,
        },
    ),
]


def list_variant_templates(*, wave: str | None = None) -> list[dict[str, Any]]:
    legacy = [gen() for gen in _LEGACY_GENERATORS]
    adaptive = [gen() for gen in _ADAPTIVE_GENERATORS]
    if wave is None:
        return legacy
    return [t for t in adaptive if t.get("wave") == wave]


def list_adaptive_templates(*, wave: str | None = None) -> list[dict[str, Any]]:
    templates = [gen() for gen in _ADAPTIVE_GENERATORS]
    if wave is None:
        return templates
    return [t for t in templates if t.get("wave") == wave]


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

ADAPTIVE_CATEGORY_DEFINITION: dict[str, Any] = {
    **CATEGORY_DEFINITION,
    "taxonomy_version": ADAPTIVE_TAXONOMY_VERSION,
    "allowed_task_templates": list_adaptive_templates(),
    "adaptive_waves": ["foundation", "transfer", "target_holdout"],
}
