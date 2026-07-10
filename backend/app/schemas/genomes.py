"""Genome and birth certificate Pydantic models."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class PersonalityGenome(BaseModel):
    """~25 trait fields derived from Standard Origin questionnaire answers."""

    primary_purpose: str
    direct_gentle: str
    serious_playful: str
    concise_detailed: str
    cautious_bold: str
    logical_creative: str
    independent_asks_first: str
    skeptical_encouraging: str
    fast_thorough: str
    uncertainty_policy: str
    bad_idea_response: str
    relationship_mode: str
    starter_move_preference: str
    starting_type: str
    directness_score: float = Field(ge=0.0, le=1.0)
    playfulness_score: float = Field(ge=0.0, le=1.0)
    verbosity_score: float = Field(ge=0.0, le=1.0)
    boldness_score: float = Field(ge=0.0, le=1.0)
    creativity_score: float = Field(ge=0.0, le=1.0)
    autonomy_score: float = Field(ge=0.0, le=1.0)
    encouragement_score: float = Field(ge=0.0, le=1.0)
    thoroughness_score: float = Field(ge=0.0, le=1.0)
    risk_awareness_score: float = Field(ge=0.0, le=1.0)
    precision_score: float = Field(ge=0.0, le=1.0)
    adaptability_score: float = Field(ge=0.0, le=1.0)
    empathy_score: float = Field(ge=0.0, le=1.0)
    initiative_score: float = Field(ge=0.0, le=1.0)


class AvatarLockedTraits(BaseModel):
    base_species: str
    primary_color: str
    signature_mark: str
    style_lock: str
    forbidden_traits: list[str] = Field(default_factory=list)
    core_silhouette: str


class AvatarMutableTraits(BaseModel):
    aura_strength: str = "moderate"
    body_size: str = "medium"
    posture: str = "upright"
    mark_complexity: str = "simple"
    skill_symbols: list[str] = Field(default_factory=list)
    badge_symbols: list[str] = Field(default_factory=list)
    evolution_features: list[str] = Field(default_factory=list)


class AvatarGenome(BaseModel):
    locked: AvatarLockedTraits
    mutable: AvatarMutableTraits
    visual_vibe: str = ""
    body_details: dict[str, str] = Field(default_factory=dict)


class BirthCertificate(BaseModel):
    id: str
    agent_id: str
    name: str
    species: str
    born_date: str
    starting_type: str
    nature: str
    starter_moves: list[str]
    original_form: dict[str, Any]
    locked_visual_traits: dict[str, Any]
    creator_preferences: dict[str, Any]
    first_avatar_prompt: str
    personality_genome_id: str
    avatar_genome_id: str
    created_at: str
