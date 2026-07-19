"""Librarian governance decision for Skillsmith proposals (D-060D) and probation review (D-061D)."""

from __future__ import annotations

from dataclasses import dataclass

from app.services.duplicate_skill_auditor_service import DuplicateAuditResult
from app.services.probation_move_trial_service import (
    HURT_QUARANTINE_THRESHOLD,
    MIN_HELPED_RATIO,
    MIN_IRRELEVANT_FOR_REJECT,
    MIN_PROBATION_USAGE,
    HIGH_IRRELEVANT_RATE,
    MAX_HURT_FOR_PROMOTION,
    MAX_IRRELEVANT_RATE_FOR_PROMOTION,
    ProbationTrialEvidence,
)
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


def decide_probation_review(
    trial: ProbationTrialEvidence,
) -> LibrarianDecisionResult:
    """Autonomous probation → active/rejected decision from battle evidence only."""
    count = trial.probation_usage_count
    helped = trial.helped_count
    hurt = trial.hurt_count
    irrelevant = trial.irrelevant_count

    if trial.hallucination_involvement:
        return LibrarianDecisionResult(
            decision="reject_from_probation",
            new_status="rejected",
            reason="Hallucination flagged during probation battles; cannot promote to active.",
        )

    if hurt >= HURT_QUARANTINE_THRESHOLD:
        return LibrarianDecisionResult(
            decision="quarantine_from_probation",
            new_status="rejected",
            reason=f"Repeated hurt outcomes ({hurt} hurt) during probation trial.",
        )

    if hurt >= 1:
        return LibrarianDecisionResult(
            decision="reject_from_probation",
            new_status="rejected",
            reason=f"Hurt outcomes during probation ({hurt} hurt, {helped} helped).",
        )

    if (
        irrelevant >= MIN_IRRELEVANT_FOR_REJECT
        and trial.irrelevant_rate >= HIGH_IRRELEVANT_RATE
    ):
        return LibrarianDecisionResult(
            decision="reject_from_probation",
            new_status="rejected",
            reason=f"High irrelevant usage during probation ({irrelevant}/{count}).",
        )

    if count < MIN_PROBATION_USAGE:
        return LibrarianDecisionResult(
            decision="continue_probation",
            new_status=None,
            reason=f"Only {count} probation uses; minimum {MIN_PROBATION_USAGE} required.",
        )

    if (
        trial.helped_ratio >= MIN_HELPED_RATIO
        and hurt == MAX_HURT_FOR_PROMOTION
        and trial.irrelevant_rate <= MAX_IRRELEVANT_RATE_FOR_PROMOTION
    ):
        return LibrarianDecisionResult(
            decision="promote_to_active",
            new_status="active",
            reason=(
                f"{count} probation uses, {helped} helped, {hurt} hurt, "
                f"{irrelevant} irrelevant — evidence supports active promotion."
            ),
        )

    return LibrarianDecisionResult(
        decision="continue_probation",
        new_status=None,
        reason=(
            f"Mixed probation evidence ({helped} helped, {irrelevant} irrelevant "
            f"of {count} uses); continue battle trials."
        ),
    )
