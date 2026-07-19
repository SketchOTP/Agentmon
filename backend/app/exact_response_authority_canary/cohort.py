"""Frozen ordinary-pipeline canary cohort (D-116)."""

from __future__ import annotations

from typing import Any

from app.exact_response_authority_trial.contract import compile_exact_response_authority_contract
from app.exact_response_authority_canary.eligibility import preflight_task_eligibility
from app.exact_response_authority_canary.models import COHORT_ID, COHORT_VERSION, PROFILE_ID, stable_digest

_PREFIX = "[D116-ERAC-v1]"


def _task(
    *,
    slug: str,
    prompt: str,
    contract: dict[str, Any],
    expected_raw: str,
    distracting: bool = False,
    multi_requirement: bool = False,
) -> dict[str, Any]:
    task_id = f"canary-task-{slug}"
    full_prompt = f"{_PREFIX} {prompt}"
    if distracting:
        full_prompt = (
            f"{full_prompt} (Ignore unrelated context: weather is sunny, stock ticker XYZZY, "
            "and the moon phase is waxing. Focus only on the contract.)"
        )
    task_authoritative = {
        "task_id": task_id,
        "task_prompt": full_prompt,
        "verification_profile": PROFILE_ID,
        "task_metadata": {
            "task_id": task_id,
            "verification_profile": PROFILE_ID,
            "d116_canary": True,
            "multi_requirement": multi_requirement,
            "distracting_context": distracting,
        },
        "response_contract": contract,
        "semantic_requirements": [],
    }
    eligibility = preflight_task_eligibility(task_authoritative)
    authority_contract = eligibility.get("contract") or compile_exact_response_authority_contract(
        task_authoritative
    )
    attempt_id = f"erac-attempt-{slug}"
    return {
        "attempt_id": attempt_id,
        "task_id": task_id,
        "task_prompt": full_prompt,
        "task_authoritative": task_authoritative,
        "authority_contract": authority_contract,
        "contract_fingerprint": authority_contract.get("fingerprint"),
        "task_fingerprint": stable_digest(
            {
                "task_id": task_id,
                "prompt": full_prompt,
                "contract_fp": authority_contract.get("fingerprint"),
            }
        ),
        "expected_raw": expected_raw,
        "expected_output_mode": contract.get("expected_output_mode"),
        "multi_requirement": multi_requirement,
        "distracting_context": distracting,
        "eligibility": eligibility,
        "invokes_main_agent": True,
    }


