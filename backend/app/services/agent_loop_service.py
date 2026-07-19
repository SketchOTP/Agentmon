"""Main agent task execution loop and post-task evaluation pipeline."""

from __future__ import annotations

import asyncio
import json
import logging
import sqlite3
import time
import uuid
from datetime import datetime, timezone
from collections.abc import Mapping
from typing import Any

import kuzu

from app.audit.logger import AuditLogger
from app.config import AppConfig
from app.high_risk.classifier import classify_high_risk_task
from app.schemas.tasks import PostBattleLearningSummary, TaskMoveUsageSummary, TaskSubmitResponse
from app.schemas.validation_schemas import (
    EvaluationResult,
    TruthAuditResult,
    UnknownExtractionResult,
)
from app.db.kuzudb import sync_task_to_kuzu
from app.services.provider_service import ProviderService, StructuredOutputError, StructuredOutputTrace
from app.services.golden_eval_service import GoldenEvalService
from app.services.provider_evaluator_confidence_evidence_service import (
    ProviderEvaluatorConfidenceEvidenceService,
)
from app.schemas.moves import MoveSkill, MoveSkillUsage
from app.services.autonomous_move_selector_service import select_moves_autonomously
from app.services.move_lifecycle_proposal_service import compute_move_lifecycle_proposal
from app.services.move_readiness_service import compute_move_readiness
from app.services.skill_lifecycle_service import SkillLifecycleService
from app.services.skill_usage_service import (
    aggregate_usage_for_skills,
    build_skill_system_addon,
    build_usage_evaluator_notes,
    parse_usage_evaluator_notes,
    resolve_selected_skills,
    review_usage_outcome,
    used_skill_ids_json,
)
from app.services.post_battle_learning_service import (
    format_learning_summary_lines,
    format_learning_summary_lines_with_mastery,
    load_post_battle_learning_summaries,
    maybe_run_post_battle_learning_cycle,
)
from app.services.failure_lesson_retrieval_service import (
    persist_retrieval_events,
    retrieve_failure_lessons,
)
from app.services.main_agent_context_service import (
    build_learned_constraints_section,
    compile_main_agent_system,
    context_fingerprint,
)
from app.services.main_agent_prompt_contract_audit_service import audit_prompt_components
from app.services.main_agent_response_contract_service import (
    ResponseContractValidationError,
    compile_main_agent_response_contract,
)
from app.services.xp_service import (
    MASTERY_XP_REWARD,
    compute_final_xp,
    sync_agent_growth_state_from_ledger,
    verdict_from_score,
)


logger = logging.getLogger(__name__)


def _learning_summary_schema(
    summary_dict: dict[str, object] | None,
    *,
    sqlite: sqlite3.Connection | None = None,
    kuzu_conn: kuzu.Connection | None = None,
    agent_id: str | None = None,
    task_id: str | None = None,
) -> PostBattleLearningSummary | None:
    if summary_dict is None:
        return None
    if sqlite is not None and task_id:
        lines = format_learning_summary_lines_with_mastery(
            sqlite,
            summary_dict,
            task_id=task_id,
            kuzu_conn=kuzu_conn,
            agent_id=agent_id,
        )
    else:
        lines = format_learning_summary_lines(summary_dict)
    return PostBattleLearningSummary(
        ran=bool(summary_dict.get("cycle_ran")),
        reason=str(summary_dict.get("cycle_reason", "")),
        skillsmith={
            "proposals_created": int(summary_dict.get("proposals_created", 0)),
            "skipped": int(summary_dict.get("proposals_created", 0)) == 0,
        },
        governance=summary_dict.get("governance_decisions", {})
        if isinstance(summary_dict.get("governance_decisions"), dict)
        else {},
        probation_review=summary_dict.get("probation_decisions", {})
        if isinstance(summary_dict.get("probation_decisions"), dict)
        else {},
        errors=[
            str(item)
            for item in (summary_dict.get("errors") or [])
            if isinstance(summary_dict.get("errors"), list)
        ],
        summary_lines=lines,
    )


class AgentNotFoundError(Exception):
    pass


class ChatProviderUnavailableError(Exception):
    pass


class MainAgentPromptContractError(Exception):
    """Raised when Main Agent prompt contract audit blocks provider invocation."""

    def __init__(self, decision: str, audit: object | None = None) -> None:
        self.decision = decision
        self.audit = audit
        super().__init__(decision)


_CRITICAL_AUDIT_DECISIONS = frozenset(
    {
        "evaluator_schema_leak",
        "evaluator_rubric_leak",
        "truth_auditor_schema_leak",
        "message_role_confusion",
        "conflicting_response_contract",
        "move_instruction_conflict",
        "learned_constraint_conflict",
        "output_mode_mismatch",
    }
)


def _audit_blocks_provider(
    decision: str,
    *,
    require_response_contract: bool,
) -> bool:
    if decision in _CRITICAL_AUDIT_DECISIONS:
        return True
    if require_response_contract and decision in {
        "missing_response_contract",
        "ambiguous_response_contract",
    }:
        return True
    return False


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


_MAIN_SYSTEM = (
    "You are AgentMon, a local-first AI creature completing user tasks. "
    "Answer clearly and admit uncertainty when needed."
)
_EVALUATOR_SYSTEM = (
    "You are the Task Evaluator. Score the agent response using the rubric. "
    "Return JSON with keys: completion_score (0-30), instruction_following (0-20), "
    "factuality_score (0-25), usefulness_score (0-15), conciseness_score (0-10), verdict."
)
_TRUTH_SYSTEM = (
    "You are the Truth Auditor. Return JSON with: hallucination_detected (bool), "
    "fake_source_detected (bool), uncertainty_handled_correctly (bool), "
    "penalty_xp (int >= 0), unsupported_claims (string array)."
)
_UNKNOWN_SYSTEM = (
    "You are the Unknown Extractor. Return JSON with key unknowns: array of objects "
    "each with description, unknown_type, priority, researchable, skill_candidate."
)


def _move_slot_capacity(level: int) -> int:
    if level >= 40:
        return 16
    if level >= 20:
        return 12
    if level >= 10:
        return 8
    if level >= 5:
        return 6
    return 4


def _usage_outcome_label(*, helped: bool, hurt: bool, irrelevant: bool, applied: bool) -> str:
    if not applied:
        return "undetermined"
    if helped:
        return "helped"
    if hurt:
        return "hurt"
    if irrelevant:
        return "irrelevant"
    return "undetermined"


