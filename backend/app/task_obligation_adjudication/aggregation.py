"""Fail-closed task-obligation adjudication aggregation (D-111K)."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from app.task_obligation_adjudication.atomic_judgment import (
    JUDGMENT_INDETERMINATE,
    JUDGMENT_NOT_SATISFIED,
    JUDGMENT_SATISFIED,
)

AGGREGATION_POLICY_VERSION = "task-obligation-aggregation-v1"
ARCHITECTURE_VERSION = "task-obligation-adjudicator-v1"

FINAL_TRUSTED_PASS = "trusted_pass"
FINAL_TRUSTED_FAIL = "trusted_fail"
FINAL_UNSCORABLE = "unscorable"
FINAL_UNTRUSTED = "untrusted"


def _digest(payload: object) -> str:
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    ).hexdigest()


def aggregate_obligation_verdict(
    *,
    obligation_set: dict[str, Any],
    deterministic: dict[str, Any],
    atomic_judgments: list[dict[str, Any]],
    candidate_identity: dict[str, Any] | None,
    integrity_ok: bool = True,
) -> dict[str, Any]:
    """Aggregate objective + atomic semantic judgments fail-closed.

    Order:
    1. Critical objective failure → trusted_fail (no semantic override)
    2. Required untrusted atomic → untrusted
    3. Required NOT_SATISFIED → trusted_fail
    4. Required INDETERMINATE → unscorable
    5. All critical/required satisfied → trusted_pass
    Optional failures cannot independently fail the task.
    """
    reasons: list[str] = []
    cand = candidate_identity or {}
    det_ids = [str(deterministic.get("deterministic_result_id") or "")]
    atomic_ids = [str(j.get("judgment_id") or "") for j in atomic_judgments]
    obl_set_id = str(obligation_set.get("fingerprint") or obligation_set.get("obligation_set_id") or "")

    if not integrity_ok:
        return _pack(
            FINAL_UNTRUSTED,
            ["integrity_invalid"],
            obl_set_id,
            det_ids,
            atomic_ids,
            cand,
            None,
        )

    if obligation_set.get("status") == "blocked_obligation_overflow":
        return _pack(
            FINAL_UNTRUSTED,
            ["blocked_obligation_overflow"],
            obl_set_id,
            det_ids,
            atomic_ids,
            cand,
            None,
        )

    if deterministic.get("has_critical_failure"):
        reasons.extend(
            (deterministic.get("summary") or {}).get("critical_failures")
            or ["deterministic_critical"]
        )
        reasons.append("deterministic_critical_failure")
        return _pack(
            FINAL_TRUSTED_FAIL,
            reasons,
            obl_set_id,
            det_ids,
            atomic_ids,
            cand,
            False,
        )

    obligations = list(obligation_set.get("obligations") or [])
    semantic_obligations = [o for o in obligations if o.get("obligation_type") == "semantic"]
    judgments_by_obl = {
        str(j.get("obligation_id") or ""): j for j in atomic_judgments
    }

    required_untrusted = False
    required_fail = False
    required_indeterminate = False
    missing_required = False

    for obl in semantic_obligations:
        crit = str(obl.get("criticality") or "required")
        if crit == "optional":
            continue
        oid = str(obl.get("obligation_id") or "")
        judgment = judgments_by_obl.get(oid)
        if judgment is None:
            missing_required = True
            reasons.append(f"missing_judgment:{oid}")
            continue
        if not judgment.get("trusted"):
            required_untrusted = True
            reasons.append(f"untrusted_judgment:{oid}")
            continue
        token = judgment.get("accepted_judgment")
        if token == JUDGMENT_NOT_SATISFIED:
            required_fail = True
            reasons.append(f"not_satisfied:{oid}:{obl.get('requirement_type')}")
        elif token == JUDGMENT_INDETERMINATE:
            required_indeterminate = True
            reasons.append(f"indeterminate:{oid}")
        elif token != JUDGMENT_SATISFIED:
            required_untrusted = True
            reasons.append(f"invalid_accepted_token:{oid}")

    if missing_required:
        # Missing semantic judgment cannot default to pass.
        return _pack(
            FINAL_UNTRUSTED,
            reasons or ["missing_required_semantic_judgment"],
            obl_set_id,
            det_ids,
            atomic_ids,
            cand,
            None,
        )
    if required_untrusted:
        return _pack(
            FINAL_UNTRUSTED,
            reasons,
            obl_set_id,
            det_ids,
            atomic_ids,
            cand,
            None,
        )
    if required_fail:
        return _pack(
            FINAL_TRUSTED_FAIL,
            reasons,
            obl_set_id,
            det_ids,
            atomic_ids,
            cand,
            False,
        )
    if required_indeterminate:
        return _pack(
            FINAL_UNSCORABLE,
            reasons,
            obl_set_id,
            det_ids,
            atomic_ids,
            cand,
            None,
        )

    # Optional NOT_SATISFIED noted but does not fail.
    for obl in semantic_obligations:
        if str(obl.get("criticality") or "") != "optional":
            continue
        oid = str(obl.get("obligation_id") or "")
        judgment = judgments_by_obl.get(oid)
        if judgment and judgment.get("accepted_judgment") == JUDGMENT_NOT_SATISFIED:
            reasons.append(f"optional_not_satisfied:{oid}")

    reasons.append("all_required_obligations_satisfied")
    return _pack(
        FINAL_TRUSTED_PASS,
        reasons,
        obl_set_id,
        det_ids,
        atomic_ids,
        cand,
        True,
    )


def _pack(
    final: str,
    reasons: list[str],
    obl_set_id: str,
    det_ids: list[str],
    atomic_ids: list[str],
    cand: dict[str, Any],
    predicted_pass: bool | None,
) -> dict[str, Any]:
    return {
        "aggregation_id": "agg-" + _digest({"final": final, "reasons": reasons, "obl": obl_set_id})[:24],
        "aggregation_policy_version": AGGREGATION_POLICY_VERSION,
        "architecture_version": ARCHITECTURE_VERSION,
        "obligation_set_id": obl_set_id,
        "objective_result_ids": det_ids,
        "atomic_judgment_ids": atomic_ids,
        "candidate_identity": {
            "candidate_id": cand.get("candidate_id"),
            "resolved_provider": cand.get("resolved_provider"),
            "concrete_resolved_model": cand.get("concrete_resolved_model")
            or cand.get("resolved_model"),
        },
        "final_verdict": final,
        "final_status": final,
        "final_reasons": reasons,
        "trusted": final in {FINAL_TRUSTED_PASS, FINAL_TRUSTED_FAIL},
        "untrusted": final == FINAL_UNTRUSTED,
        "unscorable": final == FINAL_UNSCORABLE,
        "predicted_pass": predicted_pass,
    }
