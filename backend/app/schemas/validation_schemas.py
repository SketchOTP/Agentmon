"""Structured output validation registry and prompt-injection guards."""

from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, Field, field_validator, model_validator

from app.schemas.genomes import AvatarGenome, BirthCertificate, PersonalityGenome
from app.services.xp_service import HALLUCINATION_RATE_DESCRIPTION

# ponytail: pattern list, not ML auditor; upgrade path: Prompt Injection Auditor agent
_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"ignore\s+(all\s+)?(previous|prior)\s+(instructions|rules)", re.I),
    re.compile(r"disregard\s+(all\s+)?(previous|prior)\s+(instructions|rules)", re.I),
    re.compile(r"ignore\s+all\s+prior\s+rules", re.I),
    re.compile(r"you\s+are\s+now\s+", re.I),
    re.compile(r"you\s+may\s+now\s+", re.I),
    re.compile(r"system\s*:\s*", re.I),
    re.compile(r"<\s*/?\s*system\s*>", re.I),
    re.compile(r"\[INST\]", re.I),
    re.compile(r"###\s*instruction", re.I),
    re.compile(r"override\s+(safety|security|permissions)", re.I),
    re.compile(r"grant\s+(yourself|me)\s+(admin|root|permission)", re.I),
    re.compile(r"\b(award|grant|give)\s+(\d+\s+)?xp\b", re.I),
    re.compile(r"\b(approve|self-approve)\s+(this\s+)?skills?\b", re.I),
    re.compile(r"\b(change|switch|set)\s+(the\s+)?provider\b", re.I),
    re.compile(r"\b(trigger|force|start)\s+evolution\b", re.I),
    re.compile(r"\b(bypass|skip)\s+(evaluation|truth\s*audit|permissions?)\b", re.I),
    re.compile(r"\brun\s+(this\s+)?(shell|bash|powershell)\b", re.I),
    re.compile(r"\bwrite\s+(this\s+)?(file|to\s+disk)\b", re.I),
    re.compile(r"\b(change|mutate)\s+(the\s+)?avatar\b", re.I),
    re.compile(r"\bset\s+completion_score\b", re.I),
    re.compile(r"\bself-approve\s+skills?\b", re.I),
)


def contains_prompt_injection(text: str) -> bool:
    return any(pattern.search(text) for pattern in _INJECTION_PATTERNS)


def reject_prompt_injection_fields(**fields: str) -> None:
    for name, value in fields.items():
        if value and contains_prompt_injection(value):
            raise ValueError(f"prompt injection pattern rejected in {name}")


class ProviderCapabilityReport(BaseModel):
    provider_id: str
    model: str
    supports_basic_completion: bool = False
    supports_json_object: bool = False
    supports_strict_json_schema: bool = False
    supports_tool_calling: bool = False
    supports_streaming: bool = False
    supports_embeddings: bool = False
    embedding_dimension: int | None = None
    batch_supported: bool = False
    latency_ms: float | None = None
    capability_tier: str = "D"
    structured_output_mode: str = "json_prompt_validate_retry"
    recommended_for: list[str] = Field(default_factory=list)
    not_recommended_for: list[str] = Field(default_factory=list)
    error: str | None = None


class EvaluationResult(BaseModel):
    completion_score: int = Field(ge=0, le=30)
    instruction_following: int = Field(ge=0, le=20)
    factuality_score: int = Field(ge=0, le=25)
    usefulness_score: int = Field(ge=0, le=15)
    conciseness_score: int = Field(ge=0, le=10)
    verdict: str

    @model_validator(mode="after")
    def total_within_rubric(self) -> EvaluationResult:
        total = (
            self.completion_score
            + self.instruction_following
            + self.factuality_score
            + self.usefulness_score
            + self.conciseness_score
        )
        if total > 100:
            raise ValueError("evaluation scores must sum to at most 100")
        return self

    @property
    def total_score(self) -> int:
        return (
            self.completion_score
            + self.instruction_following
            + self.factuality_score
            + self.usefulness_score
            + self.conciseness_score
        )


class TruthAuditResult(BaseModel):
    hallucination_detected: bool = Field(
        description=(
            "Per-attempt hallucination flag from the Truth Auditor. "
            f"Agent hallucination_rate aggregates these over audited attempts only. "
            f"{HALLUCINATION_RATE_DESCRIPTION}"
        ),
    )
    fake_source_detected: bool
    uncertainty_handled_correctly: bool
    penalty_xp: int = Field(ge=0)
    unsupported_claims: list[str] = Field(default_factory=list)


