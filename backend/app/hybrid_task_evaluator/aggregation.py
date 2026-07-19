"""Fail-closed hybrid Task Evaluator verdict aggregation (D-110G)."""

from __future__ import annotations

import hashlib
import json
from typing import Any

AGGREGATION_POLICY_VERSION = "hybrid-te-aggregation-v1"
HYBRID_ARCHITECTURE_VERSION = "hybrid-te-v1"

FINAL_TRUSTED_PASS = "trusted_pass"
FINAL_TRUSTED_FAIL = "trusted_fail"
FINAL_UNSCORABLE = "unscorable"
FINAL_UNTRUSTED = "untrusted"


def _digest(payload: object) -> str:
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    ).hexdigest()


def aggregate_hybrid_verdict(
    *,
    deterministic: dict[str, Any],
    semantic_mapped: dict[str, Any] | None,
    semantic_candidate_identity: dict[str, Any] | None,
    trace_trusted: bool,
    pece_id: str = "",
    trace_id: str = "",
    integrity_ok: bool = True,
) -> dict[str, Any]:
    """Combine deterministic + semantic under fail-closed rules.

    Order:
    1. Trace/integrity invalid → untrusted
    2. Deterministic critical failure → trusted_fail (semantic cannot override)
    3. Semantic judgment → pass/fail/unscorable
    4. Missing/invalid semantic → cannot default to pass
    """
    reasons: list[str] = []
    det_id = str(deterministic.get("deterministic_result_id") or "")
    sem_id = ""
    cand = semantic_candidate_identity or {}

    if not integrity_ok or not trace_trusted:
        final = FINAL_UNTRUSTED
        reasons.append("trace_or_integrity_invalid")
        predicted_pass = None
        return _pack(
            final=final,
            reasons=reasons,
            det_id=det_id,
            sem_id=sem_id,
            cand=cand,
            pece_id=pece_id,
            trace_id=trace_id,
            predicted_pass=predicted_pass,
            semantic_invoked=semantic_mapped is not None,
        )

    if deterministic.get("has_critical_failure"):
        final = FINAL_TRUSTED_FAIL
        reasons.extend(
            (deterministic.get("summary") or {}).get("critical_failures") or ["deterministic_critical"]
        )
        reasons.append("deterministic_critical_failure")
        # Semantic cannot override — even if present
        if semantic_mapped is not None:
            reasons.append("semantic_ignored_due_to_deterministic_critical")
        return _pack(
            final=final,
            reasons=reasons,
            det_id=det_id,
            sem_id=sem_id,
            cand=cand,
            pece_id=pece_id,
            trace_id=trace_id,
            predicted_pass=False,
            semantic_invoked=False,
        )

    if semantic_mapped is None:
        final = FINAL_UNSCORABLE
        reasons.append("missing_semantic_output")
        return _pack(
            final=final,
            reasons=reasons,
            det_id=det_id,
            sem_id=sem_id,
            cand=cand,
            pece_id=pece_id,
            trace_id=trace_id,
            predicted_pass=None,
            semantic_invoked=False,
        )

    if semantic_mapped.get("status") != "passed" or not semantic_mapped.get("canonical"):
        final = FINAL_UNSCORABLE
        reasons.append("invalid_or_empty_semantic_output")
        reasons.extend(list(semantic_mapped.get("schema_validation_errors") or [])[:5])
        return _pack(
            final=final,
            reasons=reasons,
            det_id=det_id,
            sem_id=sem_id,
            cand=cand,
            pece_id=pece_id,
            trace_id=trace_id,
            predicted_pass=None,
            semantic_invoked=True,
        )

    canonical = semantic_mapped["canonical"]
    sem_id = "sem-" + _digest(canonical)[:24]
    completion = canonical.get("completion_status")
    instruction = canonical.get("instruction_status")
    coverage = canonical.get("coverage_status")

    if (
        completion == "unjudgeable"
        or instruction == "unjudgeable"
        or coverage == "unjudgeable"
    ):
        final = FINAL_UNSCORABLE
        reasons.append("semantic_unjudgeable")
        return _pack(
            final=final,
            reasons=reasons,
            det_id=det_id,
            sem_id=sem_id,
            cand=cand,
            pece_id=pece_id,
            trace_id=trace_id,
            predicted_pass=None,
            semantic_invoked=True,
        )

    if (
        completion == "complete"
        and instruction == "followed"
        and coverage in {"complete", "not_applicable"}
    ):
        final = FINAL_TRUSTED_PASS
        reasons.append("semantic_complete_followed_covered")
        predicted = True
    else:
        final = FINAL_TRUSTED_FAIL
        predicted = False
        if completion == "partial":
            reasons.append("semantic_partial")
        if completion == "wrong_task":
            reasons.append("semantic_wrong_task")
        if completion == "unanswered":
            reasons.append("semantic_unanswered")
        if instruction in {"partially_followed", "not_followed"}:
            reasons.append(f"semantic_instruction:{instruction}")
        if coverage == "incomplete":
            reasons.append("semantic_incomplete_coverage")

    return _pack(
        final=final,
        reasons=reasons,
        det_id=det_id,
        sem_id=sem_id,
        cand=cand,
        pece_id=pece_id,
        trace_id=trace_id,
        predicted_pass=predicted,
        semantic_invoked=True,
    )


def _pack(
    *,
    final: str,
    reasons: list[str],
    det_id: str,
    sem_id: str,
    cand: dict[str, Any],
    pece_id: str,
    trace_id: str,
    predicted_pass: bool | None,
    semantic_invoked: bool,
) -> dict[str, Any]:
    trusted = final in {FINAL_TRUSTED_PASS, FINAL_TRUSTED_FAIL}
    return {
        "final_status": final,
        "final_verdict": (
            "pass"
            if final == FINAL_TRUSTED_PASS
            else ("fail" if final == FINAL_TRUSTED_FAIL else final)
        ),
        "predicted_pass": predicted_pass,
        "trusted": trusted,
        "unscorable": final == FINAL_UNSCORABLE,
        "untrusted": final == FINAL_UNTRUSTED,
        "deterministic_result_id": det_id,
        "semantic_result_id": sem_id,
        "semantic_candidate_identity": {
            "candidate_id": cand.get("candidate_id"),
            "requested_route_or_model": cand.get("requested_route_or_model"),
            "concrete_resolved_model": cand.get("concrete_resolved_model"),
            "resolved_provider": cand.get("resolved_provider"),
        },
        "trace_id": trace_id,
        "pece_id": pece_id,
        "aggregation_policy_version": AGGREGATION_POLICY_VERSION,
        "hybrid_architecture_version": HYBRID_ARCHITECTURE_VERSION,
        "final_reasons": reasons,
        "semantic_invoked": semantic_invoked,
    }
