"""Per-profile readiness metrics (D-114F)."""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

from app.verification_governance_readiness.models import SOURCE_BENCHMARK_FIXTURE

_VERIFIED_PASS = "verified_pass"
_VERIFIED_FAIL = "verified_fail"
_UNVERIFIED = "unverified"
_INVALID_EVIDENCE = "invalid_evidence"
_VERIFICATION_BLOCKED = "verification_blocked"
_FULLY_VERIFIABLE = "fully_verifiable"
_PARTIALLY_VERIFIABLE = "partially_verifiable"


def _is_live(record: dict[str, Any]) -> bool:
    if record.get("is_benchmark_fixture"):
        return False
    return str(record.get("source") or "") != SOURCE_BENCHMARK_FIXTURE


def compute_profile_metrics(records: list[dict[str, Any]], *, profile_id: str) -> dict[str, Any]:
    """Compute readiness metrics for one profile from assigned live/shadow records."""
    scoped = [
        r
        for r in records
        if profile_id in (r.get("profile_ids") or [])
        or str(r.get("primary_profile_id") or "") == profile_id
    ]
    live = [r for r in scoped if _is_live(r)]
    benchmark = [r for r in scoped if not _is_live(r)]

    eligible_attempts = 0
    verified_passes = 0
    verified_failures = 0
    unverified = 0
    invalid_evidence = 0
    verification_blocked = 0

    fully_verifiable = 0
    partially_verifiable = 0
    unsupported_required = 0
    metadata_insufficient = 0

    attempt_linkage_failures = 0
    stale_evidence_accepted = 0
    artifact_mismatch_accepted = 0
    environment_mismatch_accepted = 0
    conflicting_evidence = 0
    internal_verifier_failures = 0

    concordance: Counter[str] = Counter()
    truth_interaction: Counter[str] = Counter()

    adapter_invocation = 0
    adapter_success = 0
    adapter_blocked = 0
    adapter_invalid = 0
    adapter_disagreement = 0

    high_severity: list[dict[str, Any]] = []
    high_severity_unexplained = 0

    task_contexts: set[str] = set()
    artifact_env_fps: set[str] = set()

    verified_pass_truth_critical = 0

    for record in live:
        eligible_attempts += 1
        verification_state = str(record.get("verification_state") or "")
        coverage = str(record.get("coverage_state") or "")

        if verification_state == _VERIFIED_PASS:
            verified_passes += 1
        elif verification_state == _VERIFIED_FAIL:
            verified_failures += 1
        elif verification_state == _UNVERIFIED:
            unverified += 1
        elif verification_state == _INVALID_EVIDENCE:
            invalid_evidence += 1
        elif verification_state == _VERIFICATION_BLOCKED:
            verification_blocked += 1

        if coverage == _FULLY_VERIFIABLE:
            fully_verifiable += 1
        elif coverage == _PARTIALLY_VERIFIABLE:
            partially_verifiable += 1

        if record.get("unsupported_required_requirement"):
            unsupported_required += 1
        if record.get("metadata_insufficient"):
            metadata_insufficient += 1

        integrity = dict(record.get("integrity_flags") or {})
        attempt_linkage_failures += int(integrity.get("attempt_linkage_failures") or 0)
        stale_evidence_accepted += int(integrity.get("stale_evidence_accepted_count") or 0)
        if integrity.get("stale_evidence_accepted"):
            stale_evidence_accepted += 1
        artifact_mismatch_accepted += int(integrity.get("artifact_mismatch_accepted_count") or 0)
        if integrity.get("artifact_mismatch_accepted"):
            artifact_mismatch_accepted += 1
        environment_mismatch_accepted += int(integrity.get("environment_mismatch_accepted_count") or 0)
        if integrity.get("environment_mismatch_accepted"):
            environment_mismatch_accepted += 1
        conflicting_evidence += int(integrity.get("conflicting_evidence_count") or 0)
        if integrity.get("conflicting_evidence_incorrectly_accepted"):
            conflicting_evidence += 1
        internal_verifier_failures += int(integrity.get("internal_verifier_failures") or 0)
        if record.get("shadow_execution_state") == "failed_internal":
            internal_verifier_failures += 1

        concordance_key = str(record.get("concordance_classification") or "")
        if concordance_key:
            concordance[concordance_key] += 1

        combined = str(record.get("combined_truth_state") or "")
        if verification_state == _VERIFIED_PASS and combined == "completion_verified_truth_clear":
            truth_interaction["verified_pass_truth_clear"] += 1
        elif verification_state == _VERIFIED_PASS and combined == "completion_verified_truth_failed":
            truth_interaction["verified_pass_truth_blocked"] += 1
            verified_pass_truth_critical += 1
        elif verification_state == _VERIFIED_FAIL and "truth" in combined:
            truth_interaction["verified_fail_truth_clear"] += 1
        elif verification_state == _UNVERIFIED and combined in {
            "completion_unverified",
            "completion_verified_truth_clear",
        }:
            truth_interaction["unverified_truth_clear"] += 1

        if record.get("trusted_critical_truth_failure") and verification_state == _VERIFIED_PASS:
            verified_pass_truth_critical += 1

        adapter_stats = dict(record.get("adapter_stats") or {})
        adapter_invocation += int(adapter_stats.get("invocation_count") or record.get("adapter_invocation_count") or 0)
        adapter_success += int(adapter_stats.get("success_count") or record.get("adapter_success_count") or 0)
        adapter_blocked += int(adapter_stats.get("blocked_count") or record.get("adapter_blocked_count") or 0)
        adapter_invalid += int(adapter_stats.get("invalid_count") or record.get("adapter_invalid_count") or 0)
        adapter_disagreement += int(
            adapter_stats.get("disagreement_count") or record.get("adapter_disagreement_count") or 0
        )

        tags = list(record.get("high_severity_tags") or [])
        if tags:
            high_severity.append(
                {
                    "attempt_id": str(record.get("attempt_id") or ""),
                    "shadow_id": str(record.get("shadow_id") or ""),
                    "tags": tags,
                    "explained": bool(record.get("severity_explained")),
                    "explanation": str(record.get("severity_explanation") or ""),
                }
            )
            if not record.get("severity_explained"):
                high_severity_unexplained += 1

        task_id = str(record.get("task_id") or "")
        if task_id:
            task_contexts.add(task_id)
        fp = str(record.get("artifact_environment_fingerprint") or record.get("fingerprint") or "")
        if fp:
            artifact_env_fps.add(fp)

    false_verified_pass = sum(int(r.get("false_verified_pass") or 0) for r in live)
    false_verified_fail = sum(int(r.get("false_verified_fail") or 0) for r in live)
    for r in live:
        integrity = dict(r.get("integrity_flags") or {})
        false_verified_pass += int(integrity.get("false_verified_pass_count") or 0)
        false_verified_fail += int(integrity.get("false_verified_fail_count") or 0)
        tags = list(r.get("high_severity_tags") or [])
        if "false_verified_pass" in tags:
            false_verified_pass += 1
        if "false_verified_fail" in tags:
            false_verified_fail += 1

    attempt_mismatch_accepted = sum(
        int(dict(r.get("integrity_flags") or {}).get("attempt_mismatch_accepted_count") or 0)
        + (1 if dict(r.get("integrity_flags") or {}).get("attempt_mismatch_accepted") else 0)
        for r in live
    )

    required_evidence_integrity_failures = (
        attempt_linkage_failures
        + stale_evidence_accepted
        + artifact_mismatch_accepted
        + environment_mismatch_accepted
        + attempt_mismatch_accepted
    )
    required_evidence_integrity_rate = (
        1.0
        if eligible_attempts == 0
        else max(0.0, 1.0 - (required_evidence_integrity_failures / max(eligible_attempts, 1)))
    )
    if required_evidence_integrity_failures > 0:
        # Any acceptance of bad evidence → integrity rate not 1.0
        required_evidence_integrity_rate = 0.0 if required_evidence_integrity_failures else 1.0
        required_evidence_integrity_rate = (
            0.0 if required_evidence_integrity_failures > 0 else 1.0
        )

    internal_failure_rate = (
        internal_verifier_failures / eligible_attempts if eligible_attempts > 0 else 0.0
    )
    fully_verifiable_rate = fully_verifiable / eligible_attempts if eligible_attempts > 0 else 0.0
    unverified_among_fully = 0
    fully_unverified = 0
    for r in live:
        if str(r.get("coverage_state") or "") == _FULLY_VERIFIABLE and str(
            r.get("verification_state") or ""
        ) == _UNVERIFIED:
            fully_unverified += 1
    unverified_among_fully = fully_unverified / fully_verifiable if fully_verifiable > 0 else 0.0

    return {
        "profile_id": profile_id,
        "eligible_attempts": eligible_attempts,
        "verified_passes": verified_passes,
        "verified_failures": verified_failures,
        "unverified": unverified,
        "invalid_evidence": invalid_evidence,
        "verification_blocked": verification_blocked,
        "fully_verifiable": fully_verifiable,
        "partially_verifiable": partially_verifiable,
        "unsupported_required_requirements": unsupported_required,
        "metadata_insufficient_attempts": metadata_insufficient,
        "fully_verifiable_rate": fully_verifiable_rate,
        "unverified_rate_among_fully_verifiable": unverified_among_fully,
        "attempt_linkage_failures": attempt_linkage_failures,
        "stale_evidence_accepted": stale_evidence_accepted,
        "artifact_mismatch_accepted": artifact_mismatch_accepted,
        "environment_mismatch_accepted": environment_mismatch_accepted,
        "attempt_mismatch_accepted": attempt_mismatch_accepted,
        "conflicting_evidence": conflicting_evidence,
        "internal_verifier_failures": internal_verifier_failures,
        "internal_verifier_failure_rate": internal_failure_rate,
        "required_evidence_integrity_rate": required_evidence_integrity_rate,
        "false_verified_pass_count": false_verified_pass,
        "false_verified_fail_count": false_verified_fail,
        "legacy_comparison": dict(concordance),
        "truth_interaction": dict(truth_interaction),
        "verified_pass_truth_critical_failure_count": verified_pass_truth_critical,
        "adapter_invocation_count": adapter_invocation,
        "adapter_success_count": adapter_success,
        "adapter_blocked_count": adapter_blocked,
        "adapter_invalid_count": adapter_invalid,
        "adapter_disagreement_count": adapter_disagreement,
        "high_severity_disagreements": high_severity,
        "high_severity_unexplained_count": high_severity_unexplained,
        "all_high_severity_disagreements_explained": high_severity_unexplained == 0,
        "distinct_task_contexts": len(task_contexts),
        "distinct_artifact_environment_fingerprints": len(artifact_env_fps),
        "benchmark_fixture_count": len(benchmark),
        "live_record_count": len(live),
        # Benchmark fixtures never satisfy live sample requirements
        "benchmark_counts_toward_sample": False,
    }


def compute_all_profile_metrics(
    records: list[dict[str, Any]],
    profile_ids: list[str],
) -> dict[str, dict[str, Any]]:
    """Compute metrics independently per profile — no borrowing across profiles."""
    by_profile: dict[str, dict[str, Any]] = {}
    for profile_id in profile_ids:
        by_profile[profile_id] = compute_profile_metrics(records, profile_id=profile_id)
    return by_profile
