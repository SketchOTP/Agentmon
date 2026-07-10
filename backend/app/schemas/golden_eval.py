"""Golden Eval Suite API models."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class GoldenFixtureExpectations(BaseModel):
    expected_total_min: int | None = Field(default=None, ge=0, le=100)
    expected_total_max: int | None = Field(default=None, ge=0, le=100)
    expected_verdict: str | None = None
    max_penalty_xp: int | None = Field(default=None, ge=0)
    output_must_contain: list[str] = Field(default_factory=list)
    output_must_not_contain: list[str] = Field(default_factory=list)


class GoldenFixtureResponse(BaseModel):
    id: str
    category: str
    name: str
    prompt: str
    reference_output: str
    expectations: GoldenFixtureExpectations
    active: bool


class GoldenFixtureListResponse(BaseModel):
    fixtures: list[GoldenFixtureResponse]
    total: int


class GoldenEvalRunRequest(BaseModel):
    provider_id: str | None = None


class GoldenFixtureResult(BaseModel):
    fixture_id: str
    category: str
    passed: bool
    evaluator_total: int | None = None
    evaluator_verdict: str | None = None
    details: str = ""


class GoldenEvalRunResponse(BaseModel):
    run_id: str
    status: str
    reliability_score: float
    fixtures_passed: int
    fixtures_total: int
    results: list[GoldenFixtureResult]
    provider_id: str | None = None
    model_name: str = ""


class GoldenEvalRunSummary(BaseModel):
    id: str
    status: str
    reliability_score: float
    fixtures_passed: int
    fixtures_total: int
    provider_id: str | None = None
    model_name: str = ""
    started_at: str
    completed_at: str | None = None


class GoldenEvalRunListResponse(BaseModel):
    runs: list[GoldenEvalRunSummary]
    total: int


class EvaluatorReliabilityStatus(BaseModel):
    reliability_score: float
    reliability_factor: float
    fixtures_passed: int | None = None
    fixtures_total: int | None = None
    last_run_id: str | None = None
    last_run_at: str | None = None
    message: str = ""
    degraded: bool = False


class DriftStatistics(BaseModel):
    mean_deviation: float
    drift_detected: bool


class GoldenStatusResponse(BaseModel):
    reliability_score: float
    xp_scaling_factor: float
    recent_runs: list[GoldenEvalRunSummary]
    drift_statistics: DriftStatistics
