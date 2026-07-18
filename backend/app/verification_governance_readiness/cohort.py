"""Readiness evidence cohort selection (D-114E)."""

from __future__ import annotations

from collections import Counter
from typing import Any

from app.verification_governance_readiness.models import (
    COHORT_ID,
    SELECTION_POLICY_VERSION,
    SOURCE_BENCHMARK_FIXTURE,
    stable_digest,
)

# Selection must not use these fields
FORBIDDEN_SELECTION_KEYS = frozenset(
    {
        "legacy_agreement",
        "verification_outcome",
        "verification_state",
        "expected_pass",
        "expected_fail",
        "helps_profile_qualify",
        "desired_readiness",
        "concordance_classification",
    }
)


def _sort_key(candidate: dict[str, Any]) -> tuple[str, str, str]:
    return (
        str(candidate.get("created_at") or ""),
        str(candidate.get("attempt_id") or ""),
        str(candidate.get("shadow_id") or ""),
    )


def select_readiness_cohort(
    candidates: list[dict[str, Any]],
    *,
    version: int = 1,
    request_id: str = "",
) -> dict[str, Any]:
    """Select every eligible real shadow record without outcome/legacy bias.

    Benchmark fixtures may be retained for architecture validation only and are
    excluded from live sample counts via ``is_benchmark_fixture``.

    Forbidden selection keys must not influence inclusion order or filtering;
    they remain on candidate payloads for downstream metrics.
    """
    eligible: list[dict[str, Any]] = []
    exclusions: list[dict[str, Any]] = []

    for candidate in candidates:
        raw = dict(candidate)
        # Never branch selection on forbidden outcome/agreement fields
        _ = {k: raw.get(k) for k in FORBIDDEN_SELECTION_KEYS}
        if raw.get("eligible") is False:
            exclusions.append(
                {
                    "attempt_id": str(raw.get("attempt_id") or ""),
                    "shadow_id": str(raw.get("shadow_id") or ""),
                    "reason": str(raw.get("exclusion_reason") or "ineligible"),
                }
            )
            continue
        if not raw.get("attempt_id") and not raw.get("shadow_id"):
            exclusions.append(
                {
                    "attempt_id": "",
                    "shadow_id": "",
                    "reason": "missing_identity",
                }
            )
            continue
        eligible.append(raw)

    selected = sorted(eligible, key=_sort_key)
    attempt_ids = [str(c.get("attempt_id") or "") for c in selected]
    shadow_ids = [str(c.get("shadow_id") or "") for c in selected]

    profile_distribution: Counter[str] = Counter()
    for candidate in selected:
        for profile_id in candidate.get("profile_ids") or []:
            profile_distribution[str(profile_id)] += 1
        if not candidate.get("profile_ids"):
            profile_distribution["unassigned"] += 1

    live_attempt_ids = [
        str(c.get("attempt_id") or "")
        for c in selected
        if str(c.get("source") or "") != SOURCE_BENCHMARK_FIXTURE
        and not c.get("is_benchmark_fixture")
    ]
    benchmark_attempt_ids = [
        str(c.get("attempt_id") or "")
        for c in selected
        if str(c.get("source") or "") == SOURCE_BENCHMARK_FIXTURE or c.get("is_benchmark_fixture")
    ]

    cohort_key = f"{COHORT_ID}-v{version}"
    fingerprint_body = {
        "cohort_id": cohort_key,
        "cohort_version": version,
        "selection_policy_version": SELECTION_POLICY_VERSION,
        "request_id": request_id,
        "selected_attempt_ids": attempt_ids,
        "selected_shadow_ids": shadow_ids,
        "profile_distribution": dict(profile_distribution),
        "exclusion_reasons": exclusions,
        "live_attempt_ids": live_attempt_ids,
        "benchmark_attempt_ids": benchmark_attempt_ids,
    }
    return {
        **fingerprint_body,
        "cohort_fingerprint": stable_digest(fingerprint_body),
        "selected_candidates": selected,
    }
