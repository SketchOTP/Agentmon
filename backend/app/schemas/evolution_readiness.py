"""Evolution readiness API models (D-067, D-084)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class EvolutionBrainHealthExcludedCategory(BaseModel):
    category: str
    reason: str


class EvolutionBrainHealthProvenanceItem(BaseModel):
    category: str
    status: str
    reason: str | None = None


class EvolutionBrainHealthGateSummary(BaseModel):
    classification: str = Field(
        default="integrated",
        description="integrated when evolution-safe Brain Health gate is connected.",
    )
    gate_status: str = Field(
        description="pass | watch | block | missing_signal | limited",
    )
    source_status: str = Field(
        description="Aggregate Brain Health overall_status at gate evaluation time.",
    )
    required: bool = True
    satisfied: bool
    blocking_reasons: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    provenance: list[EvolutionBrainHealthProvenanceItem] = Field(default_factory=list)
    excluded_categories: list[EvolutionBrainHealthExcludedCategory] = Field(
        default_factory=list,
    )
    cycle_detected: bool = False
    source_fingerprint: str | None = None
    source_generated_at: str | None = None
    gating_categories: list[str] = Field(default_factory=list)


class EvolutionReadinessEvidenceSummary(BaseModel):
    total_xp: int
    passed_tasks: int
    excellent_tasks: int
    failed_tasks: int
    mastered_moves: int
    active_moves: int
    harmful_rejected_moves: int
    hallucination_rate: float
    unsupported_claim_count: int
    days_alive: int | None = None
    duplicate_risk_signals: int | None = None
    brain_health: str | None = Field(
        default=None,
        description="Brain/graph health signal or missing_signal when unavailable.",
    )
    golden_eval_status: str | None = Field(
        default=None,
        description="Golden Eval calibration status or missing_signal when unavailable.",
    )
    domain_badge_count: int | None = None


class EvolutionReadinessResponse(BaseModel):
    readiness_label: str = Field(
        description="not_ready | developing | near_evolution | blocked",
    )
    readiness_score: float = Field(ge=0.0, le=1.0)
    current_stage: str
    candidate_next_stage: str | None = None
    met_requirements: list[str] = Field(default_factory=list)
    missing_requirements: list[str] = Field(default_factory=list)
    blocking_reasons: list[str] = Field(default_factory=list)
    evidence_summary: EvolutionReadinessEvidenceSummary
    missing_signals: list[str] = Field(
        default_factory=list,
        description="Evidence types not yet implemented; never synthesized.",
    )
    brain_health: EvolutionBrainHealthGateSummary | None = Field(
        default=None,
        description="Evolution-safe Brain Health gate projection consumed by readiness.",
    )
    inspection_note: str = Field(
        default="Read-only evolution readiness inspection. No evolution triggered.",
    )
