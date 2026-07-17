"""Evidence grounding adapter — claim refs + Truth Auditor checks (D-112)."""

from __future__ import annotations

from typing import Any

from app.task_verification.adapters.base import build_evidence
from app.task_verification.models import INSUFFICIENT, INVALID, SUPPORTS_FAIL, SUPPORTS_PASS

ADAPTER_ID = "evidence-grounding-verifier-v1"
ADAPTER_VERSION = "1"


class EvidenceGroundingAdapter:
    adapter_id = ADAPTER_ID
    adapter_version = ADAPTER_VERSION
    supported_modes = ("evidence_grounding", "claim_support", "citation_presence")

    def run(self, requirement: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        """Grounding evidence supports the grounding requirement only — never whole-task completion."""
        claim_id = str(requirement.get("claim_id") or requirement.get("source_reference") or "")
        required_refs = list(requirement.get("required_references") or [])
        available_refs = set(str(r) for r in (context.get("available_references") or []))
        ta = context.get("truth_auditor_result") or {}
        ta_trusted = bool(ta.get("trusted"))
        critical_unsupported = list(ta.get("critical_unsupported_claims") or [])

        missing_refs = [r for r in required_refs if r not in available_refs]
        if missing_refs:
            return build_evidence(
                requirement=requirement,
                adapter_id=ADAPTER_ID,
                adapter_version=ADAPTER_VERSION,
                status=INVALID,
                observations={
                    "reason": "missing_claim_references",
                    "claim_id": claim_id,
                    "missing": missing_refs,
                },
                context=context,
            )

        if requirement.get("truth_auditor_trusted_required", True) and not ta_trusted:
            return build_evidence(
                requirement=requirement,
                adapter_id=ADAPTER_ID,
                adapter_version=ADAPTER_VERSION,
                status=INSUFFICIENT,
                observations={"reason": "truth_auditor_not_trusted", "claim_id": claim_id},
                context=context,
            )

        if critical_unsupported:
            return build_evidence(
                requirement=requirement,
                adapter_id=ADAPTER_ID,
                adapter_version=ADAPTER_VERSION,
                status=SUPPORTS_FAIL,
                observations={
                    "reason": "critical_unsupported_claims",
                    "claim_id": claim_id,
                    "unsupported": critical_unsupported,
                },
                context=context,
            )

        # Truth Auditor alone cannot prove task completion — grounding req may pass locally.
        ta_only = bool(context.get("truth_auditor_only_evidence"))
        if ta_only:
            return build_evidence(
                requirement=requirement,
                adapter_id=ADAPTER_ID,
                adapter_version=ADAPTER_VERSION,
                status=INSUFFICIENT,
                observations={"reason": "truth_auditor_alone_insufficient_for_completion", "claim_id": claim_id},
                context=context,
            )

        return build_evidence(
            requirement=requirement,
            adapter_id=ADAPTER_ID,
            adapter_version=ADAPTER_VERSION,
            status=SUPPORTS_PASS,
            observations={"reason": "claims_grounded", "claim_id": claim_id, "reference_count": len(required_refs)},
            context=context,
        )
