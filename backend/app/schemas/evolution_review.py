"""Evolution governance review API models (D-068)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.schemas.evolution_readiness import EvolutionReadinessEvidenceSummary


class EvolutionReviewResponse(BaseModel):
    decision: str = Field(
        description="evolve | continue_current_stage | blocked | needs_more_evidence",
    )
    reason: str
    evolved: bool = False
    previous_stage: str
    new_stage: str | None = None
    current_stage: str
    candidate_next_stage: str | None = None
    readiness_label: str
    readiness_score: float = Field(ge=0.0, le=1.0)
    met_requirements: list[str] = Field(default_factory=list)
    missing_requirements: list[str] = Field(default_factory=list)
    blocking_reasons: list[str] = Field(default_factory=list)
    missing_signals: list[str] = Field(default_factory=list)
    evidence_summary: EvolutionReadinessEvidenceSummary
    evolution_event_id: str | None = None
    governance_actor: str = "evolution_governance"
    avatar_update_note: str | None = Field(
        default=None,
        description="Set when evolved; avatar mutation deferred to future directive.",
    )
    inspection_note: str = Field(
        default="Governed evolution review. Avatar update deferred when evolved.",
    )
