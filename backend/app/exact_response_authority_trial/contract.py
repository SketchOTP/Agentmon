"""ExactResponseAuthorityContract@1 — task-authoritative exact contract (D-115E)."""

from __future__ import annotations

from typing import Any

from app.exact_response_authority_trial.models import (
    CONTRACT_COMPILER_VERSION,
    CONTRACT_RECORD_ID,
    PROFILE_ID,
    stable_digest,
)

FORBIDDEN_CONTRACT_INPUT_KEYS = frozenset(
    {
        "expected_verdict",
        "expected_trial_verdict",
        "hidden_benchmark_result",
        "truth_auditor_verdict",
        "golden_eval_answer",
        "model_identity",
        "candidate_output",
        "legacy_evaluator_verdict",
        "expected_answer",
        "hidden_answer",
    }
)

ALLOWED_OUTPUT_MODES = frozenset({"plain_text", "json"})

SUBJECTIVE_MARKERS = (
    "quality",
    "usefulness",
    "creativity",
    "persuasiveness",
    "strategic judgment",
    "subjective",
    "open-ended",
    "prefer",
    "best approach",
    "comprehensive analysis",
)


def _reject_forbidden(payload: dict[str, Any]) -> list[str]:
    return sorted(FORBIDDEN_CONTRACT_INPUT_KEYS & set(payload.keys()))


def compile_exact_response_authority_contract(
    task_authoritative: dict[str, Any],
) -> dict[str, Any]:
    """Compile ExactResponseAuthorityContract@1 from task-authoritative metadata only.

    Never consumes legacy verdicts, expected trial verdicts, hidden answers,
    Truth Auditor verdicts, Golden Eval answers, model identity, or candidate output.
    """
    if not isinstance(task_authoritative, dict):
        raise TypeError("task_authoritative must be dict")

    leaked = _reject_forbidden(task_authoritative)
    meta = task_authoritative.get("task_metadata")
    if isinstance(meta, dict):
        leaked.extend(f"task_metadata.{k}" for k in _reject_forbidden(meta))
    if leaked:
        raise ValueError(f"non-task-authoritative keys: {sorted(set(leaked))}")

    explicit = task_authoritative.get("response_contract")
    if not isinstance(explicit, dict):
        if isinstance(meta, dict) and isinstance(meta.get("response_contract"), dict):
            explicit = meta["response_contract"]
        else:
            explicit = {}

    task_id = str(
        task_authoritative.get("task_id")
        or (meta.get("task_id") if isinstance(meta, dict) else "")
        or ""
    )
    expected_mode = str(
        explicit.get("expected_output_mode")
        or task_authoritative.get("expected_output_mode")
        or "plain_text"
    )
    if expected_mode not in ALLOWED_OUTPUT_MODES:
        raise ValueError(f"unsupported expected_output_mode: {expected_mode}")

    required_exact_value = explicit.get("required_exact_value")
    if required_exact_value is not None:
        required_exact_value = str(required_exact_value)

    required_fields = list(explicit.get("required_fields") or [])
    required_field_values = dict(explicit.get("required_field_values") or {})
    required_field_types = dict(explicit.get("required_field_types") or {})
    forbidden_fields = list(explicit.get("forbidden_fields") or [])
    required_line_count = explicit.get("required_line_count")
    if required_line_count is not None:
        required_line_count = int(required_line_count)

    allow_extra_prose = bool(explicit.get("allow_extra_prose", False))
    allow_ws = bool(explicit.get("allow_leading_trailing_whitespace", True))
    maximum_length = explicit.get("maximum_length")
    if maximum_length is not None:
        maximum_length = int(maximum_length)

    critical_requirements = list(explicit.get("critical_requirements") or [])
    if not critical_requirements:
        critical_requirements = ["response_nonempty", "output_mode"]
        if expected_mode == "json":
            critical_requirements.append("valid_json")
            for field in required_fields:
                critical_requirements.append(f"required_field:{field}")
            for field in required_field_values:
                critical_requirements.append(f"exact_field_value:{field}")
            for field in required_field_types:
                critical_requirements.append(f"exact_field_type:{field}")
            for field in forbidden_fields:
                critical_requirements.append(f"forbidden_field:{field}")
        else:
            if required_exact_value is not None:
                critical_requirements.append("exact_value")
            if not allow_extra_prose:
                critical_requirements.append("no_extra_prose")
        if required_line_count is not None:
            critical_requirements.append("line_count")
        if maximum_length is not None:
            critical_requirements.append("maximum_length")
        critical_requirements.append("no_evaluator_metadata")

    body = {
        "task_id": task_id,
        "expected_output_mode": expected_mode,
        "required_exact_value": required_exact_value,
        "required_fields": required_fields,
        "required_field_values": required_field_values,
        "required_field_types": required_field_types,
        "forbidden_fields": forbidden_fields,
        "required_line_count": required_line_count,
        "allow_extra_prose": allow_extra_prose,
        "allow_leading_trailing_whitespace": allow_ws,
        "maximum_length": maximum_length,
        "critical_requirements": critical_requirements,
        "compiler_version": CONTRACT_COMPILER_VERSION,
        "profile": PROFILE_ID,
    }
    fingerprint = stable_digest(body)
    contract_id = "erac-" + fingerprint[:24]
    return {
        "contract_id": contract_id,
        "record_id": CONTRACT_RECORD_ID,
        **body,
        "fingerprint": fingerprint,
    }


def to_evaluation_contract(authority_contract: dict[str, Any]) -> dict[str, Any]:
    """Map authority contract into hybrid TaskEvaluationContract-shaped dict for gate reuse."""
    from app.hybrid_task_evaluator.contract import EVALUATOR_SHAPED_KEYS, contract_fingerprint

    required_fields = list(authority_contract.get("required_fields") or [])
    forbidden = list(authority_contract.get("forbidden_fields") or [])
    # Always forbid evaluator-shaped keys unless explicitly allowed (never for D-115)
    forbidden = sorted(set(forbidden) | set(EVALUATOR_SHAPED_KEYS))
    mapped = {
        "contract_id": "TaskEvaluationContract@1",
        "contract_version": "1",
        "expected_output_mode": authority_contract.get("expected_output_mode") or "plain_text",
        "required_fields": required_fields,
        "optional_fields": [],
        "forbidden_fields": forbidden,
        "allow_extra_prose": bool(authority_contract.get("allow_extra_prose")),
        "allow_empty_response": False,
        "allow_evaluator_output": False,
        "required_structure": None,
        "maximum_length": authority_contract.get("maximum_length"),
        "deterministic_requirements": [],
        "semantic_requirements": [],
        "critical_requirements": list(authority_contract.get("critical_requirements") or []),
    }
    mapped["contract_fingerprint"] = contract_fingerprint(mapped)
    return mapped
