"""Truth auditor structured-output failure contract."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from app.schemas.validation_schemas import TruthAuditResult
from app.services.agent_loop_service import AgentLoopService
from app.services.provider_service import StructuredOutputParserError


def test_truth_evaluator_raises_on_structured_output_failure() -> None:
    providers = MagicMock()
    providers.request_structured_output.side_effect = StructuredOutputParserError(
        "malformed JSON",
        provider_id="p1",
        schema_name="TruthAuditResult",
        retryable=False,
    )
    loop = AgentLoopService(MagicMock(), MagicMock(), providers)

    with pytest.raises(StructuredOutputParserError) as exc_info:
        loop._run_truth_auditor({"id": "p1"}, "prompt", "output")

    assert exc_info.value.schema_name == "TruthAuditResult"
    assert exc_info.value.provider_id == "p1"
    assert providers.request_structured_output.call_args[0][1] == "TruthAuditResult"


def test_truth_evaluator_returns_validated_result_on_success() -> None:
    expected = TruthAuditResult(
        hallucination_detected=False,
        fake_source_detected=False,
        uncertainty_handled_correctly=True,
        penalty_xp=0,
        unsupported_claims=[],
    )
    providers = MagicMock()
    providers.request_structured_output.return_value = expected
    loop = AgentLoopService(MagicMock(), MagicMock(), providers)

    result = loop._run_truth_auditor({"id": "p1"}, "prompt", "output")
    assert result is expected
