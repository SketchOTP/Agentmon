"""Dedupe Link Influence Readiness API models (D-078).

Read-only readiness layer: evaluates whether existing governed duplicate
evidence links are mature enough to influence future decisions. It never
executes that influence.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

ReadinessLabel = Literal[
    "not_ready",
    "watch",
    "ready_for_health_influence",
    "ready_for_proposal_influence",
    "blocked",
]

LinkType = Literal[
    "SKILL_DUPLICATES_SKILL",
    "UNKNOWN_DUPLICATES_UNKNOWN",
    "SKILL_HAS_TOMBSTONE",
]


class ReadinessCandidateRef(BaseModel):
    type: str
    id: str
    label: str | None = None


class DedupeLinkReadinessItem(BaseModel):
    readiness_id: str
    link_type: LinkType
    candidate_refs: list[ReadinessCandidateRef] = Field(default_factory=list)
    readiness_label: ReadinessLabel
    confidence: float
    reasons: list[str] = Field(default_factory=list)
    blocking_reasons: list[str] = Field(default_factory=list)
    allowed_future_influences: list[str] = Field(default_factory=list)
    forbidden_current_influences: list[str] = Field(default_factory=list)


class DedupeLinkInfluenceReadinessResponse(BaseModel):
    overall_status: str
    items: list[DedupeLinkReadinessItem] = Field(default_factory=list)
    missing_signals: list[str] = Field(default_factory=list)
    bounds: dict[str, int] = Field(default_factory=dict)
    inspection_note: str = (
        "Read-only dedupe link influence readiness. Future influence only; "
        "no selection, scoring, lifecycle, unknown, or graph mutation triggered."
    )
