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


class EvolutionGoldenEvalConfidenceSummary(BaseModel):
    decision: str
    satisfied: bool
    evidence_id: str | None = None
    provider_id: str | None = None
    model_id: str | None = None
    model_name: str | None = None
    evaluator_agent_id: str | None = None
    reliability_status: str | None = None
    reliability_score: float | None = None
    calibration_status: str | None = None
    structured_output_valid: bool = False
    schema_validation_status: str | None = None
    fallback_used: bool = False
    retry_count: int = 0
    missing_fields: list[str] = Field(default_factory=list)
    blocking_reasons: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    source_fingerprint: str | None = None


class EvolutionTaskPerformanceConfidenceSummary(BaseModel):
    classification: str = "integrated"
    decision: str
    required: bool = True
    satisfied: bool
    selected_evaluation_count: int = 0
    trusted_evaluation_count: int = 0
    watch_evaluation_count: int = 0
    untrusted_evaluation_count: int = 0
    missing_evidence_count: int = 0
    legacy_missing_count: int = 0
    trusted_coverage_ratio: float = 0.0
    minimum_trusted_coverage_ratio: float = 0.0
    minimum_trusted_evaluation_count: int = 0
    trusted_passed_tasks: int | None = None
    blocking_reasons: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    source_fingerprint: str | None = None
    records: list[dict[str, Any]] = Field(default_factory=list)
    policy: dict[str, Any] = Field(default_factory=dict)


class EvolutionTruthAuditConfidenceSummary(BaseModel):
    classification: str = "integrated"
    decision: str
    required: bool = True
    satisfied: bool
    selected_audit_count: int = 0
    trusted_audit_count: int = 0
    trusted_critical_failure_count: int = 0
    untrusted_critical_claim_count: int = 0
    missing_evidence_count: int = 0
    legacy_missing_count: int = 0
    trusted_coverage_ratio: float = 0.0
    minimum_trusted_coverage_ratio: float = 0.0
    minimum_trusted_audit_count: int = 0
    trusted_hallucination_rate: float | None = None
    blocking_reasons: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    source_fingerprint: str | None = None
    records: list[dict[str, Any]] = Field(default_factory=list)
    policy: dict[str, Any] = Field(default_factory=dict)


class EvolutionGoldenEvalGateSummary(BaseModel):
    classification: str = Field(
        default="integrated",
        description="integrated when governed Golden Eval gate is connected.",
    )
    gate_status: str = Field(
        description="pass | watch | block | missing_signal | stale | untrusted | insufficient_coverage | limited",
    )
    required: bool = False
    satisfied: bool
    selected_run_id: str | None = None
    suite_id: str | None = None
    suite_version: str | None = None
    score: float | None = None
    pass_count: int | None = None
    fail_count: int | None = None
    sample_count: int | None = None
    fresh: bool | None = None
    reliability_status: str | None = None
    calibration_status: str | None = None
    blocking_reasons: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    source_fingerprint: str | None = None
    source_generated_at: str | None = None
    provenance: list[dict[str, str]] = Field(default_factory=list)
    failed_required_domains: list[str] = Field(default_factory=list)
    required_domain_results: dict[str, Any] = Field(default_factory=dict)
    policy: dict[str, Any] = Field(default_factory=dict)
    selection_reasons: list[str] = Field(default_factory=list)
    rejected_candidate_runs: list[dict[str, str]] = Field(default_factory=list)
    confidence: EvolutionGoldenEvalConfidenceSummary | None = None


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


class EvolutionDomainBadgeGoldenEvalSummary(BaseModel):
    required: bool = False
    run_id: str | None = None
    suite_id: str | None = None
    suite_version: str | None = None
    benchmark_passed: bool | None = None
    domain_score: float | None = None
    domain_case_count: int | None = None
    confidence_evidence_id: str | None = None
    confidence_decision: str | None = None


class EvolutionDomainBadgeTaskEvidenceSummary(BaseModel):
    required: bool = False
    trusted_task_count: int = 0
    distinct_task_count: int = 0
    last_success_at: str | None = None


class EvolutionDomainBadgeItem(BaseModel):
    badge_id: str | None = None
    badge_version: str | None = None
    domain: str | None = None
    current_status: str | None = None
    classification: str
    qualification_policy_version: str | None = None
    award_event_id: str | None = None
    governance_actor: str | None = None
    operator_action_present: bool = False
    operator_action_effect: str = "none"
    golden_eval: EvolutionDomainBadgeGoldenEvalSummary = Field(
        default_factory=EvolutionDomainBadgeGoldenEvalSummary,
    )
    task_evidence: EvolutionDomainBadgeTaskEvidenceSummary = Field(
        default_factory=EvolutionDomainBadgeTaskEvidenceSummary,
    )
    sqlite_present: bool = False
    kuzu_present: bool = False
    kuzu_relationship_type: str | None = None
    kuzu_consistent: bool | None = None
    fresh: bool | None = None
    qualifies_for_evolution: bool = False
    blocking_reasons: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    source_fingerprint: str | None = None


class EvolutionDomainBadgeEvidenceSummary(BaseModel):
    classification: str = Field(
        default="integrated",
        description="integrated when governed domain-badge evidence projection is connected.",
    )
    decision: str
    required: bool = False
    satisfied: bool
    selected_badge_count: int = 0
    qualifying_badge_count: int = 0
    operator_granted_count: int = 0
    legacy_unknown_count: int = 0
    stale_count: int = 0
    inconsistent_count: int = 0
    active_domain_badge_count: int = 0
    badges_missing_domain_eval_count: int = 0
    badges_with_failed_domain_eval_count: int = 0
    badges_missing_pece_count: int = 0
    badge_projection_drift_count: int = 0
    required_badge_count: int = 0
    required_domains: list[str] = Field(default_factory=list)
    qualifying_domains: list[str] = Field(default_factory=list)
    blocking_reasons: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    source_fingerprint: str | None = None
    badges: list[EvolutionDomainBadgeItem] = Field(default_factory=list)
    policy: dict[str, Any] = Field(default_factory=dict)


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
    domain_badge_count: int | None = Field(
        default=None,
        description="Backward-compat count from evidence projection (qualifying preferred).",
    )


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
    golden_eval: EvolutionGoldenEvalGateSummary | None = Field(
        default=None,
        description="Governed Golden Eval gate projection consumed by readiness.",
    )
    task_performance_confidence: EvolutionTaskPerformanceConfidenceSummary | None = Field(
        default=None,
        description="Task Evaluator PECE trust projection consumed by readiness.",
    )
    truth_audit_confidence: EvolutionTruthAuditConfidenceSummary | None = Field(
        default=None,
        description="Truth Auditor PECE trust projection consumed by readiness.",
    )
    domain_badge_evidence: EvolutionDomainBadgeEvidenceSummary | None = Field(
        default=None,
        description="Governed domain-badge evidence projection consumed by readiness.",
    )
    inspection_note: str = Field(
        default="Read-only evolution readiness inspection. No evolution triggered.",
    )
