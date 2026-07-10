"""Autonomous active → mastered promotion gate (D-064B)."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone

import kuzu

from app.audit.logger import AuditLogger
from app.services.move_mastery_readiness_service import (
    MIN_NEAR_MASTERY_AUTONOMOUS_HELPED,
    MasteryReadiness,
    evaluate_mastery_readiness,
)
from app.services.skill_lifecycle_service import SkillLifecycleService
from app.services.xp_service import MASTERY_XP_REWARD, MasteryXpAwardResult, award_mastery_xp_once

_MAX_REVIEWS_PER_SCAN = 20
_MASTERY_GOVERNANCE_ACTOR = "librarian_mastery_governance"
_MIN_DISTINCT_TASK_EVIDENCE = MIN_NEAR_MASTERY_AUTONOMOUS_HELPED

MasteryGovernanceDecision = str


@dataclass(frozen=True)
class MasteryGovernanceResult:
    decision: MasteryGovernanceDecision
    new_status: str | None
    reason: str


@dataclass(frozen=True)
class MasteryReviewRecord:
    skill_id: str
    name: str
    previous_status: str
    new_status: str
    readiness: MasteryReadiness
    governance: MasteryGovernanceResult
    reviewed_at: str
    mastery_xp: MasteryXpAwardResult | None = None


@dataclass(frozen=True)
class MasteryReviewScanResult:
    reviewed_count: int
    promoted_to_mastered: int
    continued_active: int
    blocked_count: int
    needs_more_evidence_count: int
    mastery_xp_awarded: int
    mastery_xp_total: int
    decisions: tuple[MasteryReviewRecord, ...]


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _active_agent_id(sqlite: sqlite3.Connection) -> str:
    row = sqlite.execute(
        "SELECT id FROM agents ORDER BY created_at ASC LIMIT 1"
    ).fetchone()
    if row is None:
        raise ValueError("no active agent; complete Origin Sequence first")
    return str(row["id"])


def _mastery_reviewed_for_post_battle_task(
    sqlite: sqlite3.Connection,
    skill_id: str,
    post_battle_task_id: str,
) -> bool:
    """Idempotency: one mastery decision per skill per post-battle cycle."""
    rows = sqlite.execute(
        """
        SELECT details_json FROM audit_log
        WHERE action = 'mastery_review_evaluate' AND resource = ?
        ORDER BY created_at DESC
        LIMIT 20
        """,
        (f"skill:{skill_id}",),
    ).fetchall()
    for row in rows:
        try:
            details = json.loads(str(row["details_json"] or "{}"))
        except json.JSONDecodeError:
            continue
        if (
            isinstance(details, dict)
            and details.get("post_battle_task_id") == post_battle_task_id
        ):
            return True
    return False


def _load_metadata(row: sqlite3.Row) -> dict:
    try:
        payload = json.loads(str(row["inputs_schema_json"] or "{}"))
    except json.JSONDecodeError:
        payload = {}
    return payload if isinstance(payload, dict) else {}


def mastery_governance_from_metadata(metadata: dict) -> dict | None:
    review = metadata.get("mastery_governance")
    return review if isinstance(review, dict) else None


def decide_mastery_governance(readiness: MasteryReadiness) -> MasteryGovernanceResult:
    """Librarian mastery gate — active → mastered only when D-063 evidence passes."""
    label = readiness.mastery_readiness_label
    blocking = readiness.blocking_reasons
    distinct_tasks = len(readiness.evidence_task_ids)

    if blocking or label == "blocked":
        return MasteryGovernanceResult(
            decision="block_mastery",
            new_status=None,
            reason=(
                blocking[0]
                if blocking
                else "Anti-gaming checks block mastery promotion."
            ),
        )

    if label == "near_mastery" and distinct_tasks >= _MIN_DISTINCT_TASK_EVIDENCE:
        return MasteryGovernanceResult(
            decision="promote_to_mastered",
            new_status="mastered",
            reason=(
                f"Near mastery with {distinct_tasks} distinct task evidence rows, "
                f"score {readiness.mastery_readiness_score:.2f}; "
                f"{readiness.readiness_reason}"
            ),
        )

    if label in {"not_ready", "developing"}:
        return MasteryGovernanceResult(
            decision="needs_more_evidence",
            new_status=None,
            reason=readiness.readiness_reason,
        )

    if label == "near_mastery":
        return MasteryGovernanceResult(
            decision="needs_more_evidence",
            new_status=None,
            reason=(
                f"Near mastery label but only {distinct_tasks} distinct tasks; "
                f"minimum {_MIN_DISTINCT_TASK_EVIDENCE} required."
            ),
        )

    return MasteryGovernanceResult(
        decision="continue_active",
        new_status=None,
        reason=readiness.readiness_reason or "Active move — mastery review continues.",
    )


def _save_mastery_governance_metadata(
    sqlite: sqlite3.Connection,
    skill_id: str,
    *,
    readiness: MasteryReadiness,
    governance: MasteryGovernanceResult,
    reviewed_at: str,
) -> None:
    row = sqlite.execute(
        "SELECT inputs_schema_json FROM skills WHERE id = ?", (skill_id,)
    ).fetchone()
    if row is None:
        raise ValueError(f"skill {skill_id} not found")
    metadata = _load_metadata(row)
    metadata["mastery_governance"] = {
        "readiness_label": readiness.mastery_readiness_label,
        "readiness_score": readiness.mastery_readiness_score,
        "evidence_task_ids": list(readiness.evidence_task_ids),
        "evidence_count": len(readiness.evidence_task_ids),
        "blocking_reasons": list(readiness.blocking_reasons),
        "decision": governance.decision,
        "reason": governance.reason,
        "reviewed_at": reviewed_at,
    }
    sqlite.execute(
        "UPDATE skills SET inputs_schema_json = ? WHERE id = ?",
        (json.dumps(metadata, separators=(",", ":")), skill_id),
    )


def review_mastery_moves(
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection,
    audit: AuditLogger,
    *,
    post_battle_task_id: str | None = None,
    max_reviews: int | None = None,
    mastery_xp_reward: int = MASTERY_XP_REWARD,
) -> MasteryReviewScanResult:
    """Scan active moves, evaluate readiness, promote eligible moves to mastered."""
    review_limit = max_reviews if max_reviews is not None else _MAX_REVIEWS_PER_SCAN
    rows = sqlite.execute(
        """
        SELECT *
        FROM skills
        WHERE status = 'active'
        ORDER BY created_at ASC
        """
    ).fetchall()

    lifecycle = SkillLifecycleService(sqlite, kuzu_conn)
    decisions: list[MasteryReviewRecord] = []
    promoted = continued = blocked = needs_more = 0
    mastery_xp_awarded = 0
    mastery_xp_total = 0
    agent_id: str | None = None

    for row in rows:
        if len(decisions) >= review_limit:
            break

        skill_id = str(row["id"])
        if post_battle_task_id and _mastery_reviewed_for_post_battle_task(
            sqlite, skill_id, post_battle_task_id
        ):
            continue

        readiness = evaluate_mastery_readiness(sqlite, row)
        if readiness is None:
            continue

        reviewed_at = _utc_now()
        governance = decide_mastery_governance(readiness)
        previous_status = str(row["status"])
        new_status = previous_status

        sqlite.execute("BEGIN IMMEDIATE")
        try:
            _save_mastery_governance_metadata(
                sqlite,
                skill_id,
                readiness=readiness,
                governance=governance,
                reviewed_at=reviewed_at,
            )
            if governance.new_status is not None:
                lifecycle.mastery_governance_transition(skill_id, governance.new_status)
                new_status = governance.new_status
                promoted += 1
            elif governance.decision == "block_mastery":
                blocked += 1
            elif governance.decision == "needs_more_evidence":
                needs_more += 1
            else:
                continued += 1
            sqlite.commit()
        except Exception:
            sqlite.rollback()
            failure_details: dict = {
                "error": "transaction failed",
                "decision": governance.decision,
            }
            if post_battle_task_id:
                failure_details["post_battle_task_id"] = post_battle_task_id
            audit.log(
                actor=_MASTERY_GOVERNANCE_ACTOR,
                action="mastery_review_evaluate",
                resource=f"skill:{skill_id}",
                details=failure_details,
                outcome="failure",
            )
            raise

        audit_details: dict = {
            "skill_id": skill_id,
            "previous_status": previous_status,
            "new_status": new_status,
            "decision": governance.decision,
            "readiness_label": readiness.mastery_readiness_label,
            "readiness_score": readiness.mastery_readiness_score,
            "evidence_task_ids": list(readiness.evidence_task_ids),
            "blocking_reasons": list(readiness.blocking_reasons),
            "reason": governance.reason,
            "created_at": reviewed_at,
            "autonomous": True,
        }
        if post_battle_task_id:
            audit_details["post_battle_task_id"] = post_battle_task_id
        audit_id = audit.log(
            actor=_MASTERY_GOVERNANCE_ACTOR,
            action="mastery_review_evaluate",
            resource=f"skill:{skill_id}",
            details=audit_details,
            outcome="success",
        )
        audit_details["audit_id"] = audit_id

        mastery_xp: MasteryXpAwardResult | None = None
        if governance.decision == "promote_to_mastered" and new_status == "mastered":
            if agent_id is None:
                agent_id = _active_agent_id(sqlite)
            sqlite.execute("BEGIN IMMEDIATE")
            try:
                mastery_xp = award_mastery_xp_once(
                    sqlite,
                    kuzu_conn,
                    agent_id=agent_id,
                    skill_id=skill_id,
                    skill_name=str(row["name"]),
                    governance_decision=governance.decision,
                    xp_reward=mastery_xp_reward,
                    source_task_id=post_battle_task_id,
                    source_mastery_audit_id=audit_id,
                )
                sqlite.commit()
            except Exception:
                sqlite.rollback()
                raise
            if mastery_xp.awarded:
                mastery_xp_awarded += 1
                mastery_xp_total += mastery_xp.xp_delta

        decisions.append(
            MasteryReviewRecord(
                skill_id=skill_id,
                name=str(row["name"]),
                previous_status=previous_status,
                new_status=new_status,
                readiness=readiness,
                governance=governance,
                reviewed_at=reviewed_at,
                mastery_xp=mastery_xp,
            )
        )

    return MasteryReviewScanResult(
        reviewed_count=len(decisions),
        promoted_to_mastered=promoted,
        continued_active=continued,
        blocked_count=blocked,
        needs_more_evidence_count=needs_more,
        mastery_xp_awarded=mastery_xp_awarded,
        mastery_xp_total=mastery_xp_total,
        decisions=tuple(decisions),
    )
