"""Skillsmith governance scan — auditor, evaluator, librarian (D-060E)."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone

import kuzu

from app.audit.logger import AuditLogger
from app.services.duplicate_skill_auditor_service import (
    DuplicateAuditResult,
    audit_proposed_skill,
)
from app.services.librarian_decision_service import (
    LibrarianDecisionResult,
    decide_librarian,
)
from app.services.skill_evaluator_service import (
    SkillEvaluationResult,
    evaluate_proposed_skill,
)
from app.services.skill_lifecycle_service import SkillLifecycleService
from app.services.skillsmith_proposal_service import SkillProposalRecord

_MAX_DECISIONS_PER_SCAN = 10
_GOVERNANCE_ACTOR = "librarian_governance"


@dataclass(frozen=True)
class GovernanceDecisionRecord:
    skill_id: str
    name: str
    previous_status: str
    new_status: str
    duplicate_audit: DuplicateAuditResult
    evaluation: SkillEvaluationResult
    librarian_decision: LibrarianDecisionResult
    evaluated_at: str


@dataclass(frozen=True)
class GovernanceScanResult:
    evaluated_count: int
    promoted_to_probation: int
    rejected_count: int
    needs_revision_count: int
    decisions: tuple[GovernanceDecisionRecord, ...]


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _load_metadata(row: sqlite3.Row) -> dict:
    try:
        payload = json.loads(str(row["inputs_schema_json"] or "{}"))
    except json.JSONDecodeError:
        payload = {}
    return payload if isinstance(payload, dict) else {}


def _save_governance_metadata(
    sqlite: sqlite3.Connection,
    skill_id: str,
    *,
    duplicate_audit: DuplicateAuditResult,
    evaluation: SkillEvaluationResult,
    librarian_decision: LibrarianDecisionResult,
    evaluated_at: str,
) -> None:
    row = sqlite.execute(
        "SELECT inputs_schema_json FROM skills WHERE id = ?", (skill_id,)
    ).fetchone()
    if row is None:
        raise ValueError(f"skill {skill_id} not found")
    metadata = _load_metadata(row)
    metadata["governance"] = {
        "duplicate_audit": {
            "duplicate_verdict": duplicate_audit.duplicate_verdict,
            "duplicate_risk": duplicate_audit.duplicate_risk,
            "matched_skill_ids": list(duplicate_audit.matched_skill_ids),
            "matched_tombstone_ids": list(duplicate_audit.matched_tombstone_ids),
            "reason": duplicate_audit.reason,
        },
        "evaluation": {
            "evaluation_verdict": evaluation.evaluation_verdict,
            "usefulness_score": evaluation.usefulness_score,
            "safety_score": evaluation.safety_score,
            "repeatability_score": evaluation.repeatability_score,
            "scope_score": evaluation.scope_score,
            "reason": evaluation.reason,
        },
        "librarian_decision": librarian_decision.decision,
        "librarian_reason": librarian_decision.reason,
        "evaluated_at": evaluated_at,
    }
    sqlite.execute(
        "UPDATE skills SET inputs_schema_json = ? WHERE id = ?",
        (json.dumps(metadata, separators=(",", ":")), skill_id),
    )


def _governance_from_metadata(metadata: dict) -> dict | None:
    governance = metadata.get("governance")
    return governance if isinstance(governance, dict) else None


def list_skillsmith_governed_records(
    sqlite: sqlite3.Connection,
) -> list[SkillProposalRecord]:
    from app.services.skillsmith_proposal_service import list_skillsmith_proposals

    return list_skillsmith_proposals(sqlite)


def evaluate_skillsmith_proposals(
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection,
    audit: AuditLogger,
) -> GovernanceScanResult:
    """Run governance on proposed skillsmith moves — autonomous, no operator approval."""
    rows = sqlite.execute(
        """
        SELECT *
        FROM skills
        WHERE status = 'proposed'
        ORDER BY created_at ASC
        """
    ).fetchall()

    lifecycle = SkillLifecycleService(sqlite, kuzu_conn)
    decisions: list[GovernanceDecisionRecord] = []
    promoted = 0
    rejected = 0
    needs_revision = 0

    for row in rows:
        if len(decisions) >= _MAX_DECISIONS_PER_SCAN:
            break
        metadata = _load_metadata(row)
        if not metadata.get("skillsmith"):
            continue

        skill_id = str(row["id"])
        evaluated_at = _utc_now()
        duplicate_audit = audit_proposed_skill(sqlite, row)
        evaluation = evaluate_proposed_skill(row)
        librarian = decide_librarian(
            duplicate_audit=duplicate_audit,
            evaluation=evaluation,
        )

        previous_status = str(row["status"])
        new_status = previous_status

        sqlite.execute("BEGIN IMMEDIATE")
        try:
            _save_governance_metadata(
                sqlite,
                skill_id,
                duplicate_audit=duplicate_audit,
                evaluation=evaluation,
                librarian_decision=librarian,
                evaluated_at=evaluated_at,
            )
            if librarian.new_status is not None:
                lifecycle.governance_transition_status(skill_id, librarian.new_status)
                new_status = librarian.new_status
                if librarian.new_status == "probation":
                    promoted += 1
                elif librarian.new_status == "rejected":
                    rejected += 1
            else:
                needs_revision += 1
            sqlite.commit()
        except Exception:
            sqlite.rollback()
            audit.log(
                actor=_GOVERNANCE_ACTOR,
                action="skillsmith_governance_evaluate",
                resource=f"skill:{skill_id}",
                details={
                    "error": "transaction failed",
                    "librarian_decision": librarian.decision,
                },
                outcome="failure",
            )
            raise

        audit.log(
            actor=_GOVERNANCE_ACTOR,
            action="skillsmith_governance_evaluate",
            resource=f"skill:{skill_id}",
            details={
                "previous_status": previous_status,
                "new_status": new_status,
                "duplicate_verdict": duplicate_audit.duplicate_verdict,
                "duplicate_risk": duplicate_audit.duplicate_risk,
                "evaluation_verdict": evaluation.evaluation_verdict,
                "librarian_decision": librarian.decision,
                "librarian_reason": librarian.reason,
                "matched_skill_ids": list(duplicate_audit.matched_skill_ids),
                "matched_tombstone_ids": list(duplicate_audit.matched_tombstone_ids),
                "evaluated_at": evaluated_at,
                "autonomous": True,
            },
            outcome="success",
        )

        decisions.append(
            GovernanceDecisionRecord(
                skill_id=skill_id,
                name=str(row["name"]),
                previous_status=previous_status,
                new_status=new_status,
                duplicate_audit=duplicate_audit,
                evaluation=evaluation,
                librarian_decision=librarian,
                evaluated_at=evaluated_at,
            )
        )

    return GovernanceScanResult(
        evaluated_count=len(decisions),
        promoted_to_probation=promoted,
        rejected_count=rejected,
        needs_revision_count=needs_revision,
        decisions=tuple(decisions),
    )
