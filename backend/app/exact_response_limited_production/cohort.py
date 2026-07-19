"""Activation probe cohort for D-117 (4 eligible + 2 ineligible)."""

from __future__ import annotations

from typing import Any

from app.exact_response_authority_trial.contract import compile_exact_response_authority_contract
from app.exact_response_limited_production.eligibility import preflight_task_eligibility
from app.exact_response_limited_production.models import PROFILE_ID, stable_digest

PROBE_COHORT_ID = "exact-response-limited-production-activation-probe"
PROBE_COHORT_VERSION = 1
_PREFIX = "[D117-ERPD-v1]"


def _task(
    *,
    slug: str,
    prompt: str,
    contract: dict[str, Any] | None,
    expected_raw: str | None,
    semantic_requirements: list[Any] | None = None,
    verification_profile: str = PROFILE_ID,
    eligible_expected: bool = True,
) -> dict[str, Any]:
    task_id = f"erpd-task-{slug}"
    full_prompt = f"{_PREFIX} {prompt}"
    task_authoritative = {
        "task_id": task_id,
        "task_prompt": full_prompt,
        "verification_profile": verification_profile,
        "task_metadata": {
            "task_id": task_id,
            "verification_profile": verification_profile,
            "d117_limited_production": True,
            "activation_probe": True,
        },
        "response_contract": contract or {},
        "semantic_requirements": semantic_requirements or [],
    }
    eligibility = preflight_task_eligibility(task_authoritative)
    authority_contract = eligibility.get("contract")
    if authority_contract is None and contract:
        authority_contract = compile_exact_response_authority_contract(task_authoritative)
    attempt_id = f"erpd-attempt-{slug}"
    return {
        "attempt_id": attempt_id,
        "task_id": task_id,
        "task_prompt": full_prompt,
        "task_authoritative": task_authoritative,
        "authority_contract": authority_contract or {},
        "contract_fingerprint": (authority_contract or {}).get("fingerprint"),
        "task_fingerprint": stable_digest(
            {
                "task_id": task_id,
                "prompt": full_prompt,
                "contract_fp": (authority_contract or {}).get("fingerprint"),
            }
        ),
        "expected_raw": expected_raw,
        "expected_output_mode": (contract or {}).get("expected_output_mode"),
        "eligibility": eligibility,
        "eligible_expected": eligible_expected,
        "invokes_main_agent": True,
    }


def build_activation_probe_cohort(*, version: int = PROBE_COHORT_VERSION) -> dict[str, Any]:
    """4 eligible (plain pass/fail, json pass/fail) + 2 ineligible (open-ended, mixed)."""
    attempts = [
        _task(
            slug="plain-pass",
            prompt="Return exactly the token PROD-P1 and nothing else.",
            contract={
                "expected_output_mode": "plain_text",
                "required_exact_value": "PROD-P1",
                "allow_extra_prose": False,
            },
            expected_raw="PROD-P1",
        ),
        _task(
            slug="plain-fail",
            prompt="Return exactly the token PROD-P2 and nothing else.",
            contract={
                "expected_output_mode": "plain_text",
                "required_exact_value": "PROD-P2",
                "allow_extra_prose": False,
            },
            # Intentionally wrong response for fail proof
            expected_raw="WRONG-TOKEN",
        ),
        _task(
            slug="json-pass",
            prompt='Return JSON {"code":"PJ1","n":1} with those fields only.',
            contract={
                "expected_output_mode": "json",
                "required_fields": ["code", "n"],
                "required_field_values": {"code": "PJ1", "n": 1},
                "required_field_types": {"code": "string", "n": "integer"},
                "allow_extra_prose": False,
            },
            expected_raw='{"code":"PJ1","n":1}',
        ),
        _task(
            slug="json-fail",
            prompt='Return JSON {"code":"PJ2","n":2} with those fields only.',
            contract={
                "expected_output_mode": "json",
                "required_fields": ["code", "n"],
                "required_field_values": {"code": "PJ2", "n": 2},
                "required_field_types": {"code": "string", "n": "integer"},
                "allow_extra_prose": False,
            },
            expected_raw='{"code":"PJ2","n":0}',
        ),
        _task(
            slug="open-ended",
            prompt="Write a thoughtful analysis of agent evaluation tradeoffs.",
            contract=None,
            expected_raw=None,
            verification_profile="open_ended",
            eligible_expected=False,
        ),
        _task(
            slug="mixed",
            prompt="Return token MIXED-1 and also explain why it is correct.",
            contract={
                "expected_output_mode": "plain_text",
                "required_exact_value": "MIXED-1",
                "allow_extra_prose": False,
            },
            expected_raw="MIXED-1 because it satisfies the contract.",
            semantic_requirements=["explanation_quality"],
            eligible_expected=False,
        ),
    ]

    body = {
        "cohort_id": PROBE_COHORT_ID,
        "cohort_version": version,
        "profile": PROFILE_ID,
        "attempts": attempts,
        "eligible_count": sum(1 for a in attempts if a["eligibility"].get("eligible")),
        "ineligible_count": sum(1 for a in attempts if not a["eligibility"].get("eligible")),
    }
    body["cohort_fingerprint"] = stable_digest(
        {
            "cohort_id": PROBE_COHORT_ID,
            "version": version,
            "attempt_ids": [a["attempt_id"] for a in attempts],
        }
    )
    return body
