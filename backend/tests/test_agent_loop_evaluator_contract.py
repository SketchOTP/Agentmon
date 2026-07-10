"""agent_loop_service orchestration for structured-output evaluator failures."""

from __future__ import annotations

from unittest.mock import patch

from fastapi.testclient import TestClient

from app.config import AppConfig
from app.main import create_app
from app.services.provider_service import StructuredOutputValidationError
from tests.conftest import complete_origin, mock_task_http


def test_agent_loop_marks_unscorable_when_task_evaluator_structured_output_fails(
    app_config: AppConfig,
) -> None:
    def structured_side_effect(provider, schema_name, user_prompt, **kwargs):
        if schema_name == "EvaluationResult":
            raise StructuredOutputValidationError("forced failure")
        if schema_name == "TruthAuditResult":
            from app.schemas.validation_schemas import TruthAuditResult

            return TruthAuditResult(
                hallucination_detected=False,
                fake_source_detected=False,
                uncertainty_handled_correctly=True,
                penalty_xp=0,
                unsupported_claims=[],
            )
        if schema_name == "UnknownExtractionResult":
            from app.schemas.validation_schemas import UnknownExtractionResult

            return UnknownExtractionResult(unknowns=[])
        raise AssertionError(f"unexpected schema {schema_name}")

    with TestClient(create_app(app_config, http_post=mock_task_http)) as client:
        with patch.object(
            client.app.state.provider_service,
            "request_structured_output",
            side_effect=structured_side_effect,
        ):
            complete_origin(client)
            response = client.post(
                "/api/tasks",
                json={
                    "prompt": "What is 2+2?",
                    "task_type": "battle",
                    "difficulty": "normal",
                    "domain": "general",
                },
            )

        assert response.status_code == 200, response.text
        data = response.json()
        assert data["status"] == "unscorable"
        assert data["evaluation_status"] == "unscorable"
        assert data["xp_delta"] is None

        sqlite = client.app.state.sqlite
        evaluation = sqlite.execute(
            "SELECT id FROM evaluations WHERE task_attempt_id IN "
            "(SELECT id FROM task_attempts WHERE task_id = ?)",
            (data["task_id"],),
        ).fetchone()
        assert evaluation is None

        ledger = sqlite.execute(
            "SELECT id FROM xp_ledger WHERE task_id = ? AND event_type = 'task_reward'",
            (data["task_id"],),
        ).fetchone()
        assert ledger is None


def test_agent_loop_truth_failure_degrades_without_uncaught_exception(
    app_config: AppConfig,
) -> None:
    from app.schemas.validation_schemas import EvaluationResult

    def structured_side_effect(provider, schema_name, user_prompt, **kwargs):
        if schema_name == "EvaluationResult":
            return EvaluationResult(
                completion_score=25,
                instruction_following=18,
                factuality_score=20,
                usefulness_score=12,
                conciseness_score=8,
                verdict="excellent",
            )
        if schema_name == "TruthAuditResult":
            raise StructuredOutputValidationError("truth parse failed")
        if schema_name == "UnknownExtractionResult":
            from app.schemas.validation_schemas import UnknownExtractionResult

            return UnknownExtractionResult(unknowns=[])
        raise AssertionError(f"unexpected schema {schema_name}")

    with TestClient(create_app(app_config, http_post=mock_task_http)) as client:
        with patch.object(
            client.app.state.provider_service,
            "request_structured_output",
            side_effect=structured_side_effect,
        ):
            complete_origin(client)
            response = client.post(
                "/api/tasks",
                json={
                    "prompt": "Explain gravity",
                    "task_type": "battle",
                    "difficulty": "normal",
                    "domain": "science",
                },
            )

        assert response.status_code == 200, response.text
        data = response.json()
        assert data["status"] == "completed"
        assert data["evaluation_status"] == "scored"
        assert data["xp_delta"] is not None

        sqlite = client.app.state.sqlite
        truth = sqlite.execute(
            "SELECT id FROM truth_audits WHERE task_attempt_id IN "
            "(SELECT id FROM task_attempts WHERE task_id = ?)",
            (data["task_id"],),
        ).fetchone()
        assert truth is None


def test_agent_loop_handles_structured_output_error_context_without_attribute_error(
    app_config: AppConfig,
) -> None:
    """Rich StructuredOutputError fields must not crash orchestration."""

    def structured_side_effect(provider, schema_name, user_prompt, **kwargs):
        raise StructuredOutputValidationError(
            "forced failure",
            provider_id=provider.get("id"),
            schema_name=schema_name,
            raw_snippet='{"bad":true}',
            retryable=False,
            detail="forced failure",
        )

    with TestClient(create_app(app_config, http_post=mock_task_http)) as client:
        with patch.object(
            client.app.state.provider_service,
            "request_structured_output",
            side_effect=structured_side_effect,
        ):
            complete_origin(client)
            response = client.post(
                "/api/tasks",
                json={
                    "prompt": "What is 2+2?",
                    "task_type": "battle",
                    "difficulty": "normal",
                    "domain": "general",
                },
            )

        assert response.status_code == 200, response.text
        data = response.json()
        assert data["status"] == "unscorable"
        assert data["evaluation_status"] == "unscorable"
        assert data["xp_delta"] is None
        assert data["output"]  # main agent output preserved
