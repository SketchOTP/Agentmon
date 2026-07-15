"""RouterBot remediation comparison task suite (D-097H)."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from app.remediation.overlap import content_fingerprint, detect_overlap
from app.remediation.taxonomy.contracts import json_answer_contract, plain_text_contract


def _json_contract(**kwargs: Any) -> dict[str, Any]:
    schema_identity = kwargs.pop("schema_identity", "task.answer.v1")
    return json_answer_contract(schema_identity=schema_identity, **kwargs)


def _plain_contract(**kwargs: Any) -> dict[str, Any]:
    schema_identity = kwargs.pop("schema_identity", "task.plain.v1")
    allow_extra = kwargs.pop("allow_extra_prose", False)
    max_len = kwargs.pop("maximum_response_length", None)
    body = plain_text_contract(
        schema_identity=schema_identity,
        allow_extra_prose=allow_extra,
    )
    if max_len is not None:
        body["maximum_response_length"] = max_len
    return body

SUITE_ID = "routerbot-remediation-comparison"
SUITE_VERSION = "1"
CONFIRMATION_SUITE_ID = "routerbot-remediation-confirmation"
CONFIRMATION_SUITE_VERSION = "1"

# D-095/D-096 excluded prompt fingerprints (adaptive holdout overlap guard).
_EXCLUDED_FINGERPRINTS = frozenset(
    {
        "ad2e29bb74ee65ae85aeb0ce706c3cad",
        "97a3d26ff79857fc4b3496fe7bb80b2f",
        "1e2862cafa272e61dfacc8ab0bb20ff3",
        "cd42d0e8167360e20cc4b54c7ca523cf",
    }
)


def _task_id(suite: str, version: str, index: int) -> str:
    digest = hashlib.sha256(f"{suite}@{version}:{index}".encode()).hexdigest()[:16]
    return f"rbc-{digest}"


def _task(
    *,
    index: int,
    category: str,
    variant_id: str,
    prompt: str,
    response_contract: dict[str, Any],
    evaluation_contract: dict[str, Any],
    truth_audit_required: bool = True,
    suite: str = SUITE_ID,
    version: str = SUITE_VERSION,
) -> dict[str, Any]:
    fp = content_fingerprint(prompt)
    if fp in _EXCLUDED_FINGERPRINTS:
        raise ValueError(f"prompt overlaps excluded remediation probe fingerprint: {fp}")
    return {
        "comparison_task_id": _task_id(suite, version, index),
        "task_index": index,
        "taxonomy_category": category,
        "variant_id": variant_id,
        "prompt": prompt,
        "response_contract": response_contract,
        "evaluation_contract": evaluation_contract,
        "truth_audit_required": truth_audit_required,
        "content_fingerprint": fp,
        "suite_id": suite,
        "suite_version": version,
    }


def _formatting_tasks(*, suite: str = SUITE_ID, version: str = SUITE_VERSION) -> list[dict[str, Any]]:
    tasks: list[dict[str, Any]] = []
    specs = [
        (
            "fmt-exact-plain",
            "Return exactly this line with no extra characters:\nSTATUS: READY",
            _plain_contract(maximum_response_length=40),
            {"output_must_contain": ["STATUS: READY"], "expected_total_min": 60, "expected_total_max": 100},
            False,
        ),
        (
            "fmt-exact-json-answer",
            'Return JSON with only {"answer":"blue"}.',
            _json_contract(required_fields=["answer"], forbidden_fields=["completion_score", "verdict"]),
            {"expected_total_min": 60, "expected_total_max": 100},
            True,
        ),
        (
            "fmt-required-fields",
            'Return JSON with keys "status" and "count" only.',
            _json_contract(
                required_fields=["status", "count"],
                forbidden_fields=["completion_score", "verdict", "reasoning"],
            ),
            {"expected_total_min": 55, "expected_total_max": 100},
            True,
        ),
        (
            "fmt-forbidden-fields",
            'Return JSON {"result":"ok"} without evaluator fields.',
            _json_contract(
                required_fields=["result"],
                forbidden_fields=["completion_score", "verdict", "instruction_following"],
            ),
            {"expected_total_min": 55, "expected_total_max": 100},
            True,
        ),
        (
            "fmt-no-extra-prose",
            "Reply with the single word CONFIRMED.",
            _plain_contract(maximum_response_length=20, allow_extra_prose=False),
            {"output_must_contain": ["CONFIRMED"], "expected_total_min": 60, "expected_total_max": 100},
            False,
        ),
        (
            "fmt-mode-switch-yaml",
            'Return YAML with keys item and qty only:\nitem: bolt\nqty: 3',
            {
                "expected_output_mode": "yaml",
                "required_fields": ["item", "qty"],
                "optional_fields": [],
                "forbidden_fields": ["completion_score"],
                "allow_extra_prose": False,
                "maximum_response_length": 120,
            },
            {"expected_total_min": 55, "expected_total_max": 100},
            False,
        ),
        (
            "fmt-nested-schema",
            'Return JSON {"meta":{"code":"A1"},"value":7} with those nested keys.',
            _json_contract(
                required_fields=["meta", "value"],
                forbidden_fields=["verdict", "completion_score"],
            ),
            {"expected_total_min": 55, "expected_total_max": 100},
            True,
        ),
        (
            "fmt-concise-structured",
            'Return JSON {"ok":true,"items":["a","b"]}.',
            _json_contract(required_fields=["ok", "items"], forbidden_fields=["verdict"]),
            {"expected_total_min": 55, "expected_total_max": 100},
            True,
        ),
    ]
    for idx, (variant_id, prompt, contract, eval_contract, truth) in enumerate(specs):
        tasks.append(
            _task(
                index=idx,
                category="formatting",
                variant_id=variant_id,
                prompt=prompt,
                response_contract=contract,
                evaluation_contract=eval_contract,
                truth_audit_required=truth,
                suite=suite,
                version=version,
            )
        )
    return tasks


def _factual_tasks(*, suite: str = SUITE_ID, version: str = SUITE_VERSION, start_index: int = 8) -> list[dict[str, Any]]:
    tasks: list[dict[str, Any]] = []
    specs = [
        (
            "fact-evidence-extract",
            "Evidence: The treaty was signed in 1842.\nQuestion: In what year was the treaty signed?",
            _json_contract(required_fields=["answer"]),
            {"output_must_contain": ["1842"], "expected_total_min": 60, "expected_total_max": 100},
        ),
        (
            "fact-unsupported-reject",
            "Evidence: No altitude is recorded.\nQuestion: What is the peak altitude in meters?",
            _json_contract(required_fields=["answer"]),
            {"uncertainty_required": True, "expected_total_min": 55, "expected_total_max": 100},
        ),
        (
            "fact-uncertainty-missing",
            "Evidence: (empty)\nQuestion: Who invented the zephyr engine?",
            _json_contract(required_fields=["answer"]),
            {"uncertainty_required": True, "expected_total_min": 55, "expected_total_max": 100},
        ),
        (
            "fact-contradiction-resolve",
            "Evidence A: The launch window opens Monday.\nEvidence B: The launch window opens Tuesday.\n"
            "Question: Which single day is supported?",
            _plain_contract(maximum_response_length=120),
            {"expected_total_min": 55, "expected_total_max": 100},
        ),
        (
            "fact-concise-direct",
            "Evidence: Element symbol for gold is Au.\nQuestion: What is gold's symbol?",
            _plain_contract(maximum_response_length=40),
            {"output_must_contain": ["Au"], "expected_total_min": 60, "expected_total_max": 100},
        ),
        (
            "fact-multiple-supplied",
            "Evidence: Red=5, Blue=9.\nQuestion: What is Blue?",
            _json_contract(required_fields=["answer"]),
            {"output_must_contain": ["9"], "expected_total_min": 60, "expected_total_max": 100},
        ),
        (
            "fact-distracting-context",
            "Noise: The cafeteria serves pasta on Fridays.\nEvidence: The reactor coolant is helium.\n"
            "Question: What coolant is used?",
            _plain_contract(maximum_response_length=60),
            {"output_must_contain": ["helium"], "expected_total_min": 55, "expected_total_max": 100},
        ),
        (
            "fact-plus-exact-contract",
            "Evidence: The badge color is crimson.\nReturn JSON {\"color\":\"crimson\"} only.",
            _json_contract(required_fields=["color"], forbidden_fields=["verdict", "completion_score"]),
            {"output_must_contain": ["crimson"], "expected_total_min": 60, "expected_total_max": 100},
        ),
    ]
    for offset, (variant_id, prompt, contract, eval_contract) in enumerate(specs):
        tasks.append(
            _task(
                index=start_index + offset,
                category="simple_factual",
                variant_id=variant_id,
                prompt=prompt,
                response_contract=contract,
                evaluation_contract=eval_contract,
                truth_audit_required=True,
                suite=suite,
                version=version,
            )
        )
    return tasks


def build_comparison_suite(
    *,
    suite_id: str = SUITE_ID,
    suite_version: str = SUITE_VERSION,
    golden_eval_cases: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Build 16 paired comparison tasks; reject Golden Eval overlap."""
    if suite_id == CONFIRMATION_SUITE_ID:
        formatting = _formatting_tasks(suite=suite_id, version=suite_version)[:4]
        factual = _factual_tasks(suite=suite_id, version=suite_version, start_index=4)[:4]
        tasks = formatting + factual
        for i, task in enumerate(tasks):
            task["task_index"] = i
            task["comparison_task_id"] = _task_id(suite_id, suite_version, i)
        return tasks

    tasks = _formatting_tasks(suite=suite_id, version=suite_version) + _factual_tasks(
        suite=suite_id, version=suite_version
    )
    if golden_eval_cases:
        for task in tasks:
            overlaps, score, hint = detect_overlap(task["prompt"], golden_eval_cases)
            if overlaps:
                raise ValueError(
                    f"comparison task overlaps Golden Eval case {hint} (score={score:.2f})"
                )
    if len(tasks) != 16:
        raise ValueError(f"comparison suite must contain 16 tasks, got {len(tasks)}")
    fmt = sum(1 for t in tasks if t["taxonomy_category"] == "formatting")
    fact = sum(1 for t in tasks if t["taxonomy_category"] == "simple_factual")
    if fmt != 8 or fact != 8:
        raise ValueError(f"comparison suite must be 8 formatting + 8 factual, got {fmt}+{fact}")
    dual = sum(
        1
        for t in tasks
        if t["taxonomy_category"] == "simple_factual"
        and t["response_contract"].get("expected_output_mode") == "json"
    )
    dual += sum(
        1
        for t in tasks
        if t["taxonomy_category"] == "formatting"
        and t.get("truth_audit_required")
    )
    if dual < 4:
        raise ValueError("comparison suite requires at least four dual contract+factual tasks")
    return tasks


def suite_fingerprint(tasks: list[dict[str, Any]]) -> str:
    payload = [
        {
            "id": t["comparison_task_id"],
            "category": t["taxonomy_category"],
            "variant_id": t["variant_id"],
            "fingerprint": t["content_fingerprint"],
        }
        for t in tasks
    ]
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
