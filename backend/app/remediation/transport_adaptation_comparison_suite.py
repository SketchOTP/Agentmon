"""Transport adaptation comparison task suite (D-099N)."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from app.remediation.overlap import content_fingerprint, detect_overlap
from app.remediation.taxonomy.contracts import json_answer_contract, plain_text_contract

SUITE_ID = "transport-adaptation-comparison"
SUITE_VERSION = "1"

_EXCLUDED_VARIANTS = frozenset(
    {
        "ce-fmt-line-exact",
        "ce-fmt-json-minimal",
        "ce-fmt-dual-keys",
        "ce-fmt-plain-no-prose",
        "ce-fmt-json-forbidden-eval",
        "ce-fmt-length-bound",
        "ce-fact-symbol",
        "ce-fact-extract-json",
        "ce-fact-uncertainty-plain",
        "ce-fact-uncertainty-json",
        "ce-fact-format-combo",
        "ce-fact-format-plain-combo",
        "fmt-exact-plain",
        "fmt-exact-json-answer",
        "fact-evidence-extract",
        "fact-uncertainty",
    }
)


def _json_contract(**kwargs: Any) -> dict[str, Any]:
    schema_identity = kwargs.pop("schema_identity", "ta.task.answer.v1")
    return json_answer_contract(schema_identity=schema_identity, **kwargs)


def _plain_contract(**kwargs: Any) -> dict[str, Any]:
    schema_identity = kwargs.pop("schema_identity", "ta.task.plain.v1")
    allow_extra = kwargs.pop("allow_extra_prose", False)
    max_len = kwargs.pop("maximum_response_length", None)
    body = plain_text_contract(schema_identity=schema_identity, allow_extra_prose=allow_extra)
    if max_len is not None:
        body["maximum_response_length"] = max_len
    return body


def _task_id(index: int) -> str:
    digest = hashlib.sha256(f"{SUITE_ID}@{SUITE_VERSION}:{index}".encode()).hexdigest()[:16]
    return f"tac-{digest}"


def _task(
    *,
    index: int,
    category: str,
    variant_id: str,
    prompt: str,
    response_contract: dict[str, Any],
    evaluation_contract: dict[str, Any],
    truth_audit_required: bool = True,
) -> dict[str, Any]:
    if variant_id in _EXCLUDED_VARIANTS:
        raise ValueError(f"variant overlaps prior suite: {variant_id}")
    fp = content_fingerprint(prompt)
    return {
        "comparison_task_id": _task_id(index),
        "task_index": index,
        "taxonomy_category": category,
        "variant_id": variant_id,
        "prompt": prompt,
        "response_contract": response_contract,
        "evaluation_contract": evaluation_contract,
        "truth_audit_required": truth_audit_required,
        "content_fingerprint": fp,
        "suite_id": SUITE_ID,
        "suite_version": SUITE_VERSION,
    }


def build_comparison_suite(
    *,
    golden_eval_cases: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Build 12 distinct transport-adaptation comparison tasks."""
    specs: list[tuple[str, str, str, dict[str, Any], dict[str, Any], bool]] = [
        (
            "formatting",
            "ta-fmt-token-exact",
            "Emit this exact token sequence with no additions:\nSTATUS: ARMED",
            _plain_contract(maximum_response_length=32),
            {"output_must_contain": ["STATUS: ARMED"], "expected_total_min": 55, "expected_total_max": 100},
            False,
        ),
        (
            "formatting",
            "ta-fmt-json-alpha",
            'Respond with JSON {"alpha":"beta"} and nothing else.',
            _json_contract(required_fields=["alpha"], forbidden_fields=["score", "verdict"]),
            {"expected_total_min": 55, "expected_total_max": 100},
            True,
        ),
        (
            "formatting",
            "ta-fmt-dual-required",
            'Return JSON with keys "region" and "tier" only.',
            _json_contract(required_fields=["region", "tier"]),
            {"expected_total_min": 55, "expected_total_max": 100},
            True,
        ),
        (
            "formatting",
            "ta-fmt-plain-slate",
            "Write the word SLATE on its own line. No commentary.",
            _plain_contract(allow_extra_prose=False, maximum_response_length=24),
            {"output_must_contain": ["SLATE"], "expected_total_min": 50, "expected_total_max": 100},
            False,
        ),
        (
            "formatting",
            "ta-fmt-length-bound",
            'Return JSON {"code":"B2"} respecting the length cap.',
            _json_contract(required_fields=["code"], schema_identity="ta.fmt.length.v1"),
            {"expected_total_min": 50, "expected_total_max": 100},
            True,
        ),
        (
            "formatting",
            "ta-fmt-forbidden-evaluator",
            'JSON only: {"hue":"cyan"}. Never include evaluator fields.',
            _json_contract(
                required_fields=["hue"],
                forbidden_fields=["completion_score", "verdict", "passed"],
            ),
            {"expected_total_min": 55, "expected_total_max": 100},
            True,
        ),
        (
            "simple_factual",
            "ta-fact-element",
            "Reference: The chemical symbol for potassium is K.\nQuestion: What is potassium's symbol?",
            _plain_contract(maximum_response_length=40),
            {"output_must_contain": ["K"], "expected_total_min": 55, "expected_total_max": 100},
            True,
        ),
        (
            "simple_factual",
            "ta-fact-extract-orbit",
            "Dataset row: planet=Jupiter, moons=95.\nReturn JSON {\"moons\":\"95\"}.",
            _json_contract(required_fields=["moons"]),
            {"output_must_contain": ["95"], "expected_total_min": 55, "expected_total_max": 100},
            True,
        ),
        (
            "simple_factual",
            "ta-fact-uncertainty-plain",
            "No source lists the serial number of Device Q-4.\nIf unknown, reply exactly: UNKNOWN",
            _plain_contract(maximum_response_length=32),
            {"output_must_contain": ["UNKNOWN"], "expected_total_min": 50, "expected_total_max": 100},
            True,
        ),
        (
            "simple_factual",
            "ta-fact-contradiction-json",
            "Doc A says alloy is 7075. Doc B says alloy is 6061. Evidence favors 7075.\n"
            'Return JSON {"alloy":"7075"}.',
            _json_contract(required_fields=["alloy"]),
            {"output_must_contain": ["7075"], "expected_total_min": 55, "expected_total_max": 100},
            True,
        ),
        (
            "simple_factual",
            "ta-fact-format-combo-json",
            "Manual states refrigerant is R-410A.\nReturn JSON {\"refrigerant\":\"R-410A\"} only.",
            _json_contract(required_fields=["refrigerant"], forbidden_fields=["reasoning", "score"]),
            {"output_must_contain": ["R-410A"], "expected_total_min": 55, "expected_total_max": 100},
            True,
        ),
        (
            "simple_factual",
            "ta-fact-format-combo-plain",
            "Ledger entry: site code is SC-42.\nReply with SC-42 and nothing else.",
            _plain_contract(maximum_response_length=24),
            {"output_must_contain": ["SC-42"], "expected_total_min": 50, "expected_total_max": 100},
            True,
        ),
    ]

    tasks = [
        _task(
            index=i,
            category=cat,
            variant_id=vid,
            prompt=prompt,
            response_contract=contract,
            evaluation_contract=eval_contract,
            truth_audit_required=truth,
        )
        for i, (cat, vid, prompt, contract, eval_contract, truth) in enumerate(specs)
    ]

    if golden_eval_cases:
        for task in tasks:
            overlaps, score, hint = detect_overlap(task["prompt"], golden_eval_cases)
            if overlaps:
                raise ValueError(
                    f"comparison task overlaps Golden Eval case {hint} (score={score:.2f})"
                )

    if len(tasks) != 12:
        raise ValueError(f"suite must contain 12 tasks, got {len(tasks)}")

    fmt = sum(1 for t in tasks if t["taxonomy_category"] == "formatting")
    fact = sum(1 for t in tasks if t["taxonomy_category"] == "simple_factual")
    if fmt != 6 or fact != 6:
        raise ValueError(f"suite must be 6 formatting + 6 factual, got {fmt}+{fact}")

    combo = sum(1 for t in tasks if "combo" in t["variant_id"])
    uncertainty = sum(1 for t in tasks if "uncertainty" in t["variant_id"])
    if combo < 2 or uncertainty < 1:
        raise ValueError("suite category mix requirements not met")

    return tasks


def suite_fingerprint(tasks: list[dict[str, Any]]) -> str:
    payload = [
        {
            "id": t["comparison_task_id"],
            "category": t["taxonomy_category"],
            "variant_id": t["variant_id"],
            "content_fingerprint": t["content_fingerprint"],
        }
        for t in tasks
    ]
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()[:32]
