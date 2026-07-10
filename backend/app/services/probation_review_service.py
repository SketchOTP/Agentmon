"""Autonomous probation trial review — evidence scan and Librarian promotion (D-061E)."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone

import kuzu

from app.audit.logger import AuditLogger
from app.services.librarian_decision_service import (
    LibrarianDecisionResult,
    decide_probation_review,
)
from app.services.probation_move_trial_service import (
    ProbationTrialEvidence,
    evaluate_probation_trial,
    trial_status_label,
)
from app.services.skill_lifecycle_service import SkillLifecycleService

_MAX_REVIEWS_PER_SCAN = 20
_PROBATION_REVIEW_ACTOR = "librarian_probation_review"


@dataclass(frozen=True)
class ProbationReviewRecord:
    skill_id: str
    name: str
    previous_status: str
    new_status: str
    trial: ProbationTrialEvidence
    trial_status: str
    librarian_decision: LibrarianDecisionResult
    reviewed_at: str


@dataclass(frozen=True)
class ProbationReviewScanResult:
    reviewed_count: int
    promoted_to_active: int
    continued_probation: int
    rejected_count: int
    quarantined_count: int
    decisions: tuple[ProbationReviewRecord, ...]


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _load_metadata(row: sqlite3.Row) -> dict:
    try:
        payload = json.loads(str(row["inputs_schema_json"] or "{}"))
    except json.JSONDecodeError:
        payload = {}
    return payload if isinstance(payload, dict) else {}


def _save_probation_review_metadata(
    sqlite: sqlite3.Connection,
    skill_id: str,
    *,
    trial: ProbationTrialEvidence,
    trial_status: str,
    librarian: LibrarianDecisionResult,
    reviewed_at: str,
) -> None:
    row = sqlite.execute(
        "SELECT inputs_schema_json FROM skills WHERE id = ?", (skill_id,)
    ).fetchone()
    if row is None:
        raise ValueError(f"skill {skill_id} not found")
    metadata = _load_metadata(row)
    metadata["probation_review"] = {
        "trial_status": trial_status,
        "probation_usage_count": trial.probation_usage_count,
        "helped_count": trial.helped_count,
        "hurt_count": trial.hurt_count,
        "irrelevant_count": trial.irrelevant_count,
        "undetermined_count": trial.undetermined_count,
        "hallucination_involvement": trial.hallucination_involvement,
        "average_task_score": trial.average_task_score,
        "evidence_task_ids": list(trial.evidence_task_ids),
        "librarian_decision": librarian.decision,
        "librarian_reason": librarian.reason,
        "reviewed_at": reviewed_at,
    }
    sqlite.execute(
        "UPDATE skills SET inputs_schema_json = ? WHERE id = ?",
        (json.dumps(metadata, separators=(",", ":")), skill_id),
    )


def probation_review_from_metadata(metadata: dict) -> dict | None:
    review = metadata.get("probation_review")
    return review if isinstance(review, dict) else None


def review_probation_moves(
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection,
    audit: AuditLogger,
) -> ProbationReviewScanResult:
    """Scan probation moves, evaluate trial evidence, apply Librarian decisions."""
    rows = sqlite.execute(
        """
        SELECT *
        FROM skills
        WHERE status = 'probation'
        ORDER BY created_at ASC
        """
    ).fetchall()

    lifecycle = SkillLifecycleService(sqlite, kuzu_conn)
    decisions: list[ProbationReviewRecord] = []
    promoted = continued = rejected = quarantined = 0

    for row in rows:
        if len(decisions) >= _MAX_REVIEWS_PER_SCAN:
            break

        skill_id = str(row["id"])
        reviewed_at = _utc_now()
        trial = evaluate_probation_trial(sqlite, skill_id)
        trial_status = trial_status_label(trial)
        librarian = decide_probation_review(trial)

        previous_status = str(row["status"])
        new_status = previous_status

        sqlite.execute("BEGIN IMMEDIATE")
        try:
            _save_probation_review_metadata(
                sqlite,
                skill_id,
                trial=trial,
                trial_status=trial_status,
                librarian=librarian,
                reviewed_at=reviewed_at,
            )
            if librarian.new_status is not None:
                lifecycle.probation_governance_transition(
                    skill_id, librarian.new_status
                )
                new_status = librarian.new_status
                if librarian.decision == "promote_to_active":
                    promoted += 1
                elif librarian.decision == "quarantine_from_probation":
                    quarantined += 1
                    rejected += 1
                elif librarian.new_status == "rejected":
                    rejected += 1
            else:
                continued += 1
            sqlite.commit()
        except Exception:
            sqlite.rollback()
            audit.log(
                actor=_PROBATION_REVIEW_ACTOR,
                action="probation_review_evaluate",
                resource=f"skill:{skill_id}",
                details={
                    "error": "transaction failed",
                    "librarian_decision": librarian.decision,
                },
                outcome="failure",
            )
            raise

        audit.log(
            actor=_PROBATION_REVIEW_ACTOR,
            action="probation_review_evaluate",
            resource=f"skill:{skill_id}",
            details={
                "previous_status": previous_status,
                "new_status": new_status,
                "trial_status": trial_status,
                "probation_usage_count": trial.probation_usage_count,
                "helped_count": trial.helped_count,
                "hurt_count": trial.hurt_count,
                "irrelevant_count": trial.irrelevant_count,
                "undetermined_count": trial.undetermined_count,
                "hallucination_involvement": trial.hallucination_involvement,
                "average_task_score": trial.average_task_score,
                "evidence_task_ids": list(trial.evidence_task_ids),
                "librarian_decision": librarian.decision,
                "librarian_reason": librarian.reason,
                "reviewed_at": reviewed_at,
                "autonomous": True,
            },
            outcome="success",
        )

        decisions.append(
            ProbationReviewRecord(
                skill_id=skill_id,
                name=str(row["name"]),
                previous_status=previous_status,
                new_status=new_status,
                trial=trial,
                trial_status=trial_status,
                librarian_decision=librarian,
                reviewed_at=reviewed_at,
            )
        )

    return ProbationReviewScanResult(
        reviewed_count=len(decisions),
        promoted_to_active=promoted,
        continued_probation=continued,
        rejected_count=rejected,
        quarantined_count=quarantined,
        decisions=tuple(decisions),
    )
