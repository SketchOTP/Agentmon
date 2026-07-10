"""Golden Eval Suite API routes."""

from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Request

from app.schemas.golden_eval import (
    EvaluatorReliabilityStatus,
    GoldenEvalRunListResponse,
    GoldenEvalRunRequest,
    GoldenEvalRunResponse,
    GoldenFixtureListResponse,
    GoldenStatusResponse,
)
from app.services.golden_eval_service import ChatProviderUnavailableError, GoldenEvalService
from app.services.provider_service import ProviderService

router = APIRouter(prefix="/api/golden", tags=["golden"])


def _golden_service(request: Request) -> GoldenEvalService:
    sqlite: sqlite3.Connection = request.app.state.sqlite
    provider_service: ProviderService = request.app.state.provider_service
    return GoldenEvalService(sqlite, provider_service)


@router.get("/fixtures", response_model=GoldenFixtureListResponse)
def list_fixtures(
    service: GoldenEvalService = Depends(_golden_service),
) -> GoldenFixtureListResponse:
    fixtures = service.list_fixtures(active_only=True)
    return GoldenFixtureListResponse(fixtures=fixtures, total=len(fixtures))


@router.post("/run", response_model=GoldenEvalRunResponse)
async def run_suite(
    body: GoldenEvalRunRequest | None = None,
    service: GoldenEvalService = Depends(_golden_service),
) -> GoldenEvalRunResponse:
    provider_id = body.provider_id if body else None
    try:
        return await service.run_suite(provider_id=provider_id)
    except ChatProviderUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/runs", response_model=GoldenEvalRunListResponse)
def list_runs(
    limit: int = 20,
    service: GoldenEvalService = Depends(_golden_service),
) -> GoldenEvalRunListResponse:
    runs, total = service.list_runs(limit=limit)
    return GoldenEvalRunListResponse(runs=runs, total=total)


@router.get("/reliability", response_model=EvaluatorReliabilityStatus)
def get_reliability(
    service: GoldenEvalService = Depends(_golden_service),
) -> EvaluatorReliabilityStatus:
    return service.get_reliability_status()


@router.get("/status", response_model=GoldenStatusResponse)
def get_status(
    service: GoldenEvalService = Depends(_golden_service),
) -> GoldenStatusResponse:
    return service.get_status()
