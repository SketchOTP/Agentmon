"""Moves API — equipped skills and declarative skill lifecycle."""

from __future__ import annotations

import sqlite3

import kuzu
from fastapi import APIRouter, Depends, HTTPException, Request

from app.audit.logger import AuditLogger
from app.permissions.models import PermissionScope, check_permission
from app.schemas.moves import (
    ArchiveMoveRequest,
    ArchiveMoveResponse,
    CreateMoveRequest,
    MoveLifecycleActionRequest,
    MoveLifecycleActionResponse,
    MoveSkill,
    MoveSkillUsage,
    MovesResponse,
    PatchMoveRequest,
    SkillsmithGovernanceDecision,
    SkillsmithGovernanceScanResponse,
    SkillsmithProposal,
    SkillsmithProposalScanResponse,
    SkillsmithProposalsResponse,
)
from app.services.move_lifecycle_operator_service import (
    allowed_actions_for_proposal,
    audit_details_for_action,
    execute_operator_lifecycle_action,
)
from app.services.move_lifecycle_proposal_service import compute_move_lifecycle_proposal
from app.services.move_readiness_service import compute_move_readiness
from app.services.skill_lifecycle_service import SkillLifecycleService
from app.services.skill_usage_service import aggregate_usage_for_skills
from app.services.skillsmith_governance_service import evaluate_skillsmith_proposals
from app.services.skillsmith_proposal_service import (
    SkillProposalRecord,
    list_skillsmith_proposals,
    scan_and_propose_moves,
)

router = APIRouter(prefix="/api/moves", tags=["moves"])


def _sqlite(request: Request) -> sqlite3.Connection:
    return request.app.state.sqlite


def _kuzu(request: Request) -> kuzu.Connection:
    return request.app.state.kuzu


def _audit(request: Request) -> AuditLogger:
    return request.app.state.audit


def _lifecycle(
    sqlite: sqlite3.Connection = Depends(_sqlite),
    kuzu_conn: kuzu.Connection = Depends(_kuzu),
) -> SkillLifecycleService:
    return SkillLifecycleService(sqlite, kuzu_conn)


def _require_modify_skills(actor: str = "operator") -> None:
    if not check_permission(actor, PermissionScope.MODIFY_SKILLS):
        raise HTTPException(status_code=403, detail="permission denied: modify_skills")


def move_slot_capacity(level: int) -> int:
    """Active skill slots per PROJECT_GOAL §14.4."""
    if level >= 40:
        return 16
    if level >= 20:
        return 12
    if level >= 10:
        return 8
    if level >= 5:
        return 6
    return 4


def _row_to_move_skill(
    row: sqlite3.Row,
    usage_stats: dict[str, dict] | None = None,
) -> MoveSkill:
    stats = (usage_stats or {}).get(row["id"], {})
    usage = MoveSkillUsage(
        usage_count=int(stats.get("usage_count", 0)),
        helped_count=int(stats.get("helped_count", 0)),
        hurt_count=int(stats.get("hurt_count", 0)),
        irrelevant_count=int(stats.get("irrelevant_count", 0)),
        last_used_at=stats.get("last_used_at"),
        last_task_id=stats.get("last_task_id"),
    )
    readiness = compute_move_readiness(usage)
    proposal = compute_move_lifecycle_proposal(usage)
    return MoveSkill(
        id=row["id"],
        name=row["name"],
        purpose=row["purpose"],
        domain=row["domain"],
        status=row["status"],
        trust_level=row["trust_level"],
        usage=usage,
        readiness_label=readiness.label,
        readiness_reason=readiness.reason,
        lifecycle_proposal=proposal.label,
        lifecycle_proposal_reason=proposal.reason,
        allowed_lifecycle_actions=allowed_actions_for_proposal(proposal.label),
    )


def _proposal_to_schema(record: SkillProposalRecord) -> SkillsmithProposal:
    return SkillsmithProposal(
        id=record.id,
        name=record.name,
        purpose=record.purpose,
        domain=record.domain,
        procedure=record.procedure,
        status=record.status,
        evidence_task_ids=record.evidence_task_ids,
        evidence_task_count=len(record.evidence_task_ids),
        confidence=record.confidence,
        proposal_reason=record.proposal_reason,
        duplicate_risk=record.duplicate_risk,
        safety_notes=record.safety_notes,
        duplicate_verdict=record.duplicate_verdict,
        evaluation_verdict=record.evaluation_verdict,
        librarian_decision=record.librarian_decision,
        librarian_reason=record.librarian_reason,
        governance_evaluated_at=record.governance_evaluated_at or None,
        usefulness_score=record.usefulness_score,
        safety_score=record.safety_score,
        repeatability_score=record.repeatability_score,
        scope_score=record.scope_score,
    )


