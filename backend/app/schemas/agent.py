"""Agent Summary API models."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.schemas.genomes import BirthCertificate
from app.services.xp_service import HALLUCINATION_RATE_DESCRIPTION


class AgentProfile(BaseModel):
    id: str
    name: str
    species_name: str
    level: int
    total_xp: int
    current_level_xp: int
    xp_to_next_level: int
    evolution_stage: str = Field(
        description=(
            "Evolution stage derived from XP, tasks, badges, skills, and "
            f"audited-only hallucination rate. {HALLUCINATION_RATE_DESCRIPTION}"
        ),
    )
    created_at: str


class AgentLevelStats(BaseModel):
    level: int
    total_xp: int
    current_level_xp: int


class RecomputeLevelResponse(BaseModel):
    agent_id: str
    before: AgentLevelStats
    after: AgentLevelStats
    ledger_events: int
    changed: bool
    evolution_stage: str = Field(
        description=(
            "Evolution stage derived from XP, tasks, badges, skills, and "
            f"audited-only hallucination rate. {HALLUCINATION_RATE_DESCRIPTION}"
        ),
    )


class AgentStats(BaseModel):
    total_tasks: int
    total_skills: int


class GenomeSummary(BaseModel):
    personality: dict[str, Any] = Field(default_factory=dict)
    avatar_locked: dict[str, Any] = Field(default_factory=dict)


class NeighborhoodNode(BaseModel):
    id: str
    label: str
    display_name: str


class NeighborhoodEdge(BaseModel):
    source: str
    target: str
    rel_type: str
    direction: str


class Neighborhood(BaseModel):
    nodes: list[NeighborhoodNode] = Field(default_factory=list)
    edges: list[NeighborhoodEdge] = Field(default_factory=list)


class AgentSummaryResponse(BaseModel):
    agent: AgentProfile
    birth_certificate: BirthCertificate | None
    genome: GenomeSummary
    stats: AgentStats
    neighborhood: Neighborhood
