"""Bounded post-battle learning orchestration (D-062)."""

from __future__ import annotations

import json
import logging
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import kuzu

from app.audit.logger import AuditLogger
from app.schemas.validation_schemas import TruthAuditResult
from app.services.avatar_evolution_service import (
    avatar_evolution_genome_to_response,
    review_avatar_evolution_genome,
)
from app.services.avatar_image_regeneration_service import (
    avatar_evolution_image_to_response,
    review_avatar_evolution_image,
)
from app.services.evolution_governance_service import (
    evolution_review_to_response,
    review_agent_evolution,
)
from app.services.evolution_readiness_service import (
    evaluate_evolution_readiness,
    evolution_readiness_summary_line,
)
from app.services.failure_lesson_service import create_failure_lessons_from_battle
from app.services.move_mastery_governance_service import review_mastery_moves
from app.services.move_mastery_readiness_service import mastery_readiness_summary_for_task
from app.services.probation_review_service import review_probation_moves
from app.services.provider_service import ProviderService
from app.services.skillsmith_governance_service import evaluate_skillsmith_proposals
from app.services.skillsmith_proposal_service import scan_and_propose_moves
from app.services.xp_service import MASTERY_XP_REWARD

logger = logging.getLogger(__name__)

_CYCLE_ACTOR = "post_battle_learning"
_CYCLE_ACTION = "post_battle_learning_cycle"
# ponytail: caps mirror skillsmith/governance/probation service ceilings; upgrade via AppConfig when varied
_MAX_PROPOSALS_PER_CYCLE = 5
_MAX_GOVERNANCE_EVALS_PER_CYCLE = 10
_MAX_PROBATION_REVIEWS_PER_CYCLE = 20
_MAX_MASTERY_REVIEWS_PER_CYCLE = 20
_MAX_EVOLUTION_REVIEWS_PER_CYCLE = 1

_cycle_depth = 0


def reset_post_battle_cycle_depth() -> None:
    """Reset module cycle guard — for test teardown only."""
    global _cycle_depth
    _cycle_depth = 0


@dataclass
class PostBattleLearningSummary:
    ran: bool = False
    reason: str = ""
    skillsmith: dict[str, Any] = field(
        default_factory=lambda: {"proposals_created": 0, "skipped": False}
    )
    governance: dict[str, Any] = field(
        default_factory=lambda: {
            "evaluated": 0,
            "promoted_to_probation": 0,
            "rejected": 0,
        }
    )
    probation_review: dict[str, Any] = field(
        default_factory=lambda: {
            "reviewed": 0,
            "promoted_to_active": 0,
            "continued": 0,
            "rejected": 0,
        }
    )
    mastery_review: dict[str, Any] = field(
        default_factory=lambda: {
            "reviewed": 0,
            "promoted": 0,
            "blocked": 0,
            "continued": 0,
            "needs_more_evidence": 0,
            "xp_awarded": 0,
            "xp_total": 0,
            "xp_awards": [],
        }
    )
    evolution_review: dict[str, Any] = field(default_factory=dict)
    avatar_genome_review: dict[str, Any] = field(default_factory=dict)
    avatar_image_review: dict[str, Any] = field(default_factory=dict)
    failure_lessons: dict[str, Any] = field(
        default_factory=lambda: {"created": 0, "supported": 0, "blocked": 0, "lesson_ids": []}
    )
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ran": self.ran,
            "reason": self.reason,
            "skillsmith": dict(self.skillsmith),
            "governance": dict(self.governance),
            "probation_review": dict(self.probation_review),
            "mastery_review": dict(self.mastery_review),
            "evolution_review": dict(self.evolution_review),
            "avatar_genome_review": dict(self.avatar_genome_review),
            "avatar_image_review": dict(self.avatar_image_review),
            "failure_lessons": dict(self.failure_lessons),
            "errors": list(self.errors),
        }


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _severe_hallucination(truth: TruthAuditResult | None) -> bool:
    if truth is None:
        return False
    return bool(truth.hallucination_detected or truth.fake_source_detected)


