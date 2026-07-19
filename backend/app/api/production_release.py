"""Production release readiness API (D-118AD)."""

from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Request

from app.production_release.readiness import ProductionReleaseReadinessService
from app.schemas.production_release import (
    ProductionReleaseArtifactsResponse,
    ProductionReleaseAuditResponse,
    ProductionReleaseBlockersResponse,
    ProductionReleaseEvidenceResponse,
    ProductionReleaseReadinessResponse,
    ProductionReleaseRequirementsResponse,
)

router = APIRouter(prefix="/api/agent", tags=["production-release"])


def _service(request: Request) -> ProductionReleaseReadinessService:
    sqlite: sqlite3.Connection | None = getattr(request.app.state, "sqlite", None)
    return ProductionReleaseReadinessService(sqlite)


@router.get("/production-release-readiness", response_model=ProductionReleaseReadinessResponse)
def production_release_readiness(request: Request) -> ProductionReleaseReadinessResponse:
    return ProductionReleaseReadinessResponse(**_service(request).readiness_summary())


@router.get("/production-release-requirements", response_model=ProductionReleaseRequirementsResponse)
def production_release_requirements(request: Request) -> ProductionReleaseRequirementsResponse:
    reqs = _service(request).list_requirements()
    return ProductionReleaseRequirementsResponse(
        requirements=[r.model_dump() for r in reqs],
        count=len(reqs),
    )


@router.get("/production-release-blockers", response_model=ProductionReleaseBlockersResponse)
def production_release_blockers(
    request: Request,
    open_only: bool = False,
) -> ProductionReleaseBlockersResponse:
    rows = _service(request).list_blockers(open_only=open_only)
    return ProductionReleaseBlockersResponse(
        blockers=[b.model_dump() for b in rows],
        open_only=open_only,
        count=len(rows),
    )


@router.get("/production-release-evidence", response_model=ProductionReleaseEvidenceResponse)
def production_release_evidence(request: Request) -> ProductionReleaseEvidenceResponse:
    rows = _service(request).list_evidence()
    return ProductionReleaseEvidenceResponse(
        evidence=[e.model_dump() for e in rows],
        count=len(rows),
    )


@router.get("/production-release-artifacts", response_model=ProductionReleaseArtifactsResponse)
def production_release_artifacts() -> ProductionReleaseArtifactsResponse:
    return ProductionReleaseArtifactsResponse(artifacts=[])


@router.post("/production-release-audits", response_model=ProductionReleaseAuditResponse)
def production_release_audits(request: Request) -> ProductionReleaseAuditResponse:
    """Freeze deterministic readiness evidence. Cannot waive blockers or mint tags."""
    return ProductionReleaseAuditResponse(audit=_service(request).freeze_audit())
