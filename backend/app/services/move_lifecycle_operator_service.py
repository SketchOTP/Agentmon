"""Operator-initiated move lifecycle actions with proposal gating (D-057)."""

from __future__ import annotations

import hashlib
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime

from app.schemas.moves import MoveSkillUsage
from app.services.move_lifecycle_proposal_service import compute_move_lifecycle_proposal
from app.services.skill_lifecycle_service import SkillLifecycleService
from app.services.skill_usage_service import aggregate_usage_for_skills

LifecycleAction = str

ACTION_PROMOTE_TO_ACTIVE: LifecycleAction = "promote_to_active"
ACTION_ARCHIVE_MOVE: LifecycleAction = "archive_move"
ACTION_QUARANTINE_MOVE: LifecycleAction = "quarantine_move"
ACTION_RESTORE_TO_TESTING: LifecycleAction = "restore_to_testing"

ALL_ACTIONS: frozenset[LifecycleAction] = frozenset(
    {
        ACTION_PROMOTE_TO_ACTIVE,
        ACTION_ARCHIVE_MOVE,
        ACTION_QUARANTINE_MOVE,
        ACTION_RESTORE_TO_TESTING,
    }
)

_PROPOSAL_ALLOWED_ACTIONS: dict[str, frozenset[LifecycleAction]] = {
    "candidate_for_promotion": frozenset({ACTION_PROMOTE_TO_ACTIVE}),
    "candidate_for_archive": frozenset({ACTION_ARCHIVE_MOVE}),
    "candidate_for_quarantine": frozenset({ACTION_QUARANTINE_MOVE, ACTION_ARCHIVE_MOVE}),
    "needs_review": frozenset({ACTION_RESTORE_TO_TESTING, ACTION_ARCHIVE_MOVE}),
    "keep_unproven": frozenset(),
    "continue_testing": frozenset(),
}

_ACTION_TARGET_STATUS: dict[LifecycleAction, str] = {
    ACTION_PROMOTE_TO_ACTIVE: "active",
    ACTION_QUARANTINE_MOVE: "rejected",
    ACTION_RESTORE_TO_TESTING: "probation",
}

_OPERATOR_STATUS_TRANSITIONS: dict[str, frozenset[str]] = {
    "probation": frozenset({"active", "rejected"}),
    "active": frozenset({"probation", "rejected"}),
    "mastered": frozenset({"probation", "rejected"}),
    "candidate": frozenset({"probation", "rejected"}),
    "rejected": frozenset({"probation"}),
}


@dataclass(frozen=True)
class LifecycleActionResult:
    skill_id: str
    action: LifecycleAction
    previous_status: str
    new_status: str
    proposal_at_time: str
    reason: str
    tombstone_id: str | None = None


def allowed_actions_for_proposal(proposal_label: str) -> list[LifecycleAction]:
    allowed = _PROPOSAL_ALLOWED_ACTIONS.get(proposal_label, frozenset())
    return sorted(allowed)


def _usage_for_skill(sqlite: sqlite3.Connection, skill_id: str) -> MoveSkillUsage:
    stats = aggregate_usage_for_skills(sqlite, [skill_id]).get(skill_id, {})
    return MoveSkillUsage(
        usage_count=int(stats.get("usage_count", 0)),
        helped_count=int(stats.get("helped_count", 0)),
        hurt_count=int(stats.get("hurt_count", 0)),
        irrelevant_count=int(stats.get("irrelevant_count", 0)),
        last_used_at=stats.get("last_used_at"),
        last_task_id=stats.get("last_task_id"),
    )


def execute_operator_lifecycle_action(
    lifecycle: SkillLifecycleService,
    sqlite: sqlite3.Connection,
    skill_id: str,
    action: LifecycleAction,
) -> LifecycleActionResult:
    """Apply one operator lifecycle action; never runs automatically."""
    if action not in ALL_ACTIONS:
        raise ValueError(f"unknown lifecycle action: {action}")

    row = lifecycle.get_skill(skill_id)
    if row is None:
        raise ValueError(f"skill {skill_id} not found")

    previous_status = str(row["status"])
    if previous_status == "archived":
        raise ValueError("archived skills cannot be mutated")

    usage = _usage_for_skill(sqlite, skill_id)
    proposal = compute_move_lifecycle_proposal(usage)
    allowed = _PROPOSAL_ALLOWED_ACTIONS.get(proposal.label, frozenset())
    if action not in allowed:
        raise ValueError(
            f"action {action} not allowed for proposal {proposal.label}"
        )

    if action == ACTION_ARCHIVE_MOVE:
        tombstone_id = lifecycle.archive_skill(
            skill_id,
            removal_reason=proposal.reason,
            embedding_hash=hashlib.sha256(skill_id.encode()).hexdigest(),
        )
        return LifecycleActionResult(
            skill_id=skill_id,
            action=action,
            previous_status=previous_status,
            new_status="archived",
            proposal_at_time=proposal.label,
            reason=proposal.reason,
            tombstone_id=tombstone_id,
        )

    new_status = _ACTION_TARGET_STATUS[action]
    if previous_status == new_status:
        raise ValueError(f"skill already in status {new_status}")

    operator_allowed = _OPERATOR_STATUS_TRANSITIONS.get(previous_status, frozenset())
    if new_status not in operator_allowed:
        raise ValueError(
            f"invalid operator status transition: {previous_status} -> {new_status}"
        )

    lifecycle.operator_transition_status(skill_id, new_status)
    return LifecycleActionResult(
        skill_id=skill_id,
        action=action,
        previous_status=previous_status,
        new_status=new_status,
        proposal_at_time=proposal.label,
        reason=proposal.reason,
    )


def audit_details_for_action(result: LifecycleActionResult) -> dict[str, object]:
    """Structured audit payload for move lifecycle mutations."""
    details: dict[str, object] = {
        "skill_id": result.skill_id,
        "previous_status": result.previous_status,
        "new_status": result.new_status,
        "action": result.action,
        "proposal_at_time": result.proposal_at_time,
        "reason": result.reason,
        "operator_initiated": True,
        "created_at": datetime.now(UTC).isoformat(),
    }
    if result.tombstone_id is not None:
        details["tombstone_id"] = result.tombstone_id
    return details
