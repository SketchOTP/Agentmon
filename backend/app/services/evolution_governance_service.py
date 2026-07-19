"""Governed evolution event creation (D-068B)."""

from __future__ import annotations

import json
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

import kuzu

from app.audit.logger import AuditLogger
from app.services.evolution_readiness_service import evaluate_evolution_readiness
from app.services.xp_service import EVOLUTION_STAGES

_EVOLUTION_GOVERNANCE_ACTOR = "evolution_governance"
_AVATAR_DEFERRED_NOTE = "Avatar update pending future directive."

_NON_CRITICAL_MISSING_SIGNALS = frozenset()
_CRITICAL_SIGNALS_BY_FROM_STAGE: dict[str, frozenset[str]] = {
    "Trained": frozenset({"domain_badge"}),
}

EvolutionGovernanceDecision = str


@dataclass(frozen=True)
class EvolutionGovernanceResult:
    decision: EvolutionGovernanceDecision
    new_stage: str | None
    reason: str


@dataclass(frozen=True)
class EvolutionReviewRecord:
    agent_id: str
    previous_stage: str
    new_stage: str | None
    decision: EvolutionGovernanceDecision
    reason: str
    readiness: dict[str, Any]
    evolution_event_id: str | None
    reviewed_at: str
    evolved: bool


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _next_stage(current: str) -> str | None:
    try:
        index = EVOLUTION_STAGES.index(current)
    except ValueError:
        return "Trained"
    if index + 1 >= len(EVOLUTION_STAGES):
        return None
    return EVOLUTION_STAGES[index + 1]


def _valid_single_step_transition(current: str, target: str) -> bool:
    return _next_stage(current) == target


def _critical_missing_for_transition(
    from_stage: str,
    missing_signals: list[str],
) -> list[str]:
    critical_set = _CRITICAL_SIGNALS_BY_FROM_STAGE.get(from_stage, frozenset())
    blocking: list[str] = []
    for signal in missing_signals:
        if signal in _NON_CRITICAL_MISSING_SIGNALS:
            continue
        if signal in critical_set:
            blocking.append(signal)
    return blocking


def _duplicate_evolution_event_exists(
    kuzu_conn: kuzu.Connection,
    *,
    agent_id: str,
    from_stage: str,
    to_stage: str,
) -> bool:
    result = kuzu_conn.execute(
        """
        MATCH (e:EvolutionEvent {agent_id: $agent_id, from_stage: $from_stage, to_stage: $to_stage})
        RETURN COUNT(e) AS n
        """,
        {
            "agent_id": agent_id,
            "from_stage": from_stage,
            "to_stage": to_stage,
        },
    )
    if result.has_next():
        return int(result.get_next()[0]) > 0
    return False


