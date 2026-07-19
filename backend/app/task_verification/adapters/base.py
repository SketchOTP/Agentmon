"""TaskVerificationAdapter@1 interface (D-112)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Protocol

from app.task_verification.models import ATTEMPT_BOUND, stable_digest

ADAPTER_INTERFACE_ID = "TaskVerificationAdapter@1"
ADAPTER_INTERFACE_VERSION = "1"


class TaskVerificationAdapter(Protocol):
    """Adapter metadata + evidence-producing run."""

    adapter_id: str
    adapter_version: str
    supported_modes: tuple[str, ...]

    def run(self, requirement: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        """Produce evidence for one requirement. Must not award XP or mutate task state."""
        ...


def adapter_metadata(adapter: TaskVerificationAdapter) -> dict[str, Any]:
    return {
        "adapter_interface_id": ADAPTER_INTERFACE_ID,
        "adapter_interface_version": ADAPTER_INTERFACE_VERSION,
        "adapter_id": adapter.adapter_id,
        "adapter_version": adapter.adapter_version,
        "supported_modes": list(adapter.supported_modes),
    }


def build_evidence(
    *,
    requirement: dict[str, Any],
    adapter_id: str,
    adapter_version: str,
    status: str,
    observations: dict[str, Any],
    context: dict[str, Any],
    artifact_references: list[str] | None = None,
    execution_reference: str | None = None,
    expiry_policy: str = ATTEMPT_BOUND,
) -> dict[str, Any]:
    """Standard TaskVerificationEvidence@1 shape."""
    attempt_id = str(context.get("attempt_id") or "")
    req_id = str(requirement.get("requirement_id") or "")
    input_fp = stable_digest(
        {
            "requirement_id": req_id,
            "requirement_fingerprint": requirement.get("requirement_fingerprint"),
            "attempt_id": attempt_id,
        }
    )
    output_fp = stable_digest({"status": status, "observations": observations})
    now = datetime.now(timezone.utc).isoformat()
    evidence_id = "ev-" + stable_digest(
        {"adapter_id": adapter_id, "req_id": req_id, "input_fp": input_fp, "output_fp": output_fp}
    )[:24]
    return {
        "evidence_id": evidence_id,
        "requirement_id": req_id,
        "adapter_id": adapter_id,
        "adapter_version": adapter_version,
        "status": status,
        "observations": observations,
        "artifact_references": list(artifact_references or []),
        "execution_reference": execution_reference,
        "input_fingerprint": input_fp,
        "output_fingerprint": output_fp,
        "created_at": now,
        "expires_at": None,
        "expiry_policy": expiry_policy,
        "attempt_id": attempt_id,
    }
