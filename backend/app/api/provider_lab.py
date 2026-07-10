"""Provider Lab API routes."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import ValidationError

from app.permissions.models import PermissionScope, check_permission
from app.schemas.validation_schemas import ProviderConfigInput, STRUCTURED_OUTPUT_REGISTRY
from app.services.provider_service import ProviderService

router = APIRouter(prefix="/api/provider-lab", tags=["provider-lab"])


def _validation_error_response(exc: ValidationError) -> HTTPException:
    # pydantic ctx may embed ValueError objects — stringify for JSON
    detail = json.loads(json.dumps(exc.errors(), default=str))
    return HTTPException(status_code=422, detail=detail)


def _provider_service(request: Request) -> ProviderService:
    return ProviderService(request.app.state.sqlite)


def _require_modify(actor: str = "operator") -> None:
    if not check_permission(actor, PermissionScope.MODIFY_PROVIDER_SETTINGS):
        raise HTTPException(status_code=403, detail="permission denied: modify_provider_settings")


@router.get("/status")
def provider_lab_status(service: ProviderService = Depends(_provider_service)) -> dict[str, Any]:
    return service.provider_status_summary()


@router.get("/providers")
def list_providers(service: ProviderService = Depends(_provider_service)) -> list[dict[str, Any]]:
    return service.list_providers()


@router.get("/providers/{provider_id}")
def get_provider(
    provider_id: str, service: ProviderService = Depends(_provider_service)
) -> dict[str, Any]:
    provider = service.get_provider(provider_id)
    if provider is None:
        raise HTTPException(status_code=404, detail="provider not found")
    return provider


@router.put("/providers/{provider_id}")
def upsert_provider(
    provider_id: str,
    body: dict[str, Any],
    service: ProviderService = Depends(_provider_service),
) -> dict[str, Any]:
    _require_modify()
    try:
        payload = ProviderConfigInput.model_validate(body)
    except ValidationError as exc:
        raise _validation_error_response(exc) from exc
    return service.save_provider(payload, provider_id=provider_id)


@router.post("/providers")
def create_provider(
    body: dict[str, Any],
    service: ProviderService = Depends(_provider_service),
) -> dict[str, Any]:
    _require_modify()
    try:
        payload = ProviderConfigInput.model_validate(body)
    except ValidationError as exc:
        raise _validation_error_response(exc) from exc
    return service.save_provider(payload)


@router.post("/probe")
def rerun_probes(request: Request, service: ProviderService = Depends(_provider_service)) -> dict[str, Any]:
    _require_modify()
    config = request.app.state.config
    reports = service.run_startup_probes(config)
    return {
        "probes_run": len(reports),
        "reports": [r.model_dump() for r in reports],
        "status": service.provider_status_summary(),
    }


@router.get("/capability-tests")
def capability_tests(
    limit: int = 50, service: ProviderService = Depends(_provider_service)
) -> list[dict[str, Any]]:
    return service.list_capability_tests(limit=limit)


@router.get("/structured-output-registry")
def structured_output_registry() -> dict[str, list[str]]:
    return {"schemas": sorted(STRUCTURED_OUTPUT_REGISTRY.keys())}
