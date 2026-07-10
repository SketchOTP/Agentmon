"""Read-only lifecycle proposals derived from move readiness telemetry (D-056)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Never

from app.schemas.moves import MoveSkillUsage
from app.services.move_readiness_service import MoveReadiness, compute_move_readiness

LifecycleProposalLabel = str

_READINESS_TO_PROPOSAL: dict[str, LifecycleProposalLabel] = {
    "unproven": "keep_unproven",
    "testing": "continue_testing",
    "reliable": "candidate_for_promotion",
    "needs_review": "needs_review",
    "harmful": "candidate_for_quarantine",
    "dormant": "candidate_for_archive",
}


@dataclass(frozen=True)
class MoveLifecycleProposal:
    label: LifecycleProposalLabel
    reason: str


def _proposal_reason(
    proposal: LifecycleProposalLabel,
    usage: MoveSkillUsage,
    readiness: MoveReadiness,
) -> str:
    count = usage.usage_count
    helped = usage.helped_count
    hurt = usage.hurt_count

    if proposal == "keep_unproven":
        return "No battle usage yet."
    if proposal == "continue_testing":
        return f"Only {count} uses; minimum evidence not met."
    if proposal == "candidate_for_promotion":
        return f"{count} uses, {helped} helped, {hurt} hurt."
    if proposal == "needs_review":
        if "irrelevant" in readiness.reason.lower():
            return "High irrelevant rate."
        if hurt >= 1:
            return f"Mixed outcomes ({helped} helped, {hurt} hurt)."
        return "Mixed or weak evidence."
    if proposal == "candidate_for_quarantine":
        return f"{count} uses, {hurt} hurt outcomes."
    if proposal == "candidate_for_archive":
        return "No use in more than 30 days."
    return readiness.reason


def compute_move_lifecycle_proposal(
    usage: MoveSkillUsage,
    *,
    now: datetime | None = None,
) -> MoveLifecycleProposal:
    """Map readiness telemetry to a reviewable lifecycle proposal — no skill mutation."""
    readiness = compute_move_readiness(usage, now=now)
    proposal_label = _READINESS_TO_PROPOSAL.get(readiness.label)
    if proposal_label is None:
        _assert_never_readiness(readiness.label)
    reason = _proposal_reason(proposal_label, usage, readiness)
    return MoveLifecycleProposal(label=proposal_label, reason=reason)


def _assert_never_readiness(label: str) -> Never:
    raise ValueError(f"unknown readiness label: {label}")
