"""Skill usage selection, outcome review, and aggregation for battle telemetry."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from typing import Any

from app.schemas.validation_schemas import EvaluationResult, TruthAuditResult

_PASS_VERDICTS = frozenset({"excellent", "pass"})
_FAIL_VERDICTS = frozenset({"fail", "severe_fail"})
_USEFULNESS_HELP_THRESHOLD = 8


@dataclass(frozen=True)
class SelectedSkill:
    id: str
    name: str
    purpose: str
    procedure: str
    applied: bool


@dataclass(frozen=True)
class UsageOutcome:
    selected: bool
    applied: bool
    helped: bool
    hurt: bool
    irrelevant: bool
    score_before: float | None
    score_after: float | None
    evaluator_notes: str


def resolve_selected_skills(
    sqlite: sqlite3.Connection,
    skill_ids: list[str] | None,
) -> list[SelectedSkill]:
    """Return validated selected skills; empty when none explicitly chosen."""
    if not skill_ids:
        return []

    selected: list[SelectedSkill] = []
    seen: set[str] = set()
    for skill_id in skill_ids:
        if not skill_id or skill_id in seen:
            continue
        seen.add(skill_id)
        row = sqlite.execute(
            "SELECT id, name, purpose, procedure, status FROM skills WHERE id = ?",
            (skill_id,),
        ).fetchone()
        if row is None:
            continue
        if str(row["status"]) in {"archived", "rejected"}:
            continue
        procedure = str(row["procedure"] or "").strip()
        selected.append(
            SelectedSkill(
                id=str(row["id"]),
                name=str(row["name"]),
                purpose=str(row["purpose"]),
                procedure=procedure,
                applied=bool(procedure),
            )
        )
    return selected


def build_skill_system_addon(skills: list[SelectedSkill]) -> str:
    """Material skill context injected into the main agent system prompt."""
    applied = [skill for skill in skills if skill.applied]
    if not applied:
        return ""
    blocks: list[str] = []
    for skill in applied:
        blocks.append(
            f"Move: {skill.name}\nPurpose: {skill.purpose}\nProcedure:\n{skill.procedure}"
        )
    return "Equipped moves for this battle:\n\n" + "\n\n---\n\n".join(blocks)


def review_usage_outcome(
    *,
    selected: bool,
    applied: bool,
    evaluation_status: str,
    eval_result: EvaluationResult | None,
    truth_result: TruthAuditResult | None,
) -> UsageOutcome:
    """Conservative outcome flags from evaluation results."""
    notes: list[str] = []
    helped = hurt = irrelevant = False
    score_before: float | None = None
    score_after: float | None = None

    if not selected:
        return UsageOutcome(
            selected=False,
            applied=False,
            helped=False,
            hurt=False,
            irrelevant=False,
            score_before=None,
            score_after=None,
            evaluator_notes="",
        )

    if not applied:
        irrelevant = True
        notes.append("Skill selected but procedure was empty; move did not influence the attempt.")
        return UsageOutcome(
            selected=True,
            applied=False,
            helped=False,
            hurt=False,
            irrelevant=irrelevant,
            score_before=score_before,
            score_after=score_after,
            evaluator_notes=" ".join(notes),
        )

    if evaluation_status != "scored" or eval_result is None:
        notes.append("Outcome undetermined: evaluation missing or unscorable.")
        return UsageOutcome(
            selected=True,
            applied=True,
            helped=False,
            hurt=False,
            irrelevant=False,
            score_before=score_before,
            score_after=eval_result.total_score if eval_result else None,
            evaluator_notes=" ".join(notes),
        )

    score_after = float(eval_result.total_score)
    verdict = str(eval_result.verdict)
    usefulness = int(eval_result.usefulness_score)
    hallucination = bool(truth_result.hallucination_detected) if truth_result else False

    if verdict in _PASS_VERDICTS and usefulness >= _USEFULNESS_HELP_THRESHOLD:
        helped = True
        notes.append(
            f"Task passed ({verdict}) with usefulness {usefulness}/{_USEFULNESS_HELP_THRESHOLD}+."
        )
    elif verdict in _FAIL_VERDICTS or hallucination:
        hurt = True
        if verdict in _FAIL_VERDICTS:
            notes.append(f"Task failed ({verdict}); skill may have contributed.")
        if hallucination:
            notes.append("Truth audit flagged hallucination after skill application.")
    else:
        irrelevant = True
        notes.append(
            "Skill applied but evaluation does not support clear benefit or harm (undetermined)."
        )

    return UsageOutcome(
        selected=True,
        applied=True,
        helped=helped,
        hurt=hurt,
        irrelevant=irrelevant,
        score_before=score_before,
        score_after=score_after,
        evaluator_notes=" ".join(notes),
    )


def aggregate_usage_for_skills(
    sqlite: sqlite3.Connection,
    skill_ids: list[str],
) -> dict[str, dict[str, Any]]:
    """Per-skill usage telemetry rollup for the Moves page."""
    if not skill_ids:
        return {}

    placeholders = ",".join("?" for _ in skill_ids)
    rows = sqlite.execute(
        f"""
        SELECT
            skill_id,
            COUNT(*) AS usage_count,
            COALESCE(SUM(helped), 0) AS helped_count,
            COALESCE(SUM(hurt), 0) AS hurt_count,
            COALESCE(SUM(irrelevant), 0) AS irrelevant_count,
            MAX(created_at) AS last_used_at
        FROM skill_usage
        WHERE skill_id IN ({placeholders})
        GROUP BY skill_id
        """,
        skill_ids,
    ).fetchall()

    last_task_rows = sqlite.execute(
        f"""
        SELECT su.skill_id, su.task_id
        FROM skill_usage su
        INNER JOIN (
            SELECT skill_id, MAX(created_at) AS max_created
            FROM skill_usage
            WHERE skill_id IN ({placeholders})
            GROUP BY skill_id
        ) latest
          ON latest.skill_id = su.skill_id AND latest.max_created = su.created_at
        """,
        skill_ids,
    ).fetchall()
    last_task_by_skill = {str(row["skill_id"]): str(row["task_id"]) for row in last_task_rows}

    result: dict[str, dict[str, Any]] = {}
    for row in rows:
        sid = str(row["skill_id"])
        result[sid] = {
            "usage_count": int(row["usage_count"]),
            "helped_count": int(row["helped_count"]),
            "hurt_count": int(row["hurt_count"]),
            "irrelevant_count": int(row["irrelevant_count"]),
            "last_used_at": row["last_used_at"],
            "last_task_id": last_task_by_skill.get(sid),
        }
    return result


def used_skill_ids_json(skills: list[SelectedSkill]) -> str:
    return json.dumps([skill.id for skill in skills], separators=(",", ":"))


def build_usage_evaluator_notes(
    outcome_notes: str,
    *,
    selection_mode: str,
    skill_decision_reason: str = "",
    battle_metadata: dict[str, object] | None = None,
) -> str:
    """JSON telemetry blob — avoids schema migration for selection metadata."""
    payload: dict[str, object] = {
        "selection_mode": selection_mode,
        "skill_decision_reason": skill_decision_reason,
        "outcome_notes": outcome_notes,
    }
    if battle_metadata:
        payload.update(battle_metadata)
    return json.dumps(payload, separators=(",", ":"))


def parse_usage_evaluator_notes(raw: str) -> dict[str, object]:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return {"outcome_notes": raw}
    if isinstance(parsed, dict):
        return parsed
    return {"outcome_notes": raw}
