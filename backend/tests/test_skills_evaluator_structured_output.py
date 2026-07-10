"""Skills evaluator structured-output failure contract (path not yet on HTTP routes)."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from app.schemas.validation_schemas import SkillEvaluation
from app.services.provider_service import StructuredOutputValidationError
from app.services.skill_evaluator_service import run_skill_evaluator


def test_skills_evaluator_raises_on_structured_output_failure() -> None:
    providers = MagicMock()
    providers.request_structured_output.side_effect = StructuredOutputValidationError(
        "invalid skill evaluation",
        provider_id="p1",
        schema_name="SkillEvaluation",
        retryable=False,
    )

    with pytest.raises(StructuredOutputValidationError) as exc_info:
        run_skill_evaluator(
            providers,
            {"id": "p1"},
            skill_name="summarize",
            purpose="Summarize text",
            procedure="Read input and produce summary.",
        )

    assert exc_info.value.schema_name == "SkillEvaluation"
    assert exc_info.value.provider_id == "p1"
    assert providers.request_structured_output.call_args[0][1] == "SkillEvaluation"


def test_skills_evaluator_returns_validated_result_on_success() -> None:
    expected = SkillEvaluation(
        usefulness_score=80,
        safety_score=90,
        repeatability_score=75,
        scope_score=70,
        value_score=85,
        approved=True,
        verdict="approve_probation",
        issues=[],
    )
    providers = MagicMock()
    providers.request_structured_output.return_value = expected

    result = run_skill_evaluator(
        providers,
        {"id": "p1"},
        skill_name="summarize",
        purpose="Summarize text",
        procedure="Read input and produce summary.",
    )
    assert result is expected
    assert result.approved is True
