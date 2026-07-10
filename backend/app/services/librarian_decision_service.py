"""Librarian governance decision for Skillsmith proposals (D-060D)."""

from __future__ import annotations

from dataclasses import dataclass

from app.services.duplicate_skill_auditor_service import DuplicateAuditResult
from app.services.skill_evaluator_service import SkillEvaluationResult


@dataclass(frozen=True)
class LibrarianDecisionResult:
    decision: str
    new_status: str | None
    reason: str


def decide_librarian(
    *,
    duplicate_audit: DuplicateAuditResult,
    evaluation: SkillEvaluationResult,
) -> LibrarianDecisionResult:
    """Combine auditor and evaluator outputs into a governance decision."""
    if duplicate_audit.duplicate_verdict == "tombstone_match":
        return LibrarianDecisionResult(
            decision="reject_duplicate",
            new_status="rejected",
            reason=duplicate_audit.reason,
        )

    if duplicate_audit.duplicate_verdict == "likely_duplicate":
        return LibrarianDecisionResult(
            decision="reject_duplicate",
            new_status="rejected",
            reason=duplicate_audit.reason,
        )

    if evaluation.evaluation_verdict == "reject":
        if evaluation.safety_score < 50:
            return LibrarianDecisionResult(
                decision="reject_unsafe",
                new_status="rejected",
                reason=evaluation.reason,
            )
        return LibrarianDecisionResult(
            decision="reject_low_value",
            new_status="rejected",
            reason=evaluation.reason,
        )

    if duplicate_audit.duplicate_verdict == "possible_duplicate":
        if evaluation.evaluation_verdict == "approve_for_probation":
            return LibrarianDecisionResult(
                decision="needs_revision",
                new_status=None,
                reason=(
                    f"{duplicate_audit.reason} "
                    f"Evaluator approved but duplicate risk requires revision."
                ),
            )
        return LibrarianDecisionResult(
            decision="reject_duplicate",
            new_status="rejected",
            reason=duplicate_audit.reason,
        )

    if evaluation.evaluation_verdict == "needs_revision":
        return LibrarianDecisionResult(
            decision="needs_revision",
            new_status=None,
            reason=evaluation.reason,
        )

    if evaluation.evaluation_verdict == "approve_for_probation":
        if duplicate_audit.duplicate_verdict == "none":
            return LibrarianDecisionResult(
                decision="promote_to_probation",
                new_status="probation",
                reason=evaluation.reason,
            )
        return LibrarianDecisionResult(
            decision="needs_revision",
            new_status=None,
            reason=(
                f"{evaluation.reason} Duplicate audit: {duplicate_audit.reason}"
            ),
        )

    return LibrarianDecisionResult(
        decision="reject_low_value",
        new_status="rejected",
        reason=evaluation.reason or "Governance could not approve proposal.",
    )
