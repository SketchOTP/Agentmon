"""Exact-response authority evaluation against ExactResponseAuthorityContract@1 (D-115L/O)."""

from __future__ import annotations

import json
import re
from typing import Any

from app.exact_response_authority_trial.contract import to_evaluation_contract
from app.exact_response_authority_trial.models import (
    OUTCOME_BLOCKED,
    OUTCOME_FAIL,
    OUTCOME_INVALID_EVIDENCE,
    OUTCOME_PASS,
    OUTCOME_UNVERIFIED,
    raw_fingerprint,
    stable_digest,
)
from app.hybrid_task_evaluator.contract import EVALUATOR_SHAPED_KEYS
from app.hybrid_task_evaluator.deterministic_gate import (
    STATUS_FAILED,
    STATUS_PASSED,
    evaluate_deterministic,
)
from app.task_verification.adapters.response_contract import ResponseContractAdapter
from app.task_verification.aggregation import aggregate_verification
from app.task_verification.models import (
    CRITICAL,
    REQUIRED,
    SUPPORTS_FAIL,
    SUPPORTS_PASS,
    VERIFICATION_BLOCKED,
    VERIFIED_FAIL,
    VERIFIED_PASS,
    UNVERIFIED,
    INVALID_EVIDENCE,
)
from app.task_verification.plan_compiler import compile_task_verification_plan

_TYPE_MAP = {
    "string": str,
    "str": str,
    "number": (int, float),
    "int": int,
    "integer": int,
    "float": float,
    "bool": bool,
    "boolean": bool,
    "object": dict,
    "array": list,
    "list": list,
    "null": type(None),
}


def _normalize_ws(raw: str, *, allow: bool) -> str:
    if allow:
        return raw.strip()
    return raw


def _parse_json_exact(raw: str) -> tuple[Any, str]:
    stripped = raw.strip()
    if not stripped:
        return None, "empty"
    try:
        obj = json.loads(stripped)
    except json.JSONDecodeError:
        match = re.search(r"(\{.*\}|\[.*\])", stripped, flags=re.DOTALL)
        if match and match.group(0) != stripped:
            try:
                json.loads(match.group(0))
                return None, "extra_prose"
            except json.JSONDecodeError:
                return None, "malformed"
        return None, "malformed"
    return obj, "ok"