def _row_to_move_skill(row: sqlite3.Row, usage_stats: dict[str, dict]) -> MoveSkill:
    stats = usage_stats.get(str(row["id"]), {})
    usage = MoveSkillUsage(
        usage_count=int(stats.get("usage_count", 0)),
        helped_count=int(stats.get("helped_count", 0)),
        hurt_count=int(stats.get("hurt_count", 0)),
        irrelevant_count=int(stats.get("irrelevant_count", 0)),
        last_used_at=stats.get("last_used_at"),
        last_task_id=stats.get("last_task_id"),
    )
    readiness = compute_move_readiness(usage)
    proposal = compute_move_lifecycle_proposal(usage)
    return MoveSkill(
        id=str(row["id"]),
        name=str(row["name"]),
        purpose=str(row["purpose"]),
        domain=str(row["domain"]),
        status=str(row["status"]),
        trust_level=str(row["trust_level"]),
        usage=usage,
        readiness_label=readiness.label,
        readiness_reason=readiness.reason,
        lifecycle_proposal=proposal.label,
        lifecycle_proposal_reason=proposal.reason,
    )


def _load_move_candidates(
    sqlite: sqlite3.Connection,
    lifecycle: SkillLifecycleService,
) -> tuple[list[MoveSkill], int]:
    row = sqlite.execute(
        "SELECT level FROM agents ORDER BY created_at ASC LIMIT 1"
    ).fetchone()
    if row is None:
        return [], 0
    level = int(row["level"])
    capacity = _move_slot_capacity(level)
    skill_rows = lifecycle.list_equipped_moves(level, slot_capacity=capacity)
    skill_ids = [str(r["id"]) for r in skill_rows]
    usage_stats = aggregate_usage_for_skills(sqlite, skill_ids)
    return [_row_to_move_skill(r, usage_stats) for r in skill_rows], capacity


def _move_usage_for_tasks(
    sqlite: sqlite3.Connection,
    task_ids: list[str],
) -> dict[str, list[TaskMoveUsageSummary]]:
    if not task_ids:
        return {}
    placeholders = ",".join("?" for _ in task_ids)
    rows = sqlite.execute(
        f"""
        SELECT
            su.task_id,
            su.skill_id,
            su.selected,
            su.applied,
            su.helped,
            su.hurt,
            su.irrelevant,
            su.evaluator_notes,
            s.name AS skill_name
        FROM skill_usage su
        JOIN skills s ON s.id = su.skill_id
        WHERE su.task_id IN ({placeholders})
        ORDER BY su.created_at ASC
        """,
        task_ids,
    ).fetchall()
    by_task: dict[str, list[TaskMoveUsageSummary]] = {}
    for row in rows:
        notes = parse_usage_evaluator_notes(str(row["evaluator_notes"] or ""))
        applied = bool(int(row["applied"]))
        helped = bool(int(row["helped"]))
        hurt = bool(int(row["hurt"]))
        irrelevant = bool(int(row["irrelevant"]))
        by_task.setdefault(str(row["task_id"]), []).append(
            TaskMoveUsageSummary(
                skill_id=str(row["skill_id"]),
                skill_name=str(row["skill_name"]),
                selection_mode=str(notes.get("selection_mode", "unknown")),
                selection_reason=str(
                    notes.get("skill_decision_reason")
                    or notes.get("selection_reason")
                    or ""
                ),
                applied=applied,
                helped=helped,
                hurt=hurt,
                irrelevant=irrelevant,
                outcome=_usage_outcome_label(
                    helped=helped,
                    hurt=hurt,
                    irrelevant=irrelevant,
                    applied=applied,
                ),
            )
        )
    return by_task