def _should_run_evolution_review(
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection,
    agent_id: str,
) -> tuple[bool, str]:
    """Skip autonomous evolution when terminal stage or readiness is clearly blocked."""
    try:
        readiness = evaluate_evolution_readiness(sqlite, kuzu_conn, agent_id)
    except ValueError:
        return False, "agent_not_found"

    if readiness.get("candidate_next_stage") is None:
        return False, "final_evolution_stage"

    blocking = list(readiness.get("blocking_reasons") or [])
    if blocking:
        return False, "readiness_blocked"

    if str(readiness.get("readiness_label")) == "blocked":
        return False, "readiness_blocked"

    return True, ""


def _genome_mutation_succeeded(genome: dict[str, Any]) -> bool:
    return str(genome.get("decision")) in {"mutated", "already_mutated"}


def _format_autonomous_evolution_summary_lines(summary: dict[str, Any]) -> list[str]:
    if not summary.get("cycle_ran"):
        return []

    evolution = summary.get("evolution_review")
    if not isinstance(evolution, dict) or not evolution:
        return []

    lines: list[str] = []
    if evolution.get("evolved"):
        previous_stage = evolution.get("previous_stage")
        new_stage = evolution.get("new_stage")
        lines.append(
            f"Evolution review: AgentMon evolved from {previous_stage} to {new_stage}."
        )
    elif evolution.get("decision") == "needs_more_evidence":
        lines.append("Evolution review: needs more evidence.")
    elif evolution.get("decision") == "blocked":
        lines.append("Evolution review: blocked.")

    genome = summary.get("avatar_genome_review")
    if isinstance(genome, dict) and _genome_mutation_succeeded(genome):
        lines.append("Avatar genome updated for new stage.")

    image = summary.get("avatar_image_review")
    if isinstance(image, dict) and image:
        status = str(image.get("status") or "")
        decision = str(image.get("decision") or "")
        mode = str(image.get("mode") or "")
        if status == "pending_manual_image" or (
            decision == "prompt_ready" and mode == "prompt_only"
        ):
            lines.append("Avatar prompt ready for manual image generation.")
        elif decision in {"generated", "already_generated"} and image.get("generated"):
            lines.append("Avatar image generated.")

    return lines


def cycle_already_ran(sqlite: sqlite3.Connection, task_id: str) -> bool:
    row = sqlite.execute(
        """
        SELECT 1 FROM audit_log
        WHERE action = ? AND resource = ?
        LIMIT 1
        """,
        (_CYCLE_ACTION, f"task:{task_id}"),
    ).fetchone()
    return row is not None


def _audit_cycle(
    audit: AuditLogger,
    *,
    task_id: str,
    summary: PostBattleLearningSummary,
    skipped_reason: str | None = None,
    outcome: str = "success",
) -> None:
    details = {
        "task_id": task_id,
        "cycle_ran": summary.ran,
        "cycle_reason": summary.reason,
        "proposals_created": summary.skillsmith.get("proposals_created", 0),
        "governance_decisions": dict(summary.governance),
        "probation_decisions": dict(summary.probation_review),
        "mastery_reviewed": summary.mastery_review.get("reviewed", 0),
        "mastery_promoted": summary.mastery_review.get("promoted", 0),
        "mastery_blocked": summary.mastery_review.get("blocked", 0),
        "mastery_continued": summary.mastery_review.get("continued", 0),
        "mastery_xp_awarded": summary.mastery_review.get("xp_awarded", 0),
        "mastery_xp_total": summary.mastery_review.get("xp_total", 0),
        "mastery_xp_awards": list(summary.mastery_review.get("xp_awards", [])),
        "mastery_errors": [
            err
            for err in summary.errors
            if err.startswith("mastery_review:")
        ],
        "mastery_decisions": dict(summary.mastery_review),
        "evolution_review": dict(summary.evolution_review),
        "avatar_genome_review": dict(summary.avatar_genome_review),
        "avatar_image_review": dict(summary.avatar_image_review),
        "failure_lessons": dict(summary.failure_lessons),
        "skipped_reason": skipped_reason,
        "errors": list(summary.errors),
        "created_at": _utc_now(),
    }
    audit.log(
        actor=_CYCLE_ACTOR,
        action=_CYCLE_ACTION,
        resource=f"task:{task_id}",
        details=details,
        outcome=outcome,
    )


