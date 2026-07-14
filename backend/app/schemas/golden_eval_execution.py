"""Schemas for governed Golden Eval execution (D-091)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class GoldenEvalExecutionRequest(BaseModel):
    suite_id: str = Field(min_length=1)
    suite_version: str = Field(min_length=1)
    execution_request_id: str = Field(min_length=1)
    request_reason: str = ""
    expected_fingerprint: str | None = None


class GoldenEvalRunDetailResponse(BaseModel):
    run_id: str | None = None
    governance_decision: str | None = None
    run_status: str | None = None
    status: str | None = None
    suite_id: str | None = None
    suite_version: str | None = None
    suite_fingerprint: str | None = None
    authority: str | None = None
    run_kind: str | None = None
    execution_request_id: str | None = None
    agent_id: str | None = None
    agent_snapshot: dict[str, Any] = Field(default_factory=dict)
    case_counts: dict[str, Any] = Field(default_factory=dict)
    score: float | None = None
    benchmark_passed: bool = False
    gate_eligible: bool = False
    confidence_evidence_id: str | None = None
    blocking_reasons: list[str] = Field(default_factory=list)
    aggregation: dict[str, Any] = Field(default_factory=dict)
    results: list[dict[str, Any]] = Field(default_factory=list)
    main_provider_id: str | None = None
    main_model_id: str | None = None
    evaluator_provider_id: str | None = None
    evaluator_model_id: str | None = None
    evaluator_agent_id: str | None = None
    provider_id: str | None = None
    model_name: str | None = None
    reliability_score: float | None = None
    fixtures_passed: int | None = None
    fixtures_total: int | None = None
    started_at: str | None = None
    completed_at: str | None = None
    request_reason: str | None = None
    is_authoritative: bool = False
    selected_by_readiness: bool | None = None


class GoldenEvalRunListResponse(BaseModel):
    runs: list[GoldenEvalRunDetailResponse]
    total: int
