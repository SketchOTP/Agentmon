"""Research evaluator structured-output failure contract."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from app.schemas.validation_schemas import (
    KnowledgeGraphUpdate,
    ResearchEvaluationResult,
    ResearchResult,
)
from app.services.provider_service import StructuredOutputValidationError
from app.services.research_service import ResearchService


def _research() -> ResearchResult:
    return ResearchResult(
        explanation="docs explain cadence",
        summary="release schedule documented",
        confidence="medium",
    )


def test_research_evaluator_raises_on_structured_output_failure() -> None:
    providers = MagicMock()
    providers.request_structured_output.side_effect = StructuredOutputValidationError(
        "schema mismatch",
        provider_id="p1",
        schema_name="ResearchEvaluationResult",
        retryable=False,
    )
    service = ResearchService(MagicMock(), MagicMock(), providers)

    with pytest.raises(StructuredOutputValidationError) as exc_info:
        service._run_research_evaluator({"id": "p1"}, "unknown", _research())

    assert exc_info.value.schema_name == "ResearchEvaluationResult"
    assert exc_info.value.provider_id == "p1"
    assert providers.request_structured_output.call_args[0][1] == "ResearchEvaluationResult"


def test_kg_evaluator_raises_on_structured_output_failure() -> None:
    providers = MagicMock()
    providers.request_structured_output.side_effect = StructuredOutputValidationError(
        "schema mismatch"
    )
    service = ResearchService(MagicMock(), MagicMock(), providers)

    with pytest.raises(StructuredOutputValidationError):
        service._run_kg_evaluator({"id": "p1"}, "unknown", _research())

    assert providers.request_structured_output.call_args[0][1] == "KnowledgeGraphUpdate"


def test_research_evaluator_returns_validated_result_on_success() -> None:
    expected = ResearchEvaluationResult(
        resolves_unknown=True,
        quality_score=88,
        verdict="pass",
        issues=[],
        approved=True,
    )
    providers = MagicMock()
    providers.request_structured_output.return_value = expected
    service = ResearchService(MagicMock(), MagicMock(), providers)

    result = service._run_research_evaluator({"id": "p1"}, "unknown", _research())
    assert result is expected


def test_kg_evaluator_returns_validated_result_on_success() -> None:
    expected = KnowledgeGraphUpdate(approved=True, claims=[], sources=[], notes=[])
    providers = MagicMock()
    providers.request_structured_output.return_value = expected
    service = ResearchService(MagicMock(), MagicMock(), providers)

    result = service._run_kg_evaluator({"id": "p1"}, "unknown", _research())
    assert result is expected


def test_resolve_unknown_requeues_on_structured_output_failure(app_config) -> None:
    from unittest.mock import patch

    from fastapi.testclient import TestClient

    from app.main import create_app
    from app.services.provider_service import StructuredOutputValidationError
    from tests.conftest import complete_origin, mock_task_http

    with TestClient(create_app(app_config, http_post=mock_task_http)) as client:
        complete_origin(client)
        submit = client.post(
            "/api/tasks",
            json={
                "prompt": "When is the next Python release?",
                "task_type": "battle",
                "difficulty": "normal",
                "domain": "research",
            },
        )
        assert submit.status_code == 200
        unknown_id = client.app.state.sqlite.execute(
            "SELECT id FROM unknowns LIMIT 1"
        ).fetchone()["id"]

        with patch.object(
            client.app.state.provider_service,
            "request_structured_output",
            side_effect=StructuredOutputValidationError("research eval failed"),
        ):
            response = client.post(f"/api/research/resolve/{unknown_id}")

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "queued"
    assert "structured output error" in data["message"]
    assert data.get("xp_delta") is None
