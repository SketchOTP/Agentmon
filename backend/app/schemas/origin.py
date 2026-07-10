"""Origin Sequence schemas: questionnaire flow API models."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.schemas.genomes import BirthCertificate
from app.schemas.validation_schemas import contains_prompt_injection

SpectrumChoice = Literal["low", "balanced", "high"]


class OriginStepDefinition(BaseModel):
    step_id: str
    field: str
    question: str
    step_type: Literal["spectrum", "choice", "text"]
    options: list[str] = Field(default_factory=list)
    min_length: int = 1
    max_length: int = 200


class OriginStepPayload(BaseModel):
    step_id: str
    field: str
    question: str
    step_type: Literal["spectrum", "choice", "text"]
    options: list[str] = Field(default_factory=list)


class OriginStartResponse(BaseModel):
    session_id: str
    status: Literal["in_progress", "completed"]
    current_step: OriginStepPayload | None = None
    completed_steps: int
    total_steps: int
    selections: dict[str, str]


class OriginStepRequest(BaseModel):
    session_id: str
    value: str

    @field_validator("value")
    @classmethod
    def guard_value(cls, value: str) -> str:
        cleaned = value.strip()
        if contains_prompt_injection(cleaned):
            raise ValueError("prompt injection pattern rejected in value")
        return cleaned


class OriginCompletionResult(BaseModel):
    agent_id: str
    birth_certificate_id: str
    personality_genome_id: str
    avatar_genome_id: str
    avatar_prompt: str
    name: str


class OriginStepResponse(BaseModel):
    session_id: str
    status: Literal["in_progress", "completed"]
    current_step: OriginStepPayload | None = None
    completed_steps: int
    total_steps: int
    selections: dict[str, str]
    result: OriginCompletionResult | None = None


class OriginStatusResponse(BaseModel):
    session_id: str
    status: Literal["in_progress", "completed"]
    current_step: OriginStepPayload | None = None
    completed_steps: int
    total_steps: int
    selections: dict[str, str]
    result: OriginCompletionResult | None = None
