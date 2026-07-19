"""API schemas for evaluator candidate selection (D-105)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class EvaluatorCandidateRunRequest(BaseModel):
    request_id: str
    partition: str = Field(default="screening", pattern="^(screening|holdout|diagnostic)$")
    corpus: str = "evaluator-calibration-corpus"
    version: str = "1"
    finalists_only: bool = False
    repeat_count: int = Field(default=2, ge=1, le=5)
    screening_run_id: str | None = None
    candidate_ids: list[str] | None = None
    allow_authorization: bool = True


class EvaluatorCandidateRunSummary(BaseModel):
    run_id: str
    request_id: str
    partition: str
    corpus_id: str = ""
    corpus_version: str = ""
    terminal_decision: str = ""
    authorization_id: str | None = None
    pair_selection_id: str | None = None
    created_at: str = ""
    rankings: dict[str, Any] = Field(default_factory=dict)
    finalists: dict[str, Any] = Field(default_factory=dict)


class EvaluatorCandidateRunListResponse(BaseModel):
    runs: list[EvaluatorCandidateRunSummary]
    notice: str = (
        "Candidates judge frozen answers. No Main Agent answer is regenerated."
    )


class EvaluatorCandidateRunDetailResponse(BaseModel):
    run_id: str
    request_id: str
    partition: str = ""
    corpus_id: str = ""
    corpus_version: str = ""
    corpus_fingerprint: str = ""
    repeat_count: int = 2
    case_count: int = 0
    manifest_fingerprint: str = ""
    screening_run_id: str | None = None
    finalists: dict[str, Any] = Field(default_factory=dict)
    candidate_ids: list[str] = Field(default_factory=list)
    rankings: dict[str, Any] = Field(default_factory=dict)
    pair_selection_id: str | None = None
    terminal_decision: str = ""
    authorization_id: str | None = None
    config_before: dict[str, Any] = Field(default_factory=dict)
    config_after: dict[str, Any] = Field(default_factory=dict)
    estimated_calls: int = 0
    estimated_cost: float = 0.0
    scored_fallback_count: int = 0
    created_at: str = ""
    confusion: list[dict[str, Any]] = Field(default_factory=list)
    notice: str = (
        "Candidates judge frozen answers. No Main Agent answer is regenerated."
    )


class EvaluatorCandidateListResponse(BaseModel):
    main_agent_identity: dict[str, Any] = Field(default_factory=dict)
    candidates: list[dict[str, Any]] = Field(default_factory=list)
    manifest_fingerprint: str | None = None
    frozen_before_screening: bool = True
    screening_cases: int = 0
    holdout_cases: int = 0
    notice: str = (
        "Candidates judge frozen answers. No Main Agent answer is regenerated."
    )


class EvaluatorPairSelectionResponse(BaseModel):
    selection_id: str = ""
    holdout_run_id: str = ""
    screening_run_id: str = ""
    task_evaluator_candidate_id: str = ""
    truth_auditor_candidate_id: str = ""
    te_metrics: dict[str, Any] = Field(default_factory=dict)
    ta_metrics: dict[str, Any] = Field(default_factory=dict)
    te_rank: int = 0
    ta_rank: int = 0
    te_selection_passed: bool = False
    ta_selection_passed: bool = False
    terminal_decision: str = ""
    created_at: str = ""
    authorization: dict[str, Any] | None = None
    notice: str = (
        "Candidates judge frozen answers. No Main Agent answer is regenerated."
    )
