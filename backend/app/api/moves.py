"""Moves API — equipped skills and declarative skill lifecycle."""

from __future__ import annotations

import json
import sqlite3

import kuzu
from fastapi import APIRouter, Depends, HTTPException, Request

from app.audit.logger import AuditLogger
from app.permissions.models import PermissionScope, check_permission
from app.schemas.moves import (
    ArchiveMoveRequest,
    ArchiveMoveResponse,
    CreateMoveRequest,
    MasteryGovernanceSummary,
    MasteryReviewDecision,
    MasteryReviewScanResponse,
    MoveLifecycleActionRequest,
    MoveLifecycleActionResponse,
    MoveSkill,
    MoveSkillUsage,
    MovesResponse,
    PatchMoveRequest,
    ProbationReviewDecision,
    ProbationReviewScanResponse,
    ProbationTrialSummary,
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
from app.services.move_mastery_governance_service import (
    mastery_governance_from_metadata,
    review_mastery_moves,
)
from app.services.move_mastery_readiness_service import (
    MasteryReadiness,
    evaluate_mastery_readiness,
)
from app.services.move_readiness_service import compute_move_readiness
from app.services.probation_review_service import probation_review_from_metadata, review_probation_moves
from app.services.probation_move_trial_service import evaluate_probation_trial, trial_status_label
from app.services.skill_lifecycle_service import SkillLifecycleService
from app.services.skill_usage_service import aggregate_usage_for_skills
from app.services.skillsmith_governance_service import evaluate_skillsmith_proposals
from app.services.xp_service import MASTERY_XP_REWARD, load_mastery_xp_for_skill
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


def _load_skill_metadata(row: sqlite3.Row) -> dict:
    try:
        payload = json.loads(str(row["inputs_schema_json"] or "{}"))
    except json.JSONDecodeError:
        payload = {}
    return payload if isinstance(payload, dict) else {}


def _probation_trial_for_skill(
    sqlite: sqlite3.Connection,
    row: sqlite3.Row,
    usage: MoveSkillUsage,
) -> ProbationTrialSummary:
    status = str(row["status"])
    metadata = _load_skill_metadata(row)
    stored = probation_review_from_metadata(metadata)

    if status == "probation":
        trial = evaluate_probation_trial(sqlite, str(row["id"]))
        trial_status = trial_status_label(trial)
        return ProbationTrialSummary(
            trial_status=trial_status,
            trial_evidence_count=trial.probation_usage_count,
            undetermined_count=trial.undetermined_count,
            hallucination_involvement=trial.hallucination_involvement,
            average_task_score=trial.average_task_score,
            probation_decision=str(stored.get("librarian_decision", "")) if stored else "",
            probation_decision_reason=str(stored.get("librarian_reason", "")) if stored else "",
            evidence_task_ids=list(trial.evidence_task_ids),
            reviewed_at=stored.get("reviewed_at") if stored else None,
        )

    if stored:
        return ProbationTrialSummary(
            trial_status=str(stored.get("trial_status", "")),
            trial_evidence_count=int(stored.get("probation_usage_count", 0)),
            undetermined_count=int(stored.get("undetermined_count", 0)),
            hallucination_involvement=bool(stored.get("hallucination_involvement", False)),
            average_task_score=stored.get("average_task_score"),
            probation_decision=str(stored.get("librarian_decision", "")),
            probation_decision_reason=str(stored.get("librarian_reason", "")),
            evidence_task_ids=list(stored.get("evidence_task_ids", [])),
            reviewed_at=stored.get("reviewed_at"),
        )
    return ProbationTrialSummary()


def _mastery_governance_for_skill(
    row: sqlite3.Row,
    *,
    mastery: MasteryReadiness | None,
) -> MasteryGovernanceSummary:
    status = str(row["status"])
    metadata = _load_skill_metadata(row)
    stored = mastery_governance_from_metadata(metadata)
    blocking = list(mastery.blocking_reasons) if mastery else []
    evidence_ids = list(mastery.evidence_task_ids) if mastery else []

    if status == "mastered":
        decision = str(stored.get("decision", "promote_to_mastered")) if stored else "promote_to_mastered"
        return MasteryGovernanceSummary(
            mastery_status="Mastered",
            mastery_decision=decision,
            mastery_decision_reason=str(stored.get("reason", "")) if stored else "",
            evidence_count=int(stored.get("evidence_count", len(evidence_ids))) if stored else len(evidence_ids),
            blocking_reasons=list(stored.get("blocking_reasons", blocking)) if stored else blocking,
            reviewed_at=stored.get("reviewed_at") if stored else None,
        )

    if stored:
        return MasteryGovernanceSummary(
            mastery_status="Active",
            mastery_decision=str(stored.get("decision", "")),
            mastery_decision_reason=str(stored.get("reason", "")),
            evidence_count=int(stored.get("evidence_count", len(evidence_ids))),
            blocking_reasons=list(stored.get("blocking_reasons", blocking)),
            reviewed_at=stored.get("reviewed_at"),
        )

    if mastery and status == "active":
        return MasteryGovernanceSummary(
            mastery_status="Active",
            mastery_decision="",
            mastery_decision_reason=mastery.readiness_reason,
            evidence_count=len(evidence_ids),
            blocking_reasons=blocking,
            reviewed_at=None,
        )

    return MasteryGovernanceSummary()


def _row_to_move_skill(
    row: sqlite3.Row,
    usage_stats: dict[str, dict] | None = None,
    *,
    sqlite: sqlite3.Connection | None = None,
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
    probation_trial = (
        _probation_trial_for_skill(sqlite, row, usage)
        if sqlite is not None
        else ProbationTrialSummary()
    )
    mastery = (
        evaluate_mastery_readiness(sqlite, row)
        if sqlite is not None and str(row["status"]) == "active"
        else None
    )
    mastery_governance = (
        _mastery_governance_for_skill(row, mastery=mastery)
        if sqlite is not None
        else MasteryGovernanceSummary()
    )
    mastery_xp_awarded, mastery_xp_delta = (
        load_mastery_xp_for_skill(sqlite, str(row["id"]))
        if sqlite is not None
        else (False, 0)
    )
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
        probation_trial=probation_trial,
        mastery_readiness_label=mastery.mastery_readiness_label if mastery else "",
        mastery_readiness_score=mastery.mastery_readiness_score if mastery else 0.0,
        mastery_readiness_reason=mastery.readiness_reason if mastery else "",
        mastery_blocking_reasons=list(mastery.blocking_reasons) if mastery else [],
        mastery_evidence_task_ids=list(mastery.evidence_task_ids) if mastery else [],
        mastery_governance=mastery_governance,
        mastery_xp_awarded=mastery_xp_awarded,
        mastery_xp_delta=mastery_xp_delta,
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
    skills = [_row_to_move_skill(r, usage_stats, sqlite=sqlite) for r in skill_rows]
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


@router.post("/probation/review", response_model=ProbationReviewScanResponse)
def run_probation_review(
    sqlite: sqlite3.Connection = Depends(_sqlite),
    kuzu_conn: kuzu.Connection = Depends(_kuzu),
    audit: AuditLogger = Depends(_audit),
) -> ProbationReviewScanResponse:
    """Autonomous probation trial review — promote to active or reject from evidence."""
    result = review_probation_moves(sqlite, kuzu_conn, audit)
    decisions = [
        ProbationReviewDecision(
            skill_id=item.skill_id,
            name=item.name,
            previous_status=item.previous_status,
            new_status=item.new_status,
            trial_status=item.trial_status,
            probation_usage_count=item.trial.probation_usage_count,
            helped_count=item.trial.helped_count,
            hurt_count=item.trial.hurt_count,
            irrelevant_count=item.trial.irrelevant_count,
            undetermined_count=item.trial.undetermined_count,
            hallucination_involvement=item.trial.hallucination_involvement,
            average_task_score=item.trial.average_task_score,
            evidence_task_ids=list(item.trial.evidence_task_ids),
            librarian_decision=item.librarian_decision.decision,
            librarian_reason=item.librarian_decision.reason,
            reviewed_at=item.reviewed_at,
        )
        for item in result.decisions
    ]
    return ProbationReviewScanResponse(
        reviewed_count=result.reviewed_count,
        promoted_to_active=result.promoted_to_active,
        continued_probation=result.continued_probation,
        rejected_count=result.rejected_count,
        quarantined_count=result.quarantined_count,
        decisions=decisions,
    )


@router.post("/mastery/review", response_model=MasteryReviewScanResponse)
def run_mastery_review(
    request: Request,
    sqlite: sqlite3.Connection = Depends(_sqlite),
    kuzu_conn: kuzu.Connection = Depends(_kuzu),
    audit: AuditLogger = Depends(_audit),
) -> MasteryReviewScanResponse:
    """Autonomous mastery gate — promote eligible active moves to mastered from evidence."""
    config = request.app.state.config
    mastery_xp_reward = getattr(config, "mastery_xp_reward", MASTERY_XP_REWARD)
    result = review_mastery_moves(
        sqlite,
        kuzu_conn,
        audit,
        mastery_xp_reward=mastery_xp_reward,
    )
    decisions = [
        MasteryReviewDecision(
            skill_id=item.skill_id,
            name=item.name,
            previous_status=item.previous_status,
            new_status=item.new_status,
            readiness_label=item.readiness.mastery_readiness_label,
            readiness_score=item.readiness.mastery_readiness_score,
            evidence_task_ids=list(item.readiness.evidence_task_ids),
            blocking_reasons=list(item.readiness.blocking_reasons),
            decision=item.governance.decision,
            reason=item.governance.reason,
            reviewed_at=item.reviewed_at,
        )
        for item in result.decisions
    ]
    return MasteryReviewScanResponse(
        reviewed_count=result.reviewed_count,
        promoted_to_mastered=result.promoted_to_mastered,
        continued_active=result.continued_active,
        blocked_count=result.blocked_count,
        needs_more_evidence_count=result.needs_more_evidence_count,
        decisions=decisions,
    )


@router.post("", response_model=MoveSkill, status_code=201)
def create_move(
    body: CreateMoveRequest,
    actor: str = "operator",
    sqlite: sqlite3.Connection = Depends(_sqlite),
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
    return _row_to_move_skill(row, sqlite=sqlite)


@router.patch("/{skill_id}", response_model=MoveSkill)
def patch_move(
    skill_id: str,
    body: PatchMoveRequest,
    actor: str = "operator",
    sqlite: sqlite3.Connection = Depends(_sqlite),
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
    return _row_to_move_skill(row, sqlite=sqlite)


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
