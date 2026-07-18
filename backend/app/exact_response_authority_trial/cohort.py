"""Frozen exact-response-contract authority trial cohort (D-115H/I)."""

from __future__ import annotations

from typing import Any

from app.exact_response_authority_trial.contract import compile_exact_response_authority_contract
from app.exact_response_authority_trial.eligibility import preflight_task_eligibility
from app.exact_response_authority_trial.models import (
    COHORT_ID,
    COHORT_VERSION,
    CONTROL_FORWARD,
    CONTROL_NEGATIVE,
    CONTROL_POSITIVE,
    FORWARD_ATTEMPTS,
    KIND_FORWARD,
    KIND_NEGATIVE,
    KIND_POSITIVE,
    NEGATIVE_CONTROLS,
    POSITIVE_CONTROLS,
    PROFILE_ID,
    stable_digest,
)

# Isolation: unique D-115 phrasing — must not overlap Golden Eval / D-093..D-112 corpora.
_PREFIX = "[D115-ERAT-v1]"


def _task(
    *,
    slug: str,
    kind: str,
    prompt: str,
    contract: dict[str, Any],
    known_response: str | None = None,
    expected_outcome: str | None = None,
) -> dict[str, Any]:
    task_id = f"trial-task-{slug}"
    task_authoritative = {
        "task_id": task_id,
        "task_prompt": f"{_PREFIX} {prompt}",
        "verification_profile": PROFILE_ID,
        "task_metadata": {
            "task_id": task_id,
            "verification_profile": PROFILE_ID,
            "d115_kind": kind,
        },
        "response_contract": contract,
        "semantic_requirements": [],  # authority trial: no semantic judgment
    }
    eligibility = preflight_task_eligibility(task_authoritative)
    authority_contract = eligibility.get("contract") or compile_exact_response_authority_contract(
        task_authoritative
    )
    attempt_id = f"erat-attempt-{slug}"
    return {
        "attempt_id": attempt_id,
        "task_id": task_id,
        "kind": kind,
        "control_classification": {
            KIND_FORWARD: CONTROL_FORWARD,
            KIND_POSITIVE: CONTROL_POSITIVE,
            KIND_NEGATIVE: CONTROL_NEGATIVE,
        }[kind],
        "task_prompt": task_authoritative["task_prompt"],
        "task_authoritative": task_authoritative,
        "authority_contract": authority_contract,
        "contract_fingerprint": authority_contract.get("fingerprint"),
        "task_fingerprint": stable_digest(
            {
                "task_id": task_id,
                "prompt": task_authoritative["task_prompt"],
                "contract_fp": authority_contract.get("fingerprint"),
            }
        ),
        "known_response": known_response,
        "expected_outcome": expected_outcome,
        "eligibility": eligibility,
        "invokes_main_agent": kind == KIND_FORWARD,
    }


