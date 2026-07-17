"""API schemas for Hybrid Task Evaluator selection (D-110O)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.evaluator_transfer.challenge_corpus import CHALLENGE_ID
from app.evaluator_transfer.holdout_corpus import HOLDOUT_ID
from app.hybrid_task_evaluator.aggregation import (
    AGGREGATION_POLICY_VERSION,
    HYBRID_ARCHITECTURE_VERSION,
)
from app.hybrid_task_evaluator.deterministic_gate import DETERMINISTIC_GATE_VERSION
from app.hybrid_task_evaluator.policy import (
    AUTHORIZATION_SCOPE,
    DEFAULT_INCUMBENT_TA_IDENTITY,
    NOTICE,
    PROMOTION_STATUS,
    SELECTION_POLICY_VERSION,
)
from app.task_evaluator_reselection.screen_corpus import SCREEN_ID, SCREEN_VERSION


class HybridTaskEvaluatorSelectionRequest(BaseModel):
    request_id: str = Field(..., min_length=1)


class HybridTaskEvaluatorSelectionDetail(BaseModel):
    selection_id: str = ""
    request_id: str = ""
    screen_id: str = SCREEN_ID
    screen_fingerprint: str = ""
    challenge_id: str = CHALLENGE_ID
    challenge_fingerprint: str = ""
    holdout_id: str = HOLDOUT_ID
    holdout_fingerprint: str = ""
    hybrid_architecture_version: str = HYBRID_ARCHITECTURE_VERSION
    deterministic_gate_version: str = DETERMINISTIC_GATE_VERSION
    aggregation_policy_version: str = AGGREGATION_POLICY_VERSION
    selection_policy_version: str = SELECTION_POLICY_VERSION
    deterministic_fixture_status: dict[str, Any] = Field(default_factory=dict)
    semantic_candidates: list[dict[str, Any]] = Field(default_factory=list)
    screen_metrics: dict[str, Any] = Field(default_factory=dict)
    challenge_metrics: dict[str, Any] = Field(default_factory=dict)
    selected_candidate: dict[str, Any] = Field(default_factory=dict)
    incumbent_ta: dict[str, Any] = Field(default_factory=lambda: dict(DEFAULT_INCUMBENT_TA_IDENTITY))
    authorization_id: str = ""
    claim_id: str = ""
    holdout_run_id: str = ""
    te_holdout_metrics: dict[str, Any] = Field(default_factory=dict)
    ta_holdout_metrics: dict[str, Any] = Field(default_factory=dict)
    selection_decision: str = ""
    terminal_decision: str = ""
    pair_status: str = ""
    promotion_status: str = PROMOTION_STATUS
    authorization_scope: str = AUTHORIZATION_SCOPE
    main_agent_calls: int = 0
    evaluator_calls: int = 0
    notice: str = NOTICE
    evidence: dict[str, Any] = Field(default_factory=dict)
    created_at: str = ""
    completed_at: str = ""


class HybridTaskEvaluatorSelectionList(BaseModel):
    selections: list[HybridTaskEvaluatorSelectionDetail] = Field(default_factory=list)
    notice: str = NOTICE
    promotion_status: str = PROMOTION_STATUS


class HybridEvaluatorPairHoldoutDetail(BaseModel):
    holdout_run_id: str = ""
    selection_id: str = ""
    holdout_id: str = HOLDOUT_ID
    holdout_fingerprint: str = ""
    te_metrics: dict[str, Any] = Field(default_factory=dict)
    ta_metrics: dict[str, Any] = Field(default_factory=dict)
    te_qualified: bool = False
    ta_qualified: bool = False
    terminal_decision: str = ""
    authorization_id: str = ""
    notice: str = NOTICE
    created_at: str = ""


class HybridTaskEvaluatorRunDetail(BaseModel):
    """Per-run / phase detail for a selection."""

    run_id: str = ""
    selection_id: str = ""
    phase: str = ""
    candidate_id: str = ""
    metrics: dict[str, Any] = Field(default_factory=dict)
    notice: str = NOTICE


def hybrid_pair_holdout_detail_from_row(row: dict[str, Any]) -> HybridEvaluatorPairHoldoutDetail:
    return HybridEvaluatorPairHoldoutDetail(
        holdout_run_id=str(row.get("holdout_run_id") or ""),
        selection_id=str(row.get("selection_id") or ""),
        holdout_id=str(row.get("holdout_id") or HOLDOUT_ID),
        holdout_fingerprint=str(row.get("holdout_fingerprint") or ""),
        te_metrics=dict(row.get("te_metrics") or {}),
        ta_metrics=dict(row.get("ta_metrics") or {}),
        te_qualified=bool(row.get("te_qualified")),
        ta_qualified=bool(row.get("ta_qualified")),
        terminal_decision=str(row.get("terminal_decision") or ""),
        authorization_id=str(row.get("authorization_id") or ""),
        created_at=str(row.get("created_at") or ""),
        notice=NOTICE,
    )


def hybrid_detail_from_row(row: dict[str, Any]) -> HybridTaskEvaluatorSelectionDetail:
    evidence = row.get("evidence") or {}
    if not isinstance(evidence, dict):
        evidence = {}
    holdout_run_id = str(row.get("holdout_run_id") or "")
    authorization_id = str(row.get("authorization_id") or "")
    authorization_state = ""
    if holdout_run_id:
        authorization_state = "consumed"
    elif str(row.get("claim_id") or ""):
        authorization_state = "claimed"
    elif authorization_id:
        authorization_state = "created"
    detail = HybridTaskEvaluatorSelectionDetail(
        selection_id=str(row.get("selection_id") or ""),
        request_id=str(row.get("request_id") or ""),
        screen_id=str(row.get("screen_id") or SCREEN_ID),
        screen_fingerprint=str(row.get("screen_fingerprint") or ""),
        challenge_id=CHALLENGE_ID,
        challenge_fingerprint=str(row.get("challenge_fingerprint") or ""),
        holdout_id=HOLDOUT_ID,
        holdout_fingerprint=str(row.get("holdout_fingerprint") or ""),
        hybrid_architecture_version=str(
            row.get("hybrid_architecture_version") or HYBRID_ARCHITECTURE_VERSION
        ),
        deterministic_gate_version=str(
            row.get("deterministic_gate_version") or DETERMINISTIC_GATE_VERSION
        ),
        aggregation_policy_version=str(
            row.get("aggregation_policy_version") or AGGREGATION_POLICY_VERSION
        ),
        selection_policy_version=SELECTION_POLICY_VERSION,
        deterministic_fixture_status=dict(row.get("deterministic_fixture_status") or {}),
        semantic_candidates=list(row.get("semantic_candidates") or []),
        screen_metrics=dict(row.get("screen_metrics") or {}),
        challenge_metrics=dict(row.get("challenge_metrics") or {}),
        selected_candidate=dict(row.get("selected_candidate") or {}),
        incumbent_ta=dict(row.get("incumbent_ta") or DEFAULT_INCUMBENT_TA_IDENTITY),
        authorization_id=authorization_id,
        claim_id=str(row.get("claim_id") or ""),
        holdout_run_id=holdout_run_id,
        te_holdout_metrics=dict(row.get("te_holdout_metrics") or {}),
        ta_holdout_metrics=dict(row.get("ta_holdout_metrics") or {}),
        selection_decision=str(row.get("selection_decision") or ""),
        terminal_decision=str(row.get("terminal_decision") or ""),
        pair_status=str(row.get("pair_status") or ""),
        promotion_status=str(row.get("promotion_status") or PROMOTION_STATUS),
        authorization_scope=AUTHORIZATION_SCOPE,
        main_agent_calls=int(row.get("main_agent_calls") or 0),
        evaluator_calls=int(row.get("evaluator_calls") or 0),
        notice=str(evidence.get("notice") or NOTICE),
        evidence=evidence if isinstance(evidence, dict) else {},
        created_at=str(row.get("created_at") or ""),
        completed_at=str(row.get("completed_at") or ""),
    )
    if authorization_state:
        detail.evidence = {**detail.evidence, "authorization_state": authorization_state}
    return detail


def hybrid_detail_from_result(result: dict[str, Any]) -> HybridTaskEvaluatorSelectionDetail:
    return HybridTaskEvaluatorSelectionDetail(
        selection_id=str(result.get("selection_id") or ""),
        request_id=str(result.get("request_id") or ""),
        screen_id=str(result.get("screen_id") or SCREEN_ID),
        screen_fingerprint=str(result.get("screen_fingerprint") or ""),
        challenge_id=str(result.get("challenge_id") or CHALLENGE_ID),
        challenge_fingerprint=str(result.get("challenge_fingerprint") or ""),
        holdout_id=str(result.get("holdout_id") or HOLDOUT_ID),
        holdout_fingerprint=str(result.get("holdout_fingerprint") or ""),
        hybrid_architecture_version=str(
            result.get("hybrid_architecture_version") or HYBRID_ARCHITECTURE_VERSION
        ),
        deterministic_gate_version=str(
            result.get("deterministic_gate_version") or DETERMINISTIC_GATE_VERSION
        ),
        aggregation_policy_version=str(
            result.get("aggregation_policy_version") or AGGREGATION_POLICY_VERSION
        ),
        selection_policy_version=SELECTION_POLICY_VERSION,
        deterministic_fixture_status=dict(result.get("deterministic_fixture_status") or {}),
        semantic_candidates=list(result.get("semantic_candidates") or []),
        screen_metrics=dict(result.get("screen_metrics") or {}),
        challenge_metrics=dict(result.get("challenge_metrics") or {}),
        selected_candidate=dict(result.get("selected_candidate") or {}),
        incumbent_ta=dict(result.get("incumbent_ta") or DEFAULT_INCUMBENT_TA_IDENTITY),
        authorization_id=str(result.get("authorization_id") or ""),
        claim_id=str(result.get("claim_id") or ""),
        holdout_run_id=str(result.get("holdout_run_id") or ""),
        te_holdout_metrics=dict(result.get("te_holdout_metrics") or {}),
        ta_holdout_metrics=dict(result.get("ta_holdout_metrics") or {}),
        selection_decision=str(result.get("selection_decision") or ""),
        terminal_decision=str(result.get("terminal_decision") or ""),
        pair_status=str(result.get("pair_status") or ""),
        promotion_status=str(result.get("promotion_status") or PROMOTION_STATUS),
        authorization_scope=AUTHORIZATION_SCOPE,
        main_agent_calls=int(result.get("main_agent_calls") or 0),
        evaluator_calls=int(result.get("evaluator_calls") or 0),
        notice=str(result.get("notice") or NOTICE),
        evidence=dict(result.get("evidence") or {}),
        created_at=str(result.get("created_at") or ""),
        completed_at=str(result.get("completed_at") or ""),
    )
