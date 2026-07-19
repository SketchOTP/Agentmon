"""Task submission API routes."""

from __future__ import annotations

import logging
import sqlite3

import kuzu
from fastapi import APIRouter, Depends, HTTPException, Request

from app.config import AppConfig
from app.schemas.tasks import TaskListResponse, TaskSubmitRequest, TaskSubmitResponse
from app.services.agent_loop_service import (
    AgentLoopService,
    AgentNotFoundError,
    ChatProviderUnavailableError,
)
from app.services.provider_service import ProviderService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/tasks", tags=["tasks"])

_SUBMIT_DEPRECATION_MSG = (
    "POST /api/tasks/submit is deprecated; use POST /api/tasks instead"
)


def _agent_loop_service(request: Request) -> AgentLoopService:
    sqlite: sqlite3.Connection = request.app.state.sqlite
    kuzu_conn: kuzu.Connection = request.app.state.kuzu
    provider_service: ProviderService = request.app.state.provider_service
    config: AppConfig = request.app.state.config
    return AgentLoopService(sqlite, kuzu_conn, provider_service, config=config)


@router.post("", response_model=TaskSubmitResponse)
async def submit_task(
    body: TaskSubmitRequest,
    service: AgentLoopService = Depends(_agent_loop_service),
) -> TaskSubmitResponse:
    try:
        return await service.submit_task(
            prompt=body.prompt,
            task_type=body.task_type,
            difficulty=body.difficulty,
            domain=body.domain,
            skill_ids=body.skill_ids,
        )
    except AgentNotFoundError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ChatProviderUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/submit", response_model=TaskSubmitResponse, deprecated=True)
async def submit_task_deprecated(
    body: TaskSubmitRequest,
    service: AgentLoopService = Depends(_agent_loop_service),
) -> TaskSubmitResponse:
    logger.warning(_SUBMIT_DEPRECATION_MSG)
    return await submit_task(body, service)


@router.get("", response_model=TaskListResponse)
def list_tasks(
    limit: int = 50,
    offset: int = 0,
    service: AgentLoopService = Depends(_agent_loop_service),
) -> TaskListResponse:
    """Paginated task history with evaluation and truth-audit summaries.

    ``truth_audit`` is present only for attempts with a completed truth_audits
    record; those without are excluded from agent hallucination_rate.
    """
    items, total = service.list_tasks(limit=limit, offset=offset)
    return TaskListResponse(tasks=items, limit=limit, offset=offset, total=total)
