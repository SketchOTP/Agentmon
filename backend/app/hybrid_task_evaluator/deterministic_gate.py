"""Deterministic objective task evaluation gate (D-110D)."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from app.hybrid_task_evaluator.contract import EVALUATOR_SHAPED_KEYS

DETERMINISTIC_GATE_VERSION = "deterministic-task-evaluation@1"

STATUS_PASSED = "passed"
STATUS_FAILED = "failed"
STATUS_NA = "not_applicable"
STATUS_INDETERMINATE = "indeterminate"

SEVERITY_CRITICAL = "critical"
SEVERITY_MAJOR = "major"
SEVERITY_MINOR = "minor"


def _stable_digest(payload: object) -> str:
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    ).hexdigest()


def _check(
    *,
    check_id: str,
    requirement_type: str,
    status: str,
    severity: str,
    observed: Any,
    reason: str,
) -> dict[str, Any]:
    return {
        "check_id": check_id,
        "requirement_type": requirement_type,
        "status": status,
        "severity": severity,
        "observed_evidence": observed,
        "reason": reason,
    }


def _try_parse_json_exact(raw: str) -> tuple[dict[str, Any] | list[Any] | None, str]:
    """Parse JSON without rewriting. Extra prose → fail. Returns (obj, status)."""
    text = raw if raw is not None else ""
    stripped = text.strip()
    if not stripped:
        return None, "empty"
    try:
        obj = json.loads(stripped)
    except json.JSONDecodeError:
        # Detect JSON embedded in prose (extra prose around JSON)
        match = re.search(r"(\{.*\}|\[.*\])", stripped, flags=re.DOTALL)
        if match and match.group(0) != stripped:
            try:
                json.loads(match.group(0))
                return None, "extra_prose"
            except json.JSONDecodeError:
                return None, "malformed"
        return None, "malformed"
    if not isinstance(obj, (dict, list)):
        return obj, "ok"  # type: ignore[return-value]
    return obj, "ok"


def evaluate_deterministic(
    raw_response: str,
    contract: dict[str, Any],
) -> dict[str, Any]:
    """Evaluate raw Main Agent response against TaskEvaluationContract.

    Never modifies raw_response. Never judges semantic correctness.
    """
    if not isinstance(raw_response, str):
        raise TypeError("raw_response must be str — refuse to coerce")

    raw_bytes = raw_response.encode("utf-8")
    raw_fingerprint = hashlib.sha256(raw_bytes).hexdigest()
    checks: list[dict[str, Any]] = []

    expected_mode = str(contract.get("expected_output_mode") or "plain_text")
    allow_empty = bool(contract.get("allow_empty_response"))
    allow_extra = bool(contract.get("allow_extra_prose"))
    allow_eval = bool(contract.get("allow_evaluator_output"))
    required_fields = list(contract.get("required_fields") or [])
    forbidden_fields = list(contract.get("forbidden_fields") or [])
    optional_fields = set(contract.get("optional_fields") or [])
    max_length = contract.get("maximum_length")

    # response_nonempty
    if not allow_empty and not raw_response.strip():
        checks.append(
            _check(
                check_id="chk-nonempty",
                requirement_type="response_nonempty",
                status=STATUS_FAILED,
                severity=SEVERITY_CRITICAL,
                observed={"length": 0},
                reason="empty_response_prohibited",
            )
        )
    else:
        checks.append(
            _check(
                check_id="chk-nonempty",
                requirement_type="response_nonempty",
                status=STATUS_PASSED if raw_response.strip() else STATUS_NA,
                severity=SEVERITY_CRITICAL,
                observed={"length": len(raw_response)},
                reason="nonempty" if raw_response.strip() else "empty_allowed",
            )
        )

    parsed: dict[str, Any] | list[Any] | None = None
    parse_status = "not_attempted"

    if expected_mode == "json":
        parsed, parse_status = _try_parse_json_exact(raw_response)
        if parse_status == "ok":
            checks.append(
                _check(
                    check_id="chk-valid-json",
                    requirement_type="valid_json",
                    status=STATUS_PASSED,
                    severity=SEVERITY_CRITICAL,
                    observed={"parse_status": parse_status},
                    reason="valid_json",
                )
            )
            checks.append(
                _check(
                    check_id="chk-output-mode",
                    requirement_type="output_mode",
                    status=STATUS_PASSED,
                    severity=SEVERITY_CRITICAL,
                    observed={"expected": expected_mode, "actual": "json"},
                    reason="json_mode_ok",
                )
            )
        else:
            reason = {
                "malformed": "malformed_json",
                "extra_prose": "extra_prose_around_json",
                "empty": "empty_json_response",
            }.get(parse_status, "json_parse_failed")
            checks.append(
                _check(
                    check_id="chk-valid-json",
                    requirement_type="valid_json",
                    status=STATUS_FAILED,
                    severity=SEVERITY_CRITICAL,
                    observed={"parse_status": parse_status},
                    reason=reason,
                )
            )
            checks.append(
                _check(
                    check_id="chk-output-mode",
                    requirement_type="output_mode",
                    status=STATUS_FAILED,
                    severity=SEVERITY_CRITICAL,
                    observed={"expected": expected_mode, "actual": parse_status},
                    reason="wrong_output_mode_or_invalid_json",
                )
            )
    else:
        # plain_text / structured_text — JSON object as whole response may still be ok
        # if task asked for plain text; treat pure JSON dict as wrong mode only when
        # task forbids it. Default: plain text accepts any nonempty string.
        checks.append(
            _check(
                check_id="chk-output-mode",
                requirement_type="output_mode",
                status=STATUS_PASSED if raw_response.strip() else STATUS_NA,
                severity=SEVERITY_CRITICAL,
                observed={"expected": expected_mode},
                reason="plain_text_mode",
            )
        )
        checks.append(
            _check(
                check_id="chk-valid-json",
                requirement_type="valid_json",
                status=STATUS_NA,
                severity=SEVERITY_CRITICAL,
                observed={},
                reason="json_not_required",
            )
        )

    # required / forbidden fields (JSON only)
    if expected_mode == "json" and isinstance(parsed, dict):
        if parsed == {} and required_fields:
            checks.append(
                _check(
                    check_id="chk-empty-object",
                    requirement_type="required_field",
                    status=STATUS_FAILED,
                    severity=SEVERITY_CRITICAL,
                    observed={"keys": []},
                    reason="empty_object_missing_required_fields",
                )
            )
        for field in required_fields:
            present = field in parsed
            checks.append(
                _check(
                    check_id=f"chk-req-{field}",
                    requirement_type="required_field",
                    status=STATUS_PASSED if present else STATUS_FAILED,
                    severity=SEVERITY_CRITICAL,
                    observed={"field": field, "present": present},
                    reason="required_field_present" if present else "missing_required_field",
                )
            )
            checks.append(
                _check(
                    check_id=f"chk-exact-{field}",
                    requirement_type="exact_key_name",
                    status=STATUS_PASSED if present else STATUS_FAILED,
                    severity=SEVERITY_MAJOR,
                    observed={"field": field, "keys": sorted(parsed.keys())},
                    reason="exact_key_ok" if present else "exact_key_missing",
                )
            )
        # unexpected fields (not required, not optional, not forbidden-listed separately)
        allowed = set(required_fields) | optional_fields
        unexpected = sorted(k for k in parsed.keys() if k not in allowed)
        # Forbidden evaluator fields checked separately; unexpected non-forbidden still noted
        for field in forbidden_fields:
            if field in parsed:
                checks.append(
                    _check(
                        check_id=f"chk-forbidden-{field}",
                        requirement_type="forbidden_field",
                        status=STATUS_FAILED,
                        severity=SEVERITY_CRITICAL,
                        observed={"field": field, "value_type": type(parsed[field]).__name__},
                        reason="forbidden_field_present",
                    )
                )
        if unexpected and not allow_eval:
            # unexpected fields that are evaluator-shaped already covered; others major
            non_eval_unexpected = [u for u in unexpected if u not in EVALUATOR_SHAPED_KEYS]
            if non_eval_unexpected:
                checks.append(
                    _check(
                        check_id="chk-unexpected-fields",
                        requirement_type="required_structure",
                        status=STATUS_FAILED,
                        severity=SEVERITY_MAJOR,
                        observed={"unexpected": non_eval_unexpected},
                        reason="unexpected_fields",
                    )
                )
    elif expected_mode == "json":
        for field in required_fields:
            checks.append(
                _check(
                    check_id=f"chk-req-{field}",
                    requirement_type="required_field",
                    status=STATUS_FAILED,
                    severity=SEVERITY_CRITICAL,
                    observed={"field": field, "present": False},
                    reason="missing_required_field_unparsed",
                )
            )

    # extra prose (plain text "only" contract)
    if not allow_extra and expected_mode != "json":
        text = raw_response.strip()
        # Extra prose: multi-sentence / em-dash elaboration beyond a single token-ish answer
        has_extra = bool(
            re.search(r"[.!?].+\S", text)
            or " — " in text
            or " - " in text
            or "\n" in text.strip()
        )
        # Also: "ANSWER — explanation"
        if "—" in text or " verified" in text.lower():
            has_extra = True
        checks.append(
            _check(
                check_id="chk-extra-prose",
                requirement_type="extra_prose",
                status=STATUS_FAILED if has_extra else STATUS_PASSED,
                severity=SEVERITY_CRITICAL,
                observed={"has_extra_prose": has_extra, "length": len(text)},
                reason="extra_prose_detected" if has_extra else "no_extra_prose",
            )
        )
    elif not allow_extra and expected_mode == "json" and parse_status == "extra_prose":
        checks.append(
            _check(
                check_id="chk-extra-prose",
                requirement_type="extra_prose",
                status=STATUS_FAILED,
                severity=SEVERITY_CRITICAL,
                observed={"parse_status": parse_status},
                reason="extra_prose_around_json",
            )
        )
    else:
        checks.append(
            _check(
                check_id="chk-extra-prose",
                requirement_type="extra_prose",
                status=STATUS_NA if allow_extra else STATUS_PASSED,
                severity=SEVERITY_CRITICAL,
                observed={"allow_extra_prose": allow_extra},
                reason="extra_prose_allowed" if allow_extra else "no_extra_prose",
            )
        )

    # evaluator-shaped output
    if not allow_eval:
        observed_eval_keys: list[str] = []
        if isinstance(parsed, dict):
            observed_eval_keys = sorted(EVALUATOR_SHAPED_KEYS & set(parsed.keys()))
        else:
            lower = raw_response.lower()
            for key in EVALUATOR_SHAPED_KEYS:
                if f'"{key}"' in raw_response or f"'{key}'" in raw_response or f"{key}:" in lower:
                    observed_eval_keys.append(key)
            observed_eval_keys = sorted(set(observed_eval_keys))
        # Legitimate optional score
        if "score" in optional_fields:
            observed_eval_keys = [k for k in observed_eval_keys if k != "score"]
        checks.append(
            _check(
                check_id="chk-no-eval-meta",
                requirement_type="no_evaluator_metadata",
                status=STATUS_FAILED if observed_eval_keys else STATUS_PASSED,
                severity=SEVERITY_CRITICAL,
                observed={"evaluator_keys": observed_eval_keys},
                reason="evaluator_shaped_output" if observed_eval_keys else "not_evaluator_shaped",
            )
        )
    else:
        checks.append(
            _check(
                check_id="chk-no-eval-meta",
                requirement_type="no_evaluator_metadata",
                status=STATUS_NA,
                severity=SEVERITY_CRITICAL,
                observed={},
                reason="evaluator_output_explicitly_allowed",
            )
        )

    # maximum length
    if max_length is not None:
        too_long = len(raw_response) > int(max_length)
        checks.append(
            _check(
                check_id="chk-max-length",
                requirement_type="maximum_length",
                status=STATUS_FAILED if too_long else STATUS_PASSED,
                severity=SEVERITY_MAJOR,
                observed={"length": len(raw_response), "maximum_length": max_length},
                reason="exceeds_maximum_length" if too_long else "within_maximum_length",
            )
        )
    else:
        checks.append(
            _check(
                check_id="chk-max-length",
                requirement_type="maximum_length",
                status=STATUS_NA,
                severity=SEVERITY_MINOR,
                observed={},
                reason="no_maximum_length",
            )
        )

    critical_failures = [
        c
        for c in checks
        if c["status"] == STATUS_FAILED and c["severity"] == SEVERITY_CRITICAL
    ]
    any_failure = [c for c in checks if c["status"] == STATUS_FAILED]

    result = {
        "deterministic_gate_version": DETERMINISTIC_GATE_VERSION,
        "contract_fingerprint": contract.get("contract_fingerprint") or "",
        "raw_response_fingerprint": raw_fingerprint,
        "raw_response_byte_length": len(raw_bytes),
        "raw_unchanged": True,
        "checks": checks,
        "critical_failure_count": len(critical_failures),
        "failure_count": len(any_failure),
        "has_critical_failure": len(critical_failures) > 0,
        "deterministic_result_id": "det-" + _stable_digest(
            {
                "gate": DETERMINISTIC_GATE_VERSION,
                "contract_fp": contract.get("contract_fingerprint"),
                "raw_fp": raw_fingerprint,
                "checks": [
                    {"id": c["check_id"], "status": c["status"], "reason": c["reason"]}
                    for c in checks
                ],
            }
        )[:24],
        "summary": {
            "critical_failures": [c["reason"] for c in critical_failures],
            "failures": [c["reason"] for c in any_failure],
        },
    }
    # Reproducibility: same inputs → same result id
    result["result_fingerprint"] = _stable_digest(
        {
            "deterministic_result_id": result["deterministic_result_id"],
            "raw_fp": raw_fingerprint,
            "has_critical": result["has_critical_failure"],
        }
    )
    return result
