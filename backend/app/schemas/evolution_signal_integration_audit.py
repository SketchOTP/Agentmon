"""Evolution Signal Integration Audit API models (D-083). Read-only inspection."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

SignalClassification = Literal[
    "integrated",
    "partial",
    "missing",
    "stale",
    "inconsistent",
    "untrusted",
    "unavailable",
    "not_applicable",
]

GatingRole = Literal[
    "required_gate",
    "blocking_gate",
    "supporting_signal",
    "informational_only",
    "not_connected",
    "unknown",
]

OverallAuditStatus = Literal[
    "healthy",
    "watch",
    "degraded",
    "blocked",
    "missing_signal",
    "limited",
]


class SignalSourceSnapshot(BaseModel):
    service: str
    available: bool = False
    table_or_graph: str | None = None
    record_ids: list[str] = Field(default_factory=list)
    aggregation_id: str | None = None
    value: Any = None
    generated_at: str | None = None
    freshness_window_days: int | None = None
    authoritative: bool = True


class ReadinessInputSnapshot(BaseModel):
    field: str | None = None
    value: Any = None
    blocker_references: list[str] = Field(default_factory=list)
    requirement_references: list[str] = Field(default_factory=list)


class EvolutionSignalAuditItem(BaseModel):
    signal: str
    classification: SignalClassification
    intended_role: GatingRole
    observed_role: GatingRole
    source: SignalSourceSnapshot
    readiness_input: ReadinessInputSnapshot
    provenance_present: bool = False
    fresh: bool | None = None
    reasons: list[str] = Field(default_factory=list)
    mutation_allowed: bool = False


class EvolutionSignalIntegrationAuditResponse(BaseModel):
    audit_id: str
    readiness_snapshot_id: str
    current_stage: str
    target_stage: str | None = None
    overall_status: OverallAuditStatus
    readiness_decision: str
    signals: list[EvolutionSignalAuditItem] = Field(default_factory=list)
    integrated_count: int = 0
    partial_count: int = 0
    missing_count: int = 0
    stale_count: int = 0
    inconsistent_count: int = 0
    critical_gaps: list[str] = Field(default_factory=list)
    recommended_next_integration: str | None = None
    recommended_next_integration_reason: str | None = None
    execution_supported: bool = False
    bounds: dict[str, int] = Field(default_factory=dict)
    inspection_note: str = Field(
        default=(
            "Read-only Evolution Signal Integration audit. Compares authoritative "
            "subsystem evidence with evolution readiness inputs. No evolution, XP, "
            "badge, skill, avatar, or provider mutation."
        ),
    )
