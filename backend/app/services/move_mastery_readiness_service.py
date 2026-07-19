"""Read-only mastery readiness analysis for active moves (D-063)."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from app.services.duplicate_skill_auditor_service import audit_proposed_skill
from app.services.skill_usage_service import parse_usage_evaluator_notes

MasteryReadinessLabel = str

MIN_NEAR_MASTERY_USAGE = 8
MIN_NEAR_MASTERY_AUTONOMOUS_HELPED = 6
MIN_DEVELOPING_USAGE = 3
MIN_HELPED_RATIO = 0.6
MAX_HURT_FOR_NEAR = 0
MAX_IRRELEVANT_RATE = 0.25
HIGH_IRRELEVANT_RATE = 0.5
MIN_IRRELEVANT_FOR_BLOCK = 3
HURT_BLOCK_THRESHOLD = 2
OPERATOR_DOMINANCE_THRESHOLD = 0.7
TRIVIAL_DIFFICULTIES = frozenset({"trivial", "easy"})
SPIKE_WINDOW_DAYS = 7
SPIKE_RATIO_THRESHOLD = 0.6


@dataclass(frozen=True)
class MasteryReadinessEvidence:
    skill_id: str
    total_usage: int
    autonomous_helped: int
    operator_helped: int
    hurt_count: int
    irrelevant_count: int
    undetermined_count: int
    hallucination_involvement: bool
    trivial_only_helped: bool
    operator_dominates: bool
    usage_spike: bool
    overuse_without_benefit: bool
    overlapping_active_move_ids: tuple[str, ...]
    evidence_task_ids: tuple[str, ...]


@dataclass(frozen=True)
class MasteryReadiness:
    skill_id: str
    mastery_readiness_label: MasteryReadinessLabel
    mastery_readiness_score: float
    readiness_reason: str
    evidence_task_ids: tuple[str, ...]
    blocking_reasons: tuple[str, ...]


def _parse_ts(value: str | None) -> datetime | None:
    if not value:
        return None
    normalized = value.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _usage_involves_hallucination(evaluator_notes: str) -> bool:
    parsed = parse_usage_evaluator_notes(evaluator_notes)
    blob = " ".join(
        str(parsed.get(key, ""))
        for key in ("outcome_notes", "skill_decision_reason")
    ).lower()
    return "hallucination" in blob


def _selection_mode(evaluator_notes: str) -> str:
    parsed = parse_usage_evaluator_notes(evaluator_notes)
    return str(parsed.get("selection_mode", "unknown")).strip().lower()


def _collect_evidence(
    sqlite: sqlite3.Connection,
    skill_row: sqlite3.Row,
) -> MasteryReadinessEvidence:
    skill_id = str(skill_row["id"])
    rows = sqlite.execute(
        """
        SELECT
            su.task_id,
            su.helped,
            su.hurt,
            su.irrelevant,
            su.applied,
            su.evaluator_notes,
            su.created_at,
            t.difficulty
        FROM skill_usage su
        LEFT JOIN tasks t ON t.id = su.task_id
        WHERE su.skill_id = ?
        ORDER BY su.created_at ASC
        """,
        (skill_id,),
    ).fetchall()

    autonomous_helped = operator_helped = 0
    hurt = irrelevant = undetermined = 0
    hallucination = False
    task_ids: list[str] = []
    helped_difficulties: list[str] = []
    recent_count = 0
    older_count = 0
    selected_applied = 0
    now = datetime.now(UTC)
    spike_cutoff = now - timedelta(days=SPIKE_WINDOW_DAYS)

    for row in rows:
        task_id = str(row["task_id"])
        if task_id not in task_ids:
            task_ids.append(task_id)
        mode = _selection_mode(str(row["evaluator_notes"] or ""))
        created = _parse_ts(str(row["created_at"]))
        if created and created >= spike_cutoff:
            recent_count += 1
        else:
            older_count += 1

        if int(row["applied"]):
            selected_applied += 1

        if int(row["helped"]):
            difficulty = str(row["difficulty"] or "normal").lower()
            helped_difficulties.append(difficulty)
            if mode in {"operator_forced", "debug"}:
                operator_helped += 1
            else:
                autonomous_helped += 1
        elif int(row["hurt"]):
            hurt += 1
        elif int(row["irrelevant"]):
            irrelevant += 1
        elif int(row["applied"]):
            undetermined += 1

        if _usage_involves_hallucination(str(row["evaluator_notes"] or "")):
            hallucination = True

    total = len(rows)
    total_helped = autonomous_helped + operator_helped
    helped_only_trivial = bool(
        helped_difficulties
        and all(item in TRIVIAL_DIFFICULTIES for item in helped_difficulties)
    )
    operator_dominates = bool(
        total_helped > 0
        and operator_helped / total_helped >= OPERATOR_DOMINANCE_THRESHOLD
    )
    usage_spike = bool(
        older_count >= 2
        and recent_count >= 4
        and recent_count / total >= SPIKE_RATIO_THRESHOLD
    )
    overuse_without_benefit = bool(
        selected_applied >= 6 and total_helped / max(selected_applied, 1) < 0.35
    )

    overlap_ids: tuple[str, ...] = ()
    audit = audit_proposed_skill(sqlite, skill_row)
    if audit.duplicate_verdict in {"likely_duplicate", "possible_duplicate"}:
        overlap_ids = tuple(
            mid
            for mid in audit.matched_skill_ids
            if mid != skill_id
        )

    return MasteryReadinessEvidence(
        skill_id=skill_id,
        total_usage=total,
        autonomous_helped=autonomous_helped,
        operator_helped=operator_helped,
        hurt_count=hurt,
        irrelevant_count=irrelevant,
        undetermined_count=undetermined,
        hallucination_involvement=hallucination,
        trivial_only_helped=helped_only_trivial,
        operator_dominates=operator_dominates,
        usage_spike=usage_spike,
        overuse_without_benefit=overuse_without_benefit,
        overlapping_active_move_ids=overlap_ids,
        evidence_task_ids=tuple(task_ids),
    )


def _score_from_evidence(
    evidence: MasteryReadinessEvidence,
    *,
    blocking: list[str],
) -> float:
    if evidence.total_usage <= 0:
        return 0.0
    if blocking:
        return max(0.0, min(0.35, evidence.autonomous_helped / (MIN_NEAR_MASTERY_USAGE * 2)))

    helped_total = evidence.autonomous_helped + evidence.operator_helped
    autonomous_weight = evidence.autonomous_helped * 1.0 + evidence.operator_helped * 0.35
    usage_factor = min(1.0, evidence.total_usage / MIN_NEAR_MASTERY_USAGE)
    helped_factor = min(1.0, autonomous_weight / MIN_NEAR_MASTERY_AUTONOMOUS_HELPED)
    ratio_factor = min(1.0, helped_total / max(evidence.total_usage, 1) / MIN_HELPED_RATIO)
    penalty = (
        evidence.irrelevant_count * 0.04
        + evidence.hurt_count * 0.12
        + evidence.undetermined_count * 0.02
    )
    raw = (usage_factor * 0.35 + helped_factor * 0.45 + ratio_factor * 0.2) - penalty
    return round(max(0.0, min(1.0, raw)), 3)


def _blocking_reasons(evidence: MasteryReadinessEvidence) -> list[str]:
    blocking: list[str] = []
    if evidence.hallucination_involvement:
        blocking.append("Hallucination involvement in battle evidence.")
    if evidence.hurt_count >= HURT_BLOCK_THRESHOLD:
        blocking.append(f"Repeated hurt outcomes ({evidence.hurt_count} hurt).")
    if (
        evidence.irrelevant_count >= MIN_IRRELEVANT_FOR_BLOCK
        and evidence.irrelevant_count / max(evidence.total_usage, 1) >= HIGH_IRRELEVANT_RATE
    ):
        blocking.append("High irrelevant usage rate.")
    if evidence.trivial_only_helped:
        blocking.append("Helped evidence only on trivial or easy tasks.")
    if evidence.operator_dominates:
        blocking.append("Operator-forced usage dominates helped evidence.")
    if evidence.overuse_without_benefit:
        blocking.append("Overuse without proportional helped outcomes.")
    if evidence.usage_spike:
        blocking.append("Recent sudden usage spike without stable benefit.")
    if evidence.overlapping_active_move_ids:
        blocking.append(
            "Overlapping active move exists; resolve duplicate before mastery readiness."
        )
    return blocking


def _label_from_evidence(
    evidence: MasteryReadinessEvidence,
    *,
    blocking: list[str],
    score: float,
) -> MasteryReadinessLabel:
    if blocking:
        return "blocked"
    if evidence.total_usage <= 0:
        return "not_ready"
    if (
        evidence.total_usage >= MIN_NEAR_MASTERY_USAGE
        and evidence.hurt_count <= MAX_HURT_FOR_NEAR
        and evidence.autonomous_helped >= MIN_NEAR_MASTERY_AUTONOMOUS_HELPED
        and evidence.autonomous_helped / max(evidence.total_usage, 1) >= MIN_HELPED_RATIO
        and evidence.irrelevant_count / max(evidence.total_usage, 1) <= MAX_IRRELEVANT_RATE
        and not evidence.operator_dominates
        and score >= 0.72
    ):
        return "near_mastery"
    if evidence.total_usage >= MIN_DEVELOPING_USAGE or evidence.autonomous_helped >= 2:
        return "developing"
    return "not_ready"


def _reason_text(
    evidence: MasteryReadinessEvidence,
    label: MasteryReadinessLabel,
    blocking: list[str],
) -> str:
    if blocking:
        return (
            f"{evidence.total_usage} uses, {evidence.autonomous_helped} autonomous helped, "
            f"{evidence.hurt_count} hurt; blocked by anti-gaming checks."
        )
    if label == "not_ready":
        return (
            f"{evidence.total_usage} uses, {evidence.autonomous_helped} autonomous helped, "
            f"{evidence.hurt_count} hurt — insufficient mastery evidence."
        )
    if label == "developing":
        return (
            f"{evidence.total_usage} uses, {evidence.autonomous_helped} autonomous helped, "
            f"{evidence.hurt_count} hurt, {evidence.irrelevant_count} irrelevant."
        )
    return (
        f"{evidence.total_usage} uses, {evidence.autonomous_helped + evidence.operator_helped} helped "
        f"({evidence.autonomous_helped} autonomous), {evidence.hurt_count} hurt, "
        f"no hallucination involvement."
    )


def evaluate_mastery_readiness(
    sqlite: sqlite3.Connection,
    skill_row: sqlite3.Row,
) -> MasteryReadiness | None:
    """Evaluate mastery readiness for a single skill — active moves only."""
    if str(skill_row["status"]) != "active":
        return None

    evidence = _collect_evidence(sqlite, skill_row)
    blocking = _blocking_reasons(evidence)
    score = _score_from_evidence(evidence, blocking=blocking)
    label = _label_from_evidence(evidence, blocking=blocking, score=score)
    return MasteryReadiness(
        skill_id=str(skill_row["id"]),
        mastery_readiness_label=label,
        mastery_readiness_score=score,
        readiness_reason=_reason_text(evidence, label, blocking),
        evidence_task_ids=evidence.evidence_task_ids,
        blocking_reasons=tuple(blocking),
    )


def mastery_readiness_summary_for_task(
    sqlite: sqlite3.Connection,
    task_id: str,
) -> list[str]:
    """Read-only post-battle lines when active moves gained mastery evidence."""
    rows = sqlite.execute(
        """
        SELECT DISTINCT s.id, s.name, s.purpose, s.domain, s.procedure, s.status,
               s.inputs_schema_json
        FROM skill_usage su
        INNER JOIN skills s ON s.id = su.skill_id
        WHERE su.task_id = ? AND s.status = 'active' AND su.helped = 1
        """,
        (task_id,),
    ).fetchall()
    if not rows:
        return []

    closer = 0
    for row in rows:
        readiness = evaluate_mastery_readiness(sqlite, row)
        if readiness is None:
            continue
        if readiness.mastery_readiness_label in {"developing", "near_mastery"}:
            closer += 1

    if closer <= 0:
        return []
    noun = "move" if closer == 1 else "moves"
    return [f"{closer} active {noun} moved closer to mastery readiness."]
