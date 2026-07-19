"""Avatar evolution genome review API models (D-069)."""

from __future__ import annotations

from pydantic import BaseModel, Field


class AvatarConsistencyReview(BaseModel):
    passed: bool
    locked_traits_preserved: bool
    derived_from_prior: bool
    matches_evolution_stage: bool
    no_visual_drift: bool
    no_banned_content: bool
    reasons: list[str] = Field(default_factory=list)


class AvatarEvolutionImageReviewResponse(BaseModel):
    decision: str = Field(
        description=(
            "generated | prompt_ready | already_generated | blocked | "
            "needs_evolution_event | needs_evolved_genome"
        ),
    )
    reason: str
    generated: bool = False
    idempotent: bool = False
    mode: str | None = Field(default=None, description="prompt_only | provider")
    status: str | None = Field(default=None, description="pending_manual_image | generated")
    agent_id: str
    evolution_event_id: str | None = None
    avatar_genome_id: str | None = None
    genome_version: int | None = None
    avatar_image_id: str | None = None
    image_path: str | None = None
    avatar_prompt: str | None = None
    prompt_metadata: dict[str, object] | None = None
    provider_id: str | None = None
    provider_model: str | None = None
    inspection_note: str = ""


class AvatarEvolutionGenomeReviewResponse(BaseModel):
    decision: str = Field(
        description=(
            "mutated | already_mutated | blocked | needs_evolution_event | validation_failed"
        ),
    )
    reason: str
    mutated: bool = False
    idempotent: bool = False
    agent_id: str
    evolution_event_id: str | None = None
    previous_genome_id: str | None = None
    new_genome_id: str | None = None
    previous_stage: str | None = None
    new_stage: str | None = None
    genome_version: int | None = None
    consistency: AvatarConsistencyReview | None = None
    image_generation_note: str = "Image regeneration pending future directive."
    inspection_note: str = Field(
        default="Avatar genome updated from evolution. Image regeneration pending future directive.",
    )