def maybe_run_post_battle_learning_cycle(
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection,
    audit: AuditLogger,
    *,
    task_id: str,
    evaluation_status: str,
    truth_result: TruthAuditResult | None,
    xp_sync_succeeded: bool,
    enabled: bool = True,
    mastery_xp_reward: int = MASTERY_XP_REWARD,
    agent_id: str | None = None,
    provider_service: ProviderService | None = None,
    data_dir: Path | None = None,
) -> PostBattleLearningSummary:
    """Run bounded learning cycle once per task after scored battle completion."""
    global _cycle_depth

    if _cycle_depth > 0:
        return PostBattleLearningSummary(ran=False, reason="recursive_guard")

    if not enabled:
        summary = PostBattleLearningSummary(
            ran=False, reason="post_battle_learning_disabled"
        )
        _audit_cycle(audit, task_id=task_id, summary=summary, skipped_reason=summary.reason)
        return summary

    if cycle_already_ran(sqlite, task_id):
        return PostBattleLearningSummary(ran=False, reason="already_ran_for_task")

    if evaluation_status == "unscorable":
        summary = PostBattleLearningSummary(ran=False, reason="evaluation_unscorable")
        _audit_cycle(audit, task_id=task_id, summary=summary, skipped_reason=summary.reason)
        return summary

    if not xp_sync_succeeded:
        summary = PostBattleLearningSummary(ran=False, reason="xp_sync_not_succeeded")
        _audit_cycle(audit, task_id=task_id, summary=summary, skipped_reason=summary.reason)
        return summary

    if _severe_hallucination(truth_result):
        summary = PostBattleLearningSummary(ran=False, reason="severe_hallucination")
        _audit_cycle(audit, task_id=task_id, summary=summary, skipped_reason=summary.reason)
        return summary

    summary = PostBattleLearningSummary(ran=True, reason="scored_battle_completed")
    evolution_readiness_snapshot: dict[str, Any] | None = None
    if agent_id:
        should_run_evolution, evolution_skip_reason = _should_run_evolution_review(
            sqlite, kuzu_conn, agent_id
        )
        if should_run_evolution:
            evolution_readiness_snapshot = evaluate_evolution_readiness(
                sqlite, kuzu_conn, agent_id
            )
        elif evolution_skip_reason:
            summary.evolution_review = {
                "skipped": True,
                "reason": evolution_skip_reason,
            }
    _cycle_depth += 1
    try:
        try:
            scan = scan_and_propose_moves(sqlite, kuzu_conn)
            created = min(scan.proposals_created, _MAX_PROPOSALS_PER_CYCLE)
            summary.skillsmith = {
                "proposals_created": created,
                "skipped": created == 0,
            }
        except Exception as exc:
            logger.exception("post-battle skillsmith scan failed task_id=%s", task_id)
            summary.errors.append(f"skillsmith_scan: {exc}")

        try:
            gov = evaluate_skillsmith_proposals(sqlite, kuzu_conn, audit)
            summary.governance = {
                "evaluated": min(gov.evaluated_count, _MAX_GOVERNANCE_EVALS_PER_CYCLE),
                "promoted_to_probation": gov.promoted_to_probation,
                "rejected": gov.rejected_count,
            }
        except Exception as exc:
            logger.exception("post-battle governance failed task_id=%s", task_id)
            summary.errors.append(f"governance: {exc}")

        try:
            prob = review_probation_moves(sqlite, kuzu_conn, audit)
            summary.probation_review = {
                "reviewed": min(prob.reviewed_count, _MAX_PROBATION_REVIEWS_PER_CYCLE),
                "promoted_to_active": prob.promoted_to_active,
                "continued": prob.continued_probation,
                "rejected": prob.rejected_count,
            }
        except Exception as exc:
            logger.exception("post-battle probation review failed task_id=%s", task_id)
            summary.errors.append(f"probation_review: {exc}")

        try:
            mastery = review_mastery_moves(
                sqlite,
                kuzu_conn,
                audit,
                post_battle_task_id=task_id,
                max_reviews=_MAX_MASTERY_REVIEWS_PER_CYCLE,
                mastery_xp_reward=mastery_xp_reward,
            )
            xp_awards = [
                {
                    "skill_id": item.skill_id,
                    "skill_name": item.name,
                    "xp_delta": item.mastery_xp.xp_delta,
                }
                for item in mastery.decisions
                if item.mastery_xp is not None and item.mastery_xp.awarded
            ]
            summary.mastery_review = {
                "reviewed": min(mastery.reviewed_count, _MAX_MASTERY_REVIEWS_PER_CYCLE),
                "promoted": mastery.promoted_to_mastered,
                "blocked": mastery.blocked_count,
                "continued": mastery.continued_active,
                "needs_more_evidence": mastery.needs_more_evidence_count,
                "xp_awarded": mastery.mastery_xp_awarded,
                "xp_total": mastery.mastery_xp_total,
                "xp_awards": xp_awards,
            }
        except Exception as exc:
            logger.exception("post-battle mastery review failed task_id=%s", task_id)
            summary.errors.append(f"mastery_review: {exc}")

        if evolution_readiness_snapshot is not None:
            try:
                evolution_record = review_agent_evolution(
                    sqlite,
                    kuzu_conn,
                    audit,
                    agent_id,
                    readiness=evolution_readiness_snapshot,
                )
                summary.evolution_review = evolution_review_to_response(
                    evolution_record
                )

                if (
                    evolution_record.evolved
                    and evolution_record.evolution_event_id
                ):
                    try:
                        genome_record = review_avatar_evolution_genome(
                            sqlite,
                            kuzu_conn,
                            audit,
                            agent_id,
                            evolution_event_id=evolution_record.evolution_event_id,
                        )
                        summary.avatar_genome_review = (
                            avatar_evolution_genome_to_response(genome_record)
                        )

                        if _genome_mutation_succeeded(summary.avatar_genome_review):
                            if provider_service is not None and data_dir is not None:
                                try:
                                    image_record = review_avatar_evolution_image(
                                        sqlite,
                                        kuzu_conn,
                                        audit,
                                        provider_service,
                                        data_dir,
                                        agent_id,
                                        evolution_event_id=evolution_record.evolution_event_id,
                                    )
                                    summary.avatar_image_review = (
                                        avatar_evolution_image_to_response(
                                            image_record
                                        )
                                    )
                                except Exception as exc:
                                    logger.exception(
                                        "post-battle avatar image regen failed task_id=%s",
                                        task_id,
                                    )
                                    summary.errors.append(f"avatar_image: {exc}")
                            else:
                                summary.errors.append(
                                    "avatar_image: provider_service or data_dir missing"
                                )
                    except Exception as exc:
                        logger.exception(
                            "post-battle avatar genome mutation failed task_id=%s",
                            task_id,
                        )
                        summary.errors.append(f"avatar_genome: {exc}")
            except Exception as exc:
                logger.exception(
                    "post-battle evolution review failed task_id=%s", task_id
                )
                summary.errors.append(f"evolution_review: {exc}")

        if agent_id:
            try:
                lesson_result = create_failure_lessons_from_battle(
                    sqlite,
                    agent_id=agent_id,
                    battle_id=task_id,
                    source_mode="live_post_battle",
                )
                lesson_ids = [
                    str(item["lesson_id"])
                    for item in lesson_result.get("lessons") or []
                    if item.get("lesson_id")
                ]
                summary.failure_lessons = {
                    "created": sum(
                        1 for item in lesson_result.get("lessons") or [] if item.get("created")
                    ),
                    "supported": len(lesson_ids),
                    "blocked": 0 if lesson_result.get("created") else 1,
                    "reason": lesson_result.get("reason"),
                    "lesson_ids": lesson_ids,
                }
            except Exception as exc:
                logger.exception("post-battle failure lesson creation failed task_id=%s", task_id)
                summary.errors.append(f"failure_lessons: {exc}")
                summary.failure_lessons = {
                    "created": 0,
                    "supported": 0,
                    "blocked": 1,
                    "reason": str(exc),
                    "lesson_ids": [],
                }
    finally:
        _cycle_depth -= 1

    outcome = "failure" if summary.errors else "success"
    _audit_cycle(audit, task_id=task_id, summary=summary, outcome=outcome)
    return summary


