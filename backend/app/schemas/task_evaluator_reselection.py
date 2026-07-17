"""API schemas for Task Evaluator reselection (D-109)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.evaluator_transfer.challenge_corpus import CHALLENGE_ID
from app.evaluator_transfer.holdout_corpus import HOLDOUT_ID
from app.task_evaluator_reselection.policy import (
    AUTHORIZATION_SCOPE,
    DEFAULT_INCUMBENT_TA_IDENTITY,
    FAILED_TE_CANDIDATE_ID,
    INCUMBENT_TA_CANDIDATE_ID,
    NOTICE,
    PROMOTION_STATUS,
    SELECTION_POLICY_VERSION,
)
from app.task_evaluator_reselection.screen_corpus import SCREEN_ID, SCREEN_VERSION

__all__ = [
    "AUTHORIZATION_SCOPE",
    "DEFAULT_INCUMBENT_TA_IDENTITY",
    "EvaluatorPairHoldoutDetail",
    "FAILED_TE_CANDIDATE_ID",
    "INCUMBENT_TA_CANDIDATE_ID",
    "NOTICE",
    "PROMOTION_STATUS",
    "SCREEN_ID",
    "SCREEN_VERSION",
    "SELECTION_POLICY_VERSION",
    "TaskEvaluatorCandidateDiscovery",
    "TaskEvaluatorReselectionDetail",
    "TaskEvaluatorReselectionListResponse",
    "TaskEvaluatorReselectionRequest",
    "TaskEvaluatorScreenDetail",
    "reselection_detail_from_result",
    "reselection_detail_from_row",
]


class TaskEvaluatorReselectionRequest(BaseModel):
    request_id: str
    screen_id: str = SCREEN_ID
    screen_version: str = SCREEN_VERSION
    challenge_id: str = "evaluator-transfer-challenge@1"
    challenge_version: str = "1"
    holdout_id: str = "evaluator-transfer-holdout@1"
    holdout_version: str = "1"


class TaskEvaluatorCandidateDiscovery(BaseModel):
    routerbot_health: str = ""
    routerbot_endpoint: str = ""
    blocked_reason: str = ""
    catalog_fingerprint: str = ""
    candidates: list[dict[str, Any]] = Field(default_factory=list)
    eligible_for_screen: list[dict[str, Any]] = Field(default_factory=list)
    eligible_count: int = 0
    discovered_count: int = 0


class TaskEvaluatorScreenDetail(BaseModel):
    screen_id: str = ""
    version: str = ""
    corpus_fingerprint: str = ""
    item_count: int = 0
    frozen_at: str = ""
    immutable: bool = True
    notice: str = NOTICE


class TaskEvaluatorReselectionDetail(BaseModel):
    selection_id: str = ""
    request_id: str = ""
    screen_id: str = ""
    screen_fingerprint: str = ""
    challenge_id: str = ""
    challenge_fingerprint: str = ""
    holdout_id: str = ""
    holdout_fingerprint: str = ""
    candidate_pool_fingerprint: str = ""
    discovery: TaskEvaluatorCandidateDiscovery = Field(
        default_factory=TaskEvaluatorCandidateDiscovery
    )
    screen_metrics: dict[str, Any] = Field(default_factory=dict)
    challenge_metrics: dict[str, Any] = Field(default_factory=dict)
    selected_candidate: dict[str, Any] = Field(default_factory=dict)
    incumbent_ta: dict[str, Any] = Field(default_factory=dict)
    authorization_id: str = ""
    claim_id: str = ""
    holdout_run_id: str = ""
    te_holdout_metrics: dict[str, Any] = Field(default_factory=dict)
    ta_holdout_metrics: dict[str, Any] = Field(default_factory=dict)
    selection_decision: str = ""
    terminal_decision: str = ""
    pair_status: str = ""
    promotion_status: str = "promotion_not_authorized"
    pipeline_ok: bool = False
    consumed_auths_ok: bool = False
    holdout_run: bool = False
    main_agent_calls: int = 0
    evaluator_calls: int = 0
    notice: str = NOTICE
    evidence: dict[str, Any] = Field(default_factory=dict)
    created_at: str = ""
    completed_at: str = ""


class TaskEvaluatorReselectionListResponse(BaseModel):
    selections: list[TaskEvaluatorReselectionDetail] = Field(default_factory=list)
    notice: str = NOTICE


class EvaluatorPairHoldoutDetail(BaseModel):
    holdout_run_id: str = ""
    selection_id: str = ""
    holdout_id: str = ""
    holdout_fingerprint: str = ""
    te_metrics: dict[str, Any] = Field(default_factory=dict)
    ta_metrics: dict[str, Any] = Field(default_factory=dict)
    te_qualified: bool = False
    ta_qualified: bool = False
    terminal_decision: str = ""
    authorization_id: str = ""
    created_at: str = ""
    notice: str = NOTICE


def pair_holdout_detail_from_row(row: dict[str, Any]) -> EvaluatorPairHoldoutDetail:
    return EvaluatorPairHoldoutDetail(
        holdout_run_id=str(row.get("holdout_run_id") or ""),
        selection_id=str(row.get("selection_id") or ""),
        holdout_id=str(row.get("holdout_id") or ""),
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


def reselection_detail_from_row(row: dict[str, Any]) -> TaskEvaluatorReselectionDetail:
    evidence = row.get("evidence") or {}
    if not isinstance(evidence, dict):
        evidence = {}
    discovery_raw = evidence.get("discovery") or {}
    candidates = row.get("candidates") or []
    discovery = TaskEvaluatorCandidateDiscovery(
        routerbot_health=str(discovery_raw.get("routerbot_health") or ""),
        routerbot_endpoint=str(discovery_raw.get("routerbot_endpoint") or ""),
        blocked_reason=str(discovery_raw.get("blocked_reason") or ""),
        catalog_fingerprint=str(discovery_raw.get("catalog_fingerprint") or ""),
        candidates=list(candidates) if isinstance(candidates, list) else [],
        eligible_for_screen=[
            c for c in (candidates if isinstance(candidates, list) else []) if c.get("eligible_for_screen")
        ],
        eligible_count=int(discovery_raw.get("eligible_count") or 0),
        discovered_count=int(discovery_raw.get("discovered_count") or len(candidates or [])),
    )
    holdout_run_id = str(row.get("holdout_run_id") or "")
    authorization_id = str(row.get("authorization_id") or "")
    authorization_state = ""
    if holdout_run_id:
        authorization_state = "consumed"
    elif authorization_id:
        authorization_state = "claimed"
    detail = TaskEvaluatorReselectionDetail(
        selection_id=str(row.get("selection_id") or ""),
        request_id=str(row.get("request_id") or ""),
        screen_id=str(row.get("screen_id") or SCREEN_ID),
        screen_fingerprint=str(row.get("screen_fingerprint") or ""),
        challenge_id=CHALLENGE_ID,
        challenge_fingerprint=str(row.get("challenge_fingerprint") or ""),
        holdout_id=HOLDOUT_ID,
        holdout_fingerprint=str(row.get("holdout_fingerprint") or ""),
        candidate_pool_fingerprint=str(row.get("candidate_pool_fingerprint") or ""),
        discovery=discovery,
        screen_metrics=dict(row.get("screen_metrics") or {}),
        challenge_metrics=dict(row.get("challenge_metrics") or {}),
        selected_candidate=dict(row.get("selected_candidate") or {}),
        incumbent_ta=dict(row.get("incumbent_ta") or {}),
        authorization_id=authorization_id,
        claim_id=str(row.get("claim_id") or ""),
        holdout_run_id=holdout_run_id,
        te_holdout_metrics=dict(row.get("te_holdout_metrics") or {}),
        ta_holdout_metrics=dict(row.get("ta_holdout_metrics") or {}),
        selection_decision=str(row.get("selection_decision") or ""),
        terminal_decision=str(row.get("terminal_decision") or ""),
        pair_status=str(row.get("pair_status") or ""),
        promotion_status=str(row.get("promotion_status") or PROMOTION_STATUS),
        pipeline_ok=bool(evidence.get("field_mapping_fixtures_ok"))
        and bool(evidence.get("pece_fixtures_ok")),
        consumed_auths_ok=bool((evidence.get("consumed_auth_check") or {}).get("ok")),
        holdout_run=bool(holdout_run_id),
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


def reselection_detail_from_result(result: dict[str, Any]) -> TaskEvaluatorReselectionDetail:
    discovery_raw = result.get("discovery") or {}
    discovery = TaskEvaluatorCandidateDiscovery(
        routerbot_health=str(discovery_raw.get("routerbot_health") or ""),
        routerbot_endpoint=str(discovery_raw.get("routerbot_endpoint") or ""),
        blocked_reason=str(discovery_raw.get("blocked_reason") or ""),
        catalog_fingerprint=str(discovery_raw.get("catalog_fingerprint") or ""),
        candidates=list(discovery_raw.get("candidates") or []),
        eligible_for_screen=list(discovery_raw.get("eligible_for_screen") or []),
        eligible_count=int(discovery_raw.get("eligible_count") or 0),
        discovered_count=int(discovery_raw.get("discovered_count") or 0),
    )
    return TaskEvaluatorReselectionDetail(
        selection_id=str(result.get("selection_id") or ""),
        request_id=str(result.get("request_id") or ""),
        screen_id=str(result.get("screen_id") or ""),
        screen_fingerprint=str(result.get("screen_fingerprint") or ""),
        challenge_id=str(result.get("challenge_id") or ""),
        challenge_fingerprint=str(result.get("challenge_fingerprint") or ""),
        holdout_id=str(result.get("holdout_id") or ""),
        holdout_fingerprint=str(result.get("holdout_fingerprint") or ""),
        candidate_pool_fingerprint=str(result.get("candidate_pool_fingerprint") or ""),
        discovery=discovery,
        screen_metrics=dict(result.get("screen_metrics") or {}),
        challenge_metrics=dict(result.get("challenge_metrics") or {}),
        selected_candidate=dict(result.get("selected_candidate") or {}),
        incumbent_ta=dict(result.get("incumbent_ta") or {}),
        authorization_id=str(result.get("authorization_id") or ""),
        claim_id=str(result.get("claim_id") or ""),
        holdout_run_id=str(result.get("holdout_run_id") or ""),
        te_holdout_metrics=dict(result.get("te_holdout_metrics") or {}),
        ta_holdout_metrics=dict(result.get("ta_holdout_metrics") or {}),
        selection_decision=str(result.get("selection_decision") or ""),
        terminal_decision=str(result.get("terminal_decision") or ""),
        pair_status=str(result.get("pair_status") or ""),
        promotion_status=str(result.get("promotion_status") or "promotion_not_authorized"),
        pipeline_ok=bool(result.get("pipeline_ok")),
        consumed_auths_ok=bool(result.get("consumed_auths_ok")),
        holdout_run=bool(result.get("holdout_run")),
        main_agent_calls=int(result.get("main_agent_calls") or 0),
        evaluator_calls=int(result.get("evaluator_calls") or 0),
        notice=str(result.get("notice") or NOTICE),
        evidence=dict(result.get("evidence") or {}),
        created_at=str(result.get("created_at") or ""),
        completed_at=str(result.get("completed_at") or ""),
    )
