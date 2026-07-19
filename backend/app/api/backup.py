"""Backup / restore API (D-118O)."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.permissions.models import PermissionScope, check_permission
from app.services.backup_restore_service import BackupRestoreError, BackupRestoreService

router = APIRouter(prefix="/api/backup", tags=["backup"])


class BackupCreateRequest(BaseModel):
    label: str = "manual"


class BackupRestoreRequest(BaseModel):
    backup_id: str
    target_data_dir: str = Field(description="Empty directory path for restored data")


def _svc(request: Request) -> BackupRestoreService:
    return BackupRestoreService(request.app.state.config.data_dir, request.app.state.sqlite)


@router.get("")
def list_backups(request: Request) -> dict:
    if not check_permission("operator", PermissionScope.CREATE_BACKUP):
        raise HTTPException(status_code=403, detail="create_backup permission required")
    return {"backups": _svc(request).list_backups()}


@router.post("")
def create_backup(request: Request, body: BackupCreateRequest) -> dict:
    if not check_permission("operator", PermissionScope.CREATE_BACKUP):
        raise HTTPException(status_code=403, detail="create_backup permission required")
    try:
        return _svc(request).create_backup(label=body.label)
    except BackupRestoreError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/{backup_id}/verify")
def verify_backup(backup_id: str, request: Request) -> dict:
    if not check_permission("operator", PermissionScope.CREATE_BACKUP):
        raise HTTPException(status_code=403, detail="create_backup permission required")
    try:
        return _svc(request).verify_backup(backup_id)
    except BackupRestoreError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/restore")
def restore_backup(request: Request, body: BackupRestoreRequest) -> dict:
    if not check_permission("operator", PermissionScope.RESTORE_BACKUP):
        raise HTTPException(status_code=403, detail="restore_backup permission required")
    try:
        return _svc(request).restore_to(body.backup_id, Path(body.target_data_dir))
    except BackupRestoreError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