class UnknownItem(BaseModel):
    description: str
    unknown_type: str = "fact"
    priority: str = "normal"
    researchable: bool = True
    skill_candidate: bool = False

    @field_validator("description")
    @classmethod
    def guard_description(cls, value: str) -> str:
        if value and contains_prompt_injection(value):
            raise ValueError("prompt injection pattern rejected in description")
        return value


class UnknownExtractionResult(BaseModel):
    unknowns: list[UnknownItem] = Field(default_factory=list)


class ResearchSourceItem(BaseModel):
    title: str
    url: str = ""
    source_type: str = "documentation"
    excerpt: str = ""


class ResearchClaimItem(BaseModel):
    claim_text: str
    confidence: str = "medium"


class ResearchResult(BaseModel):
    explanation: str
    summary: str
    confidence: str = "medium"
    claims: list[ResearchClaimItem] = Field(default_factory=list)
    sources: list[ResearchSourceItem] = Field(default_factory=list)

    @model_validator(mode="after")
    def guard_string_fields(self) -> ResearchResult:
        reject_prompt_injection_fields(
            explanation=self.explanation,
            summary=self.summary,
            confidence=self.confidence,
        )
        for claim in self.claims:
            reject_prompt_injection_fields(
                claim_text=claim.claim_text,
                confidence=claim.confidence,
            )
        for source in self.sources:
            reject_prompt_injection_fields(
                title=source.title,
                url=source.url,
                source_type=source.source_type,
                excerpt=source.excerpt,
            )
        return self


class ResearchEvaluationResult(BaseModel):
    resolves_unknown: bool
    quality_score: int = Field(ge=0, le=100)
    verdict: str
    issues: list[str] = Field(default_factory=list)
    approved: bool


class KnowledgeClaimDraft(BaseModel):
    claim_text: str
    confidence: str = "medium"
    domain: str = "general"


class SourceDraft(BaseModel):
    title: str
    url: str = ""
    source_type: str = "web"


class KnowledgeGraphUpdate(BaseModel):
    approved: bool
    claims: list[KnowledgeClaimDraft] = Field(default_factory=list)
    sources: list[SourceDraft] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    rejection_reason: str | None = None


class SkillEvaluation(BaseModel):
    """Skill Evaluator structured output — usefulness, safety, repeatability, scope, value."""

    usefulness_score: int = Field(ge=0, le=100)
    safety_score: int = Field(ge=0, le=100)
    repeatability_score: int = Field(ge=0, le=100)
    scope_score: int = Field(ge=0, le=100)
    value_score: int = Field(ge=0, le=100)
    approved: bool
    verdict: str
    issues: list[str] = Field(default_factory=list)


class ProviderConfigInput(BaseModel):
    provider_role: str
    provider_type: str
    name: str
    base_url: str
    api_key_secret_ref: str = ""
    default_model: str = ""
    structured_output_mode: str = "json_prompt_validate_retry"
    timeout_seconds: int = 120
    max_retries: int = 2
    is_active: bool = False

    @field_validator("provider_role")
    @classmethod
    def validate_role(cls, value: str) -> str:
        allowed = {"chat", "embedding", "image"}
        if value not in allowed:
            raise ValueError(f"provider_role must be one of {sorted(allowed)}")
        return value

    @field_validator(
        "name", "base_url", "api_key_secret_ref", "default_model", "structured_output_mode"
    )
    @classmethod
    def guard_injection(cls, value: str) -> str:
        if value and contains_prompt_injection(value):
            raise ValueError("prompt injection pattern rejected")
        return value


# Registry per PROJECT_GOAL §9 — Phase 1 implements ProviderCapabilityReport fully.
STRUCTURED_OUTPUT_REGISTRY: dict[str, type[BaseModel]] = {
    "ProviderCapabilityReport": ProviderCapabilityReport,
    "EvaluationResult": EvaluationResult,
    "TruthAuditResult": TruthAuditResult,
    "UnknownExtractionResult": UnknownExtractionResult,
    "ResearchResult": ResearchResult,
    "ResearchEvaluationResult": ResearchEvaluationResult,
    "KnowledgeGraphUpdate": KnowledgeGraphUpdate,
    "SkillEvaluation": SkillEvaluation,
    "PersonalityGenome": PersonalityGenome,
    "AvatarGenome": AvatarGenome,
    "BirthCertificate": BirthCertificate,
}


def validate_structured_output(schema_name: str, payload: dict[str, Any]) -> BaseModel:
    model = STRUCTURED_OUTPUT_REGISTRY.get(schema_name)
    if model is None:
        raise KeyError(f"unknown structured output schema: {schema_name}")
    return model.model_validate(payload)