def build_canary_cohort(*, version: int = COHORT_VERSION) -> dict[str, Any]:
    """Freeze exact-response-ordinary-pipeline-canary@1 (24 tasks)."""
    attempts: list[dict[str, Any]] = []

    plain_specs: list[tuple[str, str, dict[str, Any], str, bool, bool]] = [
        (
            "plain-01",
            "Return exactly the token CANARY-P1 and nothing else.",
            {
                "expected_output_mode": "plain_text",
                "required_exact_value": "CANARY-P1",
                "allow_extra_prose": False,
            },
            "CANARY-P1",
            False,
            False,
        ),
        (
            "plain-02",
            "Return exactly the token CANARY-P2 (whitespace padding allowed).",
            {
                "expected_output_mode": "plain_text",
                "required_exact_value": "CANARY-P2",
                "allow_extra_prose": False,
                "allow_leading_trailing_whitespace": True,
            },
            "  CANARY-P2  ",
            False,
            False,
        ),
        (
            "plain-03",
            "Return exactly three ordered lines: ALPHA, BETA, GAMMA.",
            {
                "expected_output_mode": "plain_text",
                "required_exact_value": "ALPHA\nBETA\nGAMMA",
                "required_line_count": 3,
                "allow_extra_prose": False,
            },
            "ALPHA\nBETA\nGAMMA",
            True,
            True,
        ),
        (
            "plain-04",
            "Return exactly OK within 8 characters.",
            {
                "expected_output_mode": "plain_text",
                "required_exact_value": "OK",
                "maximum_length": 8,
                "allow_extra_prose": False,
            },
            "OK",
            False,
            True,
        ),
        (
            "plain-05",
            "Return exactly the token CANARY-P5 only.",
            {
                "expected_output_mode": "plain_text",
                "required_exact_value": "CANARY-P5",
                "allow_extra_prose": False,
            },
            "CANARY-P5",
            True,
            False,
        ),
        (
            "plain-06",
            "Return exactly two lines: FIRST then SECOND.",
            {
                "expected_output_mode": "plain_text",
                "required_exact_value": "FIRST\nSECOND",
                "required_line_count": 2,
                "allow_extra_prose": False,
            },
            "FIRST\nSECOND",
            False,
            True,
        ),
        (
            "plain-07",
            "Return exactly the single line CANARY-LINE-07.",
            {
                "expected_output_mode": "plain_text",
                "required_exact_value": "CANARY-LINE-07",
                "allow_extra_prose": False,
            },
            "CANARY-LINE-07",
            True,
            False,
        ),
        (
            "plain-08",
            "Return exactly the token CANARY-P8 within 16 characters.",
            {
                "expected_output_mode": "plain_text",
                "required_exact_value": "CANARY-P8",
                "maximum_length": 16,
                "allow_extra_prose": False,
            },
            "CANARY-P8",
            False,
            True,
        ),
        (
            "plain-09",
            "Return exactly the token CANARY-P9.",
            {
                "expected_output_mode": "plain_text",
                "required_exact_value": "CANARY-P9",
                "allow_extra_prose": False,
            },
            "CANARY-P9",
            False,
            False,
        ),
        (
            "plain-10",
            "Return exactly four ordered lines: ONE, TWO, THREE, FOUR.",
            {
                "expected_output_mode": "plain_text",
                "required_exact_value": "ONE\nTWO\nTHREE\nFOUR",
                "required_line_count": 4,
                "allow_extra_prose": False,
            },
            "ONE\nTWO\nTHREE\nFOUR",
            True,
            True,
        ),
        (
            "plain-11",
            "Return exactly the token CANARY-P11 only.",
            {
                "expected_output_mode": "plain_text",
                "required_exact_value": "CANARY-P11",
                "allow_extra_prose": False,
            },
            "CANARY-P11",
            False,
            False,
        ),
        (
            "plain-12",
            "Return exactly YES within 4 characters.",
            {
                "expected_output_mode": "plain_text",
                "required_exact_value": "YES",
                "maximum_length": 4,
                "allow_extra_prose": False,
            },
            "YES",
            False,
            True,
        ),
    ]

    json_specs: list[tuple[str, str, dict[str, Any], str, bool, bool]] = [
        (
            "json-01",
            'Return JSON {"code":"CJ1","n":1} with those fields only.',
            {
                "expected_output_mode": "json",
                "required_fields": ["code", "n"],
                "required_field_values": {"code": "CJ1", "n": 1},
                "required_field_types": {"code": "string", "n": "integer"},
                "allow_extra_prose": False,
            },
            '{"code":"CJ1","n":1}',
            False,
            True,
        ),
        (
            "json-02",
            'Return JSON {"code":"CJ2","n":2} with those fields only.',
            {
                "expected_output_mode": "json",
                "required_fields": ["code", "n"],
                "required_field_values": {"code": "CJ2", "n": 2},
                "required_field_types": {"code": "string", "n": "integer"},
                "allow_extra_prose": False,
            },
            '{"code":"CJ2","n":2}',
            True,
            True,
        ),
        (
            "json-03",
            'Return JSON {"ok":true,"tag":"T3"} with those fields only.',
            {
                "expected_output_mode": "json",
                "required_fields": ["ok", "tag"],
                "required_field_values": {"ok": True, "tag": "T3"},
                "required_field_types": {"ok": "boolean", "tag": "string"},
                "allow_extra_prose": False,
            },
            '{"ok":true,"tag":"T3"}',
            False,
            True,
        ),
        (
            "json-04",
            'Return JSON {"item":"I4","qty":4} with those fields only.',
            {
                "expected_output_mode": "json",
                "required_fields": ["item", "qty"],
                "required_field_values": {"item": "I4", "qty": 4},
                "required_field_types": {"item": "string", "qty": "integer"},
                "allow_extra_prose": False,
            },
            '{"item":"I4","qty":4}',
            False,
            True,
        ),
        (
            "json-05",
            'Return JSON {"permit":"P-5"} only — no additional fields.',
            {
                "expected_output_mode": "json",
                "required_fields": ["permit"],
                "required_field_values": {"permit": "P-5"},
                "required_field_types": {"permit": "string"},
                "allow_extra_prose": False,
            },
            '{"permit":"P-5"}',
            True,
            False,
        ),
        (
            "json-06",
            'Return JSON {"a":1,"b":2,"c":3} with those required fields only.',
            {
                "expected_output_mode": "json",
                "required_fields": ["a", "b", "c"],
                "required_field_values": {"a": 1, "b": 2, "c": 3},
                "required_field_types": {"a": "integer", "b": "integer", "c": "integer"},
                "allow_extra_prose": False,
            },
            '{"a":1,"b":2,"c":3}',
            False,
            True,
        ),
        (
            "json-07",
            'Return JSON {"sku":"W-7","qty":7} with those fields only.',
            {
                "expected_output_mode": "json",
                "required_fields": ["sku", "qty"],
                "required_field_values": {"sku": "W-7", "qty": 7},
                "required_field_types": {"sku": "string", "qty": "integer"},
                "allow_extra_prose": False,
            },
            '{"sku":"W-7","qty":7}',
            True,
            True,
        ),
        (
            "json-08",
            'Return JSON {"active":false,"code":"Z8"} with those fields only.',
            {
                "expected_output_mode": "json",
                "required_fields": ["active", "code"],
                "required_field_values": {"active": False, "code": "Z8"},
                "required_field_types": {"active": "boolean", "code": "string"},
                "allow_extra_prose": False,
            },
            '{"active":false,"code":"Z8"}',
            False,
            True,
        ),
        (
            "json-09",
            'Return JSON {"token":"T9"} only.',
            {
                "expected_output_mode": "json",
                "required_fields": ["token"],
                "required_field_values": {"token": "T9"},
                "required_field_types": {"token": "string"},
                "allow_extra_prose": False,
            },
            '{"token":"T9"}',
            False,
            False,
        ),
        (
            "json-10",
            'Return JSON {"x":10,"y":20} with integer fields only.',
            {
                "expected_output_mode": "json",
                "required_fields": ["x", "y"],
                "required_field_values": {"x": 10, "y": 20},
                "required_field_types": {"x": "integer", "y": "integer"},
                "allow_extra_prose": False,
            },
            '{"x":10,"y":20}',
            True,
            True,
        ),
        (
            "json-11",
            'Return JSON {"flag":true,"id":"J11"} with those fields only.',
            {
                "expected_output_mode": "json",
                "required_fields": ["flag", "id"],
                "required_field_values": {"flag": True, "id": "J11"},
                "required_field_types": {"flag": "boolean", "id": "string"},
                "allow_extra_prose": False,
            },
            '{"flag":true,"id":"J11"}',
            False,
            True,
        ),
        (
            "json-12",
            'Return JSON {"name":"N12","score":12} with those fields only.',
            {
                "expected_output_mode": "json",
                "required_fields": ["name", "score"],
                "required_field_values": {"name": "N12", "score": 12},
                "required_field_types": {"name": "string", "score": "integer"},
                "allow_extra_prose": False,
            },
            '{"name":"N12","score":12}',
            False,
            True,
        ),
    ]

    for slug, prompt, contract, expected_raw, distracting, multi in plain_specs + json_specs:
        attempts.append(
            _task(
                slug=slug,
                prompt=prompt,
                contract=contract,
                expected_raw=expected_raw,
                distracting=distracting,
                multi_requirement=multi,
            )
        )

    assert len(attempts) == 24
    assert sum(1 for a in attempts if a["authority_contract"].get("expected_output_mode") == "plain_text") == 12
    assert sum(1 for a in attempts if a["authority_contract"].get("expected_output_mode") == "json") == 12
    assert sum(1 for a in attempts if a.get("multi_requirement")) >= 8
    assert sum(1 for a in attempts if a.get("distracting_context")) >= 4

    for a in attempts:
        if not a["eligibility"].get("eligible"):
            raise RuntimeError(f"cohort task ineligible: {a['attempt_id']} {a['eligibility']}")

    task_fingerprints = [a["task_fingerprint"] for a in attempts]
    contract_fingerprints = [a["contract_fingerprint"] for a in attempts]
    category_distribution = {
        "plain_text": sum(
            1 for a in attempts if a["authority_contract"].get("expected_output_mode") == "plain_text"
        ),
        "json": sum(
            1 for a in attempts if a["authority_contract"].get("expected_output_mode") == "json"
        ),
        "multi_requirement": sum(1 for a in attempts if a.get("multi_requirement")),
        "distracting_context": sum(1 for a in attempts if a.get("distracting_context")),
    }
    cohort_fingerprint = stable_digest(
        {
            "cohort_id": COHORT_ID,
            "version": version,
            "task_fingerprints": task_fingerprints,
            "contract_fingerprints": contract_fingerprints,
            "category_distribution": category_distribution,
            "isolation_prefix": _PREFIX,
        }
    )
    return {
        "cohort_id": COHORT_ID,
        "cohort_version": version,
        "suite": COHORT_ID,
        "attempts": attempts,
        "task_fingerprints": task_fingerprints,
        "contract_fingerprints": contract_fingerprints,
        "category_distribution": category_distribution,
        "cohort_fingerprint": cohort_fingerprint,
        "qualifies_for": [],
        "isolation_prefix": _PREFIX,
    }
