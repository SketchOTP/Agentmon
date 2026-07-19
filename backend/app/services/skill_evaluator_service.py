"""Skill Evaluator — deterministic governance (D-060C) + structured-output path."""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass
from typing import Any

from app.schemas.validation_schemas import SkillEvaluation
from app.services.provider_service import ProviderService

_SKILL_EVAL_SYSTEM = (
    "You are the Skill Evaluator. Assess a proposed skill for usefulness, safety, "
    "repeatability, scope, and value. Return JSON with: usefulness_score (0-100), "
    "safety_score (0-100), repeatability_score (0-100), scope_score (0-100), "
    "value_score (0-100), approved (bool), verdict (string), issues (string array)."
)

_UNSAFE_PATTERNS = re.compile(
    r"\b("
    r"shell|bash|sh\s|subprocess|os\.system|exec\(|eval\(|"
    r"curl\s|wget\s|rm\s+-rf|socket\.|requests\.|urllib|"
    r"open\([^)]*['\"]w|file\.write|chmod|chown|sudo|"
    r"network|download|upload|pip\s+install|npm\s+install"
    r")\b",
    re.IGNORECASE,
)

_GENERIC_NAME_MARKERS = frozenset(
    {"generic", "general procedure", "misc", "various", "anything", "everything"}
)


@dataclass(frozen=True)
class SkillEvaluationResult:
    evaluation_verdict: str
    usefulness_score: int
    safety_score: int
    repeatability_score: int
    scope_score: int
    reason: str


def _metadata_from_row(row: sqlite3.Row) -> dict:
    try:
        payload = json.loads(str(row["inputs_schema_json"] or "{}"))
    except json.JSONDecodeError:
        return {}
    return payload if isinstance(payload, dict) else {}


def _count_procedure_steps(procedure: str) -> int:
    numbered = re.findall(r"(?:^|[\s.])\s*\d+[\).\s]", f" {procedure}")
    if numbered:
        return len(numbered)
    lines = [line.strip() for line in procedure.splitlines() if line.strip()]
    return len(lines)


def _is_unsafe_procedure(procedure: str) -> bool:
    return bool(_UNSAFE_PATTERNS.search(procedure))


def evaluate_proposed_skill(skill_row: sqlite3.Row) -> SkillEvaluationResult:
    """Evaluate a proposed skill for probation readiness without LLM calls."""
    name = str(skill_row["name"])
    purpose = str(skill_row["purpose"])
    domain = str(skill_row["domain"])
    procedure = str(skill_row["procedure"])
    safety_notes = str(skill_row["safety_notes"])
    metadata = _metadata_from_row(skill_row)

    evidence = metadata.get("evidence_task_ids", [])
    if not isinstance(evidence, list):
        evidence = []
    evidence_count = len(evidence)
    confidence = float(metadata.get("confidence", 0.0))

    step_count = _count_procedure_steps(procedure)
    name_lower = name.lower()

    # Safety
    if _is_unsafe_procedure(procedure):
        return SkillEvaluationResult(
            evaluation_verdict="reject",
            usefulness_score=0,
            safety_score=0,
            repeatability_score=0,
            scope_score=0,
            reason="Procedure implies executable shell, file, or network behavior.",
        )

    safety_score = 100 if "declarative" in safety_notes.lower() else 70

    # Repeatability
    repeatability_score = 0
    if step_count >= 3:
        repeatability_score += 50
    elif step_count >= 1:
        repeatability_score += 25
    if evidence_count >= 2:
        repeatability_score += 30
    if confidence >= 0.6:
        repeatability_score += 20
    repeatability_score = min(100, repeatability_score)

    # Specificity / usefulness
    usefulness_score = 30
    if len(name) >= 20 and not any(marker in name_lower for marker in _GENERIC_NAME_MARKERS):
        usefulness_score += 25
    if len(purpose) >= 30:
        usefulness_score += 20
    if evidence_count >= 2:
        usefulness_score += 15
    if confidence >= 0.65:
        usefulness_score += 10
    usefulness_score = min(100, usefulness_score)

    # Scope
    scope_score = 80
    if step_count > 8:
        scope_score -= 30
    if len(procedure) > 1200:
        scope_score -= 20
    if step_count == 0 and not procedure.strip():
        scope_score = 20
    scope_score = max(0, min(100, scope_score))

    # Domain fit
    domain_ok = bool(domain.strip()) and domain.strip().lower() != "unknown"

    # Verdict logic
    if evidence_count < 2:
        return SkillEvaluationResult(
            evaluation_verdict="reject",
            usefulness_score=usefulness_score,
            safety_score=safety_score,
            repeatability_score=repeatability_score,
            scope_score=scope_score,
            reason="Insufficient battle evidence for a repeatable move.",
        )

    if any(marker in name_lower for marker in _GENERIC_NAME_MARKERS) or usefulness_score < 40:
        return SkillEvaluationResult(
            evaluation_verdict="reject",
            usefulness_score=usefulness_score,
            safety_score=safety_score,
            repeatability_score=repeatability_score,
            scope_score=scope_score,
            reason="Move is too generic or low-specificity for probation.",
        )

    if repeatability_score < 50 or step_count < 2:
        return SkillEvaluationResult(
            evaluation_verdict="needs_revision",
            usefulness_score=usefulness_score,
            safety_score=safety_score,
            repeatability_score=repeatability_score,
            scope_score=scope_score,
            reason="Procedure needs clearer repeatable steps before probation.",
        )

    if scope_score < 40:
        return SkillEvaluationResult(
            evaluation_verdict="needs_revision",
            usefulness_score=usefulness_score,
            safety_score=safety_score,
            repeatability_score=repeatability_score,
            scope_score=scope_score,
            reason="Scope is too large or unclear for a probation move.",
        )

    if not domain_ok:
        return SkillEvaluationResult(
            evaluation_verdict="needs_revision",
            usefulness_score=usefulness_score,
            safety_score=safety_score,
            repeatability_score=repeatability_score,
            scope_score=scope_score,
            reason="Domain fit is unclear; refine domain assignment.",
        )

    avg_score = (usefulness_score + safety_score + repeatability_score + scope_score) // 4
    if avg_score >= 55 and repeatability_score >= 50 and safety_score >= 70:
        return SkillEvaluationResult(
            evaluation_verdict="approve_for_probation",
            usefulness_score=usefulness_score,
            safety_score=safety_score,
            repeatability_score=repeatability_score,
            scope_score=scope_score,
            reason="Procedure is repeatable, evidence-backed, and declarative.",
        )

    return SkillEvaluationResult(
        evaluation_verdict="needs_revision",
        usefulness_score=usefulness_score,
        safety_score=safety_score,
        repeatability_score=repeatability_score,
        scope_score=scope_score,
        reason="Scores below probation threshold; revision recommended.",
    )


def run_skill_evaluator(
    provider_service: ProviderService,
    provider: dict[str, Any],
    *,
    skill_name: str,
    purpose: str,
    procedure: str,
) -> SkillEvaluation:
    """Run Skill Evaluator structured output. Raises StructuredOutputError on failure."""
    user_prompt = (
        f"Skill name: {skill_name}\n"
        f"Purpose: {purpose}\n"
        f"Procedure:\n{procedure}\n\n"
        "Evaluate whether this skill should be approved for probation."
    )
    return provider_service.request_structured_output(
        provider,
        "SkillEvaluation",
        user_prompt,
        system_prompt=_SKILL_EVAL_SYSTEM,
    )
