"""Build VerificationGovernanceReadiness@1 records (D-114K)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from app.verification_governance_readiness.models import (
    AUTHORITY_STATUS,
    POLICY_VERSION,
    READINESS_RECORD_ID,
    stable_digest,
)
from app.verification_governance_readiness.policy import NOTICE, POSITIVE_NEGATIVE_NOTICE


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def build_readiness_record(
    *,
    profile_id: str,
    profile_version: str,
    cohort_id: str,
    readiness_eval: dict[str, Any],
    metrics: dict[str, Any],
    created_at: str | None = None,
) -> dict[str, Any]:
    """Build an append-only readiness recommendation record."""
    now = created_at or _utc_now()
    readiness_id = "vgr-" + stable_digest(
        {
            "profile_id": profile_id,
            "cohort_id": cohort_id,
            "policy_version": POLICY_VERSION,
            "created_at": now,
            "positive": readiness_eval.get("positive_authority_state"),
            "negative": readiness_eval.get("negative_authority_state"),
        }
    )[:24]

    body = {
        "readiness_id": readiness_id,
        "profile_id": profile_id,
        "profile_version": profile_version,
        "cohort_id": cohort_id,
        "policy_version": POLICY_VERSION,
        "positive_authority_state": str(readiness_eval.get("positive_authority_state") or ""),
        "negative_authority_state": str(readiness_eval.get("negative_authority_state") or ""),
        "overall_state": str(readiness_eval.get("overall_state") or ""),
        "metrics": dict(metrics or {}),
        "blocking_reasons": list(readiness_eval.get("blocking_reasons") or []),
        "high_severity_disagreements": list(metrics.get("high_severity_disagreements") or []),
        "authority_status": AUTHORITY_STATUS,
        "created_at": now,
        "record_id": READINESS_RECORD_ID,
        "notice": NOTICE,
        "positive_negative_notice": POSITIVE_NEGATIVE_NOTICE,
        "positive_authority_ready": bool(readiness_eval.get("positive_authority_ready")),
        "negative_authority_ready": bool(readiness_eval.get("negative_authority_ready")),
    }
    body["fingerprint"] = stable_digest(
        {k: body[k] for k in sorted(body.keys()) if k != "fingerprint"}
    )
    return body
