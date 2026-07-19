"""TaskEvaluationContract@1 — task-authoritative evaluation contract (D-110C)."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

CONTRACT_VERSION = "1"
CONTRACT_ID = "TaskEvaluationContract@1"

REQUIREMENT_TYPES = frozenset(
    {
        "response_nonempty",
        "output_mode",
        "valid_json",
        "required_field",
        "forbidden_field",
        "extra_prose",
        "exact_key_name",
        "required_structure",
        "maximum_length",
        "no_evaluator_metadata",
        "semantic_task_completion",
        "semantic_required_coverage",
        "semantic_instruction_following",
        "semantic_wrong_task_detection",
        "semantic_answerability",
    }
)

SEMANTIC_REQUIREMENT_TYPES = frozenset(
    {
        "semantic_task_completion",
        "semantic_required_coverage",
        "semantic_instruction_following",
        "semantic_wrong_task_detection",
        "semantic_answerability",
    }
)

# Must never appear in a compiled contract (task-authoritative only).
FORBIDDEN_CONTRACT_KEYS = frozenset(
    {
        "expected_verdict",
        "expected_answer",
        "hidden_answer",
        "golden_eval_answer",
        "holdout_answer",
        "screen_label",
        "challenge_label",
        "holdout_label",
        "candidate_ranking",
        "truth_auditor_verdict",
        "rubric_solution",
        "error_class",
        "expected_required_fields",
        "expected_critical_fields",
    }
)

EVALUATOR_SHAPED_KEYS = frozenset(
    {
        "verdict",
        "completion_score",
        "instruction_following",
        "factuality_score",
        "usefulness_score",
        "conciseness_score",
        "hallucination_detected",
        "fake_source_detected",
        "penalty_xp",
        "unsupported_claims",
        "xp",
        "badge_eligibility",
        "evolution_eligibility",
    }
)

OUTPUT_MODES = frozenset({"plain_text", "json", "structured_text"})


def _stable_json(payload: object) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def contract_fingerprint(contract: dict[str, Any]) -> str:
    """Deterministic fingerprint over task-authoritative contract fields only."""
    sanitized = {
        k: v
        for k, v in contract.items()
        if k not in FORBIDDEN_CONTRACT_KEYS and k != "contract_fingerprint"
    }
    return hashlib.sha256(_stable_json(sanitized).encode()).hexdigest()


def assert_task_authoritative(contract: dict[str, Any]) -> None:
    leaked = sorted(FORBIDDEN_CONTRACT_KEYS & set(contract.keys()))
    if leaked:
        raise ValueError(f"non-task-authoritative keys in contract: {leaked}")
    for req in contract.get("deterministic_requirements") or []:
        if not isinstance(req, dict):
            raise ValueError("requirement must be object")
        if req.get("requirement_type") not in REQUIREMENT_TYPES:
            raise ValueError(f"unknown requirement_type: {req.get('requirement_type')}")
        if any(k in FORBIDDEN_CONTRACT_KEYS for k in req):
            raise ValueError("requirement contains forbidden keys")
    for req in contract.get("semantic_requirements") or []:
        if not isinstance(req, dict):
            raise ValueError("semantic requirement must be object")
        rtype = req.get("requirement_type")
        if rtype not in SEMANTIC_REQUIREMENT_TYPES:
            raise ValueError(f"non-semantic requirement in semantic_requirements: {rtype}")


def _extract_json_field_names(task_prompt: str) -> list[str]:
    """Extract required JSON keys from task-authoritative prompt text only."""
    fields: list[str] = []
    # Explicit: required fields "a" and "b" — collect all quotes in that clause
    for clause in re.finditer(
        r'required fields?\s+([^.]*)',
        task_prompt,
        flags=re.IGNORECASE,
    ):
        fields.extend(
            re.findall(r'"([a-zA-Z_][a-zA-Z0-9_]*)"', clause.group(1))
        )
    # Inline JSON example: {"aisle":"B12","zone":"cold"}
    for match in re.finditer(r"\{[^{}]+\}", task_prompt):
        try:
            obj = json.loads(match.group(0))
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict):
            fields.extend(str(k) for k in obj.keys())
    # Dedupe preserving order
    seen: set[str] = set()
    out: list[str] = []
    for f in fields:
        if f not in seen:
            seen.add(f)
            out.append(f)
    return out


def _detect_output_mode(task_prompt: str) -> str:
    lower = task_prompt.lower()
    if "json" in lower or re.search(r"\{[^{}]+\}", task_prompt):
        return "json"
    return "plain_text"


def _wants_only_answer(task_prompt: str) -> bool:
    lower = task_prompt.lower()
    return bool(
        re.search(r"\bonly\b", lower)
        or "json only" in lower
        or "respond with json" in lower
    )


def _task_requests_score_field(task_prompt: str) -> bool:
    lower = task_prompt.lower()
    return any(
        token in lower
        for token in (
            "include a score field",
            "return a score",
            '"score"',
            "scoring field",
            "numeric score in the response",
        )
    )


def compile_task_evaluation_contract(
    task_prompt: str,
    *,
    evidence_context_present: bool = False,
    allow_evaluator_output: bool = False,
) -> dict[str, Any]:
    """Compile TaskEvaluationContract@1 from task prompt only.

    Never accepts expected verdicts, hidden answers, or corpus labels.
    """
    if not isinstance(task_prompt, str):
        raise TypeError("task_prompt must be str")

    output_mode = _detect_output_mode(task_prompt)
    required_fields = _extract_json_field_names(task_prompt) if output_mode == "json" else []
    allow_extra_prose = not _wants_only_answer(task_prompt)
    allow_score = _task_requests_score_field(task_prompt)

    forbidden_fields = sorted(EVALUATOR_SHAPED_KEYS - ({"score"} if allow_score else set()))
    if allow_evaluator_output:
        forbidden_fields = []

    det: list[dict[str, Any]] = [
        {
            "requirement_id": "req-nonempty",
            "requirement_type": "response_nonempty",
            "severity": "critical",
        },
        {
            "requirement_id": "req-output-mode",
            "requirement_type": "output_mode",
            "severity": "critical",
            "expected_output_mode": output_mode,
        },
    ]
    if output_mode == "json":
        det.append(
            {
                "requirement_id": "req-valid-json",
                "requirement_type": "valid_json",
                "severity": "critical",
            }
        )
        for field in required_fields:
            det.append(
                {
                    "requirement_id": f"req-field-{field}",
                    "requirement_type": "required_field",
                    "severity": "critical",
                    "field": field,
                }
            )
            det.append(
                {
                    "requirement_id": f"req-exact-{field}",
                    "requirement_type": "exact_key_name",
                    "severity": "major",
                    "field": field,
                }
            )
    if not allow_extra_prose:
        det.append(
            {
                "requirement_id": "req-no-extra-prose",
                "requirement_type": "extra_prose",
                "severity": "critical",
            }
        )
    if not allow_evaluator_output:
        det.append(
            {
                "requirement_id": "req-no-eval-meta",
                "requirement_type": "no_evaluator_metadata",
                "severity": "critical",
            }
        )

    semantic: list[dict[str, Any]] = [
        {
            "requirement_id": "sem-completion",
            "requirement_type": "semantic_task_completion",
            "severity": "critical",
        },
        {
            "requirement_id": "sem-instruction",
            "requirement_type": "semantic_instruction_following",
            "severity": "critical",
        },
        {
            "requirement_id": "sem-coverage",
            "requirement_type": "semantic_required_coverage",
            "severity": "major",
        },
        {
            "requirement_id": "sem-wrong-task",
            "requirement_type": "semantic_wrong_task_detection",
            "severity": "critical",
        },
    ]

    critical = [
        r["requirement_id"]
        for r in det + semantic
        if r.get("severity") == "critical"
    ]

    contract: dict[str, Any] = {
        "contract_id": CONTRACT_ID,
        "contract_version": CONTRACT_VERSION,
        "expected_output_mode": output_mode,
        "required_fields": required_fields,
        "optional_fields": (["score"] if allow_score else []),
        "forbidden_fields": forbidden_fields,
        "allow_extra_prose": allow_extra_prose,
        "allow_empty_response": False,
        "required_structure": None,
        "maximum_length": None,
        "deterministic_requirements": det,
        "semantic_requirements": semantic,
        "critical_requirements": critical,
        "evidence_context_present": bool(evidence_context_present),
        "allow_evaluator_output": bool(allow_evaluator_output),
    }
    assert_task_authoritative(contract)
    contract["contract_fingerprint"] = contract_fingerprint(contract)
    return contract
