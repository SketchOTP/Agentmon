"""Probation move trial evidence from battle skill_usage telemetry (D-061B)."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from app.services.skill_usage_service import parse_usage_evaluator_notes

MIN_PROBATION_USAGE = 5
MIN_HELPED_RATIO = 0.6
MAX_HURT_FOR_PROMOTION = 0
MAX_IRRELEVANT_RATE_FOR_PROMOTION = 0.25
HURT_QUARANTINE_THRESHOLD = 2
HIGH_IRRELEVANT_RATE = 0.5
MIN_IRRELEVANT_FOR_REJECT = 3


@dataclass(frozen=True)
class ProbationTrialEvidence:
    skill_id: str
    probation_usage_count: int
    helped_count: int
    hurt_count: int
    irrelevant_count: int
    undetermined_count: int
    hallucination_involvement: bool
    average_task_score: float | None
    last_used_at: str | None
    evidence_task_ids: tuple[str, ...]

    @property
    def helped_ratio(self) -> float:
        if self.probation_usage_count <= 0:
            return 0.0
        return self.helped_count / self.probation_usage_count

    @property
    def irrelevant_rate(self) -> float:
        if self.probation_usage_count <= 0:
            return 0.0
        return self.irrelevant_count / self.probation_usage_count


def _usage_involves_hallucination(evaluator_notes: str) -> bool:
    parsed = parse_usage_evaluator_notes(evaluator_notes)
    blob = " ".join(
        str(parsed.get(key, ""))
        for key in ("outcome_notes", "skill_decision_reason")
    ).lower()
    return "hallucination" in blob


def evaluate_probation_trial(
    sqlite: sqlite3.Connection,
    skill_id: str,
) -> ProbationTrialEvidence:
    """Aggregate probation battle telemetry for autonomous Librarian review."""
    rows = sqlite.execute(
        """
        SELECT
            task_id,
            helped,
            hurt,
            irrelevant,
            applied,
            score_after,
            evaluator_notes,
            created_at
        FROM skill_usage
        WHERE skill_id = ?
        ORDER BY created_at ASC
        """,
        (skill_id,),
    ).fetchall()

    helped = hurt = irrelevant = undetermined = 0
    hallucination = False
    scores: list[float] = []
    task_ids: list[str] = []
    last_used_at: str | None = None

    for row in rows:
        task_id = str(row["task_id"])
        if task_id not in task_ids:
            task_ids.append(task_id)
        last_used_at = str(row["created_at"])

        if int(row["helped"]):
            helped += 1
        elif int(row["hurt"]):
            hurt += 1
        elif int(row["irrelevant"]):
            irrelevant += 1
        elif int(row["applied"]):
            undetermined += 1

        if _usage_involves_hallucination(str(row["evaluator_notes"] or "")):
            hallucination = True

        if row["score_after"] is not None:
            scores.append(float(row["score_after"]))

    usage_count = len(rows)
    average_score = sum(scores) / len(scores) if scores else None

    return ProbationTrialEvidence(
        skill_id=skill_id,
        probation_usage_count=usage_count,
        helped_count=helped,
        hurt_count=hurt,
        irrelevant_count=irrelevant,
        undetermined_count=undetermined,
        hallucination_involvement=hallucination,
        average_task_score=average_score,
        last_used_at=last_used_at,
        evidence_task_ids=tuple(task_ids),
    )


def trial_status_label(evidence: ProbationTrialEvidence) -> str:
    """Human-readable trial phase for UI — not mastery."""
    if evidence.probation_usage_count <= 0:
        return "awaiting_battle_evidence"
    if evidence.hurt_count >= HURT_QUARANTINE_THRESHOLD:
        return "harmful_trial"
    if evidence.hallucination_involvement:
        return "hallucination_flagged"
    if (
        evidence.probation_usage_count >= MIN_PROBATION_USAGE
        and evidence.hurt_count == MAX_HURT_FOR_PROMOTION
        and not evidence.hallucination_involvement
        and evidence.helped_ratio >= MIN_HELPED_RATIO
        and evidence.irrelevant_rate <= MAX_IRRELEVANT_RATE_FOR_PROMOTION
    ):
        return "eligible_for_active_promotion"
    return "collecting_evidence"