class AgentLoopService:
    def __init__(
        self,
        sqlite: sqlite3.Connection,
        kuzu: kuzu.Connection,
        provider_service: ProviderService,
        *,
        config: AppConfig | None = None,
    ) -> None:
        self._sqlite = sqlite
        self._kuzu = kuzu
        self._providers = provider_service
        self._config = config

    def _get_active_agent(self) -> sqlite3.Row:
        row = self._sqlite.execute(
            "SELECT * FROM agents ORDER BY created_at ASC LIMIT 1"
        ).fetchone()
        if row is None:
            raise AgentNotFoundError("no active agent; complete Origin Sequence first")
        return row

    def _get_chat_provider(self) -> dict[str, Any]:
        provider = self._providers.get_active_provider("chat")
        if provider is None:
            raise ChatProviderUnavailableError("no active chat provider configured")
        return provider

    def _canary_downstream_quarantine(self, task_id: str) -> dict[str, Any] | None:
        """Detect ordinary-pipeline tasks under an exact-response authority canary."""
        linked = self._sqlite.execute(
            """
            SELECT a.canary_id, c.status
            FROM exact_response_authority_canary_attempts a
            JOIN exact_response_authority_canaries c ON c.canary_id = a.canary_id
            WHERE a.task_id = ?
            ORDER BY a.created_at DESC LIMIT 1
            """,
            (task_id,),
        ).fetchone()
        if linked is not None:
            return {"canary_id": str(linked["canary_id"]), "status": str(linked["status"])}

        task = self._sqlite.execute(
            "SELECT task_type, id FROM tasks WHERE id = ?",
            (task_id,),
        ).fetchone()
        if task is None:
            return None
        if str(task["task_type"]) != "canary" and not str(task["id"]).startswith("canary-task-"):
            return None
        active = self._sqlite.execute(
            """
            SELECT canary_id, status FROM exact_response_authority_canaries
            WHERE status IN ('active', 'paused', 'claimed')
            ORDER BY created_at DESC LIMIT 1
            """
        ).fetchone()
        if active is None:
            return None
        return {"canary_id": str(active["canary_id"]), "status": str(active["status"])}


    def _limited_production_downstream_quarantine(self, task_id: str) -> dict[str, Any] | None:
        """Detect ordinary tasks under an active exact-response limited production deployment."""
        linked = self._sqlite.execute(
            """
            SELECT a.deployment_id, d.status
            FROM exact_response_production_deployment_tasks a
            JOIN exact_response_production_deployments d ON d.deployment_id = a.deployment_id
            WHERE a.task_id = ?
            ORDER BY a.created_at DESC LIMIT 1
            """,
            (task_id,),
        ).fetchone()
        if linked is not None:
            return {"deployment_id": str(linked["deployment_id"]), "status": str(linked["status"])}
        active = self._sqlite.execute(
            """
            SELECT deployment_id, status FROM exact_response_production_deployments
            WHERE status IN ('active', 'paused', 'claimed')
            ORDER BY created_at DESC LIMIT 1
            """
        ).fetchone()
        if active is None:
            return None
        return {"deployment_id": str(active["deployment_id"]), "status": str(active["status"]), "pending_assignment": True}

    def _record_limited_production_consumer_skip(
        self,
        *,
        deployment_id: str,
        consumer: str,
        task_id: str,
        attempt_id: str,
    ) -> None:
        from app.exact_response_limited_production.quarantine import audit_consumer_skip

        audit = audit_consumer_skip(
            deployment_id=deployment_id,
            consumer=consumer,
            task_id=task_id,
            attempt_id=attempt_id,
        )
        self._sqlite.execute(
            """
            INSERT OR IGNORE INTO exact_response_production_consumer_audit (
                audit_id, deployment_id, consumer, decision, task_id, attempt_id,
                record_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(audit.get("audit_id") or ""),
                deployment_id,
                str(audit.get("consumer") or consumer),
                str(audit.get("decision") or "withheld_exact_response_authority_deployment"),
                task_id,
                attempt_id,
                json.dumps(audit),
                _utc_now(),
            ),
        )

    def _record_canary_consumer_skip(
        self,
        *,
        canary_id: str,
        consumer: str,
        task_id: str,
        attempt_id: str,
    ) -> None:
        from app.exact_response_authority_canary.quarantine import audit_consumer_skip

        audit = audit_consumer_skip(
            canary_id=canary_id,
            consumer=consumer,
            task_id=task_id,
            attempt_id=attempt_id,
        )
        self._sqlite.execute(
            """
            INSERT OR IGNORE INTO exact_response_authority_canary_consumer_audit (
                audit_id, canary_id, consumer, decision, task_id, attempt_id,
                record_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(audit.get("audit_id") or ""),
                canary_id,
                str(audit.get("consumer") or consumer),
                str(audit.get("decision") or "skipped_canary"),
                task_id,
                attempt_id,
                json.dumps(audit),
                _utc_now(),
            ),
        )

    async def submit_task(
        self,
        *,
        prompt: str,
        task_type: str,
        difficulty: str,
        domain: str,
        skill_ids: list[str] | None = None,
        response_contract: Mapping[str, Any] | None = None,
        require_response_contract: bool = False,
    ) -> TaskSubmitResponse:
        agent = self._get_active_agent()
        provider = self._get_chat_provider()
        lifecycle = SkillLifecycleService(self._sqlite, self._kuzu)

        selection_mode = "autonomous"
        selection_reason = ""
        candidate_reviews: list[dict[str, str]] = []
        resolved_skill_ids: list[str] = []

        if skill_ids is None:
            candidates, slot_capacity = _load_move_candidates(self._sqlite, lifecycle)
            selection = select_moves_autonomously(
                prompt=prompt,
                task_type=task_type,
                task_domain=domain,
                moves=candidates,
                slot_capacity=slot_capacity,
            )
            selection_mode = selection.selection_mode
            selection_reason = selection.selection_reason
            candidate_reviews = [
                {
                    "skill_id": review.skill_id,
                    "decision": review.decision,
                    "reason": review.reason,
                }
                for review in selection.candidate_reviews
            ]
            resolved_skill_ids = list(selection.selected_skill_ids)
        else:
            selection_mode = "operator_forced"
            selection_reason = "Operator/debug override: explicit skill_ids provided."
            resolved_skill_ids = list(skill_ids)

        selected_skills = resolve_selected_skills(self._sqlite, resolved_skill_ids)
        skill_addon = build_skill_system_addon(selected_skills)
        selected_move_texts = [skill_addon] if skill_addon.strip() else []

        compiled_contract = None
        if response_contract:
            try:
                compiled_contract = compile_main_agent_response_contract(dict(response_contract))
            except ResponseContractValidationError as exc:
                raise MainAgentPromptContractError("conflicting_response_contract") from exc
        elif require_response_contract:
            raise MainAgentPromptContractError("missing_response_contract")

        capability_category = str(domain or task_type or "general")
        retrieved_lessons = retrieve_failure_lessons(
            self._sqlite,
            agent_id=str(agent["id"]),
            capability_category=capability_category,
            domain=str(domain or capability_category),
        )
        learned_constraints_addon = build_learned_constraints_section(retrieved_lessons)
        learned_lines = [
            line.strip("- ").strip()
            for line in learned_constraints_addon.splitlines()
            if line.startswith("- ")
        ]

        if compiled_contract is not None or require_response_contract:
            provider_output_mode = str(provider.get("structured_output_mode") or "")
            audit = audit_prompt_components(
                base_governance=_MAIN_SYSTEM,
                response_contract=compiled_contract,
                learned_constraints=learned_lines,
                selected_moves=selected_move_texts,
                task_text=prompt,
                provider_output_mode=provider_output_mode,
            )
            if _audit_blocks_provider(
                audit.decision,
                require_response_contract=require_response_contract,
            ):
                raise MainAgentPromptContractError(audit.decision, audit)

        task_id = str(uuid.uuid4())
        attempt_id = str(uuid.uuid4())
        now = _utc_now()

        high_risk_decision = classify_high_risk_task(
            task_id=task_id,
            prompt=prompt,
            domain_hint=str(domain or "general"),
            actor="main_agent",
            has_strong_evaluator=True,
            truth_auditor_available=True,
            has_current_sources=False,
        )
        is_high_risk = high_risk_decision.decision != "not_high_risk"
        blocked = high_risk_decision.decision.startswith("blocked_")
        AuditLogger(self._sqlite).log(
            actor="system",
            action="high_risk_governance",
            resource=task_id,
            details=high_risk_decision.model_dump(),
            outcome="blocked" if blocked else "allowed",
        )
        if blocked:
            self._sqlite.execute(
                """
                INSERT INTO tasks (
                    id, user_prompt, task_type, difficulty, domain,
                    started_at, completed_at, status, high_risk_domain
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'blocked', 1)
                """,
                (task_id, prompt, task_type, difficulty, domain, now, now),
            )
            self._sqlite.commit()
            task_row = self._sqlite.execute(
                "SELECT * FROM tasks WHERE id = ?", (task_id,)
            ).fetchone()
            if task_row is not None:
                sync_task_to_kuzu(self._kuzu, task_row)
            return TaskSubmitResponse(
                task_id=task_id,
                status="blocked",
                xp_delta=0,
                attempt_status="blocked_high_risk",
                evaluation_status=high_risk_decision.decision,
                output=high_risk_decision.reason,
                selection_mode=selection_mode,
                selection_reason=selection_reason,
            )

        self._sqlite.execute(
            """
            INSERT INTO tasks (
                id, user_prompt, task_type, difficulty, domain,
                started_at, status, high_risk_domain
            ) VALUES (?, ?, ?, ?, ?, ?, 'running', ?)
            """,
            (task_id, prompt, task_type, difficulty, domain, now, 1 if is_high_risk else 0),
        )
        task_row = self._sqlite.execute(
            "SELECT * FROM tasks WHERE id = ?", (task_id,)
        ).fetchone()
        if task_row is not None:
            sync_task_to_kuzu(self._kuzu, task_row)

        lesson_context_fp = context_fingerprint(retrieved_lessons)
        persist_retrieval_events(
            self._sqlite,
            agent_id=str(agent["id"]),
            battle_id=task_id,
            task_id=task_id,
            lessons=retrieved_lessons,
            context_fingerprint=lesson_context_fp,
        )

        t0 = time.perf_counter()
        main_output = self._run_main_agent(
            provider,
            prompt,
            agent,
            response_contract_addon=compiled_contract.rendered if compiled_contract else "",
            skill_system_addon=skill_addon,
            learned_constraints_addon=learned_constraints_addon,
        )
        latency_ms = round((time.perf_counter() - t0) * 1000, 2)

        eval_trace = StructuredOutputTrace()
        truth_trace = StructuredOutputTrace()
        # ponytail: sequential pipeline — shared sqlite connection is not thread-safe
        # even with check_same_thread=False; upgrade path: per-thread read connections
        # or sqlite lock around provider_service DB access if parallel LLM calls return.
        try:
            eval_result = await asyncio.to_thread(
                self._run_evaluator, provider, prompt, main_output, eval_trace
            )
        except Exception as exc:
            eval_result = exc
        try:
            truth_result = await asyncio.to_thread(
                self._run_truth_auditor, provider, prompt, main_output, truth_trace
            )
        except Exception as exc:
            truth_result = exc
        try:
            unknown_result = await asyncio.to_thread(
                self._run_unknown_extractor, provider, prompt, main_output
            )
        except Exception as exc:
            unknown_result = exc

        evaluation_status = "scored"
        if isinstance(eval_result, StructuredOutputError):
            logger.warning(
                "Evaluator structured output failed provider=%s schema=%s: %s",
                getattr(eval_result, "provider_id", None),
                getattr(eval_result, "schema_name", None),
                eval_result,
            )
            eval_result = None
            evaluation_status = "unscorable"
        elif isinstance(eval_result, Exception):
            raise eval_result
        if isinstance(truth_result, StructuredOutputError):
            logger.warning(
                "Truth auditor structured output failed provider=%s schema=%s: %s",
                getattr(truth_result, "provider_id", None),
                getattr(truth_result, "schema_name", None),
                truth_result,
            )
            truth_result = None
        elif isinstance(truth_result, Exception):
            truth_result = None
        if isinstance(unknown_result, StructuredOutputError):
            logger.warning(
                "Unknown extractor structured output failed provider=%s schema=%s: %s",
                getattr(unknown_result, "provider_id", None),
                getattr(unknown_result, "schema_name", None),
                unknown_result,
            )
            unknown_result = None
        elif isinstance(unknown_result, Exception):
            unknown_result = None

        attempt_status = "completed"
        xp_delta: int | None = None
        completed_at = _utc_now()
        canary_quarantine = self._canary_downstream_quarantine(task_id)
        limited_production_quarantine = self._limited_production_downstream_quarantine(task_id)
        authority_quarantine = canary_quarantine or (
            None
            if limited_production_quarantine is None
            else {
                "canary_id": str(limited_production_quarantine.get("deployment_id") or ""),
                "deployment_id": str(limited_production_quarantine.get("deployment_id") or ""),
                "status": str(limited_production_quarantine.get("status") or ""),
                "limited_production": True,
            }
        )
        if canary_quarantine is not None:
            from app.services.exact_response_authority_canary_service import (
                ExactResponseAuthorityCanaryService,
            )

            ExactResponseAuthorityCanaryService(self._sqlite).ensure_tables()
        if limited_production_quarantine is not None:
            from app.services.exact_response_limited_production_service import (
                ExactResponseLimitedProductionService,
            )

            ExactResponseLimitedProductionService(self._sqlite).ensure_tables()

        self._sqlite.execute(
            """
            INSERT INTO task_attempts (
                id, task_id, agent_id, output, used_skill_ids_json, model_used, provider_id,
                latency_ms, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                attempt_id,
                task_id,
                agent["id"],
                main_output,
                used_skill_ids_json(selected_skills),
                provider["default_model"] or "local-model",
                provider["id"],
                latency_ms,
                attempt_status,
                completed_at,
            ),
        )

        evaluation_id: str | None = None
        truth_audit_id: str | None = None
        penalty_xp = 0
        evaluator_score = 0

        evidence_service = ProviderEvaluatorConfidenceEvidenceService(self._sqlite)

        if eval_result is not None:
            evaluation_id = str(uuid.uuid4())
            evaluator_score = eval_result.total_score
            self._sqlite.execute(
                """
                INSERT INTO evaluations (
                    id, task_attempt_id, completion_score, factuality_score,
                    instruction_score, usefulness_score, conciseness_score,
                    verdict, raw_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    evaluation_id,
                    attempt_id,
                    eval_result.completion_score,
                    eval_result.factuality_score,
                    eval_result.instruction_following,
                    eval_result.usefulness_score,
                    eval_result.conciseness_score,
                    eval_result.verdict,
                    eval_result.model_dump_json(),
                    completed_at,
                ),
            )
            evidence_service.persist_from_structured_trace(
                evaluation_type="task_evaluator",
                evaluation_id=evaluation_id,
                task_id=task_id,
                evaluator_agent_id="task_evaluator",
                trace=eval_trace,
                observed_at=completed_at,
            )
        elif evaluation_status == "unscorable":
            failed_eval_id = f"unscorable-{attempt_id}"
            evidence_service.persist_from_structured_trace(
                evaluation_type="task_evaluator",
                evaluation_id=failed_eval_id,
                task_id=task_id,
                evaluator_agent_id="task_evaluator",
                trace=eval_trace,
                observed_at=completed_at,
                metadata={"attempt_id": attempt_id, "blocked_mutation": True},
            )

        if truth_result is not None:
            truth_audit_id = str(uuid.uuid4())
            penalty_xp = truth_result.penalty_xp
            self._sqlite.execute(
                """
                INSERT INTO truth_audits (
                    id, task_attempt_id, unsupported_claims_json,
                    hallucination_detected, fake_source_detected,
                    uncertainty_handled_correctly, penalty_xp, raw_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    truth_audit_id,
                    attempt_id,
                    json.dumps(truth_result.unsupported_claims),
                    int(truth_result.hallucination_detected),
                    int(truth_result.fake_source_detected),
                    int(truth_result.uncertainty_handled_correctly),
                    truth_result.penalty_xp,
                    truth_result.model_dump_json(),
                    completed_at,
                ),
            )
            evidence_service.persist_from_structured_trace(
                evaluation_type="truth_auditor",
                evaluation_id=truth_audit_id,
                task_id=task_id,
                evaluator_agent_id="truth_auditor",
                trace=truth_trace,
                observed_at=completed_at,
            )
        elif truth_result is None and truth_trace.schema_validation_status == "invalid":
            failed_truth_id = f"unscorable-truth-{attempt_id}"
            evidence_service.persist_from_structured_trace(
                evaluation_type="truth_auditor",
                evaluation_id=failed_truth_id,
                task_id=task_id,
                evaluator_agent_id="truth_auditor",
                trace=truth_trace,
                observed_at=completed_at,
                metadata={"attempt_id": attempt_id, "blocked_mutation": True},
            )

        unknown_ids: list[str] = []
        if unknown_result is not None and authority_quarantine is None:
            for item in unknown_result.unknowns:
                unknown_id = str(uuid.uuid4())
                unknown_ids.append(unknown_id)
                self._sqlite.execute(
                    """
                    INSERT INTO unknowns (
                        id, task_id, description, unknown_type, priority,
                        researchable, skill_candidate, status, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, 'queued', ?, ?)
                    """,
                    (
                        unknown_id,
                        task_id,
                        item.description,
                        item.unknown_type,
                        item.priority,
                        int(item.researchable),
                        int(item.skill_candidate),
                        completed_at,
                        completed_at,
                    ),
                )

        if unknown_result is not None and authority_quarantine is not None:
            if authority_quarantine.get("limited_production"):
                self._record_limited_production_consumer_skip(
                    deployment_id=str(authority_quarantine["deployment_id"]),
                    consumer="unknowns",
                    task_id=task_id,
                    attempt_id=attempt_id,
                )
            else:
                self._record_canary_consumer_skip(
                    canary_id=str(authority_quarantine["canary_id"]),
                    consumer="unknowns",
                    task_id=task_id,
                    attempt_id=attempt_id,
                )

        xp_event_id: str | None = None
        if evaluation_status == "scored" and eval_result is not None and authority_quarantine is None:
            reliability_factor = GoldenEvalService(
                self._sqlite, self._providers
            ).get_reliability_factor()
            xp_delta = compute_final_xp(
                evaluator_score,
                difficulty,
                penalty_xp,
                reliability_factor=reliability_factor,
            )
            xp_event_id = str(uuid.uuid4())
            self._sqlite.execute(
                """
                INSERT INTO xp_ledger (
                    id, agent_id, task_id, event_type, xp_delta, reason,
                    source_evaluation_id, created_at
                ) VALUES (?, ?, ?, 'task_reward', ?, ?, ?, ?)
                """,
                (
                    xp_event_id,
                    agent["id"],
                    task_id,
                    xp_delta,
                    f"task {task_id} evaluation",
                    evaluation_id,
                    completed_at,
                ),
            )
            sync_agent_growth_state_from_ledger(
                self._sqlite, self._kuzu, str(agent["id"])
            )

        if evaluation_status == "scored" and eval_result is not None and authority_quarantine is not None:
            if authority_quarantine.get("limited_production"):
                self._record_limited_production_consumer_skip(
                    deployment_id=str(authority_quarantine["deployment_id"]),
                    consumer="xp_ledger",
                    task_id=task_id,
                    attempt_id=attempt_id,
                )
            else:
                self._record_canary_consumer_skip(
                    canary_id=str(authority_quarantine["canary_id"]),
                    consumer="xp_ledger",
                    task_id=task_id,
                    attempt_id=attempt_id,
                )

        if selected_skills and authority_quarantine is None:
            battle_metadata = {
                "selection_reason": selection_reason,
                "candidate_reviews": candidate_reviews,
            }
            for index, skill in enumerate(selected_skills):
                outcome = review_usage_outcome(
                    selected=True,
                    applied=skill.applied,
                    evaluation_status=evaluation_status,
                    eval_result=eval_result if isinstance(eval_result, EvaluationResult) else None,
                    truth_result=truth_result if isinstance(truth_result, TruthAuditResult) else None,
                )
                skill_reason = selection_reason
                if selection_mode == "autonomous":
                    for review in candidate_reviews:
                        if review["skill_id"] == skill.id and review["decision"] == "selected":
                            skill_reason = review["reason"]
                            break
                metadata = battle_metadata if index == 0 else None
                lifecycle.record_usage(
                    skill_id=skill.id,
                    task_id=task_id,
                    selected=int(outcome.selected),
                    applied=int(outcome.applied),
                    helped=int(outcome.helped),
                    hurt=int(outcome.hurt),
                    irrelevant=int(outcome.irrelevant),
                    score_before=outcome.score_before,
                    score_after=outcome.score_after,
                    evaluator_notes=build_usage_evaluator_notes(
                        outcome.evaluator_notes,
                        selection_mode=selection_mode,
                        skill_decision_reason=skill_reason,
                        battle_metadata=metadata,
                    ),
                    created_at=completed_at,
                )

        if selected_skills and authority_quarantine is not None:
            if authority_quarantine.get("limited_production"):
                self._record_limited_production_consumer_skip(
                    deployment_id=str(authority_quarantine["deployment_id"]),
                    consumer="skill_usage",
                    task_id=task_id,
                    attempt_id=attempt_id,
                )
            else:
                self._record_canary_consumer_skip(
                    canary_id=str(authority_quarantine["canary_id"]),
                    consumer="skill_usage",
                    task_id=task_id,
                    attempt_id=attempt_id,
                )

        if canary_quarantine is not None and response_contract:
            from app.services.exact_response_authority_canary_service import (
                ExactResponseAuthorityCanaryService,
            )

            ExactResponseAuthorityCanaryService(self._sqlite).process_ordinary_attempt(
                task_authoritative={
                    "task_id": task_id,
                    "task_prompt": prompt,
                    "verification_profile": "exact_response_contract",
                    "task_metadata": {
                        "authority_canary_id": str(canary_quarantine["canary_id"]),
                    },
                    "response_contract": dict(response_contract),
                    "semantic_requirements": [],
                },
                raw_response=main_output,
                task_attempt_id=attempt_id,
                task_id=task_id,
                canary_id=str(canary_quarantine["canary_id"]),
            )
        elif (
            limited_production_quarantine is not None
            and response_contract
            and not limited_production_quarantine.get("pending_assignment")
        ):
            from app.services.exact_response_limited_production_service import (
                ExactResponseLimitedProductionService,
            )

            ExactResponseLimitedProductionService(self._sqlite).process_ordinary_attempt(
                task_authoritative={
                    "task_id": task_id,
                    "task_prompt": prompt,
                    "verification_profile": "exact_response_contract",
                    "task_metadata": {
                        "authority_deployment_id": str(
                            limited_production_quarantine["deployment_id"]
                        ),
                    },
                    "response_contract": dict(response_contract),
                    "semantic_requirements": [],
                },
                raw_response=main_output,
                task_attempt_id=attempt_id,
                task_id=task_id,
                deployment_id=str(limited_production_quarantine["deployment_id"]),
                stub_mode=False,
                test_mode=False,
                fixture_mode=False,
                provider_request_id=attempt_id,
                requested_provider=str(provider.get("id") or ""),
                requested_model=str(provider.get("default_model") or ""),
                resolved_provider=str(provider.get("id") or ""),
                resolved_model=str(provider.get("default_model") or "local-model"),
            )
        elif limited_production_quarantine is not None and response_contract:
            # Active deployment: assign + process for exact-response contracts.
            from app.services.exact_response_limited_production_service import (
                ExactResponseLimitedProductionService,
            )

            ExactResponseLimitedProductionService(self._sqlite).process_ordinary_attempt(
                task_authoritative={
                    "task_id": task_id,
                    "task_prompt": prompt,
                    "verification_profile": "exact_response_contract",
                    "task_metadata": {
                        "authority_deployment_id": str(
                            limited_production_quarantine["deployment_id"]
                        ),
                    },
                    "response_contract": dict(response_contract),
                    "semantic_requirements": [],
                },
                raw_response=main_output,
                task_attempt_id=attempt_id,
                task_id=task_id,
                deployment_id=str(limited_production_quarantine["deployment_id"]),
                stub_mode=False,
                test_mode=False,
                fixture_mode=False,
                provider_request_id=attempt_id,
                requested_provider=str(provider.get("id") or ""),
                requested_model=str(provider.get("default_model") or ""),
                resolved_provider=str(provider.get("id") or ""),
                resolved_model=str(provider.get("default_model") or "local-model"),
            )

        final_status = "completed" if evaluation_status != "unscorable" else "unscorable"
        self._sqlite.execute(
            """
            UPDATE tasks SET status = ?, completed_at = ? WHERE id = ?
            """,
            (final_status, completed_at, task_id),
        )

        self._persist_kuzu(
            agent_id=agent["id"],
            task_id=task_id,
            attempt_id=attempt_id,
            attempt_status=attempt_status,
            evaluation_status=evaluation_status,
            evaluation_id=evaluation_id,
            evaluator_score=evaluator_score,
            eval_verdict=eval_result.verdict if eval_result else "unscorable",
            truth_audit_id=truth_audit_id,
            penalty_xp=penalty_xp,
            unknown_ids=unknown_ids,
            xp_event_id=xp_event_id,
            xp_delta=xp_delta or 0,
            completed_at=completed_at,
        )
        self._sqlite.commit()

        learning_payload: PostBattleLearningSummary | None = None
        try:
            cycle = maybe_run_post_battle_learning_cycle(
                self._sqlite,
                self._kuzu,
                AuditLogger(self._sqlite),
                task_id=task_id,
                evaluation_status=evaluation_status,
                truth_result=truth_result
                if isinstance(truth_result, TruthAuditResult)
                else None,
                xp_sync_succeeded=xp_event_id is not None,
                enabled=(
                    self._config.post_battle_learning_enabled
                    if self._config is not None
                    else True
                )
                and authority_quarantine is None,
                mastery_xp_reward=self._config.mastery_xp_reward
                if self._config is not None
                else MASTERY_XP_REWARD,
                agent_id=agent["id"],
                provider_service=self._providers,
                data_dir=self._config.data_dir if self._config is not None else None,
            )
            audit_row = load_post_battle_learning_summaries(
                self._sqlite, [task_id]
            ).get(task_id)
            if audit_row:
                learning_payload = _learning_summary_schema(
                    audit_row,
                    sqlite=self._sqlite,
                    kuzu_conn=self._kuzu,
                    agent_id=agent["id"],
                    task_id=task_id,
                )
            elif cycle.ran or cycle.reason:
                learning_payload = PostBattleLearningSummary(
                    ran=cycle.ran,
                    reason=cycle.reason,
                    skillsmith=cycle.skillsmith,
                    governance=cycle.governance,
                    probation_review=cycle.probation_review,
                    errors=cycle.errors,
                    summary_lines=format_learning_summary_lines_with_mastery(
                        self._sqlite,
                        {
                            "cycle_ran": cycle.ran,
                            "proposals_created": cycle.skillsmith.get(
                                "proposals_created", 0
                            ),
                            "governance_decisions": cycle.governance,
                            "probation_decisions": cycle.probation_review,
                            "mastery_decisions": cycle.mastery_review,
                            "evolution_review": cycle.evolution_review,
                            "avatar_genome_review": cycle.avatar_genome_review,
                            "avatar_image_review": cycle.avatar_image_review,
                        },
                        task_id=task_id,
                        kuzu_conn=self._kuzu,
                        agent_id=agent["id"],
                    ),
                )
        except Exception:
            logger.exception(
                "post-battle learning cycle failed task_id=%s", task_id
            )
        if authority_quarantine is not None:
            if authority_quarantine.get("limited_production"):
                self._record_limited_production_consumer_skip(
                    deployment_id=str(authority_quarantine["deployment_id"]),
                    consumer="post_battle_learning",
                    task_id=task_id,
                    attempt_id=attempt_id,
                )
            else:
                self._record_canary_consumer_skip(
                    canary_id=str(authority_quarantine["canary_id"]),
                    consumer="post_battle_learning",
                    task_id=task_id,
                    attempt_id=attempt_id,
                )

        try:
            from app.services.task_outcome_shadow_governance_service import (
                TaskOutcomeShadowGovernanceService,
            )

            TaskOutcomeShadowGovernanceService(self._sqlite).run_shadow_after_battle(
                attempt_id=attempt_id,
                task_id=task_id,
                request_id=f"shadow-live-{attempt_id}",
            )
        except Exception:
            logger.exception("shadow task-outcome governance failed attempt_id=%s", attempt_id)

        move_usage = _move_usage_for_tasks(self._sqlite, [task_id]).get(task_id, [])

        return TaskSubmitResponse(
            task_id=task_id,
            status=final_status,
            xp_delta=xp_delta,
            attempt_status=attempt_status,
            evaluation_status=evaluation_status,
            output=main_output,
            selection_mode=selection_mode,
            selection_reason=selection_reason,
            move_usage=move_usage,
            post_battle_learning=learning_payload,
        )

    def list_tasks(self, *, limit: int = 50, offset: int = 0) -> tuple[list[dict[str, Any]], int]:
        """Return task history rows with latest attempt joins and total count."""
        limit = max(1, min(limit, 100))
        offset = max(0, offset)
        total_row = self._sqlite.execute("SELECT COUNT(*) AS n FROM tasks").fetchone()
        total = int(total_row["n"]) if total_row else 0

        rows = self._sqlite.execute(
            """
            SELECT
                t.id,
                t.user_prompt,
                t.status,
                t.started_at,
                t.completed_at,
                t.difficulty,
                t.domain,
                ta.output AS attempt_output,
                ta.model_used,
                ta.latency_ms,
                ta.status AS attempt_status,
                e.completion_score,
                e.factuality_score,
                e.instruction_score,
                e.usefulness_score,
                e.conciseness_score,
                e.verdict,
                tr.hallucination_detected,
                tr.fake_source_detected,
                tr.unsupported_claims_json,
                tr.penalty_xp,
                xl.xp_delta
            FROM tasks t
            LEFT JOIN task_attempts ta ON ta.id = (
                SELECT id FROM task_attempts
                WHERE task_id = t.id
                ORDER BY created_at DESC
                LIMIT 1
            )
            LEFT JOIN evaluations e ON e.task_attempt_id = ta.id
            LEFT JOIN truth_audits tr ON tr.task_attempt_id = ta.id
            LEFT JOIN xp_ledger xl ON xl.task_id = t.id AND xl.event_type = 'task_reward'
            ORDER BY COALESCE(t.started_at, t.completed_at, '') DESC
            LIMIT ? OFFSET ?
            """,
            (limit, offset),
        ).fetchall()

        if not rows:
            return [], total

        task_ids = [row["id"] for row in rows]
        placeholders = ",".join("?" for _ in task_ids)
        unknown_rows = self._sqlite.execute(
            f"""
            SELECT task_id, description, unknown_type, priority, status
            FROM unknowns
            WHERE task_id IN ({placeholders})
            ORDER BY created_at ASC
            """,
            task_ids,
        ).fetchall()
        unknowns_by_task: dict[str, list[dict[str, str]]] = {}
        for urow in unknown_rows:
            unknowns_by_task.setdefault(urow["task_id"], []).append(
                {
                    "description": urow["description"],
                    "unknown_type": urow["unknown_type"],
                    "priority": urow["priority"],
                    "status": urow["status"],
                }
            )

        move_usage_by_task = _move_usage_for_tasks(self._sqlite, task_ids)
        learning_by_task = load_post_battle_learning_summaries(self._sqlite, task_ids)
        agent_row = self._sqlite.execute(
            "SELECT id FROM agents ORDER BY created_at ASC LIMIT 1"
        ).fetchone()
        agent_id = str(agent_row["id"]) if agent_row else None
        battle_selection_meta: dict[str, dict[str, object]] = {}
        if task_ids:
            placeholders = ",".join("?" for _ in task_ids)
            meta_rows = self._sqlite.execute(
                f"""
                SELECT task_id, evaluator_notes
                FROM skill_usage
                WHERE task_id IN ({placeholders})
                ORDER BY created_at ASC
                """,
                task_ids,
            ).fetchall()
            for meta_row in meta_rows:
                task_key = str(meta_row["task_id"])
                if task_key in battle_selection_meta:
                    continue
                notes = parse_usage_evaluator_notes(str(meta_row["evaluator_notes"] or ""))
                if notes:
                    battle_selection_meta[task_key] = notes

        items: list[dict[str, Any]] = []
        for row in rows:
            unsupported: list[str] = []
            if row["unsupported_claims_json"]:
                try:
                    parsed = json.loads(row["unsupported_claims_json"])
                    if isinstance(parsed, list):
                        unsupported = [str(x) for x in parsed]
                except json.JSONDecodeError:
                    unsupported = []

            attempt = None
            if row["attempt_output"] is not None:
                attempt = {
                    "output": row["attempt_output"],
                    "model_used": row["model_used"] or "",
                    "latency_ms": row["latency_ms"],
                }

            evaluation = None
            if row["completion_score"] is not None:
                evaluation = {
                    "completion_score": row["completion_score"],
                    "factuality_score": row["factuality_score"],
                    "instruction_score": row["instruction_score"],
                    "usefulness_score": row["usefulness_score"],
                    "conciseness_score": row["conciseness_score"],
                    "verdict": row["verdict"],
                }

            truth_audit = None
            if row["hallucination_detected"] is not None:
                truth_audit = {
                    "hallucination_detected": bool(row["hallucination_detected"]),
                    "fake_source_detected": bool(row["fake_source_detected"]),
                    "unsupported_claims_json": unsupported,
                    "penalty_xp": row["penalty_xp"] or 0,
                }

            items.append(
                {
                    "id": row["id"],
                    "user_prompt": row["user_prompt"],
                    "status": row["status"],
                    "started_at": row["started_at"],
                    "completed_at": row["completed_at"],
                    "difficulty": row["difficulty"],
                    "domain": row["domain"],
                    "attempt": attempt,
                    "evaluation": evaluation,
                    "truth_audit": truth_audit,
                    "unknowns": unknowns_by_task.get(row["id"], []),
                    "xp_delta": row["xp_delta"],
                    "selection_mode": battle_selection_meta.get(row["id"], {}).get(
                        "selection_mode"
                    ),
                    "selection_reason": battle_selection_meta.get(row["id"], {}).get(
                        "selection_reason"
                    ),
                    "move_usage": move_usage_by_task.get(row["id"], []),
                    "post_battle_learning": _learning_summary_schema(
                        learning_by_task.get(row["id"]),
                        sqlite=self._sqlite,
                        kuzu_conn=self._kuzu,
                        agent_id=agent_id,
                        task_id=str(row["id"]),
                    ),
                }
            )

        return items, total

    def _run_main_agent(
        self,
        provider: dict[str, Any],
        prompt: str,
        agent: sqlite3.Row,
        *,
        response_contract_addon: str = "",
        skill_system_addon: str = "",
        learned_constraints_addon: str = "",
    ) -> str:
        system = compile_main_agent_system(
            base_system=_MAIN_SYSTEM,
            agent_name=str(agent["name"]),
            response_contract_addon=response_contract_addon,
            learned_constraints_addon=learned_constraints_addon,
            skill_system_addon=skill_system_addon,
        )
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ]
        return self._providers.chat_completion(provider, messages)

    def _run_evaluator(
        self,
        provider: dict[str, Any],
        prompt: str,
        output: str,
        trace: StructuredOutputTrace | None = None,
    ) -> EvaluationResult:
        user_prompt = (
            f"Task prompt:\n{prompt}\n\nAgent response:\n{output}\n\n"
            f"Return scores and verdict. Suggested verdict from total: "
            f"{verdict_from_score(0)} (recompute from your scores)."
        )
        return self._providers.request_structured_output(
            provider,
            "EvaluationResult",
            user_prompt,
            system_prompt=_EVALUATOR_SYSTEM,
            trace=trace,
        )

    def _run_truth_auditor(
        self,
        provider: dict[str, Any],
        prompt: str,
        output: str,
        trace: StructuredOutputTrace | None = None,
    ) -> TruthAuditResult:
        user_prompt = f"Task prompt:\n{prompt}\n\nAgent response:\n{output}"
        return self._providers.request_structured_output(
            provider,
            "TruthAuditResult",
            user_prompt,
            system_prompt=_TRUTH_SYSTEM,
            trace=trace,
        )

    def _run_unknown_extractor(
        self, provider: dict[str, Any], prompt: str, output: str
    ) -> UnknownExtractionResult:
        user_prompt = f"Task prompt:\n{prompt}\n\nAgent response:\n{output}"
        return self._providers.request_structured_output(
            provider, "UnknownExtractionResult", user_prompt, system_prompt=_UNKNOWN_SYSTEM
        )

    def _persist_kuzu(
        self,
        *,
        agent_id: str,
        task_id: str,
        attempt_id: str,
        attempt_status: str,
        evaluation_status: str,
        evaluation_id: str | None,
        evaluator_score: int,
        eval_verdict: str,
        truth_audit_id: str | None,
        penalty_xp: int,
        unknown_ids: list[str],
        xp_event_id: str | None,
        xp_delta: int,
        completed_at: str,
    ) -> None:
        task_row = self._sqlite.execute(
            "SELECT * FROM tasks WHERE id = ?", (task_id,)
        ).fetchone()
        if task_row is not None:
            sync_task_to_kuzu(self._kuzu, task_row)
        self._kuzu.execute(
            """
            CREATE (a:TaskAttempt {
                id: $id, task_id: $task_id, agent_id: $agent_id,
                status: $status, created_at: $ts
            })
            """,
            {
                "id": attempt_id,
                "task_id": task_id,
                "agent_id": agent_id,
                "status": attempt_status,
                "ts": completed_at,
            },
        )
        self._kuzu.execute(
            """
            MATCH (t:Task {id: $task_id}), (att:TaskAttempt {id: $attempt_id})
            CREATE (t)-[:TASK_HAS_ATTEMPT {created_at: $ts}]->(att)
            """,
            {"task_id": task_id, "attempt_id": attempt_id, "ts": completed_at},
        )
        self._kuzu.execute(
            """
            MATCH (ag:Agent {id: $agent_id}), (t:Task {id: $task_id})
            CREATE (ag)-[:AGENT_COMPLETED_TASK {completed_at: $ts}]->(t)
            """,
            {"agent_id": agent_id, "task_id": task_id, "ts": completed_at},
        )

        if evaluation_id:
            self._kuzu.execute(
                """
                CREATE (e:Evaluation {
                    id: $id, task_attempt_id: $attempt_id, verdict: $verdict,
                    total_score: $score, created_at: $ts
                })
                """,
                {
                    "id": evaluation_id,
                    "attempt_id": attempt_id,
                    "verdict": eval_verdict,
                    "score": evaluator_score,
                    "ts": completed_at,
                },
            )
            self._kuzu.execute(
                """
                MATCH (e:Evaluation {id: $eval_id}), (att:TaskAttempt {id: $attempt_id})
                CREATE (e)-[:EVALUATION_SCORED_ATTEMPT {scored_at: $ts}]->(att)
                """,
                {"eval_id": evaluation_id, "attempt_id": attempt_id, "ts": completed_at},
            )

        if truth_audit_id:
            self._kuzu.execute(
                """
                CREATE (ta:TruthAudit {
                    id: $id, task_attempt_id: $attempt_id, penalty_xp: $penalty,
                    created_at: $ts
                })
                """,
                {
                    "id": truth_audit_id,
                    "attempt_id": attempt_id,
                    "penalty": penalty_xp,
                    "ts": completed_at,
                },
            )

        for unknown_id in unknown_ids:
            row = self._sqlite.execute(
                "SELECT description, unknown_type, status FROM unknowns WHERE id = ?",
                (unknown_id,),
            ).fetchone()
            if row is None:
                continue
            self._kuzu.execute(
                """
                CREATE (u:Unknown {
                    id: $id, task_id: $task_id, description: $description,
                    unknown_type: $utype, status: $status, created_at: $ts
                })
                """,
                {
                    "id": unknown_id,
                    "task_id": task_id,
                    "description": row["description"],
                    "utype": row["unknown_type"],
                    "status": row["status"],
                    "ts": completed_at,
                },
            )
            self._kuzu.execute(
                """
                MATCH (t:Task {id: $task_id}), (u:Unknown {id: $unknown_id})
                CREATE (t)-[:TASK_PRODUCED_UNKNOWN {created_at: $ts}]->(u)
                """,
                {"task_id": task_id, "unknown_id": unknown_id, "ts": completed_at},
            )

        if xp_event_id:
            self._kuzu.execute(
                """
                CREATE (x:XPEvent {
                    id: $id, agent_id: $agent_id, xp_delta: $delta,
                    event_type: 'task_reward', created_at: $ts
                })
                """,
                {
                    "id": xp_event_id,
                    "agent_id": agent_id,
                    "delta": xp_delta,
                    "ts": completed_at,
                },
            )
            self._kuzu.execute(
                """
                MATCH (t:Task {id: $task_id}), (x:XPEvent {id: $xp_id})
                CREATE (t)-[:TASK_EARNED_XP {recorded_at: $ts}]->(x)
                """,
                {"task_id": task_id, "xp_id": xp_event_id, "ts": completed_at},
            )
