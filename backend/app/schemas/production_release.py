"""API schemas for production release readiness (D-118)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class ProductionReleaseReadinessResponse(BaseModel):
    notice: str
    architecture_version: str
    release_version: str
    source_commit: str
    coverage_percent: float
    requirement_counts: dict[str, Any]
    open_blockers: dict[str, int]
    d117: dict[str, Any]
    candidate: dict[str, Any]
    decision: dict[str, Any]
    forbidden_controls: list[str]


class ProductionReleaseRequirementsResponse(BaseModel):
    requirements: list[dict[str, Any]]
    count: int


class ProductionReleaseBlockersResponse(BaseModel):
    blockers: list[dict[str, Any]]
    open_only: bool = False
    count: int


class ProductionReleaseEvidenceResponse(BaseModel):
    evidence: list[dict[str, Any]]
    count: int


class ProductionReleaseArtifactsResponse(BaseModel):
    artifacts: list[dict[str, Any]] = Field(default_factory=list)
    notes: str = (
        "Release artifacts are produced by scripts/build_release_artifacts.py; "
        "none are embedded until packaging gates pass."
    )


class ProductionReleaseAuditResponse(BaseModel):
    audit: dict[str, Any]
