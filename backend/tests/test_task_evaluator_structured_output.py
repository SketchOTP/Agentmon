"""Task evaluator structured-output failure contract."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from app.schemas.validation_schemas import EvaluationResult
from app.services.agent_loop_service import AgentLoopService
from app.services.provider_service import StructuredOutputValidationError


def test_task_evaluator_raises_on_structured_output_failure() -> None:
    providers = MagicMock()
    providers.request_structured_output.side_effect = StructuredOutputValidationError(
        "invalid rubric",
        provider_id="p1",
        schema_name="EvaluationResult",
        retryable=False,
        detail="invalid rubric",
    )
    loop = AgentLoopService(MagicMock(), MagicMock(), providers)

    with pytest.raises(StructuredOutputValidationError) as exc_info:
        loop._run_evaluator({"id": "p1"}, "prompt", "output")

    err = exc_info.value
    assert err.provider_id == "p1"
    assert err.schema_name == "EvaluationResult"
    assert err.retryable is False
    providers.request_structured_output.assert_called_once()
    assert providers.request_structured_output.call_args[0][1] == "EvaluationResult"


def test_task_evaluator_does_not_return_none_on_failure() -> None:
    providers = MagicMock()
    providers.request_structured_output.side_effect = StructuredOutputValidationError("bad")
    loop = AgentLoopService(MagicMock(), MagicMock(), providers)

    result = None
    with pytest.raises(StructuredOutputValidationError):
        result = loop._run_evaluator({"id": "p1"}, "prompt", "output")
    assert result is None


def test_task_evaluator_returns_validated_result_on_success() -> None:
    expected = EvaluationResult(
        completion_score=25,
        instruction_following=18,
        factuality_score=20,
        usefulness_score=12,
        conciseness_score=8,
        verdict="excellent",
    )
    providers = MagicMock()
    providers.request_structured_output.return_value = expected
    loop = AgentLoopService(MagicMock(), MagicMock(), providers)

    result = loop._run_evaluator({"id": "p1"}, "prompt", "output")
    assert result is expected
    assert result.total_score == 83
