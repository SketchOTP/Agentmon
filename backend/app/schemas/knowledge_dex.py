"""Knowledge Dex API models."""

from __future__ import annotations

from pydantic import BaseModel, Field


class KnowledgeDexSource(BaseModel):
    id: str
    title: str
    url: str
    source_type: str
    retrieved_at: str | None = None


class KnowledgeDexClaim(BaseModel):
    id: str
    claim_text: str
    confidence: str
    domain: str
    created_at: str
    sources: list[KnowledgeDexSource] = Field(default_factory=list)


class KnowledgeDexResponse(BaseModel):
    claims: list[KnowledgeDexClaim]
    total: int
