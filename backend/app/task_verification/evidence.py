"""TaskVerificationEvidenceBundle@1 — evidence storage and freshness (D-112)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.task_verification.models import (
    ARTIFACT_HASH_BOUND,
    ATTEMPT_BOUND,
    ENVIRONMENT_BOUND,
    REPOSITORY_COMMIT_BOUND,
    TIME_BOUND,
    stable_digest,
)

BUNDLE_VERSION = "1"
BUNDLE_ID = "TaskVerificationEvidenceBundle@1"


def build_bundle(
    *,
    plan_id: str,
    attempt_id: str,
    evidence_items: list[dict[str, Any]],
) -> dict[str, Any]:
    sorted_items = sorted(evidence_items, key=lambda e: str(e.get("evidence_id") or ""))
    body = {
        "bundle_id": BUNDLE_ID,
        "bundle_version": BUNDLE_VERSION,
        "plan_id": plan_id,
        "attempt_id": attempt_id,
        "evidence": sorted_items,
        "evidence_count": len(sorted_items),
    }
    body["bundle_fingerprint"] = stable_digest(body)
    return body


def bundle_fingerprint(bundle: dict[str, Any]) -> str:
    sanitized = {k: v for k, v in bundle.items() if k != "bundle_fingerprint"}
    return stable_digest(sanitized)


def append_evidence(store: dict[str, list[dict[str, Any]]], attempt_id: str, evidence: dict[str, Any]) -> None:
    """Append-only in-memory store keyed by attempt_id."""
    bucket = store.setdefault(attempt_id, [])
    bucket.append(dict(evidence))


def sqlite_row_shape(bundle: dict[str, Any]) -> dict[str, Any]:
    """Row shape for append-only sqlite persistence (no DB required here)."""
    return {
        "plan_id": bundle.get("plan_id"),
        "attempt_id": bundle.get("attempt_id"),
        "bundle_fingerprint": bundle.get("bundle_fingerprint"),
        "evidence_count": bundle.get("evidence_count"),
        "payload_json": stable_digest(bundle),
        "created_at": datetime.now(timezone.utc).isoformat(),
    }


def is_evidence_fresh(evidence: dict[str, Any], context: dict[str, Any]) -> bool:
    """Stale evidence cannot produce verified_pass."""
    policy = str(evidence.get("expiry_policy") or ATTEMPT_BOUND)
    attempt_id = str(context.get("attempt_id") or "")

    if policy == ATTEMPT_BOUND:
        return str(evidence.get("attempt_id") or "") == attempt_id

    if policy == ARTIFACT_HASH_BOUND:
        refs = evidence.get("artifact_references") or []
        hashes = context.get("artifact_hashes") or {}
        for ref in refs:
            expected = hashes.get(ref)
            obs_fp = (evidence.get("observations") or {}).get("artifact_fingerprint")
            if expected and obs_fp and expected != obs_fp:
                return False
        return True

    if policy == REPOSITORY_COMMIT_BOUND:
        return str(evidence.get("repository_commit") or "") == str(context.get("repository_commit") or "")

    if policy == ENVIRONMENT_BOUND:
        return str(evidence.get("environment_id") or "") == str(context.get("environment_id") or "")

    if policy == TIME_BOUND:
        expires = evidence.get("expires_at")
        if not expires:
            return True
        try:
            exp = datetime.fromisoformat(str(expires).replace("Z", "+00:00"))
            return datetime.now(timezone.utc) <= exp
        except ValueError:
            return False

    return True
