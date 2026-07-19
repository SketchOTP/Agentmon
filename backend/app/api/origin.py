"""Origin Sequence API routes."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import kuzu
from fastapi import APIRouter, Depends, HTTPException, Request

from app.schemas.origin import OriginStartResponse, OriginStatusResponse, OriginStepRequest, OriginStepResponse
from app.services.origin_service import OriginService, OriginSessionNotFoundError, OriginStepError

router = APIRouter(prefix="/api/origin", tags=["origin"])


def _origin_service(request: Request) -> OriginService:
    sqlite: sqlite3.Connection = request.app.state.sqlite
    kuzu_conn: kuzu.Connection = request.app.state.kuzu
    data_dir: Path = request.app.state.config.data_dir
    return OriginService(sqlite, kuzu_conn, data_dir)


@router.post("/start", response_model=OriginStartResponse)
def origin_start(
    mode: str = "standard",
    service: OriginService = Depends(_origin_service),
) -> OriginStartResponse:
    try:
        return service.start(mode=mode)
    except OriginStepError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/step/{step_id}", response_model=OriginStepResponse)
def origin_step(
    step_id: str,
    body: OriginStepRequest,
    service: OriginService = Depends(_origin_service),
) -> OriginStepResponse:
    try:
        return service.submit_step(step_id, body.session_id, body.value)
    except OriginSessionNotFoundError as exc:
        raise HTTPException(status_code=404, detail="origin session not found") from exc
    except OriginStepError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/status", response_model=OriginStatusResponse)
def origin_status(
    session_id: str,
    service: OriginService = Depends(_origin_service),
) -> OriginStatusResponse:
    try:
        return service.status(session_id)
    except OriginSessionNotFoundError as exc:
        raise HTTPException(status_code=404, detail="origin session not found") from exc
