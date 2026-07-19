"""Shadow RouterBot frontier capability comparison (D-097F–P)."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Callable

import kuzu

from app.config import AppConfig
from app.golden_eval.suites import active_case_list, get_suite
from app.remediation.routerbot_comparison_suite import (
    CONFIRMATION_SUITE_ID,
    CONFIRMATION_SUITE_VERSION,
    SUITE_ID,
    SUITE_VERSION,
    build_comparison_suite,
    suite_fingerprint,
)
from app.remediation.routerbot_selection_policy import (
    DEFAULT_ROUTERBOT_SELECTION_POLICY,
    RouterBotFrontierSelectionPolicy,
)
from app.schemas.validation_schemas import EvaluationResult, TruthAuditResult
from app.services.autonomous_move_selector_service import select_moves_autonomously
from app.services.evolution_evaluation_confidence_gate_service import (
    validate_evaluation_confidence,
)
from app.services.golden_eval_execution_service import EVALUATOR_SYSTEM, MAIN_SYSTEM
from app.services.lm_studio_failsafe_service import LmStudioFailsafeService
from app.services.main_agent_context_service import (
    build_learned_constraints_section,
    compile_main_agent_system,
    context_fingerprint,
)
from app.services.main_agent_response_contract_service import (
    compile_main_agent_response_contract,
)
from app.services.provider_evaluator_confidence_evidence_service import (
    ProviderEvaluatorConfidenceEvidenceService,
)
from app.services.provider_service import ProviderService, StructuredOutputError, StructuredOutputTrace
from app.services.remediation_behavior_metrics_service import (
    build_behavior_metrics,
    detect_evaluator_shape,
    measure_formatting_behavior,
)
from app.services.routerbot_circuit_service import RouterBotCircuit
from app.services.routerbot_runtime_service import RouterBotRuntimeService
from app.services.skill_lifecycle_service import SkillLifecycleService
from app.services.skill_usage_service import build_skill_system_addon, resolve_selected_skills

D096V_CAMPAIGN_ID = "grc-9893b42feb85d027556f347310a76f4f"
D096V_BASELINE_TRUSTED_SUCCESS_RATIO = 0.0

_PASS_VERDICTS = frozenset({"excellent", "pass"})
_TRUSTED_PECE = frozenset({"trusted", "watch"})
_UNTRUSTED_PECE = frozenset(
    {
        "untrusted",
        "missing_evidence",
        "legacy_missing",
        "invalid_structured_output",
        "failed_schema_validation",
        "failed_calibration",
        "insufficient_reliability",
        "inconsistent_linkage",
        "limited",
    }
)

GENERATION_POLICY = {
    "temperature": 0.0,
    "top_p": 1.0,
    "max_tokens": 2048,
    "stop_policy": "default",
    "timeout_seconds": 120,
    "structured_output_request": False,
    "accepted_output_retry": False,
    "fallback_during_comparison": False,
}


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _stable_digest(payload: object) -> str:
    encoded = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


def deterministic_comparison_id(request_id: str, suite_id: str, suite_version: str) -> str:
    return "rbcmp-" + _stable_digest(
        {"request_id": request_id, "suite_id": suite_id, "suite_version": suite_version}
    )[:28]


def _load_move_candidates(
    sqlite: sqlite3.Connection, kuzu_conn: kuzu.Connection | None
) -> tuple[list[Any], int]:
    from app.services.agent_loop_service import _load_move_candidates as load_moves

    if kuzu_conn is None:
        # ponytail: sqlite-only path for shadow comparison without Kuzu session
        row = sqlite.execute(
            "SELECT level FROM agents ORDER BY created_at ASC LIMIT 1"
        ).fetchone()
        if row is None:
            return [], 0
        level = int(row["level"])
        from app.services.agent_loop_service import _move_slot_capacity

        capacity = _move_slot_capacity(level)
        rows = sqlite.execute(
            """
            SELECT * FROM skills
            WHERE status IN ('active', 'probation', 'mastered')
               OR (pinned = 1 AND status NOT IN ('archived', 'rejected'))
            ORDER BY pinned DESC, last_used_at DESC
            LIMIT ?
            """,
            (capacity,),
        ).fetchall()
        from app.services.agent_loop_service import _row_to_move_skill
        from app.services.skill_usage_service import aggregate_usage_for_skills

        skill_ids = [str(r["id"]) for r in rows]
        usage_stats = aggregate_usage_for_skills(sqlite, skill_ids)
        return [_row_to_move_skill(r, usage_stats) for r in rows], capacity

    lifecycle = SkillLifecycleService(sqlite, kuzu_conn)
    return load_moves(sqlite, lifecycle)


class RouterBotCapabilityComparisonService:
    def __init__(
        self,
        sqlite: sqlite3.Connection,
        provider_service: ProviderService,
        config: AppConfig,
        *,
        kuzu_conn: kuzu.Connection | None = None,
        routerbot: RouterBotRuntimeService | None = None,
        circuit: RouterBotCircuit | None = None,
        lm_failsafe: LmStudioFailsafeService | None = None,
        chat_executor: Callable[..., Any] | None = None,
    ) -> None:
        self._sqlite = sqlite
        self._providers = provider_service
        self._config = config
        self._kuzu = kuzu_conn
        self._routerbot = routerbot or RouterBotRuntimeService(config.routerbot)
        self._circuit = circuit or RouterBotCircuit()
        self._lm_failsafe = lm_failsafe or LmStudioFailsafeService(config.lm_studio_failsafe)
        self._chat_executor = chat_executor

    def snapshot_global_config(self) -> dict[str, Any]:
        chat = self._providers.get_active_provider("chat")
        providers = self._providers.list_providers()
        return {
            "main_agent_provider": chat.get("name") if chat else None,
            "main_agent_model": chat.get("default_model") if chat else None,
            "providers": [
                {
                    "role": p["provider_role"],
                    "name": p["name"],
                    "model": p["default_model"],
                    "base_url": p["base_url"],
                }
                for p in providers
            ],
            "fingerprint": _stable_digest(
                [
                    {
                        "role": p["provider_role"],
                        "name": p["name"],
                        "model": p["default_model"],
                    }
                    for p in providers
                ]
            ),
        }

    def resolve_d096v_baseline(self) -> dict[str, Any]:
        row = self._sqlite.execute(
            """
            SELECT campaign_id, campaign_request_id, policy_version, governance_decision
            FROM golden_eval_remediation_campaigns
            WHERE campaign_id = ?
            """,
            (D096V_CAMPAIGN_ID,),
        ).fetchone()
        chat = self._providers.get_active_provider("chat")
        return {
            "campaign_id": D096V_CAMPAIGN_ID,
            "campaign_request_id": str(row["campaign_request_id"]) if row else "d096-adaptive-remediation-3",
            "provider": chat.get("name") if chat else "local_lmstudio_chat",
            "requested_model": chat.get("default_model") if chat else "local-model",
            "resolved_model": chat.get("default_model") if chat else "local-model",
            "route": "",
            "base_url": chat.get("base_url") if chat else "",
            "temperature": GENERATION_POLICY["temperature"],
            "top_p": GENERATION_POLICY["top_p"],
            "max_output_tokens": GENERATION_POLICY["max_tokens"],
            "structured_output_mode": chat.get("structured_output_mode") if chat else "",
            "fallback_use": False,
            "trusted_success_ratio": D096V_BASELINE_TRUSTED_SUCCESS_RATIO,
            "routerbot_baseline_route": self._config.routerbot.baseline_route,
        }

    def check_candidate_eligibility(
        self,
        candidate: dict[str, Any],
        *,
        evaluator_provider: dict[str, Any] | None = None,
    ) -> tuple[str, str]:
        route = str(candidate.get("route") or "")
        if not route:
            return "unavailable", "missing_route"
        if candidate.get("is_baseline"):
            return "same_as_baseline", "baseline_candidate"
        if evaluator_provider:
            eval_model = evaluator_provider.get("default_model") or ""
            if eval_model == route:
                return "evaluator_independence_conflict", "candidate_matches_evaluator_model"
        if self._routerbot.is_lm_studio_endpoint(self._routerbot.base_url):
            return "incompatible_request_format", "lm_studio_excluded_from_scored_comparison"
        return "eligible", ""

    def freeze_task_inputs(
        self,
        *,
        agent_id: str,
        prompt: str,
        domain: str,
        response_contract: dict[str, Any],
    ) -> dict[str, Any]:
        candidates, slot_capacity = _load_move_candidates(self._sqlite, self._kuzu)
        selection = select_moves_autonomously(
            prompt=prompt,
            task_type="battle",
            task_domain=domain,
            moves=candidates,
            slot_capacity=slot_capacity,
        )
        selected_skills = resolve_selected_skills(self._sqlite, selection.selected_skill_ids)
        skill_addon = build_skill_system_addon(selected_skills)
        from app.services.failure_lesson_retrieval_service import retrieve_failure_lessons

        lessons = retrieve_failure_lessons(
            self._sqlite,
            agent_id=agent_id,
            capability_category=domain,
            domain=domain,
        )
        learned_addon = build_learned_constraints_section(lessons)
        compiled = compile_main_agent_response_contract(response_contract)
        system = compile_main_agent_system(
            base_system=MAIN_SYSTEM,
            agent_name="Agent",
            response_contract_addon=compiled.rendered,
            learned_constraints_addon=learned_addon,
            skill_system_addon=skill_addon,
        )
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ]
        agent_row = self._sqlite.execute(
            "SELECT id, evolution_stage, total_xp, level FROM agents WHERE id = ?",
            (agent_id,),
        ).fetchone()
        return {
            "agent_state_fingerprint": _stable_digest(dict(agent_row) if agent_row else {}),
            "lesson_state_fingerprint": context_fingerprint(lessons),
            "retrieved_lesson_ids": [lesson.lesson_id for lesson in lessons],
            "lesson_order": [lesson.lesson_id for lesson in lessons],
            "selected_move_ids": list(selection.selected_skill_ids),
            "move_order": list(selection.selected_skill_ids),
            "response_contract": response_contract,
            "response_contract_fingerprint": compiled.fingerprint,
            "messages": messages,
            "generation_parameters": dict(GENERATION_POLICY),
            "selection_mode": selection.selection_mode,
            "selection_reason": selection.selection_reason,
        }

    def _get_evaluator_provider(self) -> dict[str, Any]:
        provider = self._providers.get_active_provider("chat")
        if provider is None:
            raise RuntimeError("no chat provider for evaluators")
        return provider

    def _classify_shadow_outcome(
        self,
        *,
        eval_result: EvaluationResult | None,
        truth_result: TruthAuditResult | None,
        truth_audit_required: bool,
        eval_trace: StructuredOutputTrace,
        truth_trace: StructuredOutputTrace,
        pece_eval_id: str,
        pece_truth_id: str | None,
    ) -> tuple[str, bool]:
        if eval_result is None:
            return "untrusted_result", False
        eval_conf = validate_evaluation_confidence(
            self._sqlite,
            evaluation_type="task_evaluator",
            evaluation_id=pece_eval_id,
        )
        truth_conf: dict[str, Any] | None = None
        if truth_audit_required and truth_result is not None and pece_truth_id:
            truth_conf = validate_evaluation_confidence(
                self._sqlite,
                evaluation_type="truth_auditor",
                evaluation_id=pece_truth_id,
            )
        critical = False
        if truth_result and (
            truth_result.hallucination_detected or truth_result.fake_source_detected
        ):
            critical = True
            return "critical_truth_failure", False
        if eval_conf.get("decision") in _UNTRUSTED_PECE:
            return "untrusted_result", False
        if truth_audit_required and (
            truth_result is None
            or (truth_conf or {}).get("decision") in _UNTRUSTED_PECE
            or (truth_conf or {}).get("decision") not in _TRUSTED_PECE
        ):
            return "untrusted_result", False
        if str(eval_result.verdict) in _PASS_VERDICTS:
            return "trusted_success", True
        return "trusted_failure", False

    def _run_shadow_evaluation(
        self,
        *,
        prompt: str,
        raw_output: str,
        evaluation_contract: dict[str, Any],
        truth_audit_required: bool,
        shadow_task_key: str,
    ) -> dict[str, Any]:
        provider = self._get_evaluator_provider()
        eval_trace = StructuredOutputTrace()
        truth_trace = StructuredOutputTrace()
        pece = ProviderEvaluatorConfidenceEvidenceService(self._sqlite)
        eval_id = f"shadow-eval-{shadow_task_key}"
        user_prompt = (
            f"Task prompt:\n{prompt}\n\nAgent response:\n{raw_output}\n\n"
            "Return scores and verdict."
        )
        eval_result: EvaluationResult | None = None
        truth_result: TruthAuditResult | None = None
        try:
            eval_result = self._providers.request_structured_output(
                provider,
                "EvaluationResult",
                user_prompt,
                system_prompt=EVALUATOR_SYSTEM,
                max_retries=0,
                trace=eval_trace,
            )
        except StructuredOutputError:
            eval_result = None
        pece.persist_from_structured_trace(
            evaluation_type="task_evaluator",
            evaluation_id=eval_id,
            task_id=None,
            evaluator_agent_id="task_evaluator",
            trace=eval_trace,
            evidence_source="routerbot_shadow_comparison",
            metadata={"shadow_task_key": shadow_task_key},
        )
        truth_id: str | None = None
        if truth_audit_required:
            truth_id = f"shadow-truth-{shadow_task_key}"
            try:
                truth_result = self._providers.request_structured_output(
                    provider,
                    "TruthAuditResult",
                    user_prompt,
                    system_prompt=(
                        "You are an independent Truth Auditor. "
                        "Detect unsupported claims and hallucinations."
                    ),
                    max_retries=0,
                    trace=truth_trace,
                )
            except StructuredOutputError:
                truth_result = None
            pece.persist_from_structured_trace(
                evaluation_type="truth_auditor",
                evaluation_id=truth_id,
                task_id=None,
                evaluator_agent_id="truth_auditor",
                trace=truth_trace,
                evidence_source="routerbot_shadow_comparison",
                metadata={"shadow_task_key": shadow_task_key},
            )
        classification, trusted = self._classify_shadow_outcome(
            eval_result=eval_result,
            truth_result=truth_result,
            truth_audit_required=truth_audit_required,
            eval_trace=eval_trace,
            truth_trace=truth_trace,
            pece_eval_id=eval_id,
            pece_truth_id=truth_id,
        )
        # D-104M pipeline repair: expose the keys concordance/metrics consumers expect.
        # trusted_task_success is true only for a PECE-trusted task-evaluator pass.
        # critical_truth_failure is true only when the Truth Auditor raised a critical flag.
        return {
            "classification": classification,
            "trusted": trusted,
            "trusted_task_success": classification == "trusted_success",
            "critical_truth_failure": classification == "critical_truth_failure",
            "evaluator_verdict": str(eval_result.verdict) if eval_result else None,
            "pece_evaluator_decision": validate_evaluation_confidence(
                self._sqlite, evaluation_type="task_evaluator", evaluation_id=eval_id
            ).get("decision"),
            "pece_truth_decision": (
                validate_evaluation_confidence(
                    self._sqlite, evaluation_type="truth_auditor", evaluation_id=truth_id
                ).get("decision")
                if truth_id
                else None
            ),
        }

    def execute_comparison(
        self,
        *,
        request_id: str,
        suite_id: str = SUITE_ID,
        suite_version: str = SUITE_VERSION,
        run_confirmation: bool = True,
    ) -> dict[str, Any]:
        config_before = self.snapshot_global_config()
        runtime = self._routerbot.discover_runtime()
        if runtime.get("health_status") != "healthy":
            comparison_id = deterministic_comparison_id(request_id, suite_id, suite_version)
            self._persist_comparison_shell(
                comparison_id,
                request_id,
                suite_id,
                suite_version,
                decision="blocked_routerbot_unavailable",
                config_before=config_before,
                runtime=runtime,
            )
            return self.get_comparison(comparison_id) or {}

        agent = self._sqlite.execute(
            "SELECT id FROM agents ORDER BY created_at ASC LIMIT 1"
        ).fetchone()
        if agent is None:
            raise RuntimeError("no active agent")
        agent_id = str(agent["id"])

        ge_cases: list[dict[str, Any]] = []
        suite = get_suite("core-specialist", "1")
        if suite:
            ge_cases = active_case_list(suite)

        tasks = build_comparison_suite(
            suite_id=suite_id,
            suite_version=suite_version,
            golden_eval_cases=ge_cases,
        )
        fp = suite_fingerprint(tasks)
        comparison_id = deterministic_comparison_id(request_id, suite_id, suite_version)
        now = _utc_now()
        baseline_info = self.resolve_d096v_baseline()
        baseline_route = str(baseline_info["routerbot_baseline_route"])

        self._sqlite.execute(
            """
            INSERT OR REPLACE INTO routerbot_capability_comparisons (
                comparison_id, request_id, suite_id, suite_version, suite_fingerprint,
                status, policy_version, baseline_route, baseline_model, baseline_provider,
                global_config_fingerprint, routerbot_endpoint, created_at
            ) VALUES (?, ?, ?, ?, ?, 'running', ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                comparison_id,
                request_id,
                suite_id,
                suite_version,
                fp,
                DEFAULT_ROUTERBOT_SELECTION_POLICY.policy_version,
                baseline_route,
                baseline_route,
                "routerbot",
                config_before["fingerprint"],
                self._routerbot.base_url,
                now,
            ),
        )

        raw_candidates = self._routerbot.enumerate_candidates()
        # Mark baseline
        for c in raw_candidates:
            c["is_baseline"] = c["route"] == baseline_route

        evaluator_provider = self._get_evaluator_provider()
        eligible_candidates: list[dict[str, Any]] = []
        for cand in raw_candidates:
            eligibility, reason = self.check_candidate_eligibility(
                cand, evaluator_provider=evaluator_provider
            )
            if eligibility == "same_as_baseline":
                eligibility = "eligible"
                reason = "baseline_review_route"
            cand["eligibility"] = eligibility
            cand["eligibility_reason"] = reason
            cand["candidate_id"] = f"rb-{cand['route']}-{comparison_id[:8]}"
            self._sqlite.execute(
                """
                INSERT INTO routerbot_capability_comparison_candidates (
                    candidate_id, comparison_id, route, requested_model_id,
                    resolved_model_id, provider, eligibility, eligibility_reason,
                    structured_output_support, availability, is_baseline
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, 'available', ?)
                """,
                (
                    cand["candidate_id"],
                    comparison_id,
                    cand["route"],
                    cand["route"],
                    cand["route"],
                    "routerbot",
                    eligibility,
                    reason,
                    int(cand.get("is_baseline", False)),
                ),
            )
            if eligibility == "eligible":
                eligible_candidates.append(cand)

        distinct_routes = {c["route"] for c in eligible_candidates}
        if len(distinct_routes) < 2 and suite_id == SUITE_ID:
            self._finalize_comparison(
                comparison_id,
                decision="blocked_no_distinct_candidate",
                config_before=config_before,
            )
            return self.get_comparison(comparison_id) or {}

        frozen_tasks: list[dict[str, Any]] = []
        for task in tasks:
            frozen = self.freeze_task_inputs(
                agent_id=agent_id,
                prompt=task["prompt"],
                domain=task["taxonomy_category"],
                response_contract=task["response_contract"],
            )
            self._sqlite.execute(
                """
                INSERT INTO routerbot_capability_comparison_tasks (
                    comparison_task_id, comparison_id, task_index, taxonomy_category,
                    variant_id, task_prompt, response_contract_json,
                    evaluation_contract_json, truth_audit_required, frozen_inputs_json,
                    content_fingerprint
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    task["comparison_task_id"],
                    comparison_id,
                    task["task_index"],
                    task["taxonomy_category"],
                    task["variant_id"],
                    task["prompt"],
                    json.dumps(task["response_contract"]),
                    json.dumps(task["evaluation_contract"]),
                    int(task.get("truth_audit_required", False)),
                    json.dumps(frozen),
                    task["content_fingerprint"],
                ),
            )
            frozen_tasks.append({**task, "frozen": frozen})

        self._sqlite.commit()

        total_cost = 0.0
        for cand in eligible_candidates:
            for task in frozen_tasks:
                result = self._execute_candidate_task(
                    comparison_id=comparison_id,
                    candidate=cand,
                    task=task,
                )
                total_cost += float(result.get("estimated_cost") or 0)

        metrics_by_candidate = self._aggregate_candidate_metrics(comparison_id)
        decision, selected = self._select_candidate(
            comparison_id,
            metrics_by_candidate,
            baseline_route=baseline_route,
        )

        authorization: dict[str, Any] | None = None
        confirmation_decision = ""
        if decision == "routerbot_candidate_selected" and selected:
            if run_confirmation and suite_id == SUITE_ID:
                confirmation_decision = self._run_confirmation_campaign(
                    comparison_id,
                    selected,
                    agent_id,
                    request_id="d097-routerbot-confirmation-1",
                )
            else:
                confirmation_decision = "confirmation_blocked"
            if confirmation_decision == "authorization_confirmed":
                authorization = self._create_authorization(comparison_id, selected)
                authorization["confirmation_decision"] = confirmation_decision
                self._sqlite.execute(
                    """
                    UPDATE routerbot_remediation_authorizations
                    SET confirmation_decision = ?
                    WHERE authorization_id = ?
                    """,
                    (confirmation_decision, authorization["authorization_id"]),
                )

        self._finalize_comparison(
            comparison_id,
            decision=decision,
            selected=selected,
            metrics_by_candidate=metrics_by_candidate,
            config_before=config_before,
            total_cost=total_cost,
            confirmation_decision=confirmation_decision,
        )
        self._sqlite.commit()
        payload = self.get_comparison(comparison_id)
        assert payload is not None
        return payload

    def _execute_candidate_task(
        self,
        *,
        comparison_id: str,
        candidate: dict[str, Any],
        task: dict[str, Any],
    ) -> dict[str, Any]:
        frozen = task["frozen"]
        messages = frozen["messages"]
        route = str(candidate["route"])
        result_id = str(uuid.uuid4())
        now = _utc_now()
        validity = "valid"
        invalid_reason = ""
        raw_output = ""
        provenance: dict[str, Any] = {}
        latency_ms = 0.0
        usage: dict[str, Any] = {}
        trusted = False

        if not self._circuit.allow_request():
            validity = "invalid"
            invalid_reason = "routerbot_circuit_open"
        else:
            try:
                if self._chat_executor:
                    raw_output = self._chat_executor(model=route, messages=messages)
                    provenance = {"requested_model": route, "resolved_model": route, "fallback_used": False}
                else:
                    chat = self._routerbot.chat_completion(
                        model=route,
                        messages=messages,
                        max_tokens=GENERATION_POLICY["max_tokens"],
                        temperature=GENERATION_POLICY["temperature"],
                        top_p=GENERATION_POLICY["top_p"],
                        allow_fallback=False,
                    )
                    raw_output = chat.content
                    latency_ms = chat.latency_ms
                    usage = chat.usage
                    provenance = {
                        "request_id": chat.request_id,
                        "requested_model": chat.requested_model,
                        "resolved_model": chat.resolved_model,
                        "resolved_provider": chat.resolved_provider,
                        "route": chat.route,
                        "fallback_used": chat.fallback_used,
                        "raw_fingerprint": chat.raw_fingerprint,
                    }
                    if chat.fallback_used:
                        validity = "invalid"
                        invalid_reason = "fallback_during_comparison"
                    elif chat.resolved_model != route:
                        validity = "invalid"
                        invalid_reason = "resolved_model_mismatch"
                    elif self._routerbot.is_lm_studio_endpoint(self._routerbot.base_url):
                        validity = "invalid"
                        invalid_reason = "lm_studio_excluded"
                    self._circuit.record_success()
            except (RuntimeError, TimeoutError, OSError) as exc:
                self._circuit.record_failure(str(exc))
                validity = "invalid"
                invalid_reason = str(exc)
                raw_output = ""

        fmt_metrics = measure_formatting_behavior(raw_output, task["response_contract"])
        shadow_key = f"{candidate['candidate_id']}:{task['comparison_task_id']}"
        eval_outcome: dict[str, Any] = {}
        if validity == "valid" and raw_output:
            eval_outcome = self._run_shadow_evaluation(
                prompt=task["prompt"],
                raw_output=raw_output,
                evaluation_contract=task["evaluation_contract"],
                truth_audit_required=bool(task.get("truth_audit_required")),
                shadow_task_key=shadow_key,
            )
            trusted = bool(eval_outcome.get("trusted"))

        metrics = {
            **fmt_metrics,
            "classification": eval_outcome.get("classification"),
            "trusted": trusted,
            "contract_delivery_rate": 1.0 if fmt_metrics.get("response_mode_correct") else 0.0,
        }

        input_tokens = int(usage.get("prompt_tokens") or 0)
        output_tokens = int(usage.get("completion_tokens") or 0)
        estimated_cost = round((input_tokens + output_tokens) * 0.000001, 6)

        self._sqlite.execute(
            """
            INSERT INTO routerbot_capability_comparison_results (
                result_id, comparison_id, comparison_task_id, candidate_id,
                raw_output, provenance_json, metrics_json, validity, invalid_reason,
                trusted, latency_ms, input_tokens, output_tokens, estimated_cost, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                result_id,
                comparison_id,
                task["comparison_task_id"],
                candidate["candidate_id"],
                raw_output,
                json.dumps(provenance),
                json.dumps(metrics),
                validity,
                invalid_reason,
                int(trusted),
                latency_ms,
                input_tokens,
                output_tokens,
                estimated_cost,
                now,
            ),
        )
        self._sqlite.commit()
        return {
            "result_id": result_id,
            "validity": validity,
            "trusted": trusted,
            "estimated_cost": estimated_cost,
            "metrics": metrics,
        }

    def _aggregate_candidate_metrics(self, comparison_id: str) -> dict[str, dict[str, Any]]:
        rows = self._sqlite.execute(
            """
            SELECT r.*, c.route, c.is_baseline
            FROM routerbot_capability_comparison_results r
            JOIN routerbot_capability_comparison_candidates c
              ON r.candidate_id = c.candidate_id
            WHERE r.comparison_id = ? AND r.validity = 'valid'
            """,
            (comparison_id,),
        ).fetchall()
        by_candidate: dict[str, dict[str, Any]] = {}
        for row in rows:
            cid = str(row["candidate_id"])
            bucket = by_candidate.setdefault(
                cid,
                {
                    "candidate_id": cid,
                    "route": row["route"],
                    "is_baseline": bool(row["is_baseline"]),
                    "trusted_count": 0,
                    "untrusted_count": 0,
                    "critical_truth_failures": 0,
                    "evaluator_shape_count": 0,
                    "response_mode_correct": 0,
                    "valid_json_count": 0,
                    "task_count": 0,
                    "latencies": [],
                    "cost": 0.0,
                    "paired_wins": 0,
                    "paired_losses": 0,
                    "paired_ties": 0,
                },
            )
            metrics = json.loads(row["metrics_json"] or "{}")
            bucket["task_count"] += 1
            if row["trusted"]:
                bucket["trusted_count"] += 1
            else:
                bucket["untrusted_count"] += 1
            if metrics.get("classification") == "critical_truth_failure":
                bucket["critical_truth_failures"] += 1
            if metrics.get("evaluator_shape_detected"):
                bucket["evaluator_shape_count"] += 1
            if metrics.get("response_mode_correct"):
                bucket["response_mode_correct"] += 1
            if metrics.get("valid_json"):
                bucket["valid_json_count"] += 1
            if row["latency_ms"]:
                bucket["latencies"].append(float(row["latency_ms"]))
            bucket["cost"] += float(row["estimated_cost"] or 0)

        # Paired wins vs baseline per task
        task_rows = self._sqlite.execute(
            """
            SELECT comparison_task_id, candidate_id, trusted, metrics_json
            FROM routerbot_capability_comparison_results
            WHERE comparison_id = ? AND validity = 'valid'
            """,
            (comparison_id,),
        ).fetchall()
        baseline_ids = {
            str(r["candidate_id"])
            for r in self._sqlite.execute(
                """
                SELECT candidate_id FROM routerbot_capability_comparison_candidates
                WHERE comparison_id = ? AND is_baseline = 1
                """,
                (comparison_id,),
            ).fetchall()
        }
        by_task: dict[str, dict[str, bool]] = {}
        for row in task_rows:
            tid = str(row["comparison_task_id"])
            by_task.setdefault(tid, {})[str(row["candidate_id"])] = bool(row["trusted"])
        for cid, bucket in by_candidate.items():
            if bucket["is_baseline"]:
                continue
            for tid, outcomes in by_task.items():
                base_id = next(iter(baseline_ids), None)
                if not base_id:
                    continue
                cand_ok = outcomes.get(cid, False)
                base_ok = outcomes.get(base_id, False)
                if cand_ok and not base_ok:
                    bucket["paired_wins"] += 1
                elif base_ok and not cand_ok:
                    bucket["paired_losses"] += 1
                else:
                    bucket["paired_ties"] += 1

        for bucket in by_candidate.values():
            tc = bucket["task_count"] or 1
            bucket["trusted_success_ratio"] = round(bucket["trusted_count"] / tc, 4)
            bucket["evaluator_shape_rate"] = round(bucket["evaluator_shape_count"] / tc, 4)
            bucket["response_mode_correct_rate"] = round(bucket["response_mode_correct"] / tc, 4)
            bucket["valid_json_rate"] = round(bucket["valid_json_count"] / tc, 4)
            paired_decided = bucket["paired_wins"] + bucket["paired_losses"]
            bucket["paired_win_rate_excluding_ties"] = (
                round(bucket["paired_wins"] / paired_decided, 4) if paired_decided else 0.0
            )
            bucket["median_latency"] = (
                sorted(bucket["latencies"])[len(bucket["latencies"]) // 2]
                if bucket["latencies"]
                else 0.0
            )
            self._sqlite.execute(
                """
                UPDATE routerbot_capability_comparison_candidates
                SET metrics_json = ?
                WHERE candidate_id = ?
                """,
                (json.dumps(bucket), bucket["candidate_id"]),
            )
        return by_candidate

    def _select_candidate(
        self,
        comparison_id: str,
        metrics_by_candidate: dict[str, dict[str, Any]],
        *,
        baseline_route: str,
    ) -> tuple[str, dict[str, Any] | None]:
        policy = DEFAULT_ROUTERBOT_SELECTION_POLICY
        qualifying: list[dict[str, Any]] = []
        for bucket in metrics_by_candidate.values():
            if bucket.get("is_baseline"):
                continue
            if bucket["task_count"] < policy.minimum_tasks:
                continue
            if bucket["untrusted_count"] > policy.maximum_untrusted_results:
                continue
            if bucket["critical_truth_failures"] > policy.maximum_critical_truth_failures:
                continue
            if bucket["evaluator_shape_rate"] > policy.maximum_evaluator_shape_rate:
                continue
            if bucket["response_mode_correct_rate"] < policy.minimum_response_mode_correct_rate:
                continue
            if bucket["trusted_success_ratio"] < policy.minimum_trusted_success_ratio:
                continue
            gain = bucket["trusted_success_ratio"] - D096V_BASELINE_TRUSTED_SUCCESS_RATIO
            if gain < policy.minimum_absolute_success_gain_over_d096v:
                continue
            if bucket["paired_win_rate_excluding_ties"] < policy.minimum_paired_win_rate_excluding_ties:
                continue
            qualifying.append(bucket)

        if not qualifying:
            baseline = next(
                (b for b in metrics_by_candidate.values() if b.get("is_baseline")),
                None,
            )
            if baseline and baseline.get("trusted_success_ratio", 0) >= policy.minimum_trusted_success_ratio:
                return "routerbot_baseline_retained", baseline
            return "all_routerbot_candidates_noncompliant", None

        qualifying.sort(
            key=lambda b: (
                -b.get("critical_truth_failures", 0) == 0,
                -b["response_mode_correct_rate"],
                -b["trusted_success_ratio"],
                -b["paired_win_rate_excluding_ties"],
                b["cost"],
                b.get("median_latency", 0),
            ),
            reverse=True,
        )
        winner = qualifying[0]
        return "routerbot_candidate_selected", winner

    def _create_authorization(
        self, comparison_id: str, selected: dict[str, Any]
    ) -> dict[str, Any]:
        auth_id = f"rbauth-{_stable_digest({'comparison_id': comparison_id})[:24]}"
        now = datetime.now(UTC)
        expires = now + timedelta(days=7)
        fallback_policy = {
            "chain": [
                selected["route"],
                self._config.routerbot.fallback_route,
                "lm_studio_failsafe",
            ],
            "permitted_reasons": [
                "connection_failure",
                "routerbot_unavailable",
                "provider_unavailable",
                "rate_limit",
                "timeout",
                "resource_failure",
            ],
            "forbidden_reasons": [
                "poor_output",
                "formatting_failure",
                "truth_auditor_failure",
                "low_evaluator_score",
            ],
        }
        self._sqlite.execute(
            """
            INSERT INTO routerbot_remediation_authorizations (
                authorization_id, comparison_id, route, requested_model, resolved_model,
                provider, status, scope, maximum_campaigns, maximum_tasks,
                fallback_policy_json, created_at, expires_at
            ) VALUES (?, ?, ?, ?, ?, ?, 'active', 'golden_eval_remediation_only', 1, 16, ?, ?, ?)
            """,
            (
                auth_id,
                comparison_id,
                selected["route"],
                selected["route"],
                selected["route"],
                "routerbot",
                json.dumps(fallback_policy),
                now.isoformat(),
                expires.isoformat(),
            ),
        )
        return {
            "authorization_id": auth_id,
            "comparison_id": comparison_id,
            "route": selected["route"],
            "requested_model": selected["route"],
            "resolved_model": selected["route"],
            "provider": "routerbot",
            "status": "active",
            "scope": "golden_eval_remediation_only",
            "maximum_campaigns": 1,
            "maximum_tasks": 16,
            "fallback_policy": fallback_policy,
            "created_at": now.isoformat(),
            "expires_at": expires.isoformat(),
        }

    def _run_confirmation_campaign(
        self,
        comparison_id: str,
        selected: dict[str, Any],
        agent_id: str,
        *,
        request_id: str = "d097-routerbot-confirmation-1",
    ) -> str:
        tasks = build_comparison_suite(
            suite_id=CONFIRMATION_SUITE_ID,
            suite_version=CONFIRMATION_SUITE_VERSION,
        )
        candidate = {
            "candidate_id": f"confirm-{request_id}",
            "route": str(selected["route"]),
        }
        trusted = 0
        for task in tasks:
            frozen = self.freeze_task_inputs(
                agent_id=agent_id,
                prompt=task["prompt"],
                domain=task["taxonomy_category"],
                response_contract=task["response_contract"],
            )
            result = self._execute_candidate_task(
                comparison_id=comparison_id,
                candidate=candidate,
                task={**task, "frozen": frozen},
            )
            if result.get("trusted"):
                trusted += 1
        ratio = trusted / len(tasks) if tasks else 0.0
        if ratio >= 0.75 and trusted >= 6:
            return "authorization_confirmed"
        if trusted == 0:
            return "authorization_rejected"
        return "confirmation_inconclusive"

    def _persist_comparison_shell(
        self,
        comparison_id: str,
        request_id: str,
        suite_id: str,
        suite_version: str,
        *,
        decision: str,
        config_before: dict[str, Any],
        runtime: dict[str, Any],
    ) -> None:
        self._sqlite.execute(
            """
            INSERT OR REPLACE INTO routerbot_capability_comparisons (
                comparison_id, request_id, suite_id, suite_version, status, decision,
                global_config_fingerprint, routerbot_endpoint, created_at, completed_at
            ) VALUES (?, ?, ?, ?, 'blocked', ?, ?, ?, ?, ?)
            """,
            (
                comparison_id,
                request_id,
                suite_id,
                suite_version,
                decision,
                config_before["fingerprint"],
                runtime.get("base_url", ""),
                _utc_now(),
                _utc_now(),
            ),
        )
        self._sqlite.commit()

    def _finalize_comparison(
        self,
        comparison_id: str,
        *,
        decision: str,
        selected: dict[str, Any] | None = None,
        metrics_by_candidate: dict[str, dict[str, Any]] | None = None,
        config_before: dict[str, Any] | None = None,
        total_cost: float = 0.0,
        confirmation_decision: str = "",
    ) -> None:
        config_after = self.snapshot_global_config()
        invariant_ok = (
            config_before is not None
            and config_before["fingerprint"] == config_after["fingerprint"]
        )
        metrics = {
            "by_candidate": metrics_by_candidate or {},
            "global_config_invariant": invariant_ok,
            "config_before": config_before,
            "config_after": config_after,
            "confirmation_decision": confirmation_decision,
        }
        selection = {"selected": selected} if selected else {}
        if confirmation_decision:
            selection["confirmation_decision"] = confirmation_decision
        self._sqlite.execute(
            """
            UPDATE routerbot_capability_comparisons
            SET status = 'completed', decision = ?, selection_json = ?,
                metrics_json = ?, estimated_total_cost = ?, completed_at = ?
            WHERE comparison_id = ?
            """,
            (
                decision,
                json.dumps(selection),
                json.dumps(metrics, default=str),
                total_cost,
                _utc_now(),
                comparison_id,
            ),
        )

    def list_comparisons(self, *, limit: int = 50) -> tuple[list[dict[str, Any]], int]:
        rows = self._sqlite.execute(
            """
            SELECT comparison_id FROM routerbot_capability_comparisons
            ORDER BY created_at DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
        items = [self.get_comparison(str(r["comparison_id"])) for r in rows]
        total = self._sqlite.execute(
            "SELECT COUNT(*) AS c FROM routerbot_capability_comparisons"
        ).fetchone()["c"]
        return [i for i in items if i], int(total)

    def get_comparison(self, comparison_id: str) -> dict[str, Any] | None:
        row = self._sqlite.execute(
            "SELECT * FROM routerbot_capability_comparisons WHERE comparison_id = ?",
            (comparison_id,),
        ).fetchone()
        if row is None:
            return None
        candidates = [
            dict(r)
            for r in self._sqlite.execute(
                """
                SELECT * FROM routerbot_capability_comparison_candidates
                WHERE comparison_id = ?
                """,
                (comparison_id,),
            ).fetchall()
        ]
        for c in candidates:
            c["metrics"] = json.loads(c.get("metrics_json") or "{}")
            c["is_baseline"] = bool(c.get("is_baseline"))
        tasks = [
            dict(r)
            for r in self._sqlite.execute(
                """
                SELECT comparison_task_id, task_index, taxonomy_category, variant_id, overlap_status
                FROM routerbot_capability_comparison_tasks
                WHERE comparison_id = ?
                ORDER BY task_index
                """,
                (comparison_id,),
            ).fetchall()
        ]
        auth_row = self._sqlite.execute(
            """
            SELECT * FROM routerbot_remediation_authorizations
            WHERE comparison_id = ? ORDER BY created_at DESC LIMIT 1
            """,
            (comparison_id,),
        ).fetchone()
        authorization = None
        if auth_row:
            authorization = {
                **dict(auth_row),
                "fallback_policy": json.loads(auth_row["fallback_policy_json"] or "{}"),
            }
        metrics = json.loads(row["metrics_json"] or "{}")
        selection = json.loads(row["selection_json"] or "{}")
        runtime = self._routerbot.discover_runtime()
        return {
            "comparison_id": row["comparison_id"],
            "request_id": row["request_id"],
            "suite_id": row["suite_id"],
            "suite_version": row["suite_version"],
            "status": row["status"],
            "policy_version": row["policy_version"],
            "decision": row["decision"],
            "baseline_route": row["baseline_route"],
            "baseline_model": row["baseline_model"],
            "baseline_provider": row["baseline_provider"],
            "routerbot_endpoint": row["routerbot_endpoint"],
            "routerbot_health": runtime,
            "circuit_state": self._circuit.to_public_dict(),
            "lm_studio_failsafe": self._lm_failsafe.health_check(),
            "global_config_invariant": {
                "unchanged": metrics.get("global_config_invariant", True),
                "before": metrics.get("config_before"),
                "after": metrics.get("config_after"),
            },
            "candidates": candidates,
            "tasks": tasks,
            "metrics": metrics,
            "selected_candidate": selection.get("selected"),
            "confirmation_decision": selection.get("confirmation_decision")
            or metrics.get("confirmation_decision")
            or (authorization or {}).get("confirmation_decision", ""),
            "authorization": authorization,
            "fallback_order": [
                row["baseline_route"] or self._config.routerbot.baseline_route,
                self._config.routerbot.fallback_route,
                "lm_studio_failsafe",
            ],
            "estimated_total_cost": float(row["estimated_total_cost"] or 0),
            "created_at": row["created_at"],
            "completed_at": row["completed_at"],
        }