@router.get("", response_model=MovesResponse)
def list_moves(
    sqlite: sqlite3.Connection = Depends(_sqlite),
    lifecycle: SkillLifecycleService = Depends(_lifecycle),
) -> MovesResponse:
    row = sqlite.execute(
        "SELECT level FROM agents ORDER BY created_at ASC LIMIT 1"
    ).fetchone()
    if row is None:
        raise HTTPException(
            status_code=409,
            detail="no active agent; complete Origin Sequence first",
        )
    level = int(row["level"])
    capacity = move_slot_capacity(level)
    skill_rows = lifecycle.list_equipped_moves(level, slot_capacity=capacity)
    skill_ids = [str(r["id"]) for r in skill_rows]
    usage_stats = aggregate_usage_for_skills(sqlite, skill_ids)
    skills = [_row_to_move_skill(r, usage_stats) for r in skill_rows]
    return MovesResponse(
        agent_level=level,
        slot_capacity=capacity,
        skills=skills,
        total=len(skills),
    )


@router.get("/skillsmith-proposals", response_model=SkillsmithProposalsResponse)
def get_skillsmith_proposals(
    sqlite: sqlite3.Connection = Depends(_sqlite),
) -> SkillsmithProposalsResponse:
    """List Skillsmith candidate proposals — never equipped or auto-selected."""
    proposals = [_proposal_to_schema(item) for item in list_skillsmith_proposals(sqlite)]
    return SkillsmithProposalsResponse(proposals=proposals, total=len(proposals))


@router.post("/skillsmith-proposals/scan", response_model=SkillsmithProposalScanResponse)
def run_skillsmith_proposal_scan(
    sqlite: sqlite3.Connection = Depends(_sqlite),
    kuzu_conn: kuzu.Connection = Depends(_kuzu),
) -> SkillsmithProposalScanResponse:
    """Scan battle history and persist candidate proposals only (no activation)."""
    result = scan_and_propose_moves(sqlite, kuzu_conn)
    proposals = [_proposal_to_schema(item) for item in result.proposals]
    return SkillsmithProposalScanResponse(
        proposals_created=result.proposals_created,
        proposals=proposals,
        skipped_duplicate=result.skipped_duplicate,
        skipped_insufficient_evidence=result.skipped_insufficient_evidence,
    )


@router.post(
    "/skillsmith-proposals/evaluate",
    response_model=SkillsmithGovernanceScanResponse,
)
def run_skillsmith_governance_evaluate(
    sqlite: sqlite3.Connection = Depends(_sqlite),
    kuzu_conn: kuzu.Connection = Depends(_kuzu),
    audit: AuditLogger = Depends(_audit),
) -> SkillsmithGovernanceScanResponse:
    """Autonomous governance scan — auditor, evaluator, librarian; no operator approval."""
    result = evaluate_skillsmith_proposals(sqlite, kuzu_conn, audit)
    decisions = [
        SkillsmithGovernanceDecision(
            skill_id=item.skill_id,
            name=item.name,
            previous_status=item.previous_status,
            new_status=item.new_status,
            duplicate_verdict=item.duplicate_audit.duplicate_verdict,
            duplicate_risk=item.duplicate_audit.duplicate_risk,
            evaluation_verdict=item.evaluation.evaluation_verdict,
            librarian_decision=item.librarian_decision.decision,
            librarian_reason=item.librarian_decision.reason,
            evaluated_at=item.evaluated_at,
        )
        for item in result.decisions
    ]
    return SkillsmithGovernanceScanResponse(
        evaluated_count=result.evaluated_count,
        promoted_to_probation=result.promoted_to_probation,
        rejected_count=result.rejected_count,
        needs_revision_count=result.needs_revision_count,
        decisions=decisions,
    )


@router.post("", response_model=MoveSkill, status_code=201)
def create_move(
    body: CreateMoveRequest,
    actor: str = "operator",
    lifecycle: SkillLifecycleService = Depends(_lifecycle),
    audit: AuditLogger = Depends(_audit),
) -> MoveSkill:
    _require_modify_skills(actor)
    try:
        skill_id = lifecycle.create_skill(
            name=body.name,
            purpose=body.purpose,
            domain=body.domain,
            procedure=body.procedure,
        )
    except Exception as exc:
        audit.log(
            actor=actor,
            action="create_skill",
            resource="skill:new",
            details={"name": body.name, "error": str(exc)},
            outcome="failure",
        )
        raise HTTPException(status_code=500, detail="skill creation failed") from exc

    row = lifecycle.get_skill(skill_id)
    assert row is not None
    audit.log(
        actor=actor,
        action="create_skill",
        resource=f"skill:{skill_id}",
        details={"name": body.name, "domain": body.domain, "status": row["status"]},
        outcome="success",
    )
    return _row_to_move_skill(row)


