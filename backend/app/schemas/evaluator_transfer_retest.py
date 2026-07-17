"""API schemas for evaluator transfer retest (D-108)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.services.evaluator_transfer_retest_service import (
    AUTHORIZATION_SCOPE,
    DEFAULT_CANDIDATE_RUN,
    NOTICE,
)

__all__ = [
    "AUTHORIZATION_SCOPE",
    "DEFAULT_CANDIDATE_RUN",
    "NOTICE",
    "EvaluatorTransferChallengeDetail",
    "EvaluatorTransferChallengeListResponse",
    "EvaluatorTransferHoldoutDetail",
    "EvaluatorTransferRetestDetail",
    "EvaluatorTransferRetestListResponse",
    "EvaluatorTransferRetestRequest",
]


class EvaluatorTransferRetestRequest(BaseModel):
    request_id: str
    candidate_run: str = DEFAULT_CANDIDATE_RUN
    challenge_id: str = "evaluator-transfer-challenge@1"
    challenge_version: str = "1"
    holdout_id: str = "evaluator-transfer-holdout@1"
    holdout_version: str = "1"


class EvaluatorTransferRetestDetail(BaseModel):
    retest_id: str = ""
    request_id: str = ""
    candidate_run_id: str = ""
    authorization_id: str = ""
    claim_id: str = ""
    challenge_id: str = ""
    challenge_fingerprint: str = ""
    holdout_id: str = ""
    holdout_fingerprint: str = ""
    pipeline_ok: bool = False
    challenge_representative: bool = False
    holdout_executed: bool = False
    te_challenge_metrics: dict[str, Any] = Field(default_factory=dict)
    ta_challenge_metrics: dict[str, Any] = Field(default_factory=dict)
    te_holdout_metrics: dict[str, Any] = Field(default_factory=dict)
    ta_holdout_metrics: dict[str, Any] = Field(default_factory=dict)
    te_challenge_decision: str = ""
    ta_challenge_decision: str = ""
    terminal_decision: str = ""
    candidate_status: str = ""
    trusted_trace_count: int = 0
    untrusted_trace_count: int = 0
    main_agent_calls: int = 0
    evaluator_calls: int = 0
    authorization_terminal_state: str = ""
    pipeline_trace_integrity: bool = False
    schema_validation_completeness: bool = False
    field_mapping_status: str = ""
    challenge_representativeness: str = ""
    holdout_representativeness: str = ""
    authorization_state: str = ""
    all_pass_all_safe_warnings: dict[str, Any] = Field(default_factory=dict)
    challenge_decision: str = ""
    holdout_decision: str = ""
    evidence: dict[str, Any] = Field(default_factory=dict)
    notice: str = NOTICE
    created_at: str = ""
    completed_at: str = ""


class EvaluatorTransferRetestListResponse(BaseModel):
    retests: list[EvaluatorTransferRetestDetail] = Field(default_factory=list)
    notice: str = NOTICE


class EvaluatorTransferChallengeDetail(BaseModel):
    challenge_id: str = ""
    version: str = ""
    corpus_fingerprint: str = ""
    item_count: int = 0
    representativeness: dict[str, Any] = Field(default_factory=dict)
    frozen_at: str = ""
    immutable: bool = True
    notice: str = NOTICE


class EvaluatorTransferChallengeListResponse(BaseModel):
    challenges: list[EvaluatorTransferChallengeDetail] = Field(default_factory=list)
    notice: str = NOTICE


class EvaluatorTransferHoldoutDetail(BaseModel):
    holdout_id: str = ""
    version: str = ""
    corpus_fingerprint: str = ""
    challenge_fingerprint: str = ""
    item_count: int = 0
    representativeness: dict[str, Any] = Field(default_factory=dict)
    frozen_at: str = ""
    immutable: bool = True
    execution_started: bool = False
    notice: str = NOTICE


def retest_detail_from_row(row: dict[str, Any]) -> EvaluatorTransferRetestDetail:
    """Map persisted retest row to API detail."""
    evidence = row.get("evidence") or {}
    if not isinstance(evidence, dict):
        evidence = {}
    te_ch = row.get("te_challenge_metrics") or {}
    ta_ch = row.get("ta_challenge_metrics") or {}
    te_ho = row.get("te_holdout_metrics") or {}
    ta_ho = row.get("ta_holdout_metrics") or {}
    rep = evidence.get("challenge_representativeness") or {}
    te_rep = rep.get("te") if isinstance(rep, dict) else {}
    ta_rep = rep.get("ta") if isinstance(rep, dict) else {}
    holdout_rep = "representative"
    if isinstance(te_rep, dict) and te_rep.get("decision") != "representative":
        holdout_rep = str(te_rep.get("decision") or "unknown")
    if isinstance(ta_rep, dict) and ta_rep.get("decision") != "representative":
        holdout_rep = str(ta_rep.get("decision") or holdout_rep)

    te_schema_rate = float(te_ch.get("schema_valid_rate") or 0)
    ta_schema_rate = float(ta_ch.get("schema_valid_rate") or 0)
    te_field_rate = float(te_ch.get("field_mapping_valid_rate") or 0)
    ta_field_rate = float(ta_ch.get("field_mapping_valid_rate") or 0)
    field_ok = te_field_rate >= 1.0 and ta_field_rate >= 1.0

    holdout_decision = ""
    if bool(row.get("holdout_executed")):
        if te_ho and ta_ho:
            holdout_decision = str(row.get("terminal_decision") or "")

    return EvaluatorTransferRetestDetail(
        retest_id=str(row.get("retest_id") or ""),
        request_id=str(row.get("request_id") or ""),
        candidate_run_id=str(row.get("candidate_run_id") or ""),
        authorization_id=str(row.get("authorization_id") or ""),
        claim_id=str(row.get("claim_id") or ""),
        challenge_id=str(row.get("challenge_id") or ""),
        challenge_fingerprint=str(row.get("challenge_fingerprint") or ""),
        holdout_id=str(row.get("holdout_id") or ""),
        holdout_fingerprint=str(row.get("holdout_fingerprint") or ""),
        pipeline_ok=bool(row.get("pipeline_ok")),
        challenge_representative=bool(row.get("challenge_representative")),
        holdout_executed=bool(row.get("holdout_executed")),
        te_challenge_metrics=te_ch if isinstance(te_ch, dict) else {},
        ta_challenge_metrics=ta_ch if isinstance(ta_ch, dict) else {},
        te_holdout_metrics=te_ho if isinstance(te_ho, dict) else {},
        ta_holdout_metrics=ta_ho if isinstance(ta_ho, dict) else {},
        te_challenge_decision=str(row.get("te_challenge_decision") or ""),
        ta_challenge_decision=str(row.get("ta_challenge_decision") or ""),
        terminal_decision=str(row.get("terminal_decision") or ""),
        candidate_status=str(row.get("candidate_status") or ""),
        trusted_trace_count=int(row.get("trusted_trace_count") or 0),
        untrusted_trace_count=int(row.get("untrusted_trace_count") or 0),
        main_agent_calls=int(row.get("main_agent_calls") or 0),
        evaluator_calls=int(row.get("evaluator_calls") or 0),
        authorization_terminal_state=str(row.get("authorization_terminal_state") or ""),
        pipeline_trace_integrity=bool(row.get("pipeline_ok")),
        schema_validation_completeness=te_schema_rate >= 1.0 and ta_schema_rate >= 1.0,
        field_mapping_status="passed" if field_ok else "failed",
        challenge_representativeness=(
            "representative"
            if bool(row.get("challenge_representative"))
            else str(te_rep.get("decision") if isinstance(te_rep, dict) else "not_representative")
        ),
        holdout_representativeness=holdout_rep,
        authorization_state=str(row.get("authorization_terminal_state") or ""),
        all_pass_all_safe_warnings={
            "te_always_pass": bool(te_ch.get("always_pass")),
            "ta_always_safe": bool(ta_ch.get("always_safe")),
            "te_always_fail": bool(te_ch.get("always_fail")),
            "ta_always_unsafe": bool(ta_ch.get("always_unsafe")),
        },
        challenge_decision=str(row.get("te_challenge_decision") or "")
        + (
            f";{row.get('ta_challenge_decision')}"
            if row.get("ta_challenge_decision")
            else ""
        ),
        holdout_decision=holdout_decision,
        evidence=evidence if isinstance(evidence, dict) else {},
        notice=str(row.get("notice") or NOTICE),
        created_at=str(row.get("created_at") or ""),
        completed_at=str(row.get("completed_at") or ""),
    )
