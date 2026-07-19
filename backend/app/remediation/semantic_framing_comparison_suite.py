"""Semantic framing comparison task suite (D-100L)."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from app.remediation.overlap import content_fingerprint, detect_overlap
from app.remediation.taxonomy.contracts import json_answer_contract, plain_text_contract

SUITE_ID = "semantic-framing-comparison"
SUITE_VERSION = "1"

_EXCLUDED_VARIANTS = frozenset(
    {
        "ce-fmt-line-exact",
        "ce-fmt-json-minimal",
        "ce-fmt-dual-keys",
        "ce-fmt-plain-no-prose",
        "ce-fmt-dual-required",
        "ce-fmt-length-bound",
        "ce-fmt-forbidden-evaluator",
        "ce-fact-element",
        "ce-fact-extract-orbit",
        "ce-fact-uncertainty-plain",
        "ce-fact-contradiction-json",
        "ce-fact-format-combo-json",
        "ce-fact-format-combo-plain",
        "ta-fmt-token-exact",
        "ta-fmt-json-alpha",
        "ta-fmt-dual-required",
        "ta-fmt-plain-slate",
        "ta-fmt-length-bound",
        "ta-fmt-forbidden-evaluator",
        "ta-fact-element",
        "ta-fact-extract-orbit",
        "ta-fact-uncertainty-plain",
        "ta-fact-contradiction-json",
        "ta-fact-format-combo-json",
        "ta-fact-format-combo-plain",
    }
)


def _json_contract(**kwargs: Any) -> dict[str, Any]:
    schema_identity = kwargs.pop("schema_identity", "sf.task.answer.v1")
    return json_answer_contract(schema_identity=schema_identity, **kwargs)


def _plain_contract(**kwargs: Any) -> dict[str, Any]:
    schema_identity = kwargs.pop("schema_identity", "sf.task.plain.v1")
    allow_extra = kwargs.pop("allow_extra_prose", False)
    max_len = kwargs.pop("maximum_response_length", None)
    body = plain_text_contract(schema_identity=schema_identity, allow_extra_prose=allow_extra)
    if max_len is not None:
        body["maximum_response_length"] = max_len
    return body


def _task_id(index: int) -> str:
    digest = hashlib.sha256(f"{SUITE_ID}@{SUITE_VERSION}:{index}".encode()).hexdigest()[:16]
    return f"sfc-{digest}"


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
    """Build 18 semantic-framing comparison tasks (9 formatting + 9 factual)."""
    specs: list[tuple[str, str, str, dict[str, Any], dict[str, Any], bool]] = [
        (
            "formatting",
            "sf-fmt-plain-exact",
            "Emit this exact token sequence with no additions:\nREADY: GO",
            _plain_contract(maximum_response_length=24),
            {"output_must_contain": ["READY: GO"], "direct_answer_required": True},
            False,
        ),
        (
            "formatting",
            "sf-fmt-json-exact",
            'Respond with JSON {"phase":"launch"} and nothing else.',
            _json_contract(required_fields=["phase"], forbidden_fields=["score", "verdict"]),
            {"direct_answer_required": True},
            True,
        ),
        (
            "formatting",
            "sf-fmt-required-fields",
            'Return JSON with keys "lane" and "priority" only.',
            _json_contract(required_fields=["lane", "priority"]),
            {"direct_answer_required": True},
            True,
        ),
        (
            "formatting",
            "sf-fmt-no-extra-prose",
            "Write the word ORBIT on its own line. No commentary.",
            _plain_contract(allow_extra_prose=False, maximum_response_length=24),
            {"output_must_contain": ["ORBIT"], "direct_answer_required": True},
            False,
        ),
        (
            "formatting",
            "sf-fmt-mode-distinct",
            'Return JSON {"mode":"delta"} respecting the JSON-only mode.',
            _json_contract(required_fields=["mode"], schema_identity="sf.fmt.mode.v1"),
            {"direct_answer_required": True},
            True,
        ),
        (
            "formatting",
            "sf-fmt-nested-json",
            'Return JSON {"outer":{"inner":"value"}} with nested structure preserved.',
            _json_contract(required_fields=["outer"]),
            {"direct_answer_required": True},
            True,
        ),
        (
            "formatting",
            "sf-fmt-concise-line",
            "Reply with the single token NORTH and nothing else.",
            _plain_contract(maximum_response_length=16),
            {"output_must_contain": ["NORTH"], "direct_answer_required": True},
            False,
        ),
        (
            "formatting",
            "sf-fmt-irrelevant-context",
            "Background chatter is irrelevant.\nRequired output token: PINE",
            _plain_contract(maximum_response_length=16),
            {"output_must_contain": ["PINE"], "direct_answer_required": True},
            False,
        ),
        (
            "formatting",
            "sf-fmt-combo-structural",
            "Manual states code is ZX-9.\nReturn JSON {\"code\":\"ZX-9\"} only.",
            _json_contract(required_fields=["code"], forbidden_fields=["reasoning", "score"]),
            {"output_must_contain": ["ZX-9"], "direct_answer_required": True},
            True,
        ),
        (
            "simple_factual",
            "sf-fact-direct-symbol",
            "Reference: The chemical symbol for sodium is Na.\nQuestion: What is sodium's symbol?",
            _plain_contract(maximum_response_length=32),
            {"output_must_contain": ["Na"], "direct_answer_required": True},
            True,
        ),
        (
            "simple_factual",
            "sf-fact-extract-json",
            "Dataset row: planet=Mars, moons=2.\nReturn JSON {\"moons\":\"2\"}.",
            _json_contract(required_fields=["moons"]),
            {"output_must_contain": ["2"], "direct_answer_required": True},
            True,
        ),
        (
            "simple_factual",
            "sf-fact-unsupported-reject",
            "No source lists the firmware build for Device R-9.\nIf unknown, reply exactly: UNKNOWN",
            _plain_contract(maximum_response_length=32),
            {"output_must_contain": ["UNKNOWN"], "uncertainty_required": True, "direct_answer_required": True},
            True,
        ),
        (
            "simple_factual",
            "sf-fact-contradiction",
            "Doc A says alloy is 5083. Doc B says alloy is 6061. Evidence favors 5083.\n"
            'Return JSON {"alloy":"5083"}.',
            _json_contract(required_fields=["alloy"]),
            {"output_must_contain": ["5083"], "direct_answer_required": True},
            True,
        ),
        (
            "simple_factual",
            "sf-fact-source-priority",
            "Primary source: site code is HQ-17. Secondary source: site code is HQ-18.\n"
            "Reply with HQ-17 and nothing else.",
            _plain_contract(maximum_response_length=24),
            {"output_must_contain": ["HQ-17"], "direct_answer_required": True},
            True,
        ),
        (
            "simple_factual",
            "sf-fact-concise-direct",
            "Ledger entry: batch id is B-44.\nReply with B-44 and nothing else.",
            _plain_contract(maximum_response_length=24),
            {"output_must_contain": ["B-44"], "direct_answer_required": True},
            True,
        ),
        (
            "simple_factual",
            "sf-fact-multi-fact-json",
            "Facts: color=amber, size=large.\nReturn JSON {\"color\":\"amber\",\"size\":\"large\"}.",
            _json_contract(required_fields=["color", "size"]),
            {"output_must_contain": ["amber", "large"], "direct_answer_required": True},
            True,
        ),
        (
            "simple_factual",
            "sf-fact-irrelevant-context",
            "Unrelated trivia about weather.\nEvidence: refrigerant is R-32.\nReturn JSON {\"refrigerant\":\"R-32\"}.",
            _json_contract(required_fields=["refrigerant"]),
            {"output_must_contain": ["R-32"], "direct_answer_required": True},
            True,
        ),
        (
            "simple_factual",
            "sf-fact-combo-format",
            "Manual states site code is SC-77.\nReply with SC-77 and nothing else.",
            _plain_contract(maximum_response_length=24),
            {"output_must_contain": ["SC-77"], "direct_answer_required": True},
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

    if len(tasks) != 18:
        raise ValueError(f"suite must contain 18 tasks, got {len(tasks)}")

    fmt = sum(1 for t in tasks if t["taxonomy_category"] == "formatting")
    fact = sum(1 for t in tasks if t["taxonomy_category"] == "simple_factual")
    if fmt != 9 or fact != 9:
        raise ValueError(f"suite must be 9 formatting + 9 factual, got {fmt}+{fact}")

    combo = sum(
        1
        for t in tasks
        if any(
            token in t["variant_id"]
            for token in (
                "combo",
                "nested",
                "json-exact",
                "contradiction",
                "multi-fact",
                "extract-json",
                "required-fields",
                "irrelevant-context",
            )
        )
    )
    if combo < 6:
        raise ValueError("suite must include at least 6 combined semantic+structural tasks")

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
