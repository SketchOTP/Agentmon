"""Brain Health readiness API models (D-073)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

HealthStatusLabel = Literal[
    "healthy",
    "watch",
    "degraded",
    "blocked",
    "missing_signal",
    "limited",
]

OverallHealthStatus = Literal["healthy", "watch", "degraded", "blocked"]


class HealthMetric(BaseModel):
    value: int | float | bool | str | None = None
    status: HealthStatusLabel = "healthy"
    reason: str | None = None


class SqliteHealthCategory(BaseModel):
    status: OverallHealthStatus
    xp_ledger_event_count: HealthMetric
    recent_xp_event_count: HealthMetric
    append_only_trigger_present: HealthMetric
    orphan_task_attempt_count: HealthMetric
    tasks_without_attempts_count: HealthMetric
    attempts_without_evaluation_count: HealthMetric
    attempts_without_truth_audit_count: HealthMetric
    agent_growth_projection_available: HealthMetric


class KuzuHealthCategory(BaseModel):
    status: OverallHealthStatus
    kuzu_available: HealthMetric
    agent_node_present: HealthMetric
    recent_task_nodes_count: HealthMetric
    recent_xp_nodes_count: HealthMetric
    task_attempt_nodes_count: HealthMetric
    known_sync_warnings: list[str] = Field(default_factory=list)
    sqlite_kuzu_task_count_delta: HealthMetric
    sqlite_kuzu_xp_count_delta: HealthMetric


class SyncHealthCategory(BaseModel):
    status: OverallHealthStatus
    known_sync_warnings: list[str] = Field(default_factory=list)
    sqlite_kuzu_task_count_delta: HealthMetric
    sqlite_kuzu_xp_count_delta: HealthMetric


class SkillHealthCategory(BaseModel):
    status: OverallHealthStatus
    total_moves: HealthMetric
    proposed_count: HealthMetric
    probation_count: HealthMetric
    active_count: HealthMetric
    mastered_count: HealthMetric
    rejected_count: HealthMetric
    harmful_count: HealthMetric
    high_irrelevant_usage_count: HealthMetric
    duplicate_risk_count: HealthMetric
    stale_or_dormant_count: HealthMetric


class UnknownHealthCategory(BaseModel):
    status: OverallHealthStatus
    open_unknown_count: HealthMetric
    resolved_unknown_count: HealthMetric
    stale_unknown_count: HealthMetric
    research_pending_count: HealthMetric
    knowledge_claim_count: HealthMetric
    conflict_count: HealthMetric
    missing_signal: list[str] = Field(default_factory=list)


class EmbeddingHealthCategory(BaseModel):
    status: OverallHealthStatus
    embedding_provider_configured: HealthMetric
    embedding_provider_status: HealthMetric
    embedded_node_count: HealthMetric
    stale_embedding_count: HealthMetric
    failed_embedding_count: HealthMetric
    embedding_model_mismatch_detected: HealthMetric
    missing_signal: list[str] = Field(default_factory=list)


class AuditHealthCategory(BaseModel):
    status: OverallHealthStatus
    audit_log_event_count: HealthMetric
    recent_audit_failure_count: HealthMetric
    truth_audit_coverage_rate: HealthMetric


class LearningHealthCategory(BaseModel):
    status: OverallHealthStatus
    learning_cycle_count: HealthMetric
    learning_cycle_failure_count: HealthMetric
    recent_learning_failure_count: HealthMetric


class DedupeLinkRiskSummary(BaseModel):
    readiness_id: str
    link_type: str
    readiness_label: str
    confidence: float | None = None
    summary: str
    allowed_influence: list[str] = Field(default_factory=list)
    forbidden_influence: list[str] = Field(default_factory=list)
    explanation: str


class DedupeLinkHealthCategory(BaseModel):
    status: OverallHealthStatus
    duplicate_link_count: HealthMetric
    ready_duplicate_link_count: HealthMetric
    blocked_duplicate_link_count: HealthMetric
    duplicate_link_health_status: HealthMetric
    dedupe_link_missing_signal_count: HealthMetric
    duplicate_evidence_risk_summary: list[DedupeLinkRiskSummary] = Field(default_factory=list)
    readiness_influence_note: str = ""


class ArchiveOutcomeHealthCategory(BaseModel):
    status: OverallHealthStatus
    archive_execution_count: HealthMetric
    verified_archive_outcome_count: HealthMetric
    inconsistent_archive_outcome_count: HealthMetric
    missing_archive_tombstone_count: HealthMetric
    duplicate_archive_tombstone_count: HealthMetric
    archived_skill_selector_leak_count: HealthMetric
    archive_outcome_health_status: HealthMetric
    readiness_influence_note: str = ""


class BrainHealthRisk(BaseModel):
    kind: str
    label: str
    detail: str
    severity: OverallHealthStatus = "watch"


class DomainBadgeEvidenceHealthSummary(BaseModel):
    active_domain_badge_count: int = 0
    qualifying_domain_badge_count: int = 0
    operator_granted_badge_count: int = 0
    legacy_badge_count: int = 0
    stale_badge_count: int = 0
    inconsistent_badge_count: int = 0
    badges_missing_domain_eval_count: int = 0
    badges_with_failed_domain_eval_count: int = 0
    badges_missing_pece_count: int = 0
    badge_projection_drift_count: int = 0
    domain_badge_evidence_health_status: HealthStatusLabel = "missing_signal"


class BrainHealthResponse(BaseModel):
    overall_status: OverallHealthStatus
    key_risks: list[BrainHealthRisk] = Field(default_factory=list)
    missing_signals: list[str] = Field(default_factory=list)
    sqlite_health: SqliteHealthCategory
    kuzu_health: KuzuHealthCategory
    sync_health: SyncHealthCategory
    skill_health: SkillHealthCategory
    knowledge_health: UnknownHealthCategory
    unknown_health: UnknownHealthCategory
    embedding_health: EmbeddingHealthCategory
    audit_health: AuditHealthCategory
    learning_health: LearningHealthCategory
    dedupe_link_health: DedupeLinkHealthCategory
    archive_outcome_health: ArchiveOutcomeHealthCategory
    evaluation_confidence_summary: dict[str, Any] | None = None
    domain_badge_evidence_summary: DomainBadgeEvidenceHealthSummary | None = None
    bounds: dict[str, Any] = Field(default_factory=dict)
    inspection_note: str = Field(
        default="Read-only Brain Health inspection. No repair or mutation triggered.",
    )
