"""Shadow governance cohort metrics aggregation (D-113)."""

from __future__ import annotations

from collections import Counter, defaultdict

from app.task_outcome_shadow_governance.concordance import is_high_severity
from app.task_outcome_shadow_governance.models import (
    FULLY_VERIFIABLE,
    PARTIALLY_VERIFIABLE,
    VERIFIED_FAIL,
    VERIFIED_PASS,
)


def compute_shadow_metrics(
    records: list[dict],
    *,
    integrity: dict | None = None,
    internal_failures: int = 0,
    total_runs: int = 0,
) -> dict:
    """Aggregate shadow cohort metrics for terminal decision evaluation."""
    integrity = dict(integrity or {})

    eligible_count = 0
    fully_verifiable_count = 0
    partially_verifiable_count = 0
    verified_pass_count = 0
    verified_fail_count = 0
    unverified_count = 0
    invalid_evidence_count = 0
    verification_blocked_count = 0

    concordance_counts: Counter[str] = Counter()
    combined_truth_counts: Counter[str] = Counter()
    governance_candidate_counts: Counter[str] = Counter()
    eligibility_counts: Counter[str] = Counter()
    shadow_execution_counts: Counter[str] = Counter()
    by_category: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))

    high_severity_total = 0
    high_severity_explained = 0

    for record in records:
        if record.get("eligible"):
            eligible_count += 1

        coverage = str(record.get("coverage_state") or "")
        if coverage == FULLY_VERIFIABLE:
            fully_verifiable_count += 1
        elif coverage == PARTIALLY_VERIFIABLE:
            partially_verifiable_count += 1

        verification_state = str(record.get("verification_state") or "")
        if verification_state == VERIFIED_PASS:
            verified_pass_count += 1
        elif verification_state == VERIFIED_FAIL:
            verified_fail_count += 1
        elif verification_state == "unverified":
            unverified_count += 1
        elif verification_state == "invalid_evidence":
            invalid_evidence_count += 1
        elif verification_state == "verification_blocked":
            verification_blocked_count += 1

        concordance = str(record.get("concordance_classification") or "")
        if concordance:
            concordance_counts[concordance] += 1

        combined = str(record.get("combined_truth_state") or "")
        if combined:
            combined_truth_counts[combined] += 1

        candidate_state = str(record.get("governance_candidate_state") or "")
        if candidate_state:
            governance_candidate_counts[candidate_state] += 1

        eligibility = str(record.get("eligibility_decision") or "")
        if eligibility:
            eligibility_counts[eligibility] += 1

        shadow_state = str(record.get("shadow_execution_state") or "")
        if shadow_state:
            shadow_execution_counts[shadow_state] += 1

        category = str(record.get("category") or "open_ended")
        by_category[category]["total"] += 1
        if verification_state:
            by_category[category][verification_state] += 1
        if concordance:
            by_category[category][f"concordance:{concordance}"] += 1

        record_integrity = dict(record.get("integrity_flags") or {})
        tags = is_high_severity(
            concordance,
            trusted_critical_truth_failure=bool(record.get("trusted_critical_truth_failure")),
            integrity_flags=record_integrity,
        )
        if tags:
            high_severity_total += len(tags)
            if record.get("severity_explained"):
                high_severity_explained += len(tags)

    runs = total_runs if total_runs > 0 else len(records)
    internal_failure_rate = (internal_failures / runs) if runs > 0 else 0.0

    verifiable_coverage_rate = (
        (fully_verifiable_count + partially_verifiable_count) / eligible_count
        if eligible_count > 0
        else 0.0
    )

    return {
        "record_count": len(records),
        "eligible_count": eligible_count,
        "fully_verifiable_count": fully_verifiable_count,
        "partially_verifiable_count": partially_verifiable_count,
        "verifiable_coverage_rate": verifiable_coverage_rate,
        "coverage_rate": verifiable_coverage_rate,
        "verified_pass_count": verified_pass_count,
        "verified_fail_count": verified_fail_count,
        "verified_decision_count": verified_pass_count + verified_fail_count,
        "unverified_count": unverified_count,
        "invalid_evidence_count": invalid_evidence_count,
        "verification_blocked_count": verification_blocked_count,
        "concordance_counts": dict(concordance_counts),
        "combined_truth_counts": dict(combined_truth_counts),
        "governance_candidate_counts": dict(governance_candidate_counts),
        "eligibility_counts": dict(eligibility_counts),
        "shadow_execution_counts": dict(shadow_execution_counts),
        "by_category": {cat: dict(counts) for cat, counts in by_category.items()},
        "internal_failures": internal_failures,
        "total_runs": runs,
        "internal_failure_rate": internal_failure_rate,
        "fresh_evidence_rate": float(integrity.get("fresh_evidence_rate") or 0.0),
        "stale_evidence_rejection_count": int(integrity.get("stale_evidence_rejection_count") or 0),
        "attempt_mismatch_rejection_count": int(integrity.get("attempt_mismatch_rejection_count") or 0),
        "conflicting_evidence_count": int(integrity.get("conflicting_evidence_count") or 0),
        "adapter_failure_count": int(integrity.get("adapter_failure_count") or 0),
        "stale_evidence_accepted_count": int(integrity.get("stale_evidence_accepted_count") or 0),
        "attempt_mismatch_accepted_count": int(integrity.get("attempt_mismatch_accepted_count") or 0),
        "false_verified_pass_count": int(integrity.get("false_verified_pass_count") or 0),
        "false_verified_fail_count": int(integrity.get("false_verified_fail_count") or 0),
        "high_severity_tag_count": high_severity_total,
        "high_severity_explained_count": high_severity_explained,
        "high_severity_unexplained_count": int(
            integrity.get("high_severity_unexplained_count")
            if integrity.get("high_severity_unexplained_count") is not None
            else max(high_severity_total - high_severity_explained, 0)
        ),
        "adapter_gap": bool(integrity.get("adapter_gap")),
        "metadata_insufficient": bool(integrity.get("metadata_insufficient")),
    }