def decide_evolution_governance(readiness: dict[str, Any]) -> EvolutionGovernanceResult:
    """Governance gate — evolve only when D-067 readiness evidence passes."""
    current_stage = str(readiness["current_stage"])
    candidate_next = readiness.get("candidate_next_stage")
    label = str(readiness["readiness_label"])
    blocking = list(readiness.get("blocking_reasons") or [])
    missing = list(readiness.get("missing_requirements") or [])
    missing_signals = list(readiness.get("missing_signals") or [])

    if candidate_next is None:
        return EvolutionGovernanceResult(
            decision="continue_current_stage",
            new_stage=None,
            reason=f"Terminal stage {current_stage}; no further evolution.",
        )

    target = str(candidate_next)
    if not _valid_single_step_transition(current_stage, target):
        return EvolutionGovernanceResult(
            decision="blocked",
            new_stage=None,
            reason=f"Invalid stage transition {current_stage} → {target}; only single-step allowed.",
        )

    if blocking:
        return EvolutionGovernanceResult(
            decision="blocked",
            new_stage=None,
            reason=blocking[0],
        )

    golden_eval = readiness.get("golden_eval") or {}
    if (
        isinstance(golden_eval, dict)
        and golden_eval.get("required")
        and not golden_eval.get("satisfied")
    ):
        ge_blockers = list(golden_eval.get("blocking_reasons") or [])
        return EvolutionGovernanceResult(
            decision="blocked",
            new_stage=None,
            reason=ge_blockers[0] if ge_blockers else "Golden Eval gate not satisfied.",
        )

    brain_health = readiness.get("brain_health") or {}
    if (
        isinstance(brain_health, dict)
        and brain_health.get("required")
        and not brain_health.get("satisfied")
    ):
        bh_blockers = list(brain_health.get("blocking_reasons") or [])
        return EvolutionGovernanceResult(
            decision="blocked",
            new_stage=None,
            reason=bh_blockers[0] if bh_blockers else "Brain Health gate not satisfied.",
        )

    task_confidence = readiness.get("task_performance_confidence") or {}
    if (
        isinstance(task_confidence, dict)
        and task_confidence.get("required")
        and not task_confidence.get("satisfied")
    ):
        tc_blockers = list(task_confidence.get("blocking_reasons") or [])
        return EvolutionGovernanceResult(
            decision="blocked",
            new_stage=None,
            reason=(
                tc_blockers[0]
                if tc_blockers
                else "Task-performance confidence gate not satisfied."
            ),
        )

    truth_confidence = readiness.get("truth_audit_confidence") or {}
    if (
        isinstance(truth_confidence, dict)
        and truth_confidence.get("required")
        and not truth_confidence.get("satisfied")
    ):
        ta_blockers = list(truth_confidence.get("blocking_reasons") or [])
        return EvolutionGovernanceResult(
            decision="blocked",
            new_stage=None,
            reason=(
                ta_blockers[0]
                if ta_blockers
                else "Truth-audit confidence gate not satisfied."
            ),
        )

    domain_badge = readiness.get("domain_badge_evidence") or {}
    if (
        isinstance(domain_badge, dict)
        and domain_badge.get("required")
        and not domain_badge.get("satisfied")
    ):
        dbe_blockers = list(domain_badge.get("blocking_reasons") or [])
        return EvolutionGovernanceResult(
            decision="blocked",
            new_stage=None,
            reason=(
                dbe_blockers[0]
                if dbe_blockers
                else "Domain badge evidence gate not satisfied."
            ),
        )

    critical_missing = _critical_missing_for_transition(current_stage, missing_signals)
    if critical_missing:
        return EvolutionGovernanceResult(
            decision="needs_more_evidence",
            new_stage=None,
            reason=(
                f"Critical missing signal(s) for {current_stage} → {target}: "
                f"{', '.join(critical_missing)}"
            ),
        )

    if label != "near_evolution":
        if label == "blocked":
            return EvolutionGovernanceResult(
                decision="blocked",
                new_stage=None,
                reason=blocking[0] if blocking else "Evolution readiness blocked.",
            )
        return EvolutionGovernanceResult(
            decision="needs_more_evidence",
            new_stage=None,
            reason=(
                f"Readiness label {label}; near_evolution required to evolve."
            ),
        )

    if missing:
        return EvolutionGovernanceResult(
            decision="needs_more_evidence",
            new_stage=None,
            reason=missing[0],
        )

    return EvolutionGovernanceResult(
        decision="evolve",
        new_stage=target,
        reason=f"Governed evolution approved: {current_stage} → {target}.",
    )


def _persist_evolution_event(
    kuzu_conn: kuzu.Connection,
    *,
    agent_id: str,
    from_stage: str,
    to_stage: str,
    created_at: str,
) -> str:
    event_id = str(uuid.uuid4())
    kuzu_conn.execute(
        """
        CREATE (e:EvolutionEvent {
            id: $id,
            agent_id: $agent_id,
            from_stage: $from_stage,
            to_stage: $to_stage,
            created_at: $created_at
        })
        """,
        {
            "id": event_id,
            "agent_id": agent_id,
            "from_stage": from_stage,
            "to_stage": to_stage,
            "created_at": created_at,
        },
    )
    kuzu_conn.execute(
        """
        MATCH (e:EvolutionEvent {id: $event_id}), (a:Agent {id: $agent_id})
        CREATE (e)-[:EVOLUTION_TRIGGERED_BY {triggered_at: $triggered_at}]->(a)
        """,
        {
            "event_id": event_id,
            "agent_id": agent_id,
            "triggered_at": created_at,
        },
    )
    return event_id


def _sync_agent_evolution_stage(
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection,
    *,
    agent_id: str,
    evolution_stage: str,
    updated_at: str,
) -> None:
    sqlite.execute(
        """
        UPDATE agents
        SET evolution_stage = ?, updated_at = ?
        WHERE id = ?
        """,
        (evolution_stage, updated_at, agent_id),
    )
    kuzu_conn.execute(
        """
        MATCH (a:Agent {id: $agent_id})
        SET a.evolution_stage = $evolution_stage
        """,
        {"agent_id": agent_id, "evolution_stage": evolution_stage},
    )


