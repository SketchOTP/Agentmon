"""Research quest API routes."""

from __future__ import annotations

import sqlite3

import kuzu
from fastapi import APIRouter, Depends, HTTPException, Request

from app.schemas.research import ResearchResolveResponse, UnknownQuestListResponse
from app.services.provider_service import ProviderService
from app.services.research_service import (
    AgentNotFoundError,
    ChatProviderUnavailableError,
    ResearchService,
    UnknownNotFoundError,
    UnknownNotResearchableError,
)

router = APIRouter(prefix="/api/research", tags=["research"])


def _research_service(request: Request) -> ResearchService:
    sqlite: sqlite3.Connection = request.app.state.sqlite
    kuzu_conn: kuzu.Connection = request.app.state.kuzu
    provider_service: ProviderService = request.app.state.provider_service
    return ResearchService(sqlite, kuzu_conn, provider_service)


@router.get("/unknowns", response_model=UnknownQuestListResponse)
def list_unknowns(
    service: ResearchService = Depends(_research_service),
) -> UnknownQuestListResponse:
    return service.list_unknowns()


@router.post("/resolve/{unknown_id}", response_model=ResearchResolveResponse)
async def resolve_unknown(
    unknown_id: str,
    service: ResearchService = Depends(_research_service),
) -> ResearchResolveResponse:
    try:
        return await service.resolve_unknown(unknown_id)
    except UnknownNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except UnknownNotResearchableError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except AgentNotFoundError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ChatProviderUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