@router.patch("/{skill_id}", response_model=MoveSkill)
def patch_move(
    skill_id: str,
    body: PatchMoveRequest,
    actor: str = "operator",
    lifecycle: SkillLifecycleService = Depends(_lifecycle),
    audit: AuditLogger = Depends(_audit),
) -> MoveSkill:
    _require_modify_skills(actor)
    if body.status is None and body.pinned is None:
        raise HTTPException(status_code=400, detail="no fields to update")

    try:
        if body.status is not None:
            lifecycle.transition_status(skill_id, body.status)
        if body.pinned is not None:
            lifecycle.set_pinned(skill_id, body.pinned)
    except ValueError as exc:
        audit.log(
            actor=actor,
            action="update_skill",
            resource=f"skill:{skill_id}",
            details={"error": str(exc)},
            outcome="failure",
        )
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        audit.log(
            actor=actor,
            action="update_skill",
            resource=f"skill:{skill_id}",
            details={"error": str(exc)},
            outcome="failure",
        )
        raise HTTPException(status_code=500, detail="skill update failed") from exc

    row = lifecycle.get_skill(skill_id)
    if row is None:
        raise HTTPException(status_code=404, detail=f"skill {skill_id} not found")

    audit.log(
        actor=actor,
        action="update_skill",
        resource=f"skill:{skill_id}",
        details={
            "status": body.status,
            "pinned": body.pinned,
            "result_status": row["status"],
        },
        outcome="success",
    )
    return _row_to_move_skill(row)


@router.post("/{skill_id}/archive", response_model=ArchiveMoveResponse)
def archive_move(
    skill_id: str,
    body: ArchiveMoveRequest,
    actor: str = "operator",
    lifecycle: SkillLifecycleService = Depends(_lifecycle),
    audit: AuditLogger = Depends(_audit),
) -> ArchiveMoveResponse:
    _require_modify_skills(actor)
    try:
        tombstone_id = lifecycle.archive_skill(
            skill_id,
            removal_reason=body.removal_reason,
            embedding_hash=body.embedding_hash,
        )
    except ValueError as exc:
        audit.log(
            actor=actor,
            action="archive_skill",
            resource=f"skill:{skill_id}",
            details={"error": str(exc)},
            outcome="failure",
        )
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        audit.log(
            actor=actor,
            action="archive_skill",
            resource=f"skill:{skill_id}",
            details={"error": str(exc)},
            outcome="failure",
        )
        raise HTTPException(status_code=500, detail="skill archive failed") from exc

    audit.log(
        actor=actor,
        action="archive_skill",
        resource=f"skill:{skill_id}",
        details={
            "tombstone_id": tombstone_id,
            "removal_reason": body.removal_reason,
        },
        outcome="success",
    )
    return ArchiveMoveResponse(skill_id=skill_id, tombstone_id=tombstone_id)


@router.post("/{skill_id}/lifecycle-action", response_model=MoveLifecycleActionResponse)
def apply_lifecycle_action(
    skill_id: str,
    body: MoveLifecycleActionRequest,
    actor: str = "operator",
    sqlite: sqlite3.Connection = Depends(_sqlite),
    lifecycle: SkillLifecycleService = Depends(_lifecycle),
    audit: AuditLogger = Depends(_audit),
) -> MoveLifecycleActionResponse:
    """Explicit operator Librarian action — never invoked by read/list paths."""
    _require_modify_skills(actor)
    try:
        result = execute_operator_lifecycle_action(
            lifecycle, sqlite, skill_id, body.action
        )
    except ValueError as exc:
        audit.log(
            actor=actor,
            action="move_lifecycle_action",
            resource=f"skill:{skill_id}",
            details={
                "requested_action": body.action,
                "error": str(exc),
                "operator_initiated": True,
            },
            outcome="failure",
        )
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        audit.log(
            actor=actor,
            action="move_lifecycle_action",
            resource=f"skill:{skill_id}",
            details={
                "requested_action": body.action,
                "error": str(exc),
                "operator_initiated": True,
            },
            outcome="failure",
        )
        raise HTTPException(status_code=500, detail="lifecycle action failed") from exc

    audit.log(
        actor=actor,
        action="move_lifecycle_action",
        resource=f"skill:{skill_id}",
        details=audit_details_for_action(result),
        outcome="success",
    )
    return MoveLifecycleActionResponse(
        skill_id=result.skill_id,
        action=result.action,
        previous_status=result.previous_status,
        new_status=result.new_status,
        proposal_at_time=result.proposal_at_time,
        reason=result.reason,
        tombstone_id=result.tombstone_id,
    )