def review_agent_evolution(
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection,
    audit: AuditLogger,
    agent_id: str,
    *,
    readiness: dict[str, Any] | None = None,
) -> EvolutionReviewRecord:
    """Compute readiness, run governance, persist EvolutionEvent and stage when eligible."""
    if readiness is None:
        readiness = evaluate_evolution_readiness(sqlite, kuzu_conn, agent_id)
    previous_stage = str(readiness["current_stage"])
    candidate_next = readiness.get("candidate_next_stage")
    reviewed_at = _utc_now()

    governance = decide_evolution_governance(readiness)

    if governance.decision == "evolve" and governance.new_stage is not None:
        target_stage = governance.new_stage
        if _duplicate_evolution_event_exists(
            kuzu_conn,
            agent_id=agent_id,
            from_stage=previous_stage,
            to_stage=target_stage,
        ):
            governance = EvolutionGovernanceResult(
                decision="continue_current_stage",
                new_stage=None,
                reason=(
                    f"Already evolved {previous_stage} → {target_stage}; "
                    "duplicate evolution event prevented."
                ),
            )

    evolution_event_id: str | None = None
    new_stage: str | None = None
    evolved = False

    if governance.decision == "evolve" and governance.new_stage is not None:
        target_stage = governance.new_stage
        sqlite.execute("BEGIN IMMEDIATE")
        try:
            evolution_event_id = _persist_evolution_event(
                kuzu_conn,
                agent_id=agent_id,
                from_stage=previous_stage,
                to_stage=target_stage,
                created_at=reviewed_at,
            )
            _sync_agent_evolution_stage(
                sqlite,
                kuzu_conn,
                agent_id=agent_id,
                evolution_stage=target_stage,
                updated_at=reviewed_at,
            )
            sqlite.commit()
        except Exception:
            sqlite.rollback()
            audit.log(
                actor=_EVOLUTION_GOVERNANCE_ACTOR,
                action="evolution_review_evaluate",
                resource=f"agent:{agent_id}",
                details={
                    "error": "transaction failed",
                    "decision": governance.decision,
                    "previous_stage": previous_stage,
                    "target_stage": target_stage,
                },
                outcome="failure",
            )
            raise

        new_stage = target_stage
        evolved = True

    audit_details: dict[str, Any] = {
        "agent_id": agent_id,
        "previous_stage": previous_stage,
        "new_stage": new_stage,
        "decision": governance.decision,
        "readiness_score": readiness.get("readiness_score"),
        "readiness_label": readiness.get("readiness_label"),
        "evidence_summary_json": readiness.get("evidence_summary"),
        "met_requirements_json": readiness.get("met_requirements"),
        "blocking_reasons_json": readiness.get("blocking_reasons"),
        "missing_requirements_json": readiness.get("missing_requirements"),
        "missing_signals_json": readiness.get("missing_signals"),
        "governance_actor": _EVOLUTION_GOVERNANCE_ACTOR,
        "created_at": reviewed_at,
        "reason": governance.reason,
        "evolved": evolved,
    }
    if evolution_event_id:
        audit_details["evolution_event_id"] = evolution_event_id
    audit.log(
        actor=_EVOLUTION_GOVERNANCE_ACTOR,
        action="evolution_review_evaluate",
        resource=f"agent:{agent_id}",
        details=audit_details,
        outcome="success",
    )

    return EvolutionReviewRecord(
        agent_id=agent_id,
        previous_stage=previous_stage,
        new_stage=new_stage,
        decision=governance.decision,
        reason=governance.reason,
        readiness=readiness,
        evolution_event_id=evolution_event_id,
        reviewed_at=reviewed_at,
        evolved=evolved,
    )


def evolution_review_to_response(record: EvolutionReviewRecord) -> dict[str, Any]:
    readiness = record.readiness
    current_stage = (
        record.new_stage
        if record.evolved and record.new_stage
        else record.previous_stage
    )

    return {
        "decision": record.decision,
        "reason": record.reason,
        "evolved": record.evolved,
        "previous_stage": record.previous_stage,
        "new_stage": record.new_stage,
        "current_stage": current_stage,
        "candidate_next_stage": readiness.get("candidate_next_stage"),
        "readiness_label": readiness.get("readiness_label"),
        "readiness_score": readiness.get("readiness_score"),
        "met_requirements": readiness.get("met_requirements") or [],
        "missing_requirements": readiness.get("missing_requirements") or [],
        "blocking_reasons": readiness.get("blocking_reasons") or [],
        "missing_signals": readiness.get("missing_signals") or [],
        "evidence_summary": readiness.get("evidence_summary") or {},
        "evolution_event_id": record.evolution_event_id,
        "governance_actor": _EVOLUTION_GOVERNANCE_ACTOR,
        "avatar_update_note": _AVATAR_DEFERRED_NOTE if record.evolved else None,
        "inspection_note": (
            f"Evolution achieved: {record.previous_stage} → {record.new_stage}. "
            f"{_AVATAR_DEFERRED_NOTE}"
            if record.evolved
            else "Governed evolution review. Avatar update deferred when evolved."
        ),
    }
