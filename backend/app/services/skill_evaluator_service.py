"""Skill Evaluator — structured-output path (not yet wired to HTTP routes)."""

from __future__ import annotations

from typing import Any

from app.schemas.validation_schemas import SkillEvaluation
from app.services.provider_service import ProviderService

_SKILL_EVAL_SYSTEM = (
    "You are the Skill Evaluator. Assess a proposed skill for usefulness, safety, "
    "repeatability, scope, and value. Return JSON with: usefulness_score (0-100), "
    "safety_score (0-100), repeatability_score (0-100), scope_score (0-100), "
    "value_score (0-100), approved (bool), verdict (string), issues (string array)."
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
