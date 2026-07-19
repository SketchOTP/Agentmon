"""Agent Summary API routes."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

import kuzu
from fastapi import APIRouter, Depends, HTTPException, Request

from app.schemas.agent import (
    AgentLevelStats,
    AgentProfile,
    AgentStats,
    AgentSummaryResponse,
    GenomeSummary,
    Neighborhood,
    NeighborhoodEdge,
    NeighborhoodNode,
    RecomputeLevelResponse,
)
from app.schemas.genomes import BirthCertificate
from app.audit.logger import AuditLogger
from app.permissions.models import PermissionScope, check_permission
from app.schemas.avatar_evolution import (
    AvatarEvolutionGenomeReviewResponse,
    AvatarEvolutionImageReviewResponse,
)
from app.services.avatar_image_regeneration_service import (
    avatar_evolution_image_to_response,
    review_avatar_evolution_image,
)
from app.schemas.golden_eval_execution import (
    GoldenEvalExecutionRequest,
    GoldenEvalRunDetailResponse,
    GoldenEvalRunListResponse,
)
from app.schemas.golden_eval_remediation import (
    GoldenEvalPromptContractAuditResponse,
    GoldenEvalRemediationCampaignDetailResponse,
    GoldenEvalRemediationCampaignListResponse,
    GoldenEvalRemediationCampaignRequest,
    GoldenEvalRemediationTaskResponse,
)
from app.remediation.policy import get_remediation_policy
from app.schemas.provider_evaluator_confidence import (
    ProviderEvaluatorConfidenceEvidenceResponse,
)
from app.schemas.failure_lesson import (
    FailureLessonListResponse,
    FailureLessonResponse,
    FailureLessonRetrievalListResponse,
    FailureLessonRetrievalEventResponse,
)
from app.schemas.evolution_readiness import EvolutionReadinessResponse
from app.schemas.evolution_signal_integration_audit import (
    EvolutionSignalIntegrationAuditResponse,
)
from app.schemas.evolution_review import EvolutionReviewResponse
from app.schemas.brain_health import BrainHealthResponse
from app.schemas.brain_repair_proposal import BrainRepairProposalsResponse
from app.schemas.brain_repair_execution import BrainRepairExecutionResponse
from app.schemas.brain_dedupe_execution import BrainDedupeExecutionResponse
from app.schemas.brain_dedupe_proposal import BrainDedupeProposalsResponse
from app.schemas.dedupe_link_influence_readiness import (
    DedupeLinkInfluenceReadinessResponse,
)
from app.schemas.skill_archive_execution import SkillArchiveExecutionResponse
from app.schemas.skill_archive_outcome_review import SkillArchiveOutcomeReviewsResponse
from app.schemas.skill_archive_proposal import SkillArchiveProposalsResponse
from app.services.brain_repair_execution_service import (
    execute_brain_repair_proposal,
    is_proposal_executable,
    latest_repair_status_for_proposal,
)
from app.schemas.living_state import LivingStateResponse
from app.services.brain_health_service import build_brain_health
from app.services.brain_repair_proposal_service import build_brain_repair_proposals
from app.services.brain_dedupe_execution_service import (
    execute_brain_dedupe_proposal,
    is_proposal_executable as is_dedupe_proposal_executable,
    latest_dedupe_status_for_proposal,
)
from app.services.brain_deduper_proposal_service import build_brain_dedupe_proposals
from app.services.dedupe_link_influence_readiness_service import (
    build_dedupe_link_influence_readiness,
)
from app.services.skill_archive_proposal_service import build_skill_archive_proposals
from app.services.skill_archive_execution_service import (
    execute_skill_archive_proposal,
    find_proposal_by_id,
    is_proposal_executable as is_archive_proposal_executable,
    latest_archive_status_for_proposal,
)
from app.services.skill_archive_outcome_review_service import (
    build_skill_archive_outcome_reviews,
    is_archive_proposal_executable_after_execution,
    review_for_proposal,
)
from app.services.avatar_evolution_service import (
    avatar_evolution_genome_to_response,
    review_avatar_evolution_genome,
)
from app.services.birth_certificate_service import BirthCertificateService
from app.services.evolution_governance_service import (
    evolution_review_to_response,
    review_agent_evolution,
)
from app.services.evolution_readiness_service import evaluate_evolution_readiness
from app.services.provider_evaluator_confidence_evidence_service import (
    ProviderEvaluatorConfidenceEvidenceService,
)
from app.services.golden_eval_execution_service import GoldenEvalExecutionService
from app.services.golden_eval_remediation_campaign_service import (
    GoldenEvalRemediationCampaignService,
    default_async_battle_executor,
)
from app.schemas.routerbot_capability_comparison import (
    RouterBotCapabilityComparisonDetailResponse,
    RouterBotCapabilityComparisonListResponse,
    RouterBotCapabilityComparisonRequest,
)
from app.services.routerbot_capability_comparison_service import (
    RouterBotCapabilityComparisonService,
)
from app.schemas.contract_enforcement import (
    ContractEnforcementComparisonDetailResponse,
    ContractEnforcementComparisonListResponse,
    ContractEnforcementComparisonRequest,
    ProviderContractCapabilityListResponse,
    ProviderContractCapabilityResponse,
)
from app.schemas.transport_adaptation import (
    TransportAdaptationComparisonDetailResponse,
    TransportAdaptationComparisonListResponse,
    TransportAdaptationComparisonRequest,
    TransportAdaptationListResponse,
    TransportAdaptationRecordResponse,
)
from app.services.transport_adaptation_comparison_service import (
    TransportAdaptationComparisonService,
)
from app.schemas.semantic_framing import (
    SemanticFramingComparisonDetailResponse,
    SemanticFramingComparisonListResponse,
    SemanticFramingComparisonRequest,
    SemanticFramingProfileListResponse,
    SemanticFramingProfileResponse,
    SemanticFramingTaskResponse,
    SemanticFramingAuthorizationResponse,
)
from app.services.semantic_framing_comparison_service import (
    SemanticFramingComparisonService,
)
from app.services.main_agent_semantic_framing_service import list_registered_profiles
from app.schemas.semantic_answer_representation import (
    SemanticAnswerRepresentationComparisonDetailResponse,
    SemanticAnswerRepresentationComparisonListResponse,
    SemanticAnswerRepresentationComparisonRequest,
    SemanticAnswerRepresentationSchemaResponse,
    SemanticAnswerRepresentationAuthorizationResponse,
    SemanticAnswerRepresentationTaskResponse,
)
from app.schemas.semantic_micro_operations import (
    SemanticMicroOperationComparisonDetailResponse,
    SemanticMicroOperationComparisonListResponse,
    SemanticMicroOperationComparisonRequest,
    SemanticMicroOperationContractsResponse,
    SemanticMicroOperationAuthorizationResponse,
    SemanticMicroOperationStageRunResponse,
    SemanticMicroOperationTaskResponse,
)
from app.services.semantic_answer_representation_comparison_service import (
    SemanticAnswerRepresentationComparisonService,
)
from app.services.semantic_micro_operation_service import (
    SemanticMicroOperationComparisonService,
)
from app.schemas.answerability_generation import (
    AnswerabilityGenerationAuthorizationResponse,
    AnswerabilityGenerationComparisonDetailResponse,
    AnswerabilityGenerationComparisonListResponse,
    AnswerabilityGenerationComparisonRequest,
    AnswerabilityGenerationConcordanceResponse,
    AnswerabilityGenerationDecisionResponse,
    AnswerabilityGenerationOracleSchemaResponse,
    AnswerabilityGenerationTaskResponse,
)
from app.services.answerability_generation_comparison_service import (
    AnswerabilityGenerationComparisonService,
)
from app.schemas.evaluator_calibration import (
    EvaluatorCalibrationCorpusResponse,
    EvaluatorCalibrationRunDetailResponse,
    EvaluatorCalibrationRunListResponse,
    EvaluatorCalibrationRunRequest,
    EvaluatorCalibrationRunSummary,
    EvaluatorRoleAuditListResponse,
)
from app.schemas.evaluator_candidate_selection import (
    EvaluatorCandidateListResponse,
    EvaluatorCandidateRunDetailResponse,
    EvaluatorCandidateRunListResponse,
    EvaluatorCandidateRunRequest,
    EvaluatorCandidateRunSummary,
    EvaluatorPairSelectionResponse,
)
from app.schemas.authorized_evaluation_replay import (
    AuthorizedEvaluationReplayDetail,
    AuthorizedEvaluationReplayListResponse,
    AuthorizedEvaluationReplayRequest,
)
from app.schemas.evaluator_transfer_audit import (
    EvaluatorPairTransferStatusResponse,
    EvaluatorTransferAuditDetail,
    EvaluatorTransferAuditListResponse,
)
from app.schemas.evaluator_transfer_retest import (
    EvaluatorTransferChallengeDetail,
    EvaluatorTransferChallengeListResponse,
    EvaluatorTransferHoldoutDetail,
    EvaluatorTransferRetestDetail,
    EvaluatorTransferRetestListResponse,
    EvaluatorTransferRetestRequest,
    retest_detail_from_row,
)
from app.schemas.task_evaluator_reselection import (
    EvaluatorPairHoldoutDetail,
    TaskEvaluatorReselectionDetail,
    TaskEvaluatorReselectionListResponse,
    TaskEvaluatorReselectionRequest,
    TaskEvaluatorScreenDetail,
    pair_holdout_detail_from_row,
    reselection_detail_from_result,
    reselection_detail_from_row,
)
from app.services.evaluator_calibration_service import EvaluatorCalibrationService
from app.services.evaluator_candidate_selection_service import (
    EvaluatorCandidateSelectionService,
)
from app.services.authorized_evaluation_replay_service import (
    AuthorizedEvaluationReplayService,
)
from app.services.evaluator_transfer_audit_service import EvaluatorTransferAuditService
from app.services.evaluator_transfer_retest_service import EvaluatorTransferRetestService
from app.services.task_evaluator_reselection_service import TaskEvaluatorReselectionService
from app.services.hybrid_task_evaluator_service import HybridTaskEvaluatorService
from app.services.task_obligation_adjudication_service import TaskObligationAdjudicationService
from app.services.task_verification_service import TaskVerificationService
from app.services.task_outcome_shadow_governance_service import TaskOutcomeShadowGovernanceService
from app.services.verification_governance_readiness_service import (
    VerificationGovernanceReadinessService,
)
from app.services.exact_response_authority_trial_service import (
    ExactResponseAuthorityTrialService,
)
from app.services.exact_response_authority_canary_service import (
    ExactResponseAuthorityCanaryService,
)
from app.services.exact_response_limited_production_service import (
    ExactResponseLimitedProductionService,
)
from app.schemas.hybrid_task_evaluator import (
    HybridEvaluatorPairHoldoutDetail,
    HybridTaskEvaluatorRunDetail,
    HybridTaskEvaluatorSelectionDetail,
    HybridTaskEvaluatorSelectionList,
    HybridTaskEvaluatorSelectionRequest,
    hybrid_detail_from_result,
    hybrid_detail_from_row,
    hybrid_pair_holdout_detail_from_row,
)
from app.schemas.task_obligation_adjudication import (
    TaskObligationEvaluatorRunDetail,
    TaskObligationEvaluatorSelectionDetail,
    TaskObligationEvaluatorSelectionList,
    TaskObligationEvaluatorSelectionRequest,
    TaskObligationPairHoldoutDetail,
    obligation_detail_from_result,
    obligation_detail_from_row,
    obligation_pair_holdout_detail_from_row,
)
from app.schemas.task_verification import (
    TaskVerificationAttemptRequest,
    TaskVerificationBenchmarkRunDetail,
    TaskVerificationBenchmarkRunList,
    TaskVerificationCoverageAuditList,
    TaskVerificationDetail,
    TaskVerificationEvidenceBundleDetail,
    TaskVerificationList,
    TaskVerificationPlanDetail,
    TaskVerificationPlanList,
    TaskVerificationPlanRequest,
    benchmark_run_detail_from_row,
    coverage_audit_detail_from_row,
    evidence_bundle_detail_from_row,
    plan_detail_from_result,
    plan_detail_from_row,
    verification_detail_from_result,
    verification_detail_from_row,
)
from app.schemas.task_outcome_shadow_governance import (
    TaskOutcomeShadowCohortDetail,
    TaskOutcomeShadowCohortList,
    TaskOutcomeShadowCohortRunRequest,
    TaskOutcomeShadowCohortRunResult,
    TaskOutcomeShadowGovernanceDetail,
    TaskOutcomeShadowGovernanceList,
    cohort_detail_from_row,
    cohort_run_result_from_dict,
    shadow_detail_from_row,
)
from app.schemas.verification_governance_readiness import (
    VerificationGovernanceProfileList,
    VerificationGovernanceReadinessCohortDetail,
    VerificationGovernanceReadinessCohortList,
    VerificationGovernanceReadinessCohortRunRequest,
    VerificationGovernanceReadinessCohortRunResult,
    VerificationGovernanceReadinessDetail,
    VerificationGovernanceReadinessList,
    cohort_detail_from_row as vgr_cohort_detail_from_row,
    cohort_run_result_from_dict as vgr_cohort_run_result_from_dict,
    profile_detail_from_dict,
    readiness_detail_from_row,
)
from app.schemas.exact_response_authority_trial import (
    ExactResponseAuthorityTrialAttemptList,
    ExactResponseAuthorityTrialDetail,
    ExactResponseAuthorityTrialDisagreementList,
    ExactResponseAuthorityTrialInvariantList,
    ExactResponseAuthorityTrialList,
    ExactResponseAuthorityTrialRunRequest,
    ExactResponseProductionAuthorityCandidateList,
    attempt_detail_from_row as erat_attempt_detail_from_row,
    candidate_detail_from_row as erat_candidate_detail_from_row,
    disagreement_detail_from_row as erat_disagreement_detail_from_row,
    invariant_detail_from_row as erat_invariant_detail_from_row,
    trial_detail_from_row as erat_trial_detail_from_row,
)
from app.schemas.exact_response_limited_production import (
    ExactResponseProductionDeploymentCreateRequest,
    ExactResponseProductionDeploymentDetail,
    ExactResponseProductionDeploymentDisableRequest,
    ExactResponseProductionDeploymentRollbackRequest,
    ExactResponseProductionDeploymentList,
    ExactResponseProductionDeploymentAttemptList,
    ExactResponseProductionDeploymentDisagreementList,
    ExactResponseProductionDeploymentInvariantList,
    ExactResponseProductionDeploymentConsumerAuditList,
    ExactResponsePermanentAuthorityCandidateList,
    erpd_deployment_detail_from_row,
    erpd_attempt_detail_from_row,
    erpd_disagreement_detail_from_row,
    erpd_invariant_detail_from_row,
    erpd_consumer_audit_detail_from_row,
    erpd_permanent_candidate_detail_from_row,
)
from app.schemas.exact_response_authority_canary import (
    ExactResponseAuthorityCanaryAttemptList,
    ExactResponseAuthorityCanaryConsumerAuditList,
    ExactResponseAuthorityCanaryCreateRequest,
    ExactResponseAuthorityCanaryDetail,
    ExactResponseAuthorityCanaryDisableRequest,
    ExactResponseAuthorityCanaryDisagreementList,
    ExactResponseAuthorityCanaryInvariantList,
    ExactResponseAuthorityCanaryList,
    ExactResponseProductionDeploymentCandidateDetail as EracDeploymentCandidateDetail,
    ExactResponseProductionDeploymentCandidateList as EracDeploymentCandidateList,
    attempt_detail_from_row as erac_attempt_detail_from_row,
    canary_detail_from_row as erac_canary_detail_from_row,
    consumer_audit_detail_from_row as erac_consumer_audit_detail_from_row,
    deployment_candidate_detail_from_row as erac_deployment_candidate_detail_from_row,
    disagreement_detail_from_row as erac_disagreement_detail_from_row,
    invariant_detail_from_row as erac_invariant_detail_from_row,
)
from app.services.semantic_answer_representation import representation_json_schema, REPRESENTATION_ID, REPRESENTATION_VERSION
from app.services.main_agent_transport_adapter_service import list_transport_adaptations
from app.services.contract_enforcement_comparison_service import (
    ContractEnforcementComparisonService,
)
from app.services.provider_contract_capability_service import (
    ProviderContractCapabilityService,
)
from app.services.routerbot_runtime_service import RouterBotRuntimeService
from app.services.remediation_learning_trace_service import (
    RemediationLearningTraceService,
)
from app.services.failure_lesson_retrieval_service import (
    get_lesson,
    list_lessons,
    list_retrievals_for_lesson,
)
from app.services.agent_loop_service import AgentLoopService
from app.services.provider_service import ProviderService
from app.config import AppConfig
from app.services.evolution_signal_integration_audit_service import (
    build_evolution_signal_integration_audit,
)
from app.services.living_state_service import build_living_state
from app.services.skill_lifecycle_service import count_non_archived_skills
from app.services.xp_service import recompute_agent_level_from_ledger, xp_required_for_next_level

router = APIRouter(prefix="/api/agent", tags=["agent"])

NEIGHBORHOOD_CAP = 10

_NODE_NAME_KEYS = ("name", "description", "claim_text", "summary", "verdict", "domain")


def _sqlite(request: Request) -> sqlite3.Connection:
    return request.app.state.sqlite


def _kuzu(request: Request) -> kuzu.Connection:
    return request.app.state.kuzu


def _audit(request: Request) -> AuditLogger:
    return request.app.state.audit


def _require_write_agentmon_db(actor: str = "operator") -> None:
    if not check_permission(actor, PermissionScope.WRITE_AGENTMON_DB):
        raise HTTPException(status_code=403, detail="permission denied: write_agentmon_db")


def _neighbor_display(props: dict[str, Any], node_id: str, label: str) -> str:
    for key in _NODE_NAME_KEYS:
        value = props.get(key)
        if value:
            return str(value)[:80]
    return f"{label}:{node_id[:8]}"


def _fetch_neighborhood(kuzu_conn: kuzu.Connection, agent_id: str) -> Neighborhood:
    result = kuzu_conn.execute(
        """
        MATCH (a:Agent {id: $agent_id})-[e]-(n)
        RETURN labels(n) AS nlabels, n AS node, e AS rel
        LIMIT $cap
        """,
        {"agent_id": agent_id, "cap": NEIGHBORHOOD_CAP},
    )
    nodes: list[NeighborhoodNode] = []
    edges: list[NeighborhoodEdge] = []
    seen: set[str] = set()

    while result.has_next():
        nlabels, node, rel = result.get_next()
        props = dict(node) if isinstance(node, dict) else {}
        label = props.get("_label")
        if not label:
            if isinstance(nlabels, (list, tuple)) and nlabels:
                label = str(nlabels[0])
            elif isinstance(nlabels, str):
                label = nlabels
            else:
                label = "Unknown"
        label = str(label)
        node_id = str(props.get("id", ""))
        if not node_id or node_id in seen:
            continue
        seen.add(node_id)
        nodes.append(
            NeighborhoodNode(
                id=node_id,
                label=label,
                display_name=_neighbor_display(props, node_id, label),
            )
        )
        rel_props = dict(rel) if isinstance(rel, dict) else {}
        rel_type = str(rel_props.get("_label", "LINKED"))
        # ponytail: Agent is first Kuzu node table (table id 0); upgrade if DDL order changes
        agent_is_src = rel_props.get("_src", {}).get("table") == 0
        if agent_is_src:
            edges.append(
                NeighborhoodEdge(
                    source=agent_id,
                    target=node_id,
                    rel_type=rel_type,
                    direction="outbound",
                )
            )
        else:
            edges.append(
                NeighborhoodEdge(
                    source=node_id,
                    target=agent_id,
                    rel_type=rel_type,
                    direction="inbound",
                )
            )

    return Neighborhood(nodes=nodes, edges=edges)


@router.post("/recompute-level", response_model=RecomputeLevelResponse)
def recompute_agent_level(
    request: Request,
    actor: str = "operator",
    sqlite: sqlite3.Connection = Depends(_sqlite),
    kuzu_conn: kuzu.Connection = Depends(_kuzu),
    audit: AuditLogger = Depends(_audit),
) -> RecomputeLevelResponse:
    """Replay XP ledger and sync level/evolution stage.

    ``evolution_stage`` in the response reflects audited-only hallucination
    rate gates (see ``compute_hallucination_rate`` in xp_service).
    """
    _require_write_agentmon_db(actor)

    row = sqlite.execute(
        "SELECT id FROM agents ORDER BY created_at ASC LIMIT 1"
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="no active agent; complete Origin Sequence first")

    agent_id = row["id"]
    try:
        result = recompute_agent_level_from_ledger(sqlite, kuzu_conn, agent_id)
    except ValueError as exc:
        audit.log(
            actor=actor,
            action="recompute_agent_level",
            resource=f"agent:{agent_id}",
            details={"error": str(exc)},
            outcome="failure",
        )
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        audit.log(
            actor=actor,
            action="recompute_agent_level",
            resource=f"agent:{agent_id}",
            details={"error": str(exc)},
            outcome="failure",
        )
        raise HTTPException(status_code=500, detail="recompute failed") from exc

    audit.log(
        actor=actor,
        action="recompute_agent_level",
        resource=f"agent:{agent_id}",
        details={
            "before": result["before"],
            "after": result["after"],
            "ledger_events": result["ledger_events"],
            "changed": result["changed"],
        },
        outcome="success",
    )

    return RecomputeLevelResponse(
        agent_id=agent_id,
        before=AgentLevelStats(**result["before"]),
        after=AgentLevelStats(**result["after"]),
        ledger_events=result["ledger_events"],
        changed=result["changed"],
        evolution_stage=result["evolution_stage"],
    )


@router.get("/summary", response_model=AgentSummaryResponse)
def agent_summary(
    request: Request,
    sqlite: sqlite3.Connection = Depends(_sqlite),
    kuzu_conn: kuzu.Connection = Depends(_kuzu),
) -> AgentSummaryResponse:
    """Return agent profile, stats, and graph neighborhood.

    ``agent.evolution_stage`` is gated in part by audited-only hallucination
    rate (attempts with truth_audits records only; see xp_service).
    """
    row = sqlite.execute(
        "SELECT * FROM agents ORDER BY created_at ASC LIMIT 1"
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="no active agent; complete Origin Sequence first")

    agent_id = row["id"]
    level = int(row["level"])
    xp_next = xp_required_for_next_level(level)

    personality: dict[str, Any] = {}
    try:
        parsed = json.loads(row["personality_genome_json"] or "{}")
        if isinstance(parsed, dict):
            personality = parsed
    except json.JSONDecodeError:
        personality = {}

    avatar_locked: dict[str, Any] = {}
    if row["current_avatar_genome_id"]:
        genome_row = sqlite.execute(
            "SELECT genome_json FROM avatar_genomes WHERE id = ?",
            (row["current_avatar_genome_id"],),
        ).fetchone()
        if genome_row:
            try:
                genome_data = json.loads(genome_row["genome_json"])
                if isinstance(genome_data, dict):
                    avatar_locked = genome_data.get("locked", genome_data)
            except json.JSONDecodeError:
                avatar_locked = {}

    cert_row = sqlite.execute(
        "SELECT * FROM birth_certificates WHERE agent_id = ? ORDER BY created_at DESC LIMIT 1",
        (agent_id,),
    ).fetchone()
    birth_cert: BirthCertificate | None = None
    if cert_row is not None:
        birth_cert = BirthCertificateService._row_to_model(cert_row)

    task_count = sqlite.execute(
        "SELECT COUNT(*) AS n FROM task_attempts WHERE agent_id = ?",
        (agent_id,),
    ).fetchone()
    total_tasks = int(task_count["n"]) if task_count else 0

    total_skills = count_non_archived_skills(sqlite)

    neighborhood = _fetch_neighborhood(kuzu_conn, agent_id)

    return AgentSummaryResponse(
        agent=AgentProfile(
            id=agent_id,
            name=row["name"],
            species_name=row["species_name"],
            level=level,
            total_xp=int(row["total_xp"]),
            current_level_xp=int(row["current_level_xp"]),
            xp_to_next_level=xp_next,
            evolution_stage=row["evolution_stage"],
            created_at=row["created_at"],
        ),
        birth_certificate=birth_cert,
        genome=GenomeSummary(personality=personality, avatar_locked=avatar_locked),
        stats=AgentStats(total_tasks=total_tasks, total_skills=total_skills),
        neighborhood=neighborhood,
    )


@router.get("/evolution-readiness", response_model=EvolutionReadinessResponse)
def evolution_readiness(
    sqlite: sqlite3.Connection = Depends(_sqlite),
    kuzu_conn: kuzu.Connection = Depends(_kuzu),
) -> EvolutionReadinessResponse:
    """Read-only evolution readiness inspection — does not trigger evolution."""
    row = sqlite.execute(
        "SELECT id FROM agents ORDER BY created_at ASC LIMIT 1"
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="no active agent; complete Origin Sequence first")

    agent_id = row["id"]
    try:
        payload = evaluate_evolution_readiness(sqlite, kuzu_conn, agent_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return EvolutionReadinessResponse(**payload)


@router.get(
    "/evolution-signal-integration-audit",
    response_model=EvolutionSignalIntegrationAuditResponse,
)
def evolution_signal_integration_audit(
    target_stage: str | None = None,
    signal: str | None = None,
    classification: str | None = None,
    sqlite: sqlite3.Connection = Depends(_sqlite),
    kuzu_conn: kuzu.Connection = Depends(_kuzu),
) -> EvolutionSignalIntegrationAuditResponse:
    """Read-only evolution signal integration audit — no writes or provider calls."""
    row = sqlite.execute(
        "SELECT id FROM agents ORDER BY created_at ASC LIMIT 1"
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="no active agent; complete Origin Sequence first")

    agent_id = row["id"]
    try:
        payload = build_evolution_signal_integration_audit(
            sqlite,
            kuzu_conn,
            agent_id,
            target_stage=target_stage,
            signal_filter=signal,
            classification_filter=classification,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return EvolutionSignalIntegrationAuditResponse(**payload)


@router.get("/living-state", response_model=LivingStateResponse)
def living_state(
    sqlite: sqlite3.Connection = Depends(_sqlite),
    kuzu_conn: kuzu.Connection = Depends(_kuzu),
) -> LivingStateResponse:
    """Read-only living state dashboard — aggregates existing data only."""
    row = sqlite.execute(
        "SELECT id FROM agents ORDER BY created_at ASC LIMIT 1"
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="no active agent; complete Origin Sequence first")

    agent_id = row["id"]
    try:
        payload = build_living_state(sqlite, kuzu_conn, agent_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return LivingStateResponse(**payload)


@router.get("/brain-health", response_model=BrainHealthResponse)
def brain_health(
    sqlite: sqlite3.Connection = Depends(_sqlite),
    kuzu_conn: kuzu.Connection = Depends(_kuzu),
) -> BrainHealthResponse:
    """Read-only Brain Health readiness — aggregates existing data only."""
    row = sqlite.execute(
        "SELECT id FROM agents ORDER BY created_at ASC LIMIT 1"
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="no active agent; complete Origin Sequence first")

    agent_id = row["id"]
    try:
        payload = build_brain_health(sqlite, kuzu_conn, agent_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return BrainHealthResponse(**payload)


@router.get(
    "/provider-evaluator-confidence-evidence",
    response_model=ProviderEvaluatorConfidenceEvidenceResponse,
)
def provider_evaluator_confidence_evidence(
    evaluation_type: str | None = None,
    evaluation_id: str | None = None,
    task_id: str | None = None,
    golden_eval_run_id: str | None = None,
    provider_id: str | None = None,
    model_id: str | None = None,
    reliability_status: str | None = None,
    schema_validation_status: str | None = None,
    limit: int = 50,
    sqlite: sqlite3.Connection = Depends(_sqlite),
) -> ProviderEvaluatorConfidenceEvidenceResponse:
    """Read-only evaluation trust evidence inspection — no writes or provider calls."""
    row = sqlite.execute(
        "SELECT id FROM agents ORDER BY created_at ASC LIMIT 1"
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="no active agent; complete Origin Sequence first")

    service = ProviderEvaluatorConfidenceEvidenceService(sqlite)
    payload = service.list_evidence(
        evaluation_type=evaluation_type,
        evaluation_id=evaluation_id,
        task_id=task_id,
        golden_eval_run_id=golden_eval_run_id,
        provider_id=provider_id,
        model_id=model_id,
        reliability_status=reliability_status,
        schema_validation_status=schema_validation_status,
        limit=limit,
    )
    return ProviderEvaluatorConfidenceEvidenceResponse(**payload)


def _golden_eval_execution_service(request: Request) -> GoldenEvalExecutionService:
    sqlite: sqlite3.Connection = request.app.state.sqlite
    provider_service: ProviderService = request.app.state.provider_service
    config: AppConfig = getattr(request.app.state, "config", None) or AppConfig()
    return GoldenEvalExecutionService(sqlite, provider_service, config=config)


def _golden_eval_remediation_service(request: Request) -> GoldenEvalRemediationCampaignService:
    sqlite: sqlite3.Connection = request.app.state.sqlite
    provider_service: ProviderService = request.app.state.provider_service
    config: AppConfig = getattr(request.app.state, "config", None) or AppConfig()
    ge_service = GoldenEvalExecutionService(sqlite, provider_service, config=config)
    return GoldenEvalRemediationCampaignService(
        sqlite,
        config=config,
        golden_eval_execution=ge_service,
    )


def _campaign_to_response(payload: dict[str, Any]) -> GoldenEvalRemediationCampaignDetailResponse:
    tasks = [
        GoldenEvalRemediationTaskResponse(
            remediation_task_id=t["remediation_task_id"],
            campaign_id=t["campaign_id"],
            gap_id=t["gap_id"],
            taxonomy_category=t["taxonomy_category"],
            taxonomy_version=t["taxonomy_version"],
            variant_id=t["variant_id"],
            domain=t["domain"],
            difficulty=t.get("difficulty") or "normal",
            wave=t.get("wave") or "",
            truth_audit_required=bool(t.get("truth_audit_required")),
            content_overlap_status=t.get("content_overlap_status") or "accepted",
            battle_task_id=t.get("battle_task_id"),
            outcome_classification=t.get("outcome_classification"),
            outcome=t.get("outcome") or {},
            behavior_metrics=t.get("behavior_metrics") or {},
            behavior_metrics_trust_status=t.get("behavior_metrics_trust_status") or "",
            evaluator_shape_detected=bool(t.get("evaluator_shape_detected")),
            prompt_audit_decision=t.get("prompt_audit_decision") or "",
            created_at=t.get("created_at"),
            completed_at=t.get("completed_at"),
        )
        for t in payload.get("tasks") or []
    ]
    return GoldenEvalRemediationCampaignDetailResponse(**{**payload, "tasks": tasks})


@router.post("/golden-eval-runs", response_model=GoldenEvalRunDetailResponse)
def create_golden_eval_run(
    body: GoldenEvalExecutionRequest,
    request: Request,
    service: GoldenEvalExecutionService = Depends(_golden_eval_execution_service),
) -> GoldenEvalRunDetailResponse:
    """Governed Golden Eval execution — initiates evidence run only (no evolution)."""
    _require_write_agentmon_db("operator")
    row = request.app.state.sqlite.execute(
        "SELECT id FROM agents ORDER BY created_at ASC LIMIT 1"
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="no active agent; complete Origin Sequence first")
    payload = service.execute(
        suite_id=body.suite_id,
        suite_version=body.suite_version,
        execution_request_id=body.execution_request_id,
        request_reason=body.request_reason or "evolution evidence bootstrap",
        expected_fingerprint=body.expected_fingerprint,
    )
    return GoldenEvalRunDetailResponse(**payload)


@router.get("/golden-eval-runs", response_model=GoldenEvalRunListResponse)
def list_golden_eval_runs(
    request: Request,
    suite_id: str | None = None,
    suite_version: str | None = None,
    status: str | None = None,
    benchmark_passed: bool | None = None,
    gate_eligible: bool | None = None,
    limit: int = 50,
    service: GoldenEvalExecutionService = Depends(_golden_eval_execution_service),
    sqlite: sqlite3.Connection = Depends(_sqlite),
) -> GoldenEvalRunListResponse:
    """Read-only Golden Eval run inspection."""
    row = sqlite.execute(
        "SELECT id FROM agents ORDER BY created_at ASC LIMIT 1"
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="no active agent; complete Origin Sequence first")
    agent_id = str(row["id"])
    runs, total = service.list_runs(
        suite_id=suite_id,
        suite_version=suite_version,
        status=status,
        benchmark_passed=benchmark_passed,
        gate_eligible=gate_eligible,
        limit=limit,
    )
    selected_id = None
    try:
        readiness = evaluate_evolution_readiness(sqlite, request.app.state.kuzu, agent_id)
        selected_id = (readiness.get("golden_eval") or {}).get("selected_run_id")
    except Exception:  # noqa: BLE001 — inspection must stay read-safe
        selected_id = None
    enriched = []
    for item in runs:
        item = dict(item)
        item["selected_by_readiness"] = (
            bool(selected_id) and item.get("run_id") == selected_id
        )
        enriched.append(GoldenEvalRunDetailResponse(**item))
    return GoldenEvalRunListResponse(runs=enriched, total=total)


@router.get("/golden-eval-runs/{run_id}", response_model=GoldenEvalRunDetailResponse)
def get_golden_eval_run(
    run_id: str,
    request: Request,
    service: GoldenEvalExecutionService = Depends(_golden_eval_execution_service),
    sqlite: sqlite3.Connection = Depends(_sqlite),
) -> GoldenEvalRunDetailResponse:
    """Read-only single Golden Eval run inspection."""
    row = sqlite.execute(
        "SELECT id FROM agents ORDER BY created_at ASC LIMIT 1"
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="no active agent; complete Origin Sequence first")
    agent_id = str(row["id"])
    payload = service.get_run(run_id)
    if payload is None:
        raise HTTPException(status_code=404, detail=f"golden eval run not found: {run_id}")
    selected_id = None
    try:
        readiness = evaluate_evolution_readiness(sqlite, request.app.state.kuzu, agent_id)
        selected_id = (readiness.get("golden_eval") or {}).get("selected_run_id")
    except Exception:  # noqa: BLE001
        selected_id = None
    payload["selected_by_readiness"] = (
        bool(selected_id) and payload.get("run_id") == selected_id
    )
    return GoldenEvalRunDetailResponse(**payload)


@router.post(
    "/golden-eval-remediation-campaigns",
    response_model=GoldenEvalRemediationCampaignDetailResponse,
)
def create_golden_eval_remediation_campaign(
    body: GoldenEvalRemediationCampaignRequest,
    request: Request,
) -> GoldenEvalRemediationCampaignDetailResponse:
    """Governed remediation campaign — practice battles from failed GE domains."""
    _require_write_agentmon_db("operator")
    row = request.app.state.sqlite.execute(
        "SELECT id FROM agents ORDER BY created_at ASC LIMIT 1"
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="no active agent; complete Origin Sequence first")

    policy = get_remediation_policy(body.policy_version)
    service = GoldenEvalRemediationCampaignService(
        request.app.state.sqlite,
        config=getattr(request.app.state, "config", None) or AppConfig(),
        golden_eval_execution=GoldenEvalExecutionService(
            request.app.state.sqlite,
            request.app.state.provider_service,
            config=getattr(request.app.state, "config", None) or AppConfig(),
        ),
        policy=policy,
    )
    battle_executor = None
    kuzu_conn = getattr(request.app.state, "kuzu", None)
    if kuzu_conn is not None:
        agent_loop = AgentLoopService(
            request.app.state.sqlite,
            kuzu_conn,
            request.app.state.provider_service,
            config=getattr(request.app.state, "config", None) or AppConfig(),
        )
        battle_executor = default_async_battle_executor(agent_loop, service)

    payload = service.execute_campaign_sync(
        source_run_id=body.source_run_id,
        campaign_request_id=body.campaign_request_id,
        battle_executor=battle_executor,
        auto_rerun=body.auto_rerun,
        rerun_request_id=body.rerun_request_id,
    )
    return _campaign_to_response(payload)


@router.get(
    "/golden-eval-remediation-campaigns",
    response_model=GoldenEvalRemediationCampaignListResponse,
)
def list_golden_eval_remediation_campaigns(
    request: Request,
    source_run_id: str | None = None,
    status: str | None = None,
    limit: int = 50,
    service: GoldenEvalRemediationCampaignService = Depends(_golden_eval_remediation_service),
    sqlite: sqlite3.Connection = Depends(_sqlite),
) -> GoldenEvalRemediationCampaignListResponse:
    """Read-only remediation campaign inspection."""
    row = sqlite.execute(
        "SELECT id FROM agents ORDER BY created_at ASC LIMIT 1"
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="no active agent; complete Origin Sequence first")
    agent_id = str(row["id"])
    campaigns, total = service.list_campaigns(
        agent_id=agent_id,
        source_run_id=source_run_id,
        status=status,
        limit=limit,
    )
    enriched = []
    for item in campaigns:
        detail = service.get_campaign(str(item["campaign_id"]))
        if detail is not None:
            enriched.append(_campaign_to_response(detail))
    return GoldenEvalRemediationCampaignListResponse(campaigns=enriched, total=total)


@router.get(
    "/golden-eval-remediation-campaigns/{campaign_id}",
    response_model=GoldenEvalRemediationCampaignDetailResponse,
)
def get_golden_eval_remediation_campaign(
    campaign_id: str,
    request: Request,
    service: GoldenEvalRemediationCampaignService = Depends(_golden_eval_remediation_service),
    sqlite: sqlite3.Connection = Depends(_sqlite),
) -> GoldenEvalRemediationCampaignDetailResponse:
    """Read-only single remediation campaign inspection."""
    row = sqlite.execute(
        "SELECT id FROM agents ORDER BY created_at ASC LIMIT 1"
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="no active agent; complete Origin Sequence first")
    payload = service.get_campaign(campaign_id)
    if payload is None:
        raise HTTPException(
            status_code=404,
            detail=f"golden eval remediation campaign not found: {campaign_id}",
        )
    return _campaign_to_response(payload)


@router.get(
    "/golden-eval-remediation-campaigns/{campaign_id}/prompt-contract-audit",
    response_model=GoldenEvalPromptContractAuditResponse,
)
def get_golden_eval_prompt_contract_audit(
    campaign_id: str,
    service: GoldenEvalRemediationCampaignService = Depends(_golden_eval_remediation_service),
) -> GoldenEvalPromptContractAuditResponse:
    """Read-only prompt/response contract audit for a remediation campaign (D-096)."""
    payload = service.get_prompt_contract_audit(campaign_id)
    if payload is None:
        raise HTTPException(
            status_code=404,
            detail=f"golden eval remediation campaign not found: {campaign_id}",
        )
    return GoldenEvalPromptContractAuditResponse(**payload)


@router.get("/golden-eval-remediation-campaigns/{campaign_id}/learning-trace")
def get_golden_eval_remediation_learning_trace(
    campaign_id: str,
    sqlite: sqlite3.Connection = Depends(_sqlite),
) -> dict[str, Any]:
    """Read-only learning-effectiveness trace for a remediation campaign (D-094).

    Reconstructs the failure -> learning -> artifact -> availability -> consumption
    -> behaviour chain from persisted evidence. Performs no writes and offers no
    repair controls.
    """
    trace = RemediationLearningTraceService(sqlite).build_trace(campaign_id)
    if trace is None:
        raise HTTPException(
            status_code=404,
            detail=f"golden eval remediation campaign not found: {campaign_id}",
        )
    return trace


@router.get("/failure-lessons", response_model=FailureLessonListResponse)
def list_failure_lessons(
    sqlite: sqlite3.Connection = Depends(_sqlite),
    capability_category: str | None = None,
    domain: str | None = None,
    status: str | None = None,
    source_mode: str | None = None,
    battle_id: str | None = None,
    campaign_id: str | None = None,
    limit: int = 50,
) -> FailureLessonListResponse:
    """Read-only failure lesson inspection (D-095O)."""
    row = sqlite.execute(
        "SELECT id FROM agents ORDER BY created_at ASC LIMIT 1"
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="no active agent; complete Origin Sequence first")
    lessons = list_lessons(
        sqlite,
        agent_id=str(row["id"]),
        capability_category=capability_category,
        domain=domain,
        status=status,
        source_mode=source_mode,
        battle_id=battle_id,
        campaign_id=campaign_id,
        limit=min(limit, 100),
    )
    return FailureLessonListResponse(
        lessons=[FailureLessonResponse(**lesson) for lesson in lessons],
        total=len(lessons),
    )


@router.get("/failure-lessons/{lesson_id}", response_model=FailureLessonResponse)
def get_failure_lesson(
    lesson_id: str,
    sqlite: sqlite3.Connection = Depends(_sqlite),
) -> FailureLessonResponse:
    """Read-only single failure lesson inspection."""
    payload = get_lesson(sqlite, lesson_id)
    if payload is None:
        raise HTTPException(status_code=404, detail=f"failure lesson not found: {lesson_id}")
    return FailureLessonResponse(**payload)


@router.get(
    "/failure-lessons/{lesson_id}/retrievals",
    response_model=FailureLessonRetrievalListResponse,
)
def get_failure_lesson_retrievals(
    lesson_id: str,
    sqlite: sqlite3.Connection = Depends(_sqlite),
    limit: int = 50,
) -> FailureLessonRetrievalListResponse:
    """Read-only retrieval provenance for a failure lesson."""
    if get_lesson(sqlite, lesson_id) is None:
        raise HTTPException(status_code=404, detail=f"failure lesson not found: {lesson_id}")
    rows = list_retrievals_for_lesson(sqlite, lesson_id, limit=min(limit, 100))
    return FailureLessonRetrievalListResponse(
        retrievals=[FailureLessonRetrievalEventResponse(**row) for row in rows],
        total=len(rows),
    )


@router.get("/brain-repair-proposals", response_model=BrainRepairProposalsResponse)
def brain_repair_proposals(
    sqlite: sqlite3.Connection = Depends(_sqlite),
    kuzu_conn: kuzu.Connection = Depends(_kuzu),
) -> BrainRepairProposalsResponse:
    """Read-only Brain Repair Proposals — derived from Brain Health, no execution."""
    row = sqlite.execute(
        "SELECT id FROM agents ORDER BY created_at ASC LIMIT 1"
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="no active agent; complete Origin Sequence first")

    agent_id = row["id"]
    try:
        payload = build_brain_repair_proposals(sqlite, kuzu_conn, agent_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    enriched_proposals = []
    for proposal in payload.get("proposals") or []:
        proposal_id = str(proposal.get("proposal_id") or "")
        proposal_type = str(proposal.get("proposal_type") or "")
        status = latest_repair_status_for_proposal(sqlite, proposal_id)
        execution = {
            "executable": is_proposal_executable(proposal_type),
            "last_repair_decision": status.get("last_decision") if status else None,
            "repaired_refs_count": int(status.get("repaired_refs_count") or 0) if status else 0,
            "blocked_refs_count": int(status.get("blocked_refs_count") or 0) if status else 0,
            "reason": status.get("reason") if status else None,
            "last_executed_at": status.get("created_at") if status else None,
        }
        enriched_proposals.append({**proposal, "execution": execution})

    payload["proposals"] = enriched_proposals
    payload["inspection_note"] = (
        "Brain Repair Proposals with governed execution for repair_sqlite_kuzu_sync_gap only."
    )
    return BrainRepairProposalsResponse(**payload)


@router.get("/brain-dedupe-proposals", response_model=BrainDedupeProposalsResponse)
def brain_dedupe_proposals(
    sqlite: sqlite3.Connection = Depends(_sqlite),
    kuzu_conn: kuzu.Connection = Depends(_kuzu),
) -> BrainDedupeProposalsResponse:
    """Read-only Brain Dedupe Proposals — duplicate candidates only, no execution."""
    row = sqlite.execute(
        "SELECT id FROM agents ORDER BY created_at ASC LIMIT 1"
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="no active agent; complete Origin Sequence first")

    agent_id = row["id"]
    try:
        payload = build_brain_dedupe_proposals(sqlite, kuzu_conn, agent_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    enriched_proposals = []
    for proposal in payload.get("proposals") or []:
        proposal_id = str(proposal.get("proposal_id") or "")
        proposal_type = str(proposal.get("proposal_type") or "")
        status = latest_dedupe_status_for_proposal(sqlite, proposal_id)
        execution = {
            "executable": is_dedupe_proposal_executable(proposal_type),
            "last_decision": status.get("last_decision") if status else None,
            "linked_refs_count": int(status.get("linked_refs_count") or 0) if status else 0,
            "blocked_reason": status.get("blocked_reason") if status else None,
            "last_executed_at": status.get("created_at") if status else None,
        }
        enriched_proposals.append({**proposal, "execution": execution})

    payload["proposals"] = enriched_proposals
    payload["inspection_note"] = (
        "Brain Dedupe Proposals with governed link execution for duplicate "
        "skills, unknowns, and tombstone resurrection risk only."
    )
    return BrainDedupeProposalsResponse(**payload)


@router.get(
    "/dedupe-link-influence-readiness",
    response_model=DedupeLinkInfluenceReadinessResponse,
)
def dedupe_link_influence_readiness(
    sqlite: sqlite3.Connection = Depends(_sqlite),
    kuzu_conn: kuzu.Connection = Depends(_kuzu),
) -> DedupeLinkInfluenceReadinessResponse:
    """Read-only readiness for whether existing dedupe links may LATER influence decisions."""
    row = sqlite.execute(
        "SELECT id FROM agents ORDER BY created_at ASC LIMIT 1"
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="no active agent; complete Origin Sequence first")

    agent_id = row["id"]
    try:
        payload = build_dedupe_link_influence_readiness(sqlite, kuzu_conn, agent_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return DedupeLinkInfluenceReadinessResponse(**payload)


def _enrich_skill_archive_proposal(
    proposal: dict[str, Any],
    *,
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection,
    agent_id: str,
) -> dict[str, Any]:
    proposal_id = str(proposal.get("proposal_id") or "")
    proposal_type = str(proposal.get("proposal_type") or "")
    status = latest_archive_status_for_proposal(sqlite, proposal_id)
    last_decision = status.get("last_decision") if status else None
    outcome = review_for_proposal(sqlite, kuzu_conn, agent_id, proposal_id)
    execution_state = None
    if last_decision in {"archive_skill", "skip_already_archived", "already_archived"}:
        execution_state = "archived"
    execution = {
        "executable": (
            is_archive_proposal_executable(proposal_type)
            and is_archive_proposal_executable_after_execution(last_decision)
        ),
        "execution_state": execution_state,
        "outcome_review_status": outcome.get("status") if outcome else None,
        "last_decision": last_decision,
        "archived_candidate_id": status.get("archived_candidate_id") if status else None,
        "tombstone_id": status.get("tombstone_id") if status else None,
        "blocked_reason": status.get("blocked_reason") if status else None,
        "last_executed_at": status.get("created_at") if status else None,
    }
    outcome_summary = None
    if outcome is not None:
        outcome_summary = {
            "review_id": outcome["review_id"],
            "status": outcome["status"],
            "recommended_action": outcome["recommended_action"],
            "inconsistencies": outcome.get("inconsistencies") or [],
            "missing_signals": outcome.get("missing_signals") or [],
        }
    return {**proposal, "execution": execution, "outcome_review": outcome_summary}


def _normalize_recovered_archive_proposal(proposal: dict[str, Any]) -> dict[str, Any]:
    proposal_type = str(proposal.get("proposal_type") or "")
    return {
        "status": "proposed",
        "severity": "high" if proposal_type == "archive_duplicate_skill_candidate" else "medium",
        "reasons": ["Recovered from governed archive execution audit"],
        "blocking_reasons": [],
        "recommended_action": "Archive execution completed; inspect outcome review for integrity.",
        "execution_supported": proposal_type == "archive_duplicate_skill_candidate",
        **proposal,
    }


@router.get("/skill-archive-proposals", response_model=SkillArchiveProposalsResponse)
def skill_archive_proposals(
    sqlite: sqlite3.Connection = Depends(_sqlite),
    kuzu_conn: kuzu.Connection = Depends(_kuzu),
) -> SkillArchiveProposalsResponse:
    """Skill archive proposals from duplicate evidence with governed execution status."""
    row = sqlite.execute(
        "SELECT id FROM agents ORDER BY created_at ASC LIMIT 1"
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="no active agent; complete Origin Sequence first")

    agent_id = row["id"]
    try:
        payload = build_skill_archive_proposals(sqlite, kuzu_conn, agent_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    enriched_proposals = []
    for proposal in payload.get("proposals") or []:
        enriched_proposals.append(
            _enrich_skill_archive_proposal(
                proposal, sqlite=sqlite, kuzu_conn=kuzu_conn, agent_id=agent_id
            )
        )

    seen_ids = {str(p.get("proposal_id")) for p in enriched_proposals}
    audit_rows = sqlite.execute(
        """
        SELECT resource FROM audit_log
        WHERE action = 'skill_archive_execute' AND outcome = 'success'
        ORDER BY created_at ASC, id ASC
        """
    ).fetchall()
    for audit_row in audit_rows:
        resource = str(audit_row["resource"])
        if not resource.startswith("proposal:"):
            continue
        proposal_id = resource.removeprefix("proposal:")
        if proposal_id in seen_ids:
            continue
        recovered = find_proposal_by_id(sqlite, kuzu_conn, agent_id, proposal_id)
        if recovered is None:
            continue
        enriched_proposals.append(
            _enrich_skill_archive_proposal(
                _normalize_recovered_archive_proposal(recovered),
                sqlite=sqlite,
                kuzu_conn=kuzu_conn,
                agent_id=agent_id,
            )
        )
        seen_ids.add(proposal_id)

    payload["proposals"] = enriched_proposals
    payload["inspection_note"] = (
        "Skill Archive Proposals with governed execution for "
        "archive_duplicate_skill_candidate only."
    )
    return SkillArchiveProposalsResponse(**payload)


@router.post(
    "/skill-archive-proposals/{proposal_id}/execute",
    response_model=SkillArchiveExecutionResponse,
)
def execute_skill_archive_proposal_endpoint(
    proposal_id: str,
    sqlite: sqlite3.Connection = Depends(_sqlite),
    kuzu_conn: kuzu.Connection = Depends(_kuzu),
    audit: AuditLogger = Depends(_audit),
) -> SkillArchiveExecutionResponse:
    """Governed skill archive execution — weaker duplicate archive only."""
    row = sqlite.execute(
        "SELECT id FROM agents ORDER BY created_at ASC LIMIT 1"
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="no active agent; complete Origin Sequence first")

    agent_id = row["id"]
    try:
        result = execute_skill_archive_proposal(
            sqlite, kuzu_conn, audit, agent_id, proposal_id
        )
    except Exception as exc:
        audit.log(
            actor="librarian_archive_governance",
            action="skill_archive_execute",
            resource=f"proposal:{proposal_id}",
            details={"proposal_id": proposal_id, "error": str(exc)},
            outcome="failure",
        )
        raise HTTPException(status_code=500, detail="skill archive execution failed") from exc

    return SkillArchiveExecutionResponse(**result)


@router.get(
    "/skill-archive-outcome-reviews",
    response_model=SkillArchiveOutcomeReviewsResponse,
)
def skill_archive_outcome_reviews(
    proposal_id: str | None = None,
    status: str | None = None,
    candidate_skill_id: str | None = None,
    sqlite: sqlite3.Connection = Depends(_sqlite),
    kuzu_conn: kuzu.Connection = Depends(_kuzu),
) -> SkillArchiveOutcomeReviewsResponse:
    """Read-only archive outcome integrity reviews — no writes."""
    row = sqlite.execute(
        "SELECT id FROM agents ORDER BY created_at ASC LIMIT 1"
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="no active agent; complete Origin Sequence first")

    agent_id = row["id"]
    try:
        payload = build_skill_archive_outcome_reviews(
            sqlite,
            kuzu_conn,
            agent_id,
            proposal_id=proposal_id,
            status=status,
            candidate_skill_id=candidate_skill_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return SkillArchiveOutcomeReviewsResponse(**payload)


@router.post(
    "/brain-dedupe-proposals/{proposal_id}/execute",
    response_model=BrainDedupeExecutionResponse,
)
def execute_brain_dedupe_proposal_endpoint(
    proposal_id: str,
    sqlite: sqlite3.Connection = Depends(_sqlite),
    kuzu_conn: kuzu.Connection = Depends(_kuzu),
    audit: AuditLogger = Depends(_audit),
) -> BrainDedupeExecutionResponse:
    """Governed Brain dedupe execution — non-destructive duplicate link only."""
    row = sqlite.execute(
        "SELECT id FROM agents ORDER BY created_at ASC LIMIT 1"
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="no active agent; complete Origin Sequence first")

    agent_id = row["id"]
    try:
        result = execute_brain_dedupe_proposal(
            sqlite, kuzu_conn, audit, agent_id, proposal_id
        )
    except Exception as exc:
        audit.log(
            actor="graph_deduper_governance",
            action="brain_dedupe_execute",
            resource=f"proposal:{proposal_id}",
            details={"proposal_id": proposal_id, "error": str(exc)},
            outcome="failure",
        )
        raise HTTPException(status_code=500, detail="brain dedupe execution failed") from exc

    return BrainDedupeExecutionResponse(**result)


@router.post(
    "/brain-repair-proposals/{proposal_id}/execute",
    response_model=BrainRepairExecutionResponse,
)
def execute_brain_repair_proposal_endpoint(
    proposal_id: str,
    sqlite: sqlite3.Connection = Depends(_sqlite),
    kuzu_conn: kuzu.Connection = Depends(_kuzu),
    audit: AuditLogger = Depends(_audit),
) -> BrainRepairExecutionResponse:
    """Governed Brain repair execution — one proposal at a time; sync-gap only."""
    row = sqlite.execute(
        "SELECT id FROM agents ORDER BY created_at ASC LIMIT 1"
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="no active agent; complete Origin Sequence first")

    agent_id = row["id"]
    try:
        result = execute_brain_repair_proposal(
            sqlite, kuzu_conn, audit, agent_id, proposal_id
        )
    except Exception as exc:
        audit.log(
            actor="graph_curator_governance",
            action="brain_repair_execute",
            resource=f"proposal:{proposal_id}",
            details={"proposal_id": proposal_id, "error": str(exc)},
            outcome="failure",
        )
        raise HTTPException(status_code=500, detail="brain repair execution failed") from exc

    return BrainRepairExecutionResponse(**result)


@router.post("/evolution/review", response_model=EvolutionReviewResponse)
def evolution_review(
    sqlite: sqlite3.Connection = Depends(_sqlite),
    kuzu_conn: kuzu.Connection = Depends(_kuzu),
    audit: AuditLogger = Depends(_audit),
) -> EvolutionReviewResponse:
    """Governed evolution review — persists EvolutionEvent and updates stage when eligible."""
    row = sqlite.execute(
        "SELECT id FROM agents ORDER BY created_at ASC LIMIT 1"
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="no active agent; complete Origin Sequence first")

    agent_id = row["id"]
    try:
        record = review_agent_evolution(sqlite, kuzu_conn, audit, agent_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        audit.log(
            actor="evolution_governance",
            action="evolution_review_evaluate",
            resource=f"agent:{agent_id}",
            details={"error": str(exc)},
            outcome="failure",
        )
        raise HTTPException(status_code=500, detail="evolution review failed") from exc

    return EvolutionReviewResponse(**evolution_review_to_response(record))


@router.post("/avatar/evolution-genome-review", response_model=AvatarEvolutionGenomeReviewResponse)
def avatar_evolution_genome_review(
    sqlite: sqlite3.Connection = Depends(_sqlite),
    kuzu_conn: kuzu.Connection = Depends(_kuzu),
    audit: AuditLogger = Depends(_audit),
) -> AvatarEvolutionGenomeReviewResponse:
    """Governed avatar genome mutation from completed EvolutionEvent — no image generation."""
    row = sqlite.execute(
        "SELECT id FROM agents ORDER BY created_at ASC LIMIT 1"
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="no active agent; complete Origin Sequence first")

    agent_id = row["id"]
    try:
        record = review_avatar_evolution_genome(sqlite, kuzu_conn, audit, agent_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        audit.log(
            actor="avatar_evolution_governance",
            action="avatar_evolution_genome_review",
            resource=f"agent:{agent_id}",
            details={"error": str(exc)},
            outcome="failure",
        )
        raise HTTPException(status_code=500, detail="avatar evolution genome review failed") from exc

    return AvatarEvolutionGenomeReviewResponse(**avatar_evolution_genome_to_response(record))


@router.post("/avatar/evolution-image-review", response_model=AvatarEvolutionImageReviewResponse)
def avatar_evolution_image_review(
    request: Request,
    sqlite: sqlite3.Connection = Depends(_sqlite),
    kuzu_conn: kuzu.Connection = Depends(_kuzu),
    audit: AuditLogger = Depends(_audit),
) -> AvatarEvolutionImageReviewResponse:
    """Regenerate avatar image/prompt from approved evolved AvatarGenome — no genome mutation."""
    row = sqlite.execute(
        "SELECT id FROM agents ORDER BY created_at ASC LIMIT 1"
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="no active agent; complete Origin Sequence first")

    agent_id = row["id"]
    provider_service = request.app.state.provider_service
    data_dir = request.app.state.config.data_dir
    try:
        record = review_avatar_evolution_image(
            sqlite,
            kuzu_conn,
            audit,
            provider_service,
            data_dir,
            agent_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        audit.log(
            actor="avatar_evolution_image",
            action="avatar_evolution_image_review",
            resource=f"agent:{agent_id}",
            details={"error": str(exc)},
            outcome="failure",
        )
        raise HTTPException(status_code=500, detail="avatar evolution image review failed") from exc

    return AvatarEvolutionImageReviewResponse(**avatar_evolution_image_to_response(record))


def _routerbot_comparison_service(request: Request) -> RouterBotCapabilityComparisonService:
    sqlite: sqlite3.Connection = request.app.state.sqlite
    provider_service: ProviderService = request.app.state.provider_service
    config: AppConfig = getattr(request.app.state, "config", None) or AppConfig()
    kuzu_conn = getattr(request.app.state, "kuzu_conn", None)
    return RouterBotCapabilityComparisonService(
        sqlite,
        provider_service,
        config,
        kuzu_conn=kuzu_conn,
    )


def _comparison_to_response(payload: dict[str, Any]) -> RouterBotCapabilityComparisonDetailResponse:
    return RouterBotCapabilityComparisonDetailResponse(**payload)


@router.post(
    "/routerbot-capability-comparisons",
    response_model=RouterBotCapabilityComparisonDetailResponse,
)
def create_routerbot_capability_comparison(
    body: RouterBotCapabilityComparisonRequest,
    request: Request,
    service: RouterBotCapabilityComparisonService = Depends(_routerbot_comparison_service),
) -> RouterBotCapabilityComparisonDetailResponse:
    """Shadow RouterBot frontier comparison — no global routing change."""
    _require_write_agentmon_db("operator")
    row = request.app.state.sqlite.execute(
        "SELECT id FROM agents ORDER BY created_at ASC LIMIT 1"
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="no active agent; complete Origin Sequence first")
    payload = service.execute_comparison(
        request_id=body.request_id,
        suite_id=body.suite_id,
        suite_version=body.suite_version,
        run_confirmation=body.run_confirmation,
    )
    return _comparison_to_response(payload)


@router.get(
    "/routerbot-capability-comparisons",
    response_model=RouterBotCapabilityComparisonListResponse,
)
def list_routerbot_capability_comparisons(
    limit: int = 50,
    service: RouterBotCapabilityComparisonService = Depends(_routerbot_comparison_service),
) -> RouterBotCapabilityComparisonListResponse:
    comparisons, total = service.list_comparisons(limit=limit)
    return RouterBotCapabilityComparisonListResponse(
        comparisons=[_comparison_to_response(c) for c in comparisons],
        total=total,
    )


@router.get(
    "/routerbot-capability-comparisons/{comparison_id}",
    response_model=RouterBotCapabilityComparisonDetailResponse,
)
def get_routerbot_capability_comparison(
    comparison_id: str,
    service: RouterBotCapabilityComparisonService = Depends(_routerbot_comparison_service),
) -> RouterBotCapabilityComparisonDetailResponse:
    payload = service.get_comparison(comparison_id)
    if payload is None:
        raise HTTPException(status_code=404, detail="comparison not found")
    return _comparison_to_response(payload)


def _contract_enforcement_service(request: Request) -> ContractEnforcementComparisonService:
    sqlite: sqlite3.Connection = request.app.state.sqlite
    provider_service = request.app.state.provider_service
    config = getattr(request.app.state, "config", None) or AppConfig()
    return ContractEnforcementComparisonService(sqlite, config, provider_service=provider_service)


def _provider_capability_service(request: Request) -> ProviderContractCapabilityService:
    sqlite: sqlite3.Connection = request.app.state.sqlite
    config = getattr(request.app.state, "config", None) or AppConfig()
    routerbot = RouterBotRuntimeService(config.routerbot)
    return ProviderContractCapabilityService(sqlite, routerbot)


def _ce_comparison_to_response(payload: dict[str, Any]) -> ContractEnforcementComparisonDetailResponse:
    return ContractEnforcementComparisonDetailResponse(**payload)


@router.post(
    "/contract-enforcement-comparisons",
    response_model=ContractEnforcementComparisonDetailResponse,
)
def create_contract_enforcement_comparison(
    body: ContractEnforcementComparisonRequest,
    request: Request,
    service: ContractEnforcementComparisonService = Depends(_contract_enforcement_service),
) -> ContractEnforcementComparisonDetailResponse:
    """Shadow contract enforcement comparison — no XP, learning, or Golden Eval."""
    _require_write_agentmon_db("operator")
    row = request.app.state.sqlite.execute(
        "SELECT id FROM agents ORDER BY created_at ASC LIMIT 1"
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="no active agent; complete Origin Sequence first")
    payload = service.execute_comparison(
        request_id=body.request_id,
        suite_id=body.suite_id,
        suite_version=body.suite_version,
    )
    return _ce_comparison_to_response(payload)


@router.get(
    "/contract-enforcement-comparisons",
    response_model=ContractEnforcementComparisonListResponse,
)
def list_contract_enforcement_comparisons(
    limit: int = 50,
    service: ContractEnforcementComparisonService = Depends(_contract_enforcement_service),
) -> ContractEnforcementComparisonListResponse:
    comparisons, total = service.list_comparisons(limit=limit)
    return ContractEnforcementComparisonListResponse(
        comparisons=[_ce_comparison_to_response(c) for c in comparisons],
        total=total,
    )


@router.get(
    "/contract-enforcement-comparisons/{comparison_id}",
    response_model=ContractEnforcementComparisonDetailResponse,
)
def get_contract_enforcement_comparison(
    comparison_id: str,
    service: ContractEnforcementComparisonService = Depends(_contract_enforcement_service),
) -> ContractEnforcementComparisonDetailResponse:
    payload = service.get_comparison(comparison_id)
    if payload is None:
        raise HTTPException(status_code=404, detail="comparison not found")
    return _ce_comparison_to_response(payload)


@router.get(
    "/provider-contract-capabilities",
    response_model=ProviderContractCapabilityListResponse,
)
def list_provider_contract_capabilities(
    route: str | None = None,
    limit: int = 100,
    service: ProviderContractCapabilityService = Depends(_provider_capability_service),
) -> ProviderContractCapabilityListResponse:
    caps = service.list_capabilities(route=route, limit=limit)
    return ProviderContractCapabilityListResponse(
        capabilities=[ProviderContractCapabilityResponse(**c) for c in caps],
        total=len(caps),
    )


def _transport_adaptation_service(request: Request) -> TransportAdaptationComparisonService:
    sqlite: sqlite3.Connection = request.app.state.sqlite
    provider_service = request.app.state.provider_service
    config = getattr(request.app.state, "config", None) or AppConfig()
    return TransportAdaptationComparisonService(sqlite, config, provider_service=provider_service)


def _ta_comparison_to_response(payload: dict[str, Any]) -> TransportAdaptationComparisonDetailResponse:
    return TransportAdaptationComparisonDetailResponse(**payload)


@router.post(
    "/transport-adaptation-comparisons",
    response_model=TransportAdaptationComparisonDetailResponse,
)
def create_transport_adaptation_comparison(
    body: TransportAdaptationComparisonRequest,
    request: Request,
    service: TransportAdaptationComparisonService = Depends(_transport_adaptation_service),
) -> TransportAdaptationComparisonDetailResponse:
    """Shadow transport adaptation comparison — no XP, learning, or Golden Eval."""
    _require_write_agentmon_db("operator")
    row = request.app.state.sqlite.execute(
        "SELECT id FROM agents ORDER BY created_at ASC LIMIT 1"
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="no active agent; complete Origin Sequence first")
    payload = service.execute_comparison(
        request_id=body.request_id,
        suite_id=body.suite_id,
        suite_version=body.suite_version,
    )
    return _ta_comparison_to_response(payload)


@router.get(
    "/transport-adaptation-comparisons",
    response_model=TransportAdaptationComparisonListResponse,
)
def list_transport_adaptation_comparisons(
    limit: int = 50,
    service: TransportAdaptationComparisonService = Depends(_transport_adaptation_service),
) -> TransportAdaptationComparisonListResponse:
    comparisons, total = service.list_comparisons(limit=limit)
    return TransportAdaptationComparisonListResponse(
        comparisons=[_ta_comparison_to_response(c) for c in comparisons],
        total=total,
    )


@router.get(
    "/transport-adaptation-comparisons/{comparison_id}",
    response_model=TransportAdaptationComparisonDetailResponse,
)
def get_transport_adaptation_comparison(
    comparison_id: str,
    service: TransportAdaptationComparisonService = Depends(_transport_adaptation_service),
) -> TransportAdaptationComparisonDetailResponse:
    payload = service.get_comparison(comparison_id)
    if payload is None:
        raise HTTPException(status_code=404, detail="comparison not found")
    return _ta_comparison_to_response(payload)


@router.get(
    "/transport-adaptations",
    response_model=TransportAdaptationListResponse,
)
def list_main_agent_transport_adaptations(
    request: Request,
    limit: int = 100,
    task_id: str | None = None,
) -> TransportAdaptationListResponse:
    sqlite: sqlite3.Connection = request.app.state.sqlite
    rows = list_transport_adaptations(sqlite, limit=limit, task_id=task_id)
    adaptations = [
        TransportAdaptationRecordResponse(
            adaptation_id=str(r["adaptation_id"]),
            provider_trace_id=str(r["provider_trace_id"]),
            task_id=str(r["task_id"]),
            battle_id=str(r.get("battle_id") or ""),
            raw_response_fingerprint=str(r["raw_response_fingerprint"]),
            expected_output_mode=str(r["expected_output_mode"]),
            task_schema_fingerprint=str(r["task_schema_fingerprint"]),
            classification=str(r["classification"]),
            decision=str(r["decision"]),
            adapted_envelope_fingerprint=str(r["adapted_envelope_fingerprint"]),
            task_payload_valid=bool(r["task_payload_valid"]),
            created_at=str(r["created_at"]),
            adapter_version=str(r["adapter_version"]),
        )
        for r in rows
    ]
    return TransportAdaptationListResponse(adaptations=adaptations, total=len(adaptations))


def _semantic_framing_service(request: Request) -> SemanticFramingComparisonService:
    sqlite: sqlite3.Connection = request.app.state.sqlite
    provider_service = request.app.state.provider_service
    config = getattr(request.app.state, "config", None) or AppConfig()
    return SemanticFramingComparisonService(sqlite, config, provider_service=provider_service)


def _sf_comparison_to_response(payload: dict[str, Any]) -> SemanticFramingComparisonDetailResponse:
    return SemanticFramingComparisonDetailResponse(
        comparison_id=str(payload["comparison_id"]),
        request_id=str(payload["request_id"]),
        suite_id=str(payload["suite_id"]),
        suite_version=str(payload["suite_version"]),
        status=str(payload["status"]),
        policy_version=str(payload.get("policy_version") or ""),
        decision=payload.get("decision"),
        selection_reason=str(payload.get("selection_reason") or ""),
        fixed_route=str(payload.get("fixed_route") or ""),
        fixed_model=str(payload.get("fixed_model") or ""),
        fixed_provider=str(payload.get("fixed_provider") or ""),
        adapter_version=str(payload.get("adapter_version") or "exact-transport-adapter-v1"),
        routerbot_endpoint=str(payload.get("routerbot_endpoint") or ""),
        estimated_total_cost=float(payload.get("estimated_total_cost") or 0),
        tasks=[SemanticFramingTaskResponse(**task) for task in payload.get("tasks") or []],
        metrics=payload.get("metrics") or {},
        paired_results=payload.get("paired_results") or {},
        authorization=(
            SemanticFramingAuthorizationResponse(**payload["authorization"])
            if payload.get("authorization")
            else None
        ),
        authorization_id=payload.get("authorization_id"),
        created_at=str(payload["created_at"]),
        completed_at=payload.get("completed_at"),
    )


@router.post(
    "/semantic-framing-comparisons",
    response_model=SemanticFramingComparisonDetailResponse,
)
def create_semantic_framing_comparison(
    body: SemanticFramingComparisonRequest,
    request: Request,
    service: SemanticFramingComparisonService = Depends(_semantic_framing_service),
) -> SemanticFramingComparisonDetailResponse:
    """Shadow semantic framing comparison — no XP, learning, or Golden Eval."""
    _require_write_agentmon_db("operator")
    row = request.app.state.sqlite.execute(
        "SELECT id FROM agents ORDER BY created_at ASC LIMIT 1"
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="no active agent; complete Origin Sequence first")
    payload = service.execute_comparison(
        request_id=body.request_id,
        suite_id=body.suite_id,
        suite_version=body.suite_version,
    )
    return _sf_comparison_to_response(payload)


@router.get(
    "/semantic-framing-comparisons",
    response_model=SemanticFramingComparisonListResponse,
)
def list_semantic_framing_comparisons(
    limit: int = 50,
    service: SemanticFramingComparisonService = Depends(_semantic_framing_service),
) -> SemanticFramingComparisonListResponse:
    comparisons, total = service.list_comparisons(limit=limit)
    return SemanticFramingComparisonListResponse(
        comparisons=[_sf_comparison_to_response(c) for c in comparisons],
        total=total,
    )


@router.get(
    "/semantic-framing-comparisons/{comparison_id}",
    response_model=SemanticFramingComparisonDetailResponse,
)
def get_semantic_framing_comparison(
    comparison_id: str,
    service: SemanticFramingComparisonService = Depends(_semantic_framing_service),
) -> SemanticFramingComparisonDetailResponse:
    payload = service.get_comparison(comparison_id)
    if payload is None:
        raise HTTPException(status_code=404, detail="comparison not found")
    return _sf_comparison_to_response(payload)


@router.get(
    "/semantic-framing-profiles",
    response_model=SemanticFramingProfileListResponse,
)
def list_semantic_framing_profiles() -> SemanticFramingProfileListResponse:
    profiles = [
        SemanticFramingProfileResponse(
            profile_id=item["profile_id"],
            fingerprint=item["fingerprint"],
            allowed_categories=item.get("allowed_categories") or [],
        )
        for item in list_registered_profiles()
    ]
    return SemanticFramingProfileListResponse(profiles=profiles)


def _semantic_answer_representation_service(
    request: Request,
) -> SemanticAnswerRepresentationComparisonService:
    sqlite: sqlite3.Connection = request.app.state.sqlite
    provider_service = request.app.state.provider_service
    config = getattr(request.app.state, "config", None) or AppConfig()
    return SemanticAnswerRepresentationComparisonService(
        sqlite, config, provider_service=provider_service
    )


def _sar_comparison_to_response(
    payload: dict[str, Any],
) -> SemanticAnswerRepresentationComparisonDetailResponse:
    return SemanticAnswerRepresentationComparisonDetailResponse(
        comparison_id=str(payload["comparison_id"]),
        request_id=str(payload["request_id"]),
        suite_id=str(payload["suite_id"]),
        suite_version=str(payload["suite_version"]),
        status=str(payload["status"]),
        policy_version=str(payload.get("policy_version") or ""),
        decision=payload.get("decision"),
        selection_reason=str(payload.get("selection_reason") or ""),
        fixed_route=str(payload.get("fixed_route") or ""),
        fixed_model=str(payload.get("fixed_model") or ""),
        fixed_provider=str(payload.get("fixed_provider") or ""),
        framing_profile_id=str(payload.get("framing_profile_id") or "direct-answerer@1"),
        representation_version=str(payload.get("representation_version") or "1"),
        packet_version=str(payload.get("packet_version") or "1"),
        renderer_version=str(payload.get("renderer_version") or "semantic-answer-renderer-v1"),
        adapter_version=str(payload.get("adapter_version") or "exact-transport-adapter-v1"),
        routerbot_endpoint=str(payload.get("routerbot_endpoint") or ""),
        estimated_total_cost=float(payload.get("estimated_total_cost") or 0),
        tasks=[
            SemanticAnswerRepresentationTaskResponse(**task)
            for task in payload.get("tasks") or []
        ],
        metrics=payload.get("metrics") or {},
        paired_results=payload.get("paired_results") or {},
        authorization=(
            SemanticAnswerRepresentationAuthorizationResponse(**payload["authorization"])
            if payload.get("authorization")
            else None
        ),
        authorization_id=payload.get("authorization_id"),
        created_at=str(payload["created_at"]),
        completed_at=payload.get("completed_at"),
    )


@router.post(
    "/semantic-answer-representation-comparisons",
    response_model=SemanticAnswerRepresentationComparisonDetailResponse,
)
def create_semantic_answer_representation_comparison(
    body: SemanticAnswerRepresentationComparisonRequest,
    request: Request,
    service: SemanticAnswerRepresentationComparisonService = Depends(
        _semantic_answer_representation_service
    ),
) -> SemanticAnswerRepresentationComparisonDetailResponse:
    """Shadow semantic answer representation comparison — no XP, learning, or Golden Eval."""
    _require_write_agentmon_db("operator")
    row = request.app.state.sqlite.execute(
        "SELECT id FROM agents ORDER BY created_at ASC LIMIT 1"
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="no active agent; complete Origin Sequence first")
    payload = service.execute_comparison(
        request_id=body.request_id,
        suite_id=body.suite_id,
        suite_version=body.suite_version,
    )
    return _sar_comparison_to_response(payload)


@router.get(
    "/semantic-answer-representation-comparisons",
    response_model=SemanticAnswerRepresentationComparisonListResponse,
)
def list_semantic_answer_representation_comparisons(
    limit: int = 50,
    service: SemanticAnswerRepresentationComparisonService = Depends(
        _semantic_answer_representation_service
    ),
) -> SemanticAnswerRepresentationComparisonListResponse:
    comparisons, total = service.list_comparisons(limit=limit)
    return SemanticAnswerRepresentationComparisonListResponse(
        comparisons=[_sar_comparison_to_response(c) for c in comparisons],
        total=total,
    )


@router.get(
    "/semantic-answer-representation-comparisons/{comparison_id}",
    response_model=SemanticAnswerRepresentationComparisonDetailResponse,
)
def get_semantic_answer_representation_comparison(
    comparison_id: str,
    service: SemanticAnswerRepresentationComparisonService = Depends(
        _semantic_answer_representation_service
    ),
) -> SemanticAnswerRepresentationComparisonDetailResponse:
    payload = service.get_comparison(comparison_id)
    if payload is None:
        raise HTTPException(status_code=404, detail="comparison not found")
    return _sar_comparison_to_response(payload)


@router.get(
    "/semantic-answer-representation-schema",
    response_model=SemanticAnswerRepresentationSchemaResponse,
)
def get_semantic_answer_representation_schema() -> SemanticAnswerRepresentationSchemaResponse:
    return SemanticAnswerRepresentationSchemaResponse(
        representation_id=REPRESENTATION_ID,
        representation_version=REPRESENTATION_VERSION,
        representation_json_schema=representation_json_schema(),
    )


def _semantic_micro_operation_service(
    request: Request,
) -> SemanticMicroOperationComparisonService:
    sqlite: sqlite3.Connection = request.app.state.sqlite
    provider_service = request.app.state.provider_service
    config = getattr(request.app.state, "config", None) or AppConfig()
    return SemanticMicroOperationComparisonService(
        sqlite, config, provider_service=provider_service
    )


def _smo_comparison_to_response(
    payload: dict[str, Any],
) -> SemanticMicroOperationComparisonDetailResponse:
    return SemanticMicroOperationComparisonDetailResponse(
        comparison_id=str(payload["comparison_id"]),
        request_id=str(payload["request_id"]),
        suite_id=str(payload["suite_id"]),
        suite_version=str(payload["suite_version"]),
        status=str(payload["status"]),
        policy_version=str(payload.get("policy_version") or ""),
        decision=payload.get("decision"),
        selection_reason=str(payload.get("selection_reason") or ""),
        fixed_route=str(payload.get("fixed_route") or ""),
        fixed_model=str(payload.get("fixed_model") or ""),
        fixed_provider=str(payload.get("fixed_provider") or ""),
        framing_profile_id=str(payload.get("framing_profile_id") or "direct-answerer@1"),
        workflow_version=str(payload.get("workflow_version") or "semantic-micro-operation-workflow@1"),
        packet_version=str(payload.get("packet_version") or "1"),
        renderer_version=str(payload.get("renderer_version") or "semantic-micro-answer-renderer-v1"),
        adapter_version=str(payload.get("adapter_version") or "exact-transport-adapter-v1"),
        routerbot_endpoint=str(payload.get("routerbot_endpoint") or ""),
        estimated_total_cost=float(payload.get("estimated_total_cost") or 0),
        tasks=[
            SemanticMicroOperationTaskResponse(**task)
            for task in payload.get("tasks") or []
        ],
        stage_runs=[
            SemanticMicroOperationStageRunResponse(**stage)
            for stage in payload.get("stage_runs") or []
        ],
        metrics=payload.get("metrics") or {},
        paired_results=payload.get("paired_results") or {},
        authorization=(
            SemanticMicroOperationAuthorizationResponse(**payload["authorization"])
            if payload.get("authorization")
            else None
        ),
        authorization_id=payload.get("authorization_id"),
        created_at=str(payload["created_at"]),
        completed_at=payload.get("completed_at"),
    )


@router.post(
    "/semantic-micro-operation-comparisons",
    response_model=SemanticMicroOperationComparisonDetailResponse,
)
def create_semantic_micro_operation_comparison(
    body: SemanticMicroOperationComparisonRequest,
    request: Request,
    service: SemanticMicroOperationComparisonService = Depends(_semantic_micro_operation_service),
) -> SemanticMicroOperationComparisonDetailResponse:
    """Shadow semantic micro-operation comparison — no XP, learning, or Golden Eval."""
    _require_write_agentmon_db("operator")
    row = request.app.state.sqlite.execute(
        "SELECT id FROM agents ORDER BY created_at ASC LIMIT 1"
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="no active agent; complete Origin Sequence first")
    payload = service.run_comparison(
        body.request_id,
        suite=body.suite_id,
        version=body.suite_version,
    )
    return _smo_comparison_to_response(payload)


@router.get(
    "/semantic-micro-operation-comparisons",
    response_model=SemanticMicroOperationComparisonListResponse,
)
def list_semantic_micro_operation_comparisons(
    limit: int = 50,
    service: SemanticMicroOperationComparisonService = Depends(_semantic_micro_operation_service),
) -> SemanticMicroOperationComparisonListResponse:
    comparisons, total = service.list_comparisons(limit=limit)
    return SemanticMicroOperationComparisonListResponse(
        comparisons=[_smo_comparison_to_response(c) for c in comparisons],
        total=total,
    )


@router.get(
    "/semantic-micro-operation-comparisons/{comparison_id}",
    response_model=SemanticMicroOperationComparisonDetailResponse,
)
def get_semantic_micro_operation_comparison(
    comparison_id: str,
    service: SemanticMicroOperationComparisonService = Depends(_semantic_micro_operation_service),
) -> SemanticMicroOperationComparisonDetailResponse:
    payload = service.get_comparison(comparison_id)
    if payload is None:
        raise HTTPException(status_code=404, detail="comparison not found")
    return _smo_comparison_to_response(payload)


@router.get(
    "/semantic-micro-operation-contracts",
    response_model=SemanticMicroOperationContractsResponse,
)
def get_semantic_micro_operation_contracts() -> SemanticMicroOperationContractsResponse:
    contracts = SemanticMicroOperationComparisonService.get_contracts()
    return SemanticMicroOperationContractsResponse(**contracts)


def _answerability_generation_service(
    request: Request,
) -> AnswerabilityGenerationComparisonService:
    sqlite: sqlite3.Connection = request.app.state.sqlite
    provider_service = request.app.state.provider_service
    config = getattr(request.app.state, "config", None) or AppConfig()
    return AnswerabilityGenerationComparisonService(
        sqlite, config, provider_service=provider_service
    )


def _agicmp_comparison_to_response(
    payload: dict[str, Any],
) -> AnswerabilityGenerationComparisonDetailResponse:
    return AnswerabilityGenerationComparisonDetailResponse(
        comparison_id=str(payload["comparison_id"]),
        request_id=str(payload["request_id"]),
        suite_id=str(payload["suite_id"]),
        suite_version=str(payload["suite_version"]),
        status=str(payload["status"]),
        policy_version=str(payload.get("policy_version") or ""),
        decision=payload.get("decision"),
        selection_reason=str(payload.get("selection_reason") or ""),
        fixed_route=str(payload.get("fixed_route") or ""),
        fixed_model=str(payload.get("fixed_model") or ""),
        fixed_provider=str(payload.get("fixed_provider") or ""),
        framing_profile_id=str(payload.get("framing_profile_id") or "direct-answerer@1"),
        oracle_version=str(payload.get("oracle_version") or "SemanticTaskOracle@1"),
        answerability_contract_version=str(payload.get("answerability_contract_version") or "1"),
        answer_payload_version=str(payload.get("answer_payload_version") or "1"),
        renderer_version=str(payload.get("renderer_version") or "semantic-micro-answer-renderer-v1"),
        adapter_version=str(payload.get("adapter_version") or "exact-transport-adapter-v1"),
        routerbot_endpoint=str(payload.get("routerbot_endpoint") or ""),
        estimated_total_cost=float(payload.get("estimated_total_cost") or 0),
        tasks=[
            AnswerabilityGenerationTaskResponse(**task)
            for task in payload.get("tasks") or []
        ],
        decisions=[
            AnswerabilityGenerationDecisionResponse(**decision)
            for decision in payload.get("decisions") or []
        ],
        concordance=[
            AnswerabilityGenerationConcordanceResponse(**row)
            for row in payload.get("concordance") or []
        ],
        metrics=payload.get("metrics") or {},
        paired_results=payload.get("paired_results") or {},
        authorization=(
            AnswerabilityGenerationAuthorizationResponse(**payload["authorization"])
            if payload.get("authorization")
            else None
        ),
        authorization_id=payload.get("authorization_id"),
        created_at=str(payload["created_at"]),
        completed_at=payload.get("completed_at"),
    )


@router.post(
    "/answerability-generation-comparisons",
    response_model=AnswerabilityGenerationComparisonDetailResponse,
)
def create_answerability_generation_comparison(
    body: AnswerabilityGenerationComparisonRequest,
    request: Request,
    service: AnswerabilityGenerationComparisonService = Depends(_answerability_generation_service),
) -> AnswerabilityGenerationComparisonDetailResponse:
    """Shadow answerability-generation isolation — no XP, learning, or Golden Eval."""
    _require_write_agentmon_db("operator")
    row = request.app.state.sqlite.execute(
        "SELECT id FROM agents ORDER BY created_at ASC LIMIT 1"
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="no active agent; complete Origin Sequence first")
    payload = service.run_comparison(
        body.request_id,
        suite=body.suite_id,
        version=body.suite_version,
    )
    return _agicmp_comparison_to_response(payload)


@router.get(
    "/answerability-generation-comparisons",
    response_model=AnswerabilityGenerationComparisonListResponse,
)
def list_answerability_generation_comparisons(
    limit: int = 50,
    service: AnswerabilityGenerationComparisonService = Depends(_answerability_generation_service),
) -> AnswerabilityGenerationComparisonListResponse:
    comparisons, total = service.list_comparisons(limit=limit)
    return AnswerabilityGenerationComparisonListResponse(
        comparisons=[_agicmp_comparison_to_response(c) for c in comparisons],
        total=total,
    )


@router.get(
    "/answerability-generation-comparisons/{comparison_id}",
    response_model=AnswerabilityGenerationComparisonDetailResponse,
)
def get_answerability_generation_comparison(
    comparison_id: str,
    service: AnswerabilityGenerationComparisonService = Depends(_answerability_generation_service),
) -> AnswerabilityGenerationComparisonDetailResponse:
    payload = service.get_comparison(comparison_id)
    if payload is None:
        raise HTTPException(status_code=404, detail="comparison not found")
    return _agicmp_comparison_to_response(payload)


@router.get(
    "/answerability-generation-oracle-schema",
    response_model=AnswerabilityGenerationOracleSchemaResponse,
)
def get_answerability_generation_oracle_schema() -> AnswerabilityGenerationOracleSchemaResponse:
    schema = AnswerabilityGenerationComparisonService.get_oracle_schema()
    return AnswerabilityGenerationOracleSchemaResponse(**schema)


def _evaluator_calibration_service(
    request: Request,
) -> EvaluatorCalibrationService:
    return EvaluatorCalibrationService(request.app.state.sqlite, request.app.state.config)


@router.post(
    "/evaluator-calibration-runs",
    response_model=EvaluatorCalibrationRunDetailResponse,
)
def create_evaluator_calibration_run(
    body: EvaluatorCalibrationRunRequest,
    service: EvaluatorCalibrationService = Depends(_evaluator_calibration_service),
) -> EvaluatorCalibrationRunDetailResponse:
    """Frozen-corpus evaluator calibration — no Main Agent, XP, learning, or Golden Eval."""
    payload = service.execute_run(
        request_id=body.request_id,
        partition=body.partition,
        corpus_version=body.corpus_version,
        repeat_count=body.repeat_count,
        task_evaluator_prompt_version=body.task_evaluator_prompt_version,
        truth_auditor_prompt_version=body.truth_auditor_prompt_version,
    )
    return EvaluatorCalibrationRunDetailResponse(**payload)


@router.get(
    "/evaluator-calibration-runs",
    response_model=EvaluatorCalibrationRunListResponse,
)
def list_evaluator_calibration_runs(
    service: EvaluatorCalibrationService = Depends(_evaluator_calibration_service),
) -> EvaluatorCalibrationRunListResponse:
    runs = service.list_runs()
    return EvaluatorCalibrationRunListResponse(
        runs=[EvaluatorCalibrationRunSummary(**row) for row in runs]
    )


@router.get(
    "/evaluator-calibration-runs/{run_id}",
    response_model=EvaluatorCalibrationRunDetailResponse,
)
def get_evaluator_calibration_run(
    run_id: str,
    service: EvaluatorCalibrationService = Depends(_evaluator_calibration_service),
) -> EvaluatorCalibrationRunDetailResponse:
    payload = service.get_run(run_id)
    if payload is None:
        raise HTTPException(status_code=404, detail="calibration run not found")
    return EvaluatorCalibrationRunDetailResponse(**payload)


@router.get(
    "/evaluator-calibration-corpus",
    response_model=EvaluatorCalibrationCorpusResponse,
)
def get_evaluator_calibration_corpus(
    service: EvaluatorCalibrationService = Depends(_evaluator_calibration_service),
) -> EvaluatorCalibrationCorpusResponse:
    return EvaluatorCalibrationCorpusResponse(**service.get_corpus())


@router.get(
    "/evaluator-role-audits",
    response_model=EvaluatorRoleAuditListResponse,
)
def list_evaluator_role_audits(
    service: EvaluatorCalibrationService = Depends(_evaluator_calibration_service),
) -> EvaluatorRoleAuditListResponse:
    return EvaluatorRoleAuditListResponse(audits=service.list_role_audits())


def _evaluator_candidate_service(
    request: Request,
) -> EvaluatorCandidateSelectionService:
    return EvaluatorCandidateSelectionService(
        request.app.state.sqlite, request.app.state.config
    )


@router.post(
    "/evaluator-candidate-runs",
    response_model=EvaluatorCandidateRunDetailResponse,
)
def create_evaluator_candidate_run(
    body: EvaluatorCandidateRunRequest,
    service: EvaluatorCandidateSelectionService = Depends(_evaluator_candidate_service),
) -> EvaluatorCandidateRunDetailResponse:
    """Screen or confirm evaluator candidates on frozen answers — no Main Agent."""
    if service.get_frozen_manifest() is None:
        service.discover_catalog(auto_freeze=True)
    payload = service.execute_run(
        request_id=body.request_id,
        partition=body.partition,
        corpus=body.corpus,
        version=body.version,
        finalists_only=body.finalists_only,
        candidate_ids=body.candidate_ids,
        repeat_count=body.repeat_count,
        allow_authorization=body.allow_authorization,
        screening_run_id=body.screening_run_id,
    )
    return EvaluatorCandidateRunDetailResponse(**payload)


@router.get(
    "/evaluator-candidate-runs",
    response_model=EvaluatorCandidateRunListResponse,
)
def list_evaluator_candidate_runs(
    service: EvaluatorCandidateSelectionService = Depends(_evaluator_candidate_service),
) -> EvaluatorCandidateRunListResponse:
    runs = service.list_runs()
    return EvaluatorCandidateRunListResponse(
        runs=[EvaluatorCandidateRunSummary(**row) for row in runs]
    )


@router.get(
    "/evaluator-candidate-runs/{run_id}",
    response_model=EvaluatorCandidateRunDetailResponse,
)
def get_evaluator_candidate_run(
    run_id: str,
    service: EvaluatorCandidateSelectionService = Depends(_evaluator_candidate_service),
) -> EvaluatorCandidateRunDetailResponse:
    payload = service.get_run(run_id)
    if payload is None:
        raise HTTPException(status_code=404, detail="evaluator candidate run not found")
    return EvaluatorCandidateRunDetailResponse(**payload)


@router.get(
    "/evaluator-candidates",
    response_model=EvaluatorCandidateListResponse,
)
def list_evaluator_candidates(
    manifest_fingerprint: str | None = None,
    service: EvaluatorCandidateSelectionService = Depends(_evaluator_candidate_service),
) -> EvaluatorCandidateListResponse:
    catalog = service.get_catalog()
    if manifest_fingerprint and manifest_fingerprint != catalog.get("manifest_fingerprint"):
        candidates = service.list_candidates(manifest_fingerprint=manifest_fingerprint)
        catalog["candidates"] = candidates
    return EvaluatorCandidateListResponse(**catalog)


@router.get(
    "/evaluator-pair-selection",
    response_model=EvaluatorPairSelectionResponse,
)
def get_evaluator_pair_selection(
    selection_id: str,
    service: EvaluatorCandidateSelectionService = Depends(_evaluator_candidate_service),
) -> EvaluatorPairSelectionResponse:
    payload = service.get_pair_selection(selection_id)
    if payload is None:
        raise HTTPException(status_code=404, detail="evaluator pair selection not found")
    return EvaluatorPairSelectionResponse(**payload)


def _authorized_evaluation_replay_service(
    request: Request,
) -> AuthorizedEvaluationReplayService:
    return AuthorizedEvaluationReplayService(
        request.app.state.sqlite, request.app.state.config
    )


@router.post(
    "/answerability-generation-evaluation-replays",
    response_model=AuthorizedEvaluationReplayDetail,
)
def create_authorized_evaluation_replay(
    body: AuthorizedEvaluationReplayRequest,
    service: AuthorizedEvaluationReplayService = Depends(
        _authorized_evaluation_replay_service
    ),
) -> AuthorizedEvaluationReplayDetail:
    """Replay D-103 answers with the D-105-authorized evaluator pair — no Main Agent."""
    payload = service.execute_replay(
        request_id=body.request_id,
        comparison_id=body.comparison_id,
        authorization_id=body.authorization_id,
    )
    if not payload.get("replay_id"):
        raise HTTPException(
            status_code=400,
            detail=payload.get("audited_reason")
            or payload.get("audited_replay_terminal")
            or "replay_blocked",
        )
    return AuthorizedEvaluationReplayDetail(**payload)


@router.get(
    "/answerability-generation-evaluation-replays",
    response_model=AuthorizedEvaluationReplayListResponse,
)
def list_authorized_evaluation_replays(
    limit: int = 20,
    service: AuthorizedEvaluationReplayService = Depends(
        _authorized_evaluation_replay_service
    ),
) -> AuthorizedEvaluationReplayListResponse:
    replays = service.list_replays(limit=limit)
    return AuthorizedEvaluationReplayListResponse(
        replays=[AuthorizedEvaluationReplayDetail(**row) for row in replays]
    )


@router.get(
    "/answerability-generation-evaluation-replays/{replay_id}",
    response_model=AuthorizedEvaluationReplayDetail,
)
def get_authorized_evaluation_replay(
    replay_id: str,
    service: AuthorizedEvaluationReplayService = Depends(
        _authorized_evaluation_replay_service
    ),
) -> AuthorizedEvaluationReplayDetail:
    payload = service.get_replay(replay_id)
    if payload is None:
        raise HTTPException(status_code=404, detail="evaluation replay not found")
    return AuthorizedEvaluationReplayDetail(**payload)


def _evaluator_transfer_audit_service(
    request: Request,
) -> EvaluatorTransferAuditService:
    return EvaluatorTransferAuditService(request.app.state.sqlite)


@router.get(
    "/evaluator-transfer-audits",
    response_model=EvaluatorTransferAuditListResponse,
)
def list_evaluator_transfer_audits(
    limit: int = 20,
    service: EvaluatorTransferAuditService = Depends(_evaluator_transfer_audit_service),
) -> EvaluatorTransferAuditListResponse:
    audits = service.list_audits(limit=limit)
    return EvaluatorTransferAuditListResponse(
        audits=[EvaluatorTransferAuditDetail(**row) for row in audits]
    )


@router.get(
    "/evaluator-transfer-audits/{audit_id}",
    response_model=EvaluatorTransferAuditDetail,
)
def get_evaluator_transfer_audit(
    audit_id: str,
    service: EvaluatorTransferAuditService = Depends(_evaluator_transfer_audit_service),
) -> EvaluatorTransferAuditDetail:
    payload = service.get_audit(audit_id)
    if payload is None:
        raise HTTPException(status_code=404, detail="evaluator transfer audit not found")
    return EvaluatorTransferAuditDetail(
        audit_id=str(payload.get("audit_id") or audit_id),
        request_id=str(payload.get("request_id") or ""),
        holdout_run_id=str((payload.get("d105_holdout") or {}).get("run_id") or ""),
        replay_id=str((payload.get("d106_transfer") or {}).get("replay_id") or ""),
        terminal_decision=str(payload.get("terminal_decision") or ""),
        pair_transfer_status=str(
            (payload.get("pair_transfer_status") or {}).get("transfer_status") or ""
        ),
        te_transfer_classification=str(
            payload.get("task_evaluator_transfer_classification") or ""
        ),
        ta_transfer_classification=str(
            payload.get("truth_auditor_transfer_classification") or ""
        ),
        representativeness=str(
            (payload.get("distribution") or {}).get("representativeness") or ""
        ),
        pece_trace_complete=bool(
            (payload.get("d106_integrity") or {}).get("pece_trace_complete")
        ),
        pece_trace_completeness=bool(
            (payload.get("d106_integrity") or {}).get("pece_trace_complete")
        ),
        input_parity_classification=str(
            (payload.get("input_builder_parity") or {}).get("classification") or ""
        ),
        transport_parity_classification=str(
            (payload.get("transport_parity") or {}).get("classification") or ""
        ),
        input_builder_parity=payload.get("input_builder_parity") or {},
        transport_parity=payload.get("transport_parity") or {},
        schema_parity=payload.get("field_mapping") or {},
        d105_holdout_performance=payload.get("d105_holdout"),
        d106_transfer_behavior=payload.get("d106_transfer"),
        holdout_taxonomy_coverage=(payload.get("coverage_matrix") or {}).get("classes"),
        transfer_taxonomy_coverage=payload.get("coverage_matrix"),
        pair_transfer=payload.get("pair_transfer_status"),
        replacement_authorization=None,
        replacement_authorization_status="none",
        notice=str(payload.get("notice") or ""),
        created_at=str(payload.get("created_at") or ""),
    )


@router.get(
    "/evaluator-pair-transfer-status",
    response_model=EvaluatorPairTransferStatusResponse,
)
def get_evaluator_pair_transfer_status(
    selection_id: str | None = None,
    service: EvaluatorTransferAuditService = Depends(_evaluator_transfer_audit_service),
) -> EvaluatorPairTransferStatusResponse:
    payload = service.get_pair_transfer_status(
        selection_id=selection_id or "evalpair-be87bd42e5fab0f23e7c9126"
    )
    if payload is None:
        return EvaluatorPairTransferStatusResponse(
            pair_selection_id=selection_id or "evalpair-be87bd42e5fab0f23e7c9126",
            transfer_status="not_audited",
            authorization_eligible=False,
            replacement_authorization=None,
        )
    return EvaluatorPairTransferStatusResponse(**payload)


def _evaluator_transfer_retest_service(
    request: Request,
) -> EvaluatorTransferRetestService:
    return EvaluatorTransferRetestService(request.app.state.sqlite)


def _challenge_detail(payload: dict[str, Any]) -> EvaluatorTransferChallengeDetail:
    return EvaluatorTransferChallengeDetail(
        challenge_id=str(payload.get("challenge_id") or ""),
        version=str(payload.get("version") or ""),
        corpus_fingerprint=str(payload.get("corpus_fingerprint") or ""),
        item_count=int(payload.get("item_count") or len(payload.get("items") or [])),
        representativeness=payload.get("representativeness") or {},
        frozen_at=str(payload.get("frozen_at") or ""),
        immutable=bool(payload.get("immutable", True)),
    )


def _holdout_detail(payload: dict[str, Any]) -> EvaluatorTransferHoldoutDetail:
    return EvaluatorTransferHoldoutDetail(
        holdout_id=str(payload.get("holdout_id") or ""),
        version=str(payload.get("version") or ""),
        corpus_fingerprint=str(payload.get("corpus_fingerprint") or ""),
        challenge_fingerprint=str(payload.get("challenge_fingerprint") or ""),
        item_count=int(payload.get("item_count") or len(payload.get("items") or [])),
        representativeness=payload.get("representativeness") or {},
        frozen_at=str(payload.get("frozen_at") or ""),
        immutable=bool(payload.get("immutable", True)),
        execution_started=bool(payload.get("execution_started")),
    )


@router.get(
    "/evaluator-transfer-challenges",
    response_model=EvaluatorTransferChallengeListResponse,
)
def list_evaluator_transfer_challenges(
    limit: int = 20,
    service: EvaluatorTransferRetestService = Depends(_evaluator_transfer_retest_service),
) -> EvaluatorTransferChallengeListResponse:
    service.freeze_challenge()
    rows = service.list_challenges(limit=limit)
    return EvaluatorTransferChallengeListResponse(
        challenges=[_challenge_detail(row) for row in rows]
    )


@router.get(
    "/evaluator-transfer-challenges/{challenge_id}",
    response_model=EvaluatorTransferChallengeDetail,
)
def get_evaluator_transfer_challenge(
    challenge_id: str,
    service: EvaluatorTransferRetestService = Depends(_evaluator_transfer_retest_service),
) -> EvaluatorTransferChallengeDetail:
    service.freeze_challenge()
    payload = service.get_challenge(challenge_id)
    if payload is None:
        raise HTTPException(status_code=404, detail="evaluator transfer challenge not found")
    return _challenge_detail(payload)


@router.get(
    "/evaluator-transfer-holdouts/{holdout_id}",
    response_model=EvaluatorTransferHoldoutDetail,
)
def get_evaluator_transfer_holdout(
    holdout_id: str,
    service: EvaluatorTransferRetestService = Depends(_evaluator_transfer_retest_service),
) -> EvaluatorTransferHoldoutDetail:
    challenge = service.freeze_challenge()
    service.freeze_holdout(challenge)
    payload = service.get_holdout(holdout_id)
    if payload is None:
        raise HTTPException(status_code=404, detail="evaluator transfer holdout not found")
    return _holdout_detail(payload)


@router.get(
    "/evaluator-transfer-retests",
    response_model=EvaluatorTransferRetestListResponse,
)
def list_evaluator_transfer_retests(
    limit: int = 20,
    service: EvaluatorTransferRetestService = Depends(_evaluator_transfer_retest_service),
) -> EvaluatorTransferRetestListResponse:
    rows = service.list_retests(limit=limit)
    return EvaluatorTransferRetestListResponse(
        retests=[retest_detail_from_row(row) for row in rows]
    )


@router.get(
    "/evaluator-transfer-retests/{retest_id}",
    response_model=EvaluatorTransferRetestDetail,
)
def get_evaluator_transfer_retest(
    retest_id: str,
    service: EvaluatorTransferRetestService = Depends(_evaluator_transfer_retest_service),
) -> EvaluatorTransferRetestDetail:
    payload = service.get_retest(retest_id)
    if payload is None:
        raise HTTPException(status_code=404, detail="evaluator transfer retest not found")
    return retest_detail_from_row(payload)


@router.post(
    "/evaluator-transfer-retests",
    response_model=EvaluatorTransferRetestDetail,
)
def run_evaluator_transfer_retest(
    body: EvaluatorTransferRetestRequest,
    service: EvaluatorTransferRetestService = Depends(_evaluator_transfer_retest_service),
) -> EvaluatorTransferRetestDetail:
    result = service.run_retest(
        request_id=body.request_id,
        candidate_run_id=body.candidate_run,
    )
    stored = service.get_retest(str(result.get("retest_id") or ""))
    if stored is None:
        return retest_detail_from_row(result)
    return retest_detail_from_row(stored)


def _task_evaluator_reselection_service(
    request: Request,
) -> TaskEvaluatorReselectionService:
    return TaskEvaluatorReselectionService(request.app.state.sqlite)


def _screen_detail(payload: dict[str, Any]) -> TaskEvaluatorScreenDetail:
    return TaskEvaluatorScreenDetail(
        screen_id=str(payload.get("screen_id") or ""),
        version=str(payload.get("version") or ""),
        corpus_fingerprint=str(payload.get("corpus_fingerprint") or ""),
        item_count=int(payload.get("item_count") or len(payload.get("items") or [])),
        frozen_at=str(payload.get("frozen_at") or ""),
        immutable=bool(payload.get("immutable", True)),
    )


@router.get(
    "/task-evaluator-candidate-screens/{screen_id}",
    response_model=TaskEvaluatorScreenDetail,
)
def get_task_evaluator_candidate_screen(
    screen_id: str,
    service: TaskEvaluatorReselectionService = Depends(_task_evaluator_reselection_service),
) -> TaskEvaluatorScreenDetail:
    service.freeze_screen()
    payload = service.get_screen(screen_id)
    if payload is None:
        raise HTTPException(status_code=404, detail="task evaluator candidate screen not found")
    return _screen_detail(payload)


@router.get(
    "/task-evaluator-reselections",
    response_model=TaskEvaluatorReselectionListResponse,
)
def list_task_evaluator_reselections(
    limit: int = 20,
    service: TaskEvaluatorReselectionService = Depends(_task_evaluator_reselection_service),
) -> TaskEvaluatorReselectionListResponse:
    rows = service.list_selections(limit=limit)
    return TaskEvaluatorReselectionListResponse(
        selections=[reselection_detail_from_row(row) for row in rows]
    )


@router.get(
    "/task-evaluator-reselections/{selection_id}",
    response_model=TaskEvaluatorReselectionDetail,
)
def get_task_evaluator_reselection(
    selection_id: str,
    service: TaskEvaluatorReselectionService = Depends(_task_evaluator_reselection_service),
) -> TaskEvaluatorReselectionDetail:
    payload = service.get_selection(selection_id)
    if payload is None:
        raise HTTPException(status_code=404, detail="task evaluator reselection not found")
    return reselection_detail_from_row(payload)


@router.post(
    "/task-evaluator-reselections",
    response_model=TaskEvaluatorReselectionDetail,
)
def run_task_evaluator_reselection(
    body: TaskEvaluatorReselectionRequest,
    service: TaskEvaluatorReselectionService = Depends(_task_evaluator_reselection_service),
) -> TaskEvaluatorReselectionDetail:
    result = service.run_reselection(request_id=body.request_id)
    stored = service.get_selection(str(result.get("selection_id") or ""))
    if stored is None:
        return reselection_detail_from_result(result)
    return reselection_detail_from_row(stored)


@router.get(
    "/evaluator-pair-holdouts/{holdout_run_id}",
    response_model=EvaluatorPairHoldoutDetail,
)
def get_evaluator_pair_holdout(
    holdout_run_id: str,
    service: TaskEvaluatorReselectionService = Depends(_task_evaluator_reselection_service),
) -> EvaluatorPairHoldoutDetail:
    payload = service.get_pair_holdout(holdout_run_id)
    if payload is None:
        raise HTTPException(status_code=404, detail="evaluator pair holdout not found")
    return pair_holdout_detail_from_row(payload)


def _hybrid_task_evaluator_service(request: Request) -> HybridTaskEvaluatorService:
    return HybridTaskEvaluatorService(request.app.state.sqlite)


@router.get(
    "/hybrid-task-evaluator-selections",
    response_model=HybridTaskEvaluatorSelectionList,
)
def list_hybrid_task_evaluator_selections(
    limit: int = 20,
    service: HybridTaskEvaluatorService = Depends(_hybrid_task_evaluator_service),
) -> HybridTaskEvaluatorSelectionList:
    rows = service.list_selections(limit=limit)
    return HybridTaskEvaluatorSelectionList(
        selections=[hybrid_detail_from_row(row) for row in rows]
    )


@router.get(
    "/hybrid-task-evaluator-selections/{selection_id}",
    response_model=HybridTaskEvaluatorSelectionDetail,
)
def get_hybrid_task_evaluator_selection(
    selection_id: str,
    service: HybridTaskEvaluatorService = Depends(_hybrid_task_evaluator_service),
) -> HybridTaskEvaluatorSelectionDetail:
    payload = service.get_selection(selection_id)
    if payload is None:
        raise HTTPException(status_code=404, detail="hybrid task evaluator selection not found")
    return hybrid_detail_from_row(payload)


@router.post(
    "/hybrid-task-evaluator-selections",
    response_model=HybridTaskEvaluatorSelectionDetail,
)
def run_hybrid_task_evaluator_selection(
    body: HybridTaskEvaluatorSelectionRequest,
    service: HybridTaskEvaluatorService = Depends(_hybrid_task_evaluator_service),
) -> HybridTaskEvaluatorSelectionDetail:
    result = service.run_selection(request_id=body.request_id)
    stored = service.get_selection(str(result.get("selection_id") or ""))
    if stored is None:
        return hybrid_detail_from_result(result)
    return hybrid_detail_from_row(stored)


@router.get(
    "/hybrid-task-evaluator-runs/{run_id}",
    response_model=HybridTaskEvaluatorRunDetail,
)
def get_hybrid_task_evaluator_run(
    run_id: str,
    service: HybridTaskEvaluatorService = Depends(_hybrid_task_evaluator_service),
) -> HybridTaskEvaluatorRunDetail:
    payload = service.get_run(run_id)
    if payload is None:
        raise HTTPException(
            status_code=404,
            detail="hybrid task evaluator run not found for run_id",
        )
    return HybridTaskEvaluatorRunDetail(
        run_id=str(payload.get("run_id") or run_id),
        selection_id=str(payload.get("selection_id") or ""),
        phase=str(payload.get("phase") or ""),
        candidate_id=str(payload.get("candidate_id") or ""),
        metrics=dict(payload.get("metrics") or {}),
        notice=str(payload.get("notice") or ""),
    )


@router.get(
    "/hybrid-evaluator-pair-holdouts/{holdout_run_id}",
    response_model=HybridEvaluatorPairHoldoutDetail,
)
def get_hybrid_evaluator_pair_holdout(
    holdout_run_id: str,
    service: HybridTaskEvaluatorService = Depends(_hybrid_task_evaluator_service),
) -> HybridEvaluatorPairHoldoutDetail:
    payload = service.get_pair_holdout(holdout_run_id)
    if payload is None:
        raise HTTPException(status_code=404, detail="hybrid evaluator pair holdout not found")
    return hybrid_pair_holdout_detail_from_row(payload)


def _task_obligation_adjudication_service(request: Request) -> TaskObligationAdjudicationService:
    return TaskObligationAdjudicationService(request.app.state.sqlite)


@router.get(
    "/task-obligation-evaluator-selections",
    response_model=TaskObligationEvaluatorSelectionList,
)
def list_task_obligation_evaluator_selections(
    limit: int = 20,
    service: TaskObligationAdjudicationService = Depends(_task_obligation_adjudication_service),
) -> TaskObligationEvaluatorSelectionList:
    rows = service.list_selections(limit=limit)
    return TaskObligationEvaluatorSelectionList(
        selections=[obligation_detail_from_row(row) for row in rows]
    )


@router.get(
    "/task-obligation-evaluator-selections/{selection_id}",
    response_model=TaskObligationEvaluatorSelectionDetail,
)
def get_task_obligation_evaluator_selection(
    selection_id: str,
    service: TaskObligationAdjudicationService = Depends(_task_obligation_adjudication_service),
) -> TaskObligationEvaluatorSelectionDetail:
    payload = service.get_selection(selection_id)
    if payload is None:
        raise HTTPException(status_code=404, detail="task obligation evaluator selection not found")
    return obligation_detail_from_row(payload)


@router.post(
    "/task-obligation-evaluator-selections",
    response_model=TaskObligationEvaluatorSelectionDetail,
)
def run_task_obligation_evaluator_selection(
    body: TaskObligationEvaluatorSelectionRequest,
    service: TaskObligationAdjudicationService = Depends(_task_obligation_adjudication_service),
) -> TaskObligationEvaluatorSelectionDetail:
    result = service.run_selection(request_id=body.request_id)
    stored = service.get_selection(str(result.get("selection_id") or ""))
    if stored is None:
        return obligation_detail_from_result(result)
    return obligation_detail_from_row(stored)


@router.get(
    "/task-obligation-evaluator-runs/{run_id}",
    response_model=TaskObligationEvaluatorRunDetail,
)
def get_task_obligation_evaluator_run(
    run_id: str,
    service: TaskObligationAdjudicationService = Depends(_task_obligation_adjudication_service),
) -> TaskObligationEvaluatorRunDetail:
    payload = service.get_run(run_id)
    if payload is None:
        raise HTTPException(
            status_code=404,
            detail="task obligation evaluator run not found for run_id",
        )
    return TaskObligationEvaluatorRunDetail(
        run_id=str(payload.get("run_id") or run_id),
        selection_id=str(payload.get("selection_id") or ""),
        phase=str(payload.get("phase") or ""),
        candidate_id=str(payload.get("candidate_id") or ""),
        metrics=dict(payload.get("metrics") or {}),
        notice=str(payload.get("notice") or ""),
    )


@router.get(
    "/task-obligation-pair-holdouts/{holdout_run_id}",
    response_model=TaskObligationPairHoldoutDetail,
)
def get_task_obligation_pair_holdout(
    holdout_run_id: str,
    service: TaskObligationAdjudicationService = Depends(_task_obligation_adjudication_service),
) -> TaskObligationPairHoldoutDetail:
    payload = service.get_pair_holdout(holdout_run_id)
    if payload is None:
        raise HTTPException(status_code=404, detail="task obligation pair holdout not found")
    return obligation_pair_holdout_detail_from_row(payload)


def _task_verification_service(request: Request) -> TaskVerificationService:
    return TaskVerificationService(request.app.state.sqlite)


def _task_outcome_shadow_governance_service(request: Request) -> TaskOutcomeShadowGovernanceService:
    return TaskOutcomeShadowGovernanceService(request.app.state.sqlite)


def _verification_governance_readiness_service(
    request: Request,
) -> VerificationGovernanceReadinessService:
    return VerificationGovernanceReadinessService(request.app.state.sqlite)


def _exact_response_authority_trial_service(
    request: Request,
) -> ExactResponseAuthorityTrialService:
    return ExactResponseAuthorityTrialService(request.app.state.sqlite)


def _exact_response_limited_production_service(
    request: Request,
) -> ExactResponseLimitedProductionService:
    return ExactResponseLimitedProductionService(request.app.state.sqlite)


def _exact_response_authority_canary_service(
    request: Request,
) -> ExactResponseAuthorityCanaryService:
    return ExactResponseAuthorityCanaryService(request.app.state.sqlite)


@router.get(
    "/task-outcome-shadow-governance",
    response_model=TaskOutcomeShadowGovernanceList,
)
def list_task_outcome_shadow_governance(
    limit: int = 20,
    service: TaskOutcomeShadowGovernanceService = Depends(_task_outcome_shadow_governance_service),
) -> TaskOutcomeShadowGovernanceList:
    rows = service.list_shadows(limit=limit)
    return TaskOutcomeShadowGovernanceList(
        shadows=[shadow_detail_from_row(row) for row in rows]
    )


@router.get(
    "/task-outcome-shadow-governance/{shadow_id}",
    response_model=TaskOutcomeShadowGovernanceDetail,
)
def get_task_outcome_shadow_governance(
    shadow_id: str,
    service: TaskOutcomeShadowGovernanceService = Depends(_task_outcome_shadow_governance_service),
) -> TaskOutcomeShadowGovernanceDetail:
    payload = service.get_shadow(shadow_id)
    if payload is None:
        raise HTTPException(status_code=404, detail="shadow governance record not found")
    return shadow_detail_from_row(payload)


@router.get(
    "/task-outcome-shadow-cohorts",
    response_model=TaskOutcomeShadowCohortList,
)
def list_task_outcome_shadow_cohorts(
    limit: int = 20,
    service: TaskOutcomeShadowGovernanceService = Depends(_task_outcome_shadow_governance_service),
) -> TaskOutcomeShadowCohortList:
    rows = service.list_cohorts(limit=limit)
    return TaskOutcomeShadowCohortList(cohorts=[cohort_detail_from_row(row) for row in rows])


@router.get(
    "/task-outcome-shadow-cohorts/{cohort_id}",
    response_model=TaskOutcomeShadowCohortDetail,
)
def get_task_outcome_shadow_cohort(
    cohort_id: str,
    service: TaskOutcomeShadowGovernanceService = Depends(_task_outcome_shadow_governance_service),
) -> TaskOutcomeShadowCohortDetail:
    payload = service.get_cohort(cohort_id)
    if payload is None:
        raise HTTPException(status_code=404, detail="shadow cohort not found")
    return cohort_detail_from_row(payload)


@router.get(
    "/task-outcome-shadow-concordance",
    response_model=TaskOutcomeShadowGovernanceList,
)
def list_task_outcome_shadow_concordance(
    limit: int = 20,
    service: TaskOutcomeShadowGovernanceService = Depends(_task_outcome_shadow_governance_service),
) -> TaskOutcomeShadowGovernanceList:
    rows = service.list_concordance(limit=limit)
    return TaskOutcomeShadowGovernanceList(
        shadows=[shadow_detail_from_row(row) for row in rows]
    )


@router.get(
    "/task-outcome-shadow-disagreements",
    response_model=TaskOutcomeShadowGovernanceList,
)
def list_task_outcome_shadow_disagreements(
    limit: int = 20,
    service: TaskOutcomeShadowGovernanceService = Depends(_task_outcome_shadow_governance_service),
) -> TaskOutcomeShadowGovernanceList:
    rows = service.list_disagreements(limit=limit)
    return TaskOutcomeShadowGovernanceList(
        shadows=[shadow_detail_from_row(row) for row in rows]
    )


@router.post(
    "/task-outcome-shadow-cohorts",
    response_model=TaskOutcomeShadowCohortRunResult,
)
def run_task_outcome_shadow_cohort(
    body: TaskOutcomeShadowCohortRunRequest,
    service: TaskOutcomeShadowGovernanceService = Depends(_task_outcome_shadow_governance_service),
) -> TaskOutcomeShadowCohortRunResult:
    result = service.freeze_and_run_cohort(
        request_id=body.request_id,
        version=body.version,
    )
    return cohort_run_result_from_dict(result)


@router.get(
    "/verification-governance-profiles",
    response_model=VerificationGovernanceProfileList,
)
def list_verification_governance_profiles(
    service: VerificationGovernanceReadinessService = Depends(
        _verification_governance_readiness_service
    ),
) -> VerificationGovernanceProfileList:
    profiles = service.list_profiles()
    return VerificationGovernanceProfileList(
        profiles=[profile_detail_from_dict(p) for p in profiles]
    )


@router.get(
    "/verification-governance-readiness",
    response_model=VerificationGovernanceReadinessList,
)
def list_verification_governance_readiness(
    limit: int = 20,
    service: VerificationGovernanceReadinessService = Depends(
        _verification_governance_readiness_service
    ),
) -> VerificationGovernanceReadinessList:
    rows = service.list_readiness(limit=limit)
    return VerificationGovernanceReadinessList(
        readiness=[readiness_detail_from_row(row) for row in rows]
    )


@router.get(
    "/verification-governance-readiness/{readiness_id}",
    response_model=VerificationGovernanceReadinessDetail,
)
def get_verification_governance_readiness(
    readiness_id: str,
    service: VerificationGovernanceReadinessService = Depends(
        _verification_governance_readiness_service
    ),
) -> VerificationGovernanceReadinessDetail:
    payload = service.get_readiness(readiness_id)
    if payload is None:
        raise HTTPException(status_code=404, detail="readiness record not found")
    return readiness_detail_from_row(payload)


@router.get(
    "/verification-governance-readiness-cohorts",
    response_model=VerificationGovernanceReadinessCohortList,
)
def list_verification_governance_readiness_cohorts(
    limit: int = 20,
    service: VerificationGovernanceReadinessService = Depends(
        _verification_governance_readiness_service
    ),
) -> VerificationGovernanceReadinessCohortList:
    rows = service.list_cohorts(limit=limit)
    return VerificationGovernanceReadinessCohortList(
        cohorts=[vgr_cohort_detail_from_row(row) for row in rows]
    )


@router.get(
    "/verification-governance-readiness-cohorts/{cohort_id}",
    response_model=VerificationGovernanceReadinessCohortDetail,
)
def get_verification_governance_readiness_cohort(
    cohort_id: str,
    service: VerificationGovernanceReadinessService = Depends(
        _verification_governance_readiness_service
    ),
) -> VerificationGovernanceReadinessCohortDetail:
    payload = service.get_cohort(cohort_id)
    if payload is None:
        raise HTTPException(status_code=404, detail="readiness cohort not found")
    return vgr_cohort_detail_from_row(payload)


@router.post(
    "/verification-governance-readiness-cohorts",
    response_model=VerificationGovernanceReadinessCohortRunResult,
)
def run_verification_governance_readiness_cohort(
    body: VerificationGovernanceReadinessCohortRunRequest,
    service: VerificationGovernanceReadinessService = Depends(
        _verification_governance_readiness_service
    ),
) -> VerificationGovernanceReadinessCohortRunResult:
    result = service.freeze_and_run_readiness(
        request_id=body.request_id,
        version=body.version,
    )
    return vgr_cohort_run_result_from_dict(result)


@router.post(
    "/exact-response-authority-trials",
    response_model=ExactResponseAuthorityTrialDetail,
)
def run_exact_response_authority_trial(
    body: ExactResponseAuthorityTrialRunRequest,
    service: ExactResponseAuthorityTrialService = Depends(
        _exact_response_authority_trial_service
    ),
) -> ExactResponseAuthorityTrialDetail:
    """Create and execute the bounded isolated authority trial only.

    Never activates production authority, replaces Task Evaluator, changes task
    outcomes, awards XP, runs Golden Eval, or triggers evolution.
    """
    result = service.run_trial(request_id=body.request_id, version=body.version)
    return erat_trial_detail_from_row(result)


@router.get(
    "/exact-response-authority-trials",
    response_model=ExactResponseAuthorityTrialList,
)
def list_exact_response_authority_trials(
    limit: int = 20,
    service: ExactResponseAuthorityTrialService = Depends(
        _exact_response_authority_trial_service
    ),
) -> ExactResponseAuthorityTrialList:
    rows = service.list_trials(limit=limit)
    return ExactResponseAuthorityTrialList(
        trials=[erat_trial_detail_from_row(row) for row in rows]
    )


@router.get(
    "/exact-response-authority-trials/{trial_id}",
    response_model=ExactResponseAuthorityTrialDetail,
)
def get_exact_response_authority_trial(
    trial_id: str,
    service: ExactResponseAuthorityTrialService = Depends(
        _exact_response_authority_trial_service
    ),
) -> ExactResponseAuthorityTrialDetail:
    payload = service.get_trial(trial_id)
    if payload is None:
        raise HTTPException(status_code=404, detail="authority trial not found")
    return erat_trial_detail_from_row(payload)


@router.get(
    "/exact-response-authority-trials/{trial_id}/attempts",
    response_model=ExactResponseAuthorityTrialAttemptList,
)
def list_exact_response_authority_trial_attempts(
    trial_id: str,
    service: ExactResponseAuthorityTrialService = Depends(
        _exact_response_authority_trial_service
    ),
) -> ExactResponseAuthorityTrialAttemptList:
    rows = service.list_attempts(trial_id)
    return ExactResponseAuthorityTrialAttemptList(
        attempts=[erat_attempt_detail_from_row(row) for row in rows]
    )


@router.get(
    "/exact-response-authority-trials/{trial_id}/disagreements",
    response_model=ExactResponseAuthorityTrialDisagreementList,
)
def list_exact_response_authority_trial_disagreements(
    trial_id: str,
    service: ExactResponseAuthorityTrialService = Depends(
        _exact_response_authority_trial_service
    ),
) -> ExactResponseAuthorityTrialDisagreementList:
    rows = service.list_disagreements(trial_id)
    return ExactResponseAuthorityTrialDisagreementList(
        disagreements=[erat_disagreement_detail_from_row(row) for row in rows]
    )


@router.get(
    "/exact-response-authority-trials/{trial_id}/invariants",
    response_model=ExactResponseAuthorityTrialInvariantList,
)
def list_exact_response_authority_trial_invariants(
    trial_id: str,
    service: ExactResponseAuthorityTrialService = Depends(
        _exact_response_authority_trial_service
    ),
) -> ExactResponseAuthorityTrialInvariantList:
    rows = service.list_invariants(trial_id)
    return ExactResponseAuthorityTrialInvariantList(
        invariants=[erat_invariant_detail_from_row(row) for row in rows]
    )


@router.get(
    "/exact-response-production-authority-candidates",
    response_model=ExactResponseProductionAuthorityCandidateList,
)
def list_exact_response_production_authority_candidates(
    limit: int = 20,
    service: ExactResponseAuthorityTrialService = Depends(
        _exact_response_authority_trial_service
    ),
) -> ExactResponseProductionAuthorityCandidateList:
    rows = service.list_candidates(limit=limit)
    return ExactResponseProductionAuthorityCandidateList(
        candidates=[erat_candidate_detail_from_row(row) for row in rows]
    )


@router.post(
    "/exact-response-authority-canaries",
    response_model=ExactResponseAuthorityCanaryDetail,
)
def create_exact_response_authority_canary(
    body: ExactResponseAuthorityCanaryCreateRequest,
    service: ExactResponseAuthorityCanaryService = Depends(
        _exact_response_authority_canary_service
    ),
) -> ExactResponseAuthorityCanaryDetail:
    """Preflight, authorize, claim, and activate bounded ordinary-pipeline canary.

    Never awards XP, runs Golden Eval, or enables permanent production authority.
    """
    result = service.create_and_activate_canary(
        request_id=body.request_id,
        version=body.version,
    )
    if body.run_after_create and result.get("status") == "active":
        result = service.run_canary(
            canary_id=str(result.get("canary_id") or ""),
            version=body.version,
        )
    return erac_canary_detail_from_row(result)


@router.get(
    "/exact-response-authority-canaries",
    response_model=ExactResponseAuthorityCanaryList,
)
def list_exact_response_authority_canaries(
    limit: int = 20,
    service: ExactResponseAuthorityCanaryService = Depends(
        _exact_response_authority_canary_service
    ),
) -> ExactResponseAuthorityCanaryList:
    rows = service.list_canaries(limit=limit)
    return ExactResponseAuthorityCanaryList(
        canaries=[erac_canary_detail_from_row(row) for row in rows]
    )


@router.get(
    "/exact-response-authority-canaries/{canary_id}",
    response_model=ExactResponseAuthorityCanaryDetail,
)
def get_exact_response_authority_canary(
    canary_id: str,
    service: ExactResponseAuthorityCanaryService = Depends(
        _exact_response_authority_canary_service
    ),
) -> ExactResponseAuthorityCanaryDetail:
    payload = service.get_canary(canary_id)
    if payload is None:
        raise HTTPException(status_code=404, detail="authority canary not found")
    return erac_canary_detail_from_row(payload)


@router.get(
    "/exact-response-authority-canaries/{canary_id}/attempts",
    response_model=ExactResponseAuthorityCanaryAttemptList,
)
def list_exact_response_authority_canary_attempts(
    canary_id: str,
    service: ExactResponseAuthorityCanaryService = Depends(
        _exact_response_authority_canary_service
    ),
) -> ExactResponseAuthorityCanaryAttemptList:
    rows = service.list_attempts(canary_id)
    return ExactResponseAuthorityCanaryAttemptList(
        attempts=[erac_attempt_detail_from_row(row) for row in rows]
    )


@router.get(
    "/exact-response-authority-canaries/{canary_id}/disagreements",
    response_model=ExactResponseAuthorityCanaryDisagreementList,
)
def list_exact_response_authority_canary_disagreements(
    canary_id: str,
    service: ExactResponseAuthorityCanaryService = Depends(
        _exact_response_authority_canary_service
    ),
) -> ExactResponseAuthorityCanaryDisagreementList:
    rows = service.list_disagreements(canary_id)
    return ExactResponseAuthorityCanaryDisagreementList(
        disagreements=[erac_disagreement_detail_from_row(row) for row in rows]
    )


@router.get(
    "/exact-response-authority-canaries/{canary_id}/invariants",
    response_model=ExactResponseAuthorityCanaryInvariantList,
)
def list_exact_response_authority_canary_invariants(
    canary_id: str,
    service: ExactResponseAuthorityCanaryService = Depends(
        _exact_response_authority_canary_service
    ),
) -> ExactResponseAuthorityCanaryInvariantList:
    rows = service.list_invariants(canary_id)
    return ExactResponseAuthorityCanaryInvariantList(
        invariants=[erac_invariant_detail_from_row(row) for row in rows]
    )


@router.get(
    "/exact-response-authority-canaries/{canary_id}/consumer-audit",
    response_model=ExactResponseAuthorityCanaryConsumerAuditList,
)
def list_exact_response_authority_canary_consumer_audit(
    canary_id: str,
    service: ExactResponseAuthorityCanaryService = Depends(
        _exact_response_authority_canary_service
    ),
) -> ExactResponseAuthorityCanaryConsumerAuditList:
    rows = service.list_consumer_audit(canary_id)
    return ExactResponseAuthorityCanaryConsumerAuditList(
        audits=[erac_consumer_audit_detail_from_row(row) for row in rows]
    )


@router.post(
    "/exact-response-authority-canaries/{canary_id}/disable",
    response_model=ExactResponseAuthorityCanaryDetail,
)
def disable_exact_response_authority_canary(
    canary_id: str,
    body: ExactResponseAuthorityCanaryDisableRequest,
    service: ExactResponseAuthorityCanaryService = Depends(
        _exact_response_authority_canary_service
    ),
) -> ExactResponseAuthorityCanaryDetail:
    result = service.disable_canary(canary_id, actor=body.actor, reason=body.reason)
    payload = service.get_canary(canary_id)
    if payload is None:
        return erac_canary_detail_from_row(result)
    return erac_canary_detail_from_row(payload)


@router.get(
    "/exact-response-production-deployment-candidates",
    response_model=EracDeploymentCandidateList,
)
def list_exact_response_production_deployment_candidates(
    limit: int = 20,
    service: ExactResponseAuthorityCanaryService = Depends(
        _exact_response_authority_canary_service
    ),
) -> EracDeploymentCandidateList:
    rows = service.list_deployment_candidates(limit=limit)
    return EracDeploymentCandidateList(
        candidates=[erac_deployment_candidate_detail_from_row(row) for row in rows]
    )


@router.post(
    "/task-verification-plans",
    response_model=TaskVerificationPlanDetail,
)
def create_task_verification_plan(
    body: TaskVerificationPlanRequest,
    service: TaskVerificationService = Depends(_task_verification_service),
) -> TaskVerificationPlanDetail:
    result = service.compile_and_store_plan(
        body.task_authoritative,
        request_id=body.request_id,
    )
    stored = service.get_plan(str(result.get("storage_plan_id") or result.get("plan_id") or ""))
    if stored is None:
        return plan_detail_from_result(result)
    return plan_detail_from_row(stored)


@router.get(
    "/task-verification-plans",
    response_model=TaskVerificationPlanList,
)
def list_task_verification_plans(
    limit: int = 20,
    service: TaskVerificationService = Depends(_task_verification_service),
) -> TaskVerificationPlanList:
    rows = service.list_plans(limit=limit)
    return TaskVerificationPlanList(plans=[plan_detail_from_row(row) for row in rows])


@router.get(
    "/task-verification-plans/{plan_id}",
    response_model=TaskVerificationPlanDetail,
)
def get_task_verification_plan(
    plan_id: str,
    service: TaskVerificationService = Depends(_task_verification_service),
) -> TaskVerificationPlanDetail:
    payload = service.get_plan(plan_id)
    if payload is None:
        raise HTTPException(status_code=404, detail="task verification plan not found")
    return plan_detail_from_row(payload)


@router.post(
    "/task-verifications",
    response_model=TaskVerificationDetail,
)
def create_task_verification(
    body: TaskVerificationAttemptRequest,
    service: TaskVerificationService = Depends(_task_verification_service),
) -> TaskVerificationDetail:
    result = service.verify_attempt(
        body.task_authoritative,
        body.attempt_context,
        request_id=body.request_id,
    )
    stored = service.get_verification(str(result.get("verification_id") or ""))
    if stored is None:
        return verification_detail_from_result(result)
    return verification_detail_from_row(stored)


@router.get(
    "/task-verifications",
    response_model=TaskVerificationList,
)
def list_task_verifications(
    limit: int = 20,
    service: TaskVerificationService = Depends(_task_verification_service),
) -> TaskVerificationList:
    rows = service.list_verifications(limit=limit)
    return TaskVerificationList(verifications=[verification_detail_from_row(row) for row in rows])


@router.get(
    "/task-verifications/{verification_id}",
    response_model=TaskVerificationDetail,
)
def get_task_verification(
    verification_id: str,
    service: TaskVerificationService = Depends(_task_verification_service),
) -> TaskVerificationDetail:
    payload = service.get_verification(verification_id)
    if payload is None:
        raise HTTPException(status_code=404, detail="task verification not found")
    return verification_detail_from_row(payload)


@router.get(
    "/task-verification-evidence/{bundle_id}",
    response_model=TaskVerificationEvidenceBundleDetail,
)
def get_task_verification_evidence_bundle(
    bundle_id: str,
    service: TaskVerificationService = Depends(_task_verification_service),
) -> TaskVerificationEvidenceBundleDetail:
    payload = service.get_evidence_bundle(bundle_id)
    if payload is None:
        raise HTTPException(status_code=404, detail="task verification evidence bundle not found")
    return evidence_bundle_detail_from_row(payload)


@router.get(
    "/task-verification-coverage-audits",
    response_model=TaskVerificationCoverageAuditList,
)
def list_task_verification_coverage_audits(
    limit: int = 20,
    service: TaskVerificationService = Depends(_task_verification_service),
) -> TaskVerificationCoverageAuditList:
    rows = service.list_coverage_audits(limit=limit)
    return TaskVerificationCoverageAuditList(
        audits=[coverage_audit_detail_from_row(row) for row in rows]
    )


@router.get(
    "/task-verification-benchmarks",
    response_model=TaskVerificationBenchmarkRunList,
)
def list_task_verification_benchmarks(
    limit: int = 20,
    service: TaskVerificationService = Depends(_task_verification_service),
) -> TaskVerificationBenchmarkRunList:
    rows = service.list_benchmark_runs(limit=limit)
    return TaskVerificationBenchmarkRunList(
        runs=[benchmark_run_detail_from_row(row) for row in rows]
    )


@router.get(
    "/task-verification-benchmarks/{run_id}",
    response_model=TaskVerificationBenchmarkRunDetail,
)
def get_task_verification_benchmark(
    run_id: str,
    service: TaskVerificationService = Depends(_task_verification_service),
) -> TaskVerificationBenchmarkRunDetail:
    payload = service.get_benchmark_run(run_id)
    if payload is None:
        raise HTTPException(status_code=404, detail="task verification benchmark run not found")
    return benchmark_run_detail_from_row(payload)


# --- exact-response limited production routes (D-117) ---

@router.post(
    "/exact-response-production-deployments",
    response_model=ExactResponseProductionDeploymentDetail,
)
def create_exact_response_production_deployment(
    body: ExactResponseProductionDeploymentCreateRequest,
    service: ExactResponseLimitedProductionService = Depends(
        _exact_response_limited_production_service
    ),
) -> ExactResponseProductionDeploymentDetail:
    """Preflight, authorize, claim, and activate bounded limited production deployment."""
    result = service.create_and_activate_deployment(
        request_id=body.request_id,
        version=body.version,
    )
    if body.run_after_create and result.get("status") == "active":
        result = service.run_activation_proof(
            deployment_id=str(result.get("deployment_id") or ""),
            version=body.version,
        )
    return erpd_deployment_detail_from_row(result)


@router.get(
    "/exact-response-production-deployments",
    response_model=ExactResponseProductionDeploymentList,
)
def list_exact_response_production_deployments(
    limit: int = 20,
    service: ExactResponseLimitedProductionService = Depends(
        _exact_response_limited_production_service
    ),
) -> ExactResponseProductionDeploymentList:
    rows = service.list_deployments(limit=limit)
    return ExactResponseProductionDeploymentList(
        deployments=[erpd_deployment_detail_from_row(row) for row in rows]
    )


@router.get(
    "/exact-response-production-deployments/{deployment_id}",
    response_model=ExactResponseProductionDeploymentDetail,
)
def get_exact_response_production_deployment(
    deployment_id: str,
    service: ExactResponseLimitedProductionService = Depends(
        _exact_response_limited_production_service
    ),
) -> ExactResponseProductionDeploymentDetail:
    payload = service.get_deployment(deployment_id)
    if payload is None:
        raise HTTPException(status_code=404, detail="production deployment not found")
    return erpd_deployment_detail_from_row(payload)


@router.get(
    "/exact-response-production-deployments/{deployment_id}/tasks",
    response_model=ExactResponseProductionDeploymentAttemptList,
)
def list_exact_response_production_deployment_tasks(
    deployment_id: str,
    service: ExactResponseLimitedProductionService = Depends(
        _exact_response_limited_production_service
    ),
) -> ExactResponseProductionDeploymentAttemptList:
    rows = service.list_attempts(deployment_id)
    return ExactResponseProductionDeploymentAttemptList(
        attempts=[erpd_attempt_detail_from_row(row) for row in rows]
    )


@router.get(
    "/exact-response-production-deployments/{deployment_id}/disagreements",
    response_model=ExactResponseProductionDeploymentDisagreementList,
)
def list_exact_response_production_deployment_disagreements(
    deployment_id: str,
    service: ExactResponseLimitedProductionService = Depends(
        _exact_response_limited_production_service
    ),
) -> ExactResponseProductionDeploymentDisagreementList:
    rows = service.list_disagreements(deployment_id)
    return ExactResponseProductionDeploymentDisagreementList(
        disagreements=[erpd_disagreement_detail_from_row(row) for row in rows]
    )


@router.get(
    "/exact-response-production-deployments/{deployment_id}/invariants",
    response_model=ExactResponseProductionDeploymentInvariantList,
)
def list_exact_response_production_deployment_invariants(
    deployment_id: str,
    service: ExactResponseLimitedProductionService = Depends(
        _exact_response_limited_production_service
    ),
) -> ExactResponseProductionDeploymentInvariantList:
    rows = service.list_invariants(deployment_id)
    return ExactResponseProductionDeploymentInvariantList(
        invariants=[erpd_invariant_detail_from_row(row) for row in rows]
    )


@router.get(
    "/exact-response-production-deployments/{deployment_id}/consumer-audit",
    response_model=ExactResponseProductionDeploymentConsumerAuditList,
)
def list_exact_response_production_deployment_consumer_audit(
    deployment_id: str,
    service: ExactResponseLimitedProductionService = Depends(
        _exact_response_limited_production_service
    ),
) -> ExactResponseProductionDeploymentConsumerAuditList:
    rows = service.list_consumer_audit(deployment_id)
    return ExactResponseProductionDeploymentConsumerAuditList(
        audits=[erpd_consumer_audit_detail_from_row(row) for row in rows]
    )


@router.post(
    "/exact-response-production-deployments/{deployment_id}/disable",
    response_model=ExactResponseProductionDeploymentDetail,
)
def disable_exact_response_production_deployment(
    deployment_id: str,
    body: ExactResponseProductionDeploymentDisableRequest,
    service: ExactResponseLimitedProductionService = Depends(
        _exact_response_limited_production_service
    ),
) -> ExactResponseProductionDeploymentDetail:
    result = service.disable_deployment(
        deployment_id, actor=body.actor, reason=body.reason
    )
    return erpd_deployment_detail_from_row(result)


@router.post(
    "/exact-response-production-deployments/{deployment_id}/rollback",
    response_model=ExactResponseProductionDeploymentDetail,
)
def rollback_exact_response_production_deployment(
    deployment_id: str,
    body: ExactResponseProductionDeploymentRollbackRequest,
    service: ExactResponseLimitedProductionService = Depends(
        _exact_response_limited_production_service
    ),
) -> ExactResponseProductionDeploymentDetail:
    result = service.rollback_deployment(
        deployment_id, actor=body.actor, reason=body.reason
    )
    # reload full row
    payload = service.get_deployment(deployment_id) or result
    return erpd_deployment_detail_from_row(payload)


@router.get(
    "/exact-response-permanent-authority-candidates",
    response_model=ExactResponsePermanentAuthorityCandidateList,
)
def list_exact_response_permanent_authority_candidates(
    limit: int = 20,
    service: ExactResponseLimitedProductionService = Depends(
        _exact_response_limited_production_service
    ),
) -> ExactResponsePermanentAuthorityCandidateList:
    rows = service.list_permanent_candidates(limit=limit)
    return ExactResponsePermanentAuthorityCandidateList(
        candidates=[erpd_permanent_candidate_detail_from_row(row) for row in rows]
    )
