"""Main agent task execution loop and post-task evaluation pipeline."""

from __future__ import annotations

import asyncio
import json
import logging
import sqlite3
import time
import uuid
from datetime import datetime, timezone
from typing import Any

import kuzu

from app.schemas.tasks import TaskSubmitResponse
from app.schemas.validation_schemas import (
    EvaluationResult,
    TruthAuditResult,
    UnknownExtractionResult,
)
from app.db.kuzudb import sync_task_to_kuzu
from app.services.provider_service import ProviderService, StructuredOutputError
from app.services.golden_eval_service import GoldenEvalService
from app.services.skill_lifecycle_service import SkillLifecycleService
from app.services.skill_usage_service import (
    build_skill_system_addon,
    resolve_selected_skills,
    review_usage_outcome,
    used_skill_ids_json,
)
from app.services.xp_service import (
    compute_final_xp,
    sync_agent_growth_state_from_ledger,
    verdict_from_score,
)


logger = logging.getLogger(__name__)


class AgentNotFoundError(Exception):
    pass


class ChatProviderUnavailableError(Exception):
    pass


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


class AgentLoopService:
    def __init__(
        self,
        sqlite: sqlite3.Connection,
        kuzu: kuzu.Connection,
        provider_service: ProviderService,
    ) -> None:
        self._sqlite = sqlite
        self._kuzu = kuzu
        self._providers = provider_service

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

    async def submit_task(
        self,
        *,
        prompt: str,
        task_type: str,
        difficulty: str,
        domain: str,
        skill_ids: list[str] | None = None,
    ) -> TaskSubmitResponse:
        agent = self._get_active_agent()
        provider = self._get_chat_provider()
        selected_skills = resolve_selected_skills(self._sqlite, skill_ids)
        skill_addon = build_skill_system_addon(selected_skills)
        task_id = str(uuid.uuid4())
        attempt_id = str(uuid.uuid4())
        now = _utc_now()

        self._sqlite.execute(
            """
            INSERT INTO tasks (
                id, user_prompt, task_type, difficulty, domain,
                started_at, status, high_risk_domain
            ) VALUES (?, ?, ?, ?, ?, ?, 'running', 0)
            """,
            (task_id, prompt, task_type, difficulty, domain, now),
        )
        task_row = self._sqlite.execute(
            "SELECT * FROM tasks WHERE id = ?", (task_id,)
        ).fetchone()
        if task_row is not None:
            sync_task_to_kuzu(self._kuzu, task_row)

        t0 = time.perf_counter()
        main_output = self._run_main_agent(
            provider, prompt, agent, skill_system_addon=skill_addon
        )
        latency_ms = round((time.perf_counter() - t0) * 1000, 2)

        eval_result, truth_result, unknown_result = await asyncio.gather(
            asyncio.to_thread(self._run_evaluator, provider, prompt, main_output),
            asyncio.to_thread(self._run_truth_auditor, provider, prompt, main_output),
            asyncio.to_thread(self._run_unknown_extractor, provider, prompt, main_output),
            return_exceptions=True,
        )

        evaluation_status = "scored"
        # intentional orchestration branches: gather(return_exceptions=True) may
        # surface StructuredOutputError; clear only after typed catch (never from
        # provider returning None). Downstream guards skip score/XP/persist.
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

        unknown_ids: list[str] = []
        if unknown_result is not None:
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

        xp_event_id: str | None = None
        if evaluation_status == "scored" and eval_result is not None:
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

        if selected_skills:
            lifecycle = SkillLifecycleService(self._sqlite, self._kuzu)
            for skill in selected_skills:
                outcome = review_usage_outcome(
                    selected=True,
                    applied=skill.applied,
                    evaluation_status=evaluation_status,
                    eval_result=eval_result if isinstance(eval_result, EvaluationResult) else None,
                    truth_result=truth_result if isinstance(truth_result, TruthAuditResult) else None,
                )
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
                    evaluator_notes=outcome.evaluator_notes,
                    created_at=completed_at,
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

        return TaskSubmitResponse(
            task_id=task_id,
            status=final_status,
            xp_delta=xp_delta,
            attempt_status=attempt_status,
            evaluation_status=evaluation_status,
            output=main_output,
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
                }
            )

        return items, total

    def _run_main_agent(
        self,
        provider: dict[str, Any],
        prompt: str,
        agent: sqlite3.Row,
        *,
        skill_system_addon: str = "",
    ) -> str:
        system = f"{_MAIN_SYSTEM}\nAgent name: {agent['name']}"
        if skill_system_addon:
            system = f"{system}\n\n{skill_system_addon}"
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ]
        return self._providers.chat_completion(provider, messages)

    def _run_evaluator(
        self, provider: dict[str, Any], prompt: str, output: str
    ) -> EvaluationResult:
        user_prompt = (
            f"Task prompt:\n{prompt}\n\nAgent response:\n{output}\n\n"
            f"Return scores and verdict. Suggested verdict from total: "
            f"{verdict_from_score(0)} (recompute from your scores)."
        )
        return self._providers.request_structured_output(
            provider, "EvaluationResult", user_prompt, system_prompt=_EVALUATOR_SYSTEM
        )

    def _run_truth_auditor(
        self, provider: dict[str, Any], prompt: str, output: str
    ) -> TruthAuditResult:
        user_prompt = f"Task prompt:\n{prompt}\n\nAgent response:\n{output}"
        return self._providers.request_structured_output(
            provider, "TruthAuditResult", user_prompt, system_prompt=_TRUTH_SYSTEM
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