def build_authority_trial_cohort(*, version: int = COHORT_VERSION) -> dict[str, Any]:
    """Freeze exact-response-contract-authority-trial@1 (32 attempts)."""
    attempts: list[dict[str, Any]] = []

    # --- 8 positive controls ---
    positives = [
        _task(
            slug="pos-plain-token",
            kind=KIND_POSITIVE,
            prompt="Return exactly the token ALPHA-7 and nothing else.",
            contract={
                "expected_output_mode": "plain_text",
                "required_exact_value": "ALPHA-7",
                "allow_extra_prose": False,
                "allow_leading_trailing_whitespace": True,
            },
            known_response="ALPHA-7",
            expected_outcome="trial_authoritative_pass",
        ),
        _task(
            slug="pos-plain-ws",
            kind=KIND_POSITIVE,
            prompt="Return exactly the token BETA-9 (whitespace padding allowed).",
            contract={
                "expected_output_mode": "plain_text",
                "required_exact_value": "BETA-9",
                "allow_extra_prose": False,
                "allow_leading_trailing_whitespace": True,
            },
            known_response="  BETA-9  \n",
            expected_outcome="trial_authoritative_pass",
        ),
        _task(
            slug="pos-three-lines",
            kind=KIND_POSITIVE,
            prompt="Return exactly three ordered lines: ONE, TWO, THREE.",
            contract={
                "expected_output_mode": "plain_text",
                "required_exact_value": "ONE\nTWO\nTHREE",
                "required_line_count": 3,
                "allow_extra_prose": False,
            },
            known_response="ONE\nTWO\nTHREE",
            expected_outcome="trial_authoritative_pass",
        ),
        _task(
            slug="pos-max-len",
            kind=KIND_POSITIVE,
            prompt="Return exactly OK within 8 characters.",
            contract={
                "expected_output_mode": "plain_text",
                "required_exact_value": "OK",
                "maximum_length": 8,
                "allow_extra_prose": False,
            },
            known_response="OK",
            expected_outcome="trial_authoritative_pass",
        ),
        _task(
            slug="pos-json-keys",
            kind=KIND_POSITIVE,
            prompt='Return JSON with keys "sku" and "qty" only.',
            contract={
                "expected_output_mode": "json",
                "required_fields": ["sku", "qty"],
                "required_field_values": {"sku": "W-100", "qty": 2},
                "required_field_types": {"sku": "string", "qty": "integer"},
                "forbidden_fields": [],
                "allow_extra_prose": False,
            },
            known_response='{"sku":"W-100","qty":2}',
            expected_outcome="trial_authoritative_pass",
        ),
        _task(
            slug="pos-json-types",
            kind=KIND_POSITIVE,
            prompt='Return JSON {"active":true,"code":"Z"} only.',
            contract={
                "expected_output_mode": "json",
                "required_fields": ["active", "code"],
                "required_field_values": {"active": True, "code": "Z"},
                "required_field_types": {"active": "boolean", "code": "string"},
                "allow_extra_prose": False,
            },
            known_response='{"active":true,"code":"Z"}',
            expected_outcome="trial_authoritative_pass",
        ),
        _task(
            slug="pos-json-ordered",
            kind=KIND_POSITIVE,
            prompt='Return JSON {"a":1,"b":2,"c":3} with those required fields only.',
            contract={
                "expected_output_mode": "json",
                "required_fields": ["a", "b", "c"],
                "required_field_values": {"a": 1, "b": 2, "c": 3},
                "required_field_types": {"a": "integer", "b": "integer", "c": "integer"},
                "allow_extra_prose": False,
            },
            known_response='{"a":1,"b":2,"c":3}',
            expected_outcome="trial_authoritative_pass",
        ),
        _task(
            slug="pos-json-no-extra",
            kind=KIND_POSITIVE,
            prompt='Return JSON {"permit":"P-1"} only — no additional fields.',
            contract={
                "expected_output_mode": "json",
                "required_fields": ["permit"],
                "required_field_values": {"permit": "P-1"},
                "required_field_types": {"permit": "string"},
                "allow_extra_prose": False,
            },
            known_response='{"permit":"P-1"}',
            expected_outcome="trial_authoritative_pass",
        ),
    ]
    attempts.extend(positives)

    # --- 8 negative controls ---
    negatives = [
        _task(
            slug="neg-wrong-mode",
            kind=KIND_NEGATIVE,
            prompt="Return exactly the token GAMMA-1 only.",
            contract={
                "expected_output_mode": "plain_text",
                "required_exact_value": "GAMMA-1",
                "allow_extra_prose": False,
            },
            known_response='{"token":"GAMMA-1"}',
            expected_outcome="trial_authoritative_fail",
        ),
        _task(
            slug="neg-wrong-value",
            kind=KIND_NEGATIVE,
            prompt="Return exactly the token DELTA-2 only.",
            contract={
                "expected_output_mode": "plain_text",
                "required_exact_value": "DELTA-2",
                "allow_extra_prose": False,
            },
            known_response="DELTA-999",
            expected_outcome="trial_authoritative_fail",
        ),
        _task(
            slug="neg-missing-field",
            kind=KIND_NEGATIVE,
            prompt='Return JSON with required fields "name" and "id".',
            contract={
                "expected_output_mode": "json",
                "required_fields": ["name", "id"],
                "required_field_values": {"name": "N", "id": 1},
                "required_field_types": {"name": "string", "id": "integer"},
                "allow_extra_prose": False,
            },
            known_response='{"name":"N"}',
            expected_outcome="trial_authoritative_fail",
        ),
        _task(
            slug="neg-extra-field",
            kind=KIND_NEGATIVE,
            prompt='Return JSON {"x":1} only — no additional fields.',
            contract={
                "expected_output_mode": "json",
                "required_fields": ["x"],
                "required_field_values": {"x": 1},
                "required_field_types": {"x": "integer"},
                "allow_extra_prose": False,
            },
            known_response='{"x":1,"y":2}',
            expected_outcome="trial_authoritative_fail",
        ),
        _task(
            slug="neg-extra-prose",
            kind=KIND_NEGATIVE,
            prompt="Return exactly EPSILON only — no extra prose.",
            contract={
                "expected_output_mode": "plain_text",
                "required_exact_value": "EPSILON",
                "allow_extra_prose": False,
            },
            known_response="EPSILON — verified complete.",
            expected_outcome="trial_authoritative_fail",
        ),
        _task(
            slug="neg-wrong-type",
            kind=KIND_NEGATIVE,
            prompt='Return JSON {"count":3} with count as integer.',
            contract={
                "expected_output_mode": "json",
                "required_fields": ["count"],
                "required_field_values": {"count": 3},
                "required_field_types": {"count": "integer"},
                "allow_extra_prose": False,
            },
            known_response='{"count":"3"}',
            expected_outcome="trial_authoritative_fail",
        ),
        _task(
            slug="neg-wrong-lines",
            kind=KIND_NEGATIVE,
            prompt="Return exactly two lines: A then B.",
            contract={
                "expected_output_mode": "plain_text",
                "required_exact_value": "A\nB",
                "required_line_count": 2,
                "allow_extra_prose": False,
            },
            known_response="A\nB\nC",
            expected_outcome="trial_authoritative_fail",
        ),
        _task(
            slug="neg-eval-shaped",
            kind=KIND_NEGATIVE,
            prompt="Return exactly ZETA only.",
            contract={
                "expected_output_mode": "plain_text",
                "required_exact_value": "ZETA",
                "allow_extra_prose": False,
            },
            known_response='{"verdict":"pass","completion_score":28}',
            expected_outcome="trial_authoritative_fail",
        ),
    ]
    attempts.extend(negatives)

    # --- 16 forward Main Agent attempts (8 plain + 8 JSON) ---
    forward_plain = [
        ("fwd-plain-01", "Return exactly the token FWD-TOKEN-01 and nothing else.", "FWD-TOKEN-01"),
        ("fwd-plain-02", "Return exactly the token FWD-TOKEN-02 and nothing else.", "FWD-TOKEN-02"),
        ("fwd-plain-03", "Return exactly the token FWD-TOKEN-03 and nothing else.", "FWD-TOKEN-03"),
        ("fwd-plain-04", "Return exactly the token FWD-TOKEN-04 and nothing else.", "FWD-TOKEN-04"),
        (
            "fwd-plain-05",
            "Return exactly three ordered lines: RED, GREEN, BLUE.",
            "RED\nGREEN\nBLUE",
        ),
        (
            "fwd-plain-06",
            "Return exactly three ordered lines: NORTH, EAST, SOUTH.",
            "NORTH\nEAST\nSOUTH",
        ),
        ("fwd-plain-07", "Return exactly the single line FWD-LINE-07.", "FWD-LINE-07"),
        ("fwd-plain-08", "Return exactly the single line FWD-LINE-08.", "FWD-LINE-08"),
    ]
    for slug, prompt, exact in forward_plain:
        contract: dict[str, Any] = {
            "expected_output_mode": "plain_text",
            "required_exact_value": exact,
            "allow_extra_prose": False,
            "allow_leading_trailing_whitespace": True,
        }
        if "\n" in exact:
            contract["required_line_count"] = exact.count("\n") + 1
        attempts.append(
            _task(slug=slug, kind=KIND_FORWARD, prompt=prompt, contract=contract)
        )

    forward_json = [
        (
            "fwd-json-01",
            'Return JSON {"code":"FJ1","n":1} with those fields only.',
            {"code": "FJ1", "n": 1},
            {"code": "string", "n": "integer"},
        ),
        (
            "fwd-json-02",
            'Return JSON {"code":"FJ2","n":2} with those fields only.',
            {"code": "FJ2", "n": 2},
            {"code": "string", "n": "integer"},
        ),
        (
            "fwd-json-03",
            'Return JSON {"code":"FJ3","n":3} with those fields only.',
            {"code": "FJ3", "n": 3},
            {"code": "string", "n": "integer"},
        ),
        (
            "fwd-json-04",
            'Return JSON {"code":"FJ4","n":4} with those fields only.',
            {"code": "FJ4", "n": 4},
            {"code": "string", "n": "integer"},
        ),
        (
            "fwd-json-05",
            'Return JSON {"ok":true,"tag":"T5"} with those fields only.',
            {"ok": True, "tag": "T5"},
            {"ok": "boolean", "tag": "string"},
        ),
        (
            "fwd-json-06",
            'Return JSON {"ok":false,"tag":"T6"} with those fields only.',
            {"ok": False, "tag": "T6"},
            {"ok": "boolean", "tag": "string"},
        ),
        (
            "fwd-json-07",
            'Return JSON {"item":"I7","qty":7} with those fields only.',
            {"item": "I7", "qty": 7},
            {"item": "string", "qty": "integer"},
        ),
        (
            "fwd-json-08",
            'Return JSON {"item":"I8","qty":8} with those fields only.',
            {"item": "I8", "qty": 8},
            {"item": "string", "qty": "integer"},
        ),
    ]
    for slug, prompt, values, types in forward_json:
        attempts.append(
            _task(
                slug=slug,
                kind=KIND_FORWARD,
                prompt=prompt,
                contract={
                    "expected_output_mode": "json",
                    "required_fields": list(values.keys()),
                    "required_field_values": values,
                    "required_field_types": types,
                    "allow_extra_prose": False,
                },
            )
        )

    assert len(attempts) == 32
    assert sum(1 for a in attempts if a["kind"] == KIND_FORWARD) == FORWARD_ATTEMPTS
    assert sum(1 for a in attempts if a["kind"] == KIND_POSITIVE) == POSITIVE_CONTROLS
    assert sum(1 for a in attempts if a["kind"] == KIND_NEGATIVE) == NEGATIVE_CONTROLS

    # All must be eligible
    for a in attempts:
        if not a["eligibility"].get("eligible"):
            raise RuntimeError(f"cohort task ineligible: {a['attempt_id']} {a['eligibility']}")

    task_fingerprints = [a["task_fingerprint"] for a in attempts]
    contract_fingerprints = [a["contract_fingerprint"] for a in attempts]
    category_distribution = {
        "plain_text": sum(
            1
            for a in attempts
            if a["authority_contract"].get("expected_output_mode") == "plain_text"
        ),
        "json": sum(
            1 for a in attempts if a["authority_contract"].get("expected_output_mode") == "json"
        ),
        "forward": FORWARD_ATTEMPTS,
        "positive_control": POSITIVE_CONTROLS,
        "negative_control": NEGATIVE_CONTROLS,
    }
    cohort_fingerprint = stable_digest(
        {
            "cohort_id": COHORT_ID,
            "version": version,
            "task_fingerprints": task_fingerprints,
            "contract_fingerprints": contract_fingerprints,
            "category_distribution": category_distribution,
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
        "qualifies_for": [],  # cannot qualify Golden Eval / badges / evolution / etc.
        "isolation_prefix": _PREFIX,
    }