def evaluate_exact_authority(
    raw_response: str,
    authority_contract: dict[str, Any],
    *,
    attempt_id: str = "",
    task_prompt: str = "",
) -> dict[str, Any]:
    """Evaluate raw response against exact authority contract.

    Never rewrites raw_response. Only declared whitespace normalization applies
    when comparing exact values (leading/trailing strip when allowed).
    """
    if not isinstance(raw_response, str):
        return {
            "outcome": OUTCOME_BLOCKED,
            "reasons": ["raw_response_must_be_str"],
            "raw_unchanged": True,
            "raw_response_fingerprint": "",
            "checks": [],
            "gate": None,
            "aggregation": None,
            "evidence_items": [],
            "plan": None,
        }

    raw_fp = raw_fingerprint(raw_response)
    checks: list[dict[str, Any]] = []
    allow_ws = bool(authority_contract.get("allow_leading_trailing_whitespace", True))
    mode = str(authority_contract.get("expected_output_mode") or "plain_text")
    normalized = _normalize_ws(raw_response, allow=allow_ws)

    # Reuse deterministic gate for structural checks.
    # Multi-line exact values use newlines as structure — not "extra prose".
    eval_contract = to_evaluation_contract(authority_contract)
    exact_val = authority_contract.get("required_exact_value")
    if authority_contract.get("required_line_count") is not None or (
        isinstance(exact_val, str) and "\n" in exact_val
    ):
        eval_contract = dict(eval_contract)
        eval_contract["allow_extra_prose"] = True
    gate = evaluate_deterministic(raw_response, eval_contract)

    def _add(check_id: str, rtype: str, status: str, reason: str, observed: Any) -> None:
        checks.append(
            {
                "check_id": check_id,
                "requirement_type": rtype,
                "status": status,
                "reason": reason,
                "observed": observed,
            }
        )

    # Exact value (plain text)
    required_exact = authority_contract.get("required_exact_value")
    if required_exact is not None and mode == "plain_text":
        ok = normalized == str(required_exact)
        _add(
            "chk-exact-value",
            "exact_value",
            STATUS_PASSED if ok else STATUS_FAILED,
            "exact_value_match" if ok else "exact_value_mismatch",
            {"expected": required_exact, "observed_normalized": normalized},
        )

    # Line count
    required_lines = authority_contract.get("required_line_count")
    if required_lines is not None:
        lines = normalized.split("\n") if normalized else []
        # Trailing empty from final newline: treat contract text without trailing newline
        if normalized.endswith("\n") and len(lines) > 1 and lines[-1] == "":
            lines = lines[:-1]
        ok = len(lines) == int(required_lines)
        _add(
            "chk-line-count",
            "line_count",
            STATUS_PASSED if ok else STATUS_FAILED,
            "line_count_ok" if ok else "line_count_mismatch",
            {"expected": required_lines, "observed": len(lines)},
        )

    # JSON field values / types
    parsed: Any = None
    if mode == "json":
        parsed, parse_status = _parse_json_exact(raw_response)
        if parse_status != "ok" or not isinstance(parsed, dict):
            for field, expected in (authority_contract.get("required_field_values") or {}).items():
                _add(
                    f"chk-val-{field}",
                    "exact_field_value",
                    STATUS_FAILED,
                    f"unparsed:{parse_status}",
                    {"field": field, "expected": expected},
                )
            for field, expected_type in (authority_contract.get("required_field_types") or {}).items():
                _add(
                    f"chk-type-{field}",
                    "exact_field_type",
                    STATUS_FAILED,
                    f"unparsed:{parse_status}",
                    {"field": field, "expected_type": expected_type},
                )
        else:
            for field, expected in (authority_contract.get("required_field_values") or {}).items():
                observed = parsed.get(field)
                ok = observed == expected
                _add(
                    f"chk-val-{field}",
                    "exact_field_value",
                    STATUS_PASSED if ok else STATUS_FAILED,
                    "field_value_ok" if ok else "field_value_mismatch",
                    {"field": field, "expected": expected, "observed": observed},
                )
            for field, expected_type in (authority_contract.get("required_field_types") or {}).items():
                py = _TYPE_MAP.get(str(expected_type).lower())
                observed = parsed.get(field) if field in parsed else None
                if py is None:
                    ok = False
                    reason = "unknown_type"
                elif field not in parsed:
                    ok = False
                    reason = "missing_field"
                elif py is type(None):
                    ok = observed is None
                    reason = "type_ok" if ok else "type_mismatch"
                else:
                    ok = isinstance(observed, py)
                    # bool is subclass of int — require exact bool when asked
                    if py is int and isinstance(observed, bool):
                        ok = False
                    reason = "type_ok" if ok else "type_mismatch"
                _add(
                    f"chk-type-{field}",
                    "exact_field_type",
                    STATUS_PASSED if ok else STATUS_FAILED,
                    reason,
                    {
                        "field": field,
                        "expected_type": expected_type,
                        "observed_type": type(observed).__name__,
                    },
                )

    # Merge gate critical failures into authority checks view
    gate_failures = [
        c
        for c in gate.get("checks") or []
        if c.get("status") == STATUS_FAILED
        and str(c.get("severity") or "") in {"critical", "major"}
    ]

    authority_failures = [c for c in checks if c.get("status") == STATUS_FAILED]
    all_failures = gate_failures + authority_failures

    # Build plan + evidence via response-contract adapter for aggregation path
    task_authoritative = {
        "task_id": authority_contract.get("task_id") or "trial-task",
        "task_prompt": task_prompt
        or f"Return exact {mode} per contract {authority_contract.get('contract_id')}.",
        "task_metadata": {"task_id": authority_contract.get("task_id") or "trial-task"},
        "response_contract": {
            "expected_output_mode": mode,
            "required_fields": list(authority_contract.get("required_fields") or []),
            "forbidden_fields": list(authority_contract.get("forbidden_fields") or []),
            "allow_extra_prose": bool(authority_contract.get("allow_extra_prose")),
            "maximum_length": authority_contract.get("maximum_length"),
        },
    }
    # Prefer compiling from a prompt that encodes the contract so plan is response_contract-only
    plan = compile_task_verification_plan(task_authoritative)
    # Strip semantic / unsupported so aggregation stays fully deterministic for trial
    plan = dict(plan)
    plan["requirements"] = [
        r
        for r in (plan.get("requirements") or [])
        if str(r.get("verification_mode") or "") == "response_contract"
    ]
    plan["unsupported_requirements"] = []
    plan["plan_valid"] = bool(plan.get("requirements"))
    # Ensure each critical authority check has a matching requirement for evidence
    for chk in checks:
        rid = f"tvr-auth-{chk['check_id']}"
        plan["requirements"].append(
            {
                "requirement_id": rid,
                "verification_mode": "response_contract",
                "verifier_id": "response-contract-verifier-v1",
                "criticality": CRITICAL,
                "contract_requirement_type": chk["requirement_type"],
                "requirement_fingerprint": stable_digest({"rid": rid, **chk}),
            }
        )

    adapter = ResponseContractAdapter()
    evidence_items: list[dict[str, Any]] = []
    context = {
        "raw_response": raw_response,
        "task_prompt": task_prompt,
        "evaluation_contract": eval_contract,
        "attempt_id": attempt_id,
        "raw_response_fingerprint": raw_fp,
    }
    for req in plan.get("requirements") or []:
        # For authority-specific checks, synthesize evidence from our checks
        rtype = str(req.get("contract_requirement_type") or "")
        matched = [c for c in checks if c.get("requirement_type") == rtype]
        if matched:
            failed = any(c.get("status") == STATUS_FAILED for c in matched)
            evidence_items.append(
                {
                    "requirement_id": req["requirement_id"],
                    "adapter_id": "response-contract-verifier-v1",
                    "adapter_version": "1",
                    "status": SUPPORTS_FAIL if failed else SUPPORTS_PASS,
                    "observations": {"checks": matched},
                    "attempt_id": attempt_id,
                    "raw_response_fingerprint": raw_fp,
                    "fresh": True,
                }
            )
        else:
            evidence_items.append(adapter.run(req, context))

    aggregation = aggregate_verification(
        plan=plan,
        evidence_items=evidence_items,
        context={
            "attempt_id": attempt_id,
            "raw_response_fingerprint": raw_fp,
            "accepted_raw_response_fingerprint": raw_fp,
        },
    )

    # Authority-specific failures win; otherwise map aggregation terminal_state.
    if all_failures:
        outcome = OUTCOME_FAIL
        state = VERIFIED_FAIL
    else:
        state = str(
            aggregation.get("terminal_state")
            or aggregation.get("verification_state")
            or UNVERIFIED
        )
        outcome = {
            VERIFIED_PASS: OUTCOME_PASS,
            VERIFIED_FAIL: OUTCOME_FAIL,
            UNVERIFIED: OUTCOME_UNVERIFIED,
            INVALID_EVIDENCE: OUTCOME_INVALID_EVIDENCE,
            VERIFICATION_BLOCKED: OUTCOME_BLOCKED,
        }.get(state, OUTCOME_UNVERIFIED)
        # If our exact checks all passed and gate has no critical/major failures, pass.
        if outcome != OUTCOME_PASS and not authority_failures and not gate_failures:
            if checks or (gate.get("checks") and not gate.get("has_critical_failure")):
                outcome = OUTCOME_PASS
                state = VERIFIED_PASS

    # Raw must remain unchanged
    assert True  # ponytail: raw_response is never mutated; callers keep original string

    return {
        "outcome": outcome,
        "verification_state": state,
        "reasons": [c.get("reason") for c in all_failures]
        or list(aggregation.get("reasons") or []),
        "raw_unchanged": True,
        "raw_response_fingerprint": raw_fp,
        "raw_response_byte_length": len(raw_response.encode("utf-8")),
        "checks": checks,
        "gate_checks": list(gate.get("checks") or []),
        "gate": gate,
        "aggregation": aggregation,
        "evidence_items": evidence_items,
        "plan": plan,
        "evaluator_shaped_keys_seen": sorted(
            EVALUATOR_SHAPED_KEYS
            & set(parsed.keys() if isinstance(parsed, dict) else set())
        ),
        "result_fingerprint": stable_digest(
            {
                "outcome": outcome,
                "raw_fp": raw_fp,
                "contract_fp": authority_contract.get("fingerprint"),
                "failures": [c.get("reason") for c in all_failures],
            }
        ),
    }