def load_post_battle_learning_summaries(
    sqlite: sqlite3.Connection,
    task_ids: list[str],
) -> dict[str, dict[str, Any]]:
    if not task_ids:
        return {}
    placeholders = ",".join("?" for _ in task_ids)
    resources = [f"task:{task_id}" for task_id in task_ids]
    rows = sqlite.execute(
        f"""
        SELECT resource, details_json
        FROM audit_log
        WHERE action = ? AND resource IN ({placeholders})
        ORDER BY created_at ASC
        """,
        (_CYCLE_ACTION, *resources),
    ).fetchall()
    result: dict[str, dict[str, Any]] = {}
    for row in rows:
        resource = str(row["resource"])
        task_id = resource.removeprefix("task:")
        try:
            details = json.loads(str(row["details_json"] or "{}"))
        except json.JSONDecodeError:
            continue
        if isinstance(details, dict):
            result[task_id] = details
    return result


def format_learning_summary_lines(summary: dict[str, Any]) -> list[str]:
    """Compact inspection lines for UI — no operator approval."""
    if not summary.get("cycle_ran"):
        skipped = summary.get("skipped_reason")
        if skipped:
            return [f"Skipped: {str(skipped).replace('_', ' ')}"]
        return []

    lines: list[str] = []
    proposals = int(summary.get("proposals_created", 0))
    if proposals:
        noun = "proposal" if proposals == 1 else "proposals"
        lines.append(f"{proposals} new move {noun} created")

    gov = summary.get("governance_decisions") or {}
    promoted_prob = int(gov.get("promoted_to_probation", 0))
    if promoted_prob:
        noun = "proposal" if promoted_prob == 1 else "proposals"
        lines.append(f"{promoted_prob} {noun} entered probation")

    prob = summary.get("probation_decisions") or {}
    promoted_active = int(prob.get("promoted_to_active", 0))
    if promoted_active:
        noun = "move" if promoted_active == 1 else "moves"
        lines.append(f"{promoted_active} probation {noun} promoted to active")

    mastery = summary.get("mastery_decisions") or {}
    promoted_mastered = int(mastery.get("promoted", 0))
    if promoted_mastered:
        noun = "move" if promoted_mastered == 1 else "moves"
        lines.append(
            f"Mastery review: {promoted_mastered} active {noun} promoted to mastered."
        )
    needs_more = int(mastery.get("needs_more_evidence", 0))
    if needs_more:
        noun = "move" if needs_more == 1 else "moves"
        lines.append(f"Mastery review: {needs_more} active {noun} need more evidence.")
    blocked = int(mastery.get("blocked", 0))
    if blocked:
        noun = "move" if blocked == 1 else "moves"
        lines.append(f"Mastery review: {blocked} active {noun} blocked from mastery.")

    xp_awards = mastery.get("xp_awards") or []
    if isinstance(xp_awards, list):
        for award in xp_awards:
            if not isinstance(award, dict):
                continue
            skill_name = str(award.get("skill_name", "move"))
            xp_delta = int(award.get("xp_delta", 0))
            if xp_delta > 0:
                lines.append(
                    f"Mastery XP: +{xp_delta} awarded for mastered move \"{skill_name}\"."
                )

    if not lines:
        lines.append("Cycle ran; no new move lifecycle changes this battle.")
    return lines


def format_learning_summary_lines_with_mastery(
    sqlite: sqlite3.Connection,
    summary: dict[str, Any],
    *,
    task_id: str | None = None,
    kuzu_conn: kuzu.Connection | None = None,
    agent_id: str | None = None,
) -> list[str]:
    """Post-battle summary lines including mastery governance when cycle ran."""
    lines = format_learning_summary_lines(summary)
    if summary.get("cycle_ran") and task_id and not summary.get("mastery_decisions"):
        lines = lines + mastery_readiness_summary_for_task(sqlite, task_id)

    evolution_lines = _format_autonomous_evolution_summary_lines(summary)
    if evolution_lines:
        lines = lines + evolution_lines
    elif kuzu_conn is not None and agent_id:
        readiness_line = evolution_readiness_summary_line(sqlite, kuzu_conn, agent_id)
        if readiness_line:
            lines = lines + [readiness_line]
    return lines
