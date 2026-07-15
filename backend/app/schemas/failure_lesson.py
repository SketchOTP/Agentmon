"""Failure lesson read-only API schemas (D-095O)."""

from __future__ import annotations

from pydantic import BaseModel, Field


class FailureLessonResponse(BaseModel):
    lesson_id: str
    agent_id: str
    lesson_type: str
    capability_category: str
    domain: str
    generalized_instruction: str
    applicability_tags_json: str = "[]"
    output_contract_tags_json: str = "[]"
    source_battle_count: int = 0
    trusted_evidence_count: int = 0
    source_mode: str
    status: str
    trust_status: str
    rejection_reason: str | None = None
    created_at: str
    last_supported_at: str
    schema_version: str = "1"
    content_fingerprint: str
    retrieval_count: int = 0
    latest_consumed_battle_id: str | None = None


class FailureLessonListResponse(BaseModel):
    lessons: list[FailureLessonResponse]
    total: int


class FailureLessonRetrievalEventResponse(BaseModel):
    retrieval_event_id: str
    agent_id: str
    battle_id: str
    task_id: str
    lesson_id: str
    retrieval_rank: int
    relevance_score: float
    retrieval_reason: str
    context_fingerprint: str
    created_at: str
    schema_version: str = "1"


class FailureLessonRetrievalListResponse(BaseModel):
    retrievals: list[FailureLessonRetrievalEventResponse]
    total: int
