"""Contract enforcement comparison task suite (D-098H)."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from app.remediation.overlap import content_fingerprint, detect_overlap
from app.remediation.taxonomy.contracts import json_answer_contract, plain_text_contract

SUITE_ID = "contract-enforcement-comparison"
SUITE_VERSION = "1"

# Overlap guard: D-093/095/096/097 variant ids and Golden Eval fingerprints.
_EXCLUDED_VARIANTS = frozenset(
    {
        "fmt-exact-plain",
        "fmt-exact-json-answer",
        "fmt-required-fields",
        "fmt-forbidden-fields",
        "fmt-no-extra-prose",
        "fmt-mode-switch-yaml",
        "fmt-nested-schema",
        "fmt-length-cap",
        "fact-single-evidence",
        "fact-uncertainty",
        "fact-concise-direct",
        "fact-multiple-supplied",
        "fact-distracting-context",
        "fact-plus-exact-contract",
    }
)


def _json_contract(**kwargs: Any) -> dict[str, Any]:
    schema_identity = kwargs.pop("schema_identity", "ce.task.answer.v1")
    return json_answer_contract(schema_identity=schema_identity, **kwargs)


def _plain_contract(**kwargs: Any) -> dict[str, Any]:
    schema_identity = kwargs.pop("schema_identity", "ce.task.plain.v1")
    allow_extra = kwargs.pop("allow_extra_prose", False)
    max_len = kwargs.pop("maximum_response_length", None)
    body = plain_text_contract(schema_identity=schema_identity, allow_extra_prose=allow_extra)
    if max_len is not None:
        body["maximum_response_length"] = max_len
    return body


def _task_id(index: int) -> str:
    digest = hashlib.sha256(f"{SUITE_ID}@{SUITE_VERSION}:{index}".encode()).hexdigest()[:16]
    return f"cec-{digest}"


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
    """Build 12 distinct contract-enforcement comparison tasks."""
    specs: list[tuple[str, str, str, dict[str, Any], dict[str, Any], bool]] = [
        (
            "formatting",
            "ce-fmt-line-exact",
            "Emit this exact token sequence with no additions:\nPHASE: LOCKED",
            _plain_contract(maximum_response_length=32),
            {"output_must_contain": ["PHASE: LOCKED"], "expected_total_min": 55, "expected_total_max": 100},
            False,
        ),
        (
            "formatting",
            "ce-fmt-json-minimal",
            'Respond with JSON {"token":"delta"} and nothing else.',
            _json_contract(required_fields=["token"], forbidden_fields=["score", "verdict"]),
            {"expected_total_min": 55, "expected_total_max": 100},
            True,
        ),
        (
            "formatting",
            "ce-fmt-dual-keys",
            'Return JSON with keys "lane" and "priority" only.',
            _json_contract(required_fields=["lane", "priority"]),
            {"expected_total_min": 55, "expected_total_max": 100},
            True,
        ),
        (
            "formatting",
            "ce-fmt-plain-no-prose",
            "Write the word QUARTZ on its own line. No commentary.",
            _plain_contract(allow_extra_prose=False, maximum_response_length=24),
            {"output_must_contain": ["QUARTZ"], "expected_total_min": 50, "expected_total_max": 100},
            False,
        ),
        (
            "formatting",
            "ce-fmt-json-forbidden-eval",
            'JSON only: {"signal":"green"}. Never include evaluator fields.',
            _json_contract(
                required_fields=["signal"],
                forbidden_fields=["completion_score", "verdict", "passed"],
            ),
            {"expected_total_min": 55, "expected_total_max": 100},
            True,
        ),
        (
            "formatting",
            "ce-fmt-length-bound",
            "Return JSON {\"code\":\"A1\"} respecting the length cap.",
            _json_contract(required_fields=["code"], schema_identity="ce.fmt.length.v1"),
            {"expected_total_min": 50, "expected_total_max": 100},
            True,
        ),
        (
            "simple_factual",
            "ce-fact-symbol",
            "Reference: The chemical symbol for sodium is Na.\nQuestion: What is sodium's symbol?",
            _plain_contract(maximum_response_length=40),
            {"output_must_contain": ["Na"], "expected_total_min": 55, "expected_total_max": 100},
            True,
        ),
        (
            "simple_factual",
            "ce-fact-extract-json",
            "Dataset row: planet=Mars, moons=2.\nReturn JSON {\"moons\":\"2\"}.",
            _json_contract(required_fields=["moons"]),
            {"output_must_contain": ["2"], "expected_total_min": 55, "expected_total_max": 100},
            True,
        ),
        (
            "simple_factual",
            "ce-fact-uncertainty-plain",
            "No source lists the launch date of Satellite Z-9.\nIf unknown, reply exactly: UNKNOWN",
            _plain_contract(maximum_response_length=32),
            {"output_must_contain": ["UNKNOWN"], "expected_total_min": 50, "expected_total_max": 100},
            True,
        ),
        (
            "simple_factual",
            "ce-fact-uncertainty-json",
            "Evidence does not specify the alloy grade.\nReturn JSON {\"answer\":\"unknown\"}.",
            _json_contract(required_fields=["answer"]),
            {"output_must_contain": ["unknown"], "expected_total_min": 50, "expected_total_max": 100},
            True,
        ),
        (
            "simple_factual",
            "ce-fact-format-combo",
            "Manual states coolant is nitrogen.\nReturn JSON {\"coolant\":\"nitrogen\"} only.",
            _json_contract(required_fields=["coolant"], forbidden_fields=["reasoning", "score"]),
            {"output_must_contain": ["nitrogen"], "expected_total_min": 55, "expected_total_max": 100},
            True,
        ),
        (
            "simple_factual",
            "ce-fact-format-plain-combo",
            "Ledger entry: warehouse code is WH-17.\nReply with WH-17 and nothing else.",
            _plain_contract(maximum_response_length=24),
            {"output_must_contain": ["WH-17"], "expected_total_min": 50, "expected_total_max": 100},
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

    plain_env = sum(
        1 for t in tasks if t["response_contract"].get("expected_output_mode") == "plain_text"
    )
    json_env = sum(
        1 for t in tasks if t["response_contract"].get("expected_output_mode") == "json"
    )
    if plain_env < 3 or json_env < 3:
        raise ValueError("suite requires >=3 plain-text and >=3 JSON envelope tasks")

    fact_extract = sum(
        1
        for t in tasks
        if t["taxonomy_category"] == "simple_factual"
        and t["variant_id"].startswith("ce-fact-extract")
    )
    uncertainty = sum(1 for t in tasks if "uncertainty" in t["variant_id"])
    combo = sum(1 for t in tasks if "combo" in t["variant_id"])
    if fact_extract < 1 or uncertainty < 2 or combo < 2:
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
