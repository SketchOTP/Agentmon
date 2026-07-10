"""Research quest API models."""

from __future__ import annotations

from pydantic import BaseModel, Field


class ResearchClaimSummary(BaseModel):
    claim_text: str
    confidence: str


class ResearchSourceSummary(BaseModel):
    title: str
    url: str
    source_type: str


class ResearchDetailSummary(BaseModel):
    research_result_id: str
    explanation: str
    summary: str
    confidence: str
    claims: list[ResearchClaimSummary] = Field(default_factory=list)
    sources: list[ResearchSourceSummary] = Field(default_factory=list)


class UnknownQuestItem(BaseModel):
    id: str
    task_id: str
    description: str
    unknown_type: str
    priority: str
    status: str
    researchable: bool
    skill_candidate: bool
    created_at: str
    updated_at: str
    research: ResearchDetailSummary | None = None


class UnknownQuestListResponse(BaseModel):
    unknowns: list[UnknownQuestItem]
    total: int


class ResearchResolveResponse(BaseModel):
    unknown_id: str
    status: str
    xp_delta: int | None = None
    research_result_id: str | None = None
    message: str = ""
