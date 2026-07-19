"""Deployment sample classification and ledger rows (D-117C-B/C/L)."""

from __future__ import annotations

from typing import Any

from app.exact_response_limited_production.models import (
    PROFILE_ID,
    SAMPLE_ADMINISTRATIVE,
    SAMPLE_AUTOMATED_TEST,
    SAMPLE_CONTROLLED_LIVE_PROBE,
    SAMPLE_FIXTURE,
    SAMPLE_IDEMPOTENT_REPLAY,
    SAMPLE_INELIGIBLE_TASK,
    SAMPLE_INVALID_ATTEMPT,
    SAMPLE_NATURAL_PRODUCTION,
    SAMPLE_STUB_ACTIVATION_PROBE,
    THRESHOLD_COUNTABLE_SAMPLES,
    stable_digest,
)


def classify_sample(
    *,
    eligible: bool,
    activation_probe: bool = False,
    stub_mode: bool = False,
    test_mode: bool = False,
    fixture_mode: bool = False,
    administrative: bool = False,
    idempotent_replay: bool = False,
    controlled_live_probe: bool = False,
    provider_trace_missing: bool = False,
    inflated_sample_suspected: bool = False,
) -> tuple[str, bool, list[str]]:
    """Return (classification, included_in_threshold, exclusion_reasons)."""
    reasons: list[str] = []

    if inflated_sample_suspected:
        reasons.append("suspected_sample_inflation")
        return SAMPLE_INVALID_ATTEMPT, False, reasons
    if idempotent_replay:
        reasons.append("idempotent_replay")
        return SAMPLE_IDEMPOTENT_REPLAY, False, reasons
    if administrative:
        reasons.append("administrative")
        return SAMPLE_ADMINISTRATIVE, False, reasons
    if fixture_mode:
        reasons.append("fixture_mode")
        return SAMPLE_FIXTURE, False, reasons
    if test_mode:
        reasons.append("test_mode")
        return SAMPLE_AUTOMATED_TEST, False, reasons
    if not eligible:
        reasons.append("ineligible_task")
        return SAMPLE_INELIGIBLE_TASK, False, reasons
    if activation_probe and stub_mode:
        reasons.append("stub_activation_probe")
        return SAMPLE_STUB_ACTIVATION_PROBE, False, reasons
    if activation_probe or controlled_live_probe:
        reasons.append("controlled_live_probe" if not activation_probe else "activation_probe")
        return SAMPLE_CONTROLLED_LIVE_PROBE, False, reasons
    if stub_mode:
        reasons.append("stub_mode")
        return SAMPLE_STUB_ACTIVATION_PROBE, False, reasons
    if provider_trace_missing:
        reasons.append("provider_trace_missing")
        return SAMPLE_INVALID_ATTEMPT, False, reasons

    classification = SAMPLE_NATURAL_PRODUCTION
    included = classification in THRESHOLD_COUNTABLE_SAMPLES
    return classification, included, reasons


def build_sample_ledger_row(
    *,
    deployment_id: str,
    task_id: str,
    attempt_id: str,
    sample_classification: str,
    eligibility_decision: str,
    profile: str = PROFILE_ID,
    task_fingerprint: str = "",
    contract_fingerprint: str = "",
    provider_trace_id: str = "",
    stub_mode: bool = False,
    test_mode: bool = False,
    fixture_mode: bool = False,
    duplicate_sample_warning: bool = False,
    completion_decision: str = "",
    legacy_verdict: str = "",
    truth_status: str = "",
    provenance_decision: str = "",
    consequence_hold_status: str = "",
    included_in_threshold: bool = False,
    exclusion_reasons: list[str] | None = None,
    created_at: str,
) -> dict[str, Any]:
    """Build append-only sample ledger row (D-117C-L)."""
    body = {
        "deployment_id": deployment_id,
        "task_id": task_id,
        "attempt_id": attempt_id,
        "sample_classification": sample_classification,
        "eligibility_decision": eligibility_decision,
        "profile": profile,
        "task_fingerprint": task_fingerprint,
        "contract_fingerprint": contract_fingerprint,
        "provider_trace_id": provider_trace_id,
        "stub_mode": bool(stub_mode),
        "test_mode": bool(test_mode),
        "fixture_mode": bool(fixture_mode),
        "duplicate_sample_warning": bool(duplicate_sample_warning),
        "completion_decision": completion_decision,
        "legacy_verdict": legacy_verdict,
        "truth_status": truth_status,
        "provenance_decision": provenance_decision,
        "consequence_hold_status": consequence_hold_status,
        "included_in_threshold": bool(included_in_threshold),
        "exclusion_reasons": list(exclusion_reasons or []),
        "created_at": created_at,
    }
    # ponytail: sample_id keys on deployment+attempt only so backfill is idempotent;
    # ceiling is one ledger row per attempt; upgrade path is unique index if collisions appear.
    body["sample_id"] = "erpds-" + stable_digest(
        {"deployment_id": deployment_id, "attempt_id": attempt_id}
    )[:24]
    content = {k: v for k, v in body.items() if k not in {"created_at", "sample_id"}}
    body["fingerprint"] = stable_digest(content)
    return body
