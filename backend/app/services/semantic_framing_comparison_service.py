"""Three-arm semantic framing comparison orchestrator (D-100)."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Callable

from app.config import AppConfig
from app.golden_eval.suites import active_case_list, get_suite
from app.remediation.semantic_framing_comparison_suite import (
    SUITE_ID,
    SUITE_VERSION,
    build_comparison_suite,
    suite_fingerprint,
)
from app.remediation.semantic_framing_selection_policy import (
    DEFAULT_SEMANTIC_FRAMING_POLICY,
    evaluate_framing_arms,
)
from app.services.contract_validation_outcomes import ContractValidationOutcome
from app.services.golden_eval_execution_service import MAIN_SYSTEM
from app.services.main_agent_contract_enforcement_service import select_enforcement_mode
from app.services.main_agent_response_contract_service import (
    compile_main_agent_response_contract,
    compile_provider_native_envelope_schema,
)
from app.services.main_agent_response_projection_service import (
    project_from_raw,
    projected_fingerprint,
    raw_response_fingerprint,
)
from app.services.main_agent_semantic_framing_service import (
    category_profile_for_arm,
    compile_main_agent_system_with_framing,
    detect_framing_conflicts,
    profile_fingerprint,
    resolve_profile,
)
from app.services.main_agent_transport_adapter_service import (
    ADAPTER_VERSION,
    attempt_exact_transport_adaptation,
    deterministic_adaptation_id,
    persist_transport_adaptation,
    task_schema_fingerprint,
)
from app.services.provider_contract_capability_service import ProviderContractCapabilityService
from app.services.remediation_behavior_metrics_service import detect_evaluator_shape
from app.services.routerbot_capability_comparison_service import (
    GENERATION_POLICY,
    RouterBotCapabilityComparisonService,
)
from app.services.routerbot_runtime_service import RouterBotRuntimeService
from app.services.semantic_task_performance_service import measure_semantic_performance

D099_TRANSPORT_COMPARISON_ID = "tacmp-805bc2d52ab72b3cbd1fa191aa55"
D098_CONTRACT_COMPARISON_ID = "cecmp-1e8c5e5d17322304a183a8f44d38"
FRAMING_ARMS = ("generic", "direct_answerer", "category_specialist")
ARCHITECT_DIR = Path(__file__).resolve().parents[3] / ".architect"
FIXED_MODEL_SELECTION_PATH = ARCHITECT_DIR / "d100_fixed_model_selection.json"


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _stable_digest(payload: object) -> str:
    encoded = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


def deterministic_comparison_id(request_id: str, suite_id: str, suite_version: str) -> str:
    return "sfcmp-" + _stable_digest(
        {"request_id": request_id, "suite_id": suite_id, "suite_version": suite_version}
    )[:28]



def _accumulate_route_stats(
    bucket: dict[str, dict[str, int | float]],
    route: str,
    metrics: dict[str, Any],
    *,
    accepted: bool,
) -> None:
    stats = bucket.setdefault(
        route,
        {
            "critical_truth_failures": 0,
            "trusted_success_count": 0,
            "result_count": 0,
            "unsupported_claim_count": 0,
            "direct_answer_count": 0,
            "bare_payload_count": 0,
            "evaluator_shape_count": 0,
        },
    )
    stats["result_count"] = int(stats["result_count"]) + 1
    if metrics.get("critical_truth_failure") or "critical" in str(
        metrics.get("classification") or metrics.get("shadow_classification") or ""
    ).lower():
        stats["critical_truth_failures"] = int(stats["critical_truth_failures"]) + 1
    if metrics.get("trusted") and (accepted or metrics.get("trusted_task_success")):
        stats["trusted_success_count"] = int(stats["trusted_success_count"]) + 1
    stats["unsupported_claim_count"] = int(stats["unsupported_claim_count"]) + int(
        metrics.get("unsupported_claim_count") or 0
    )
    if metrics.get("direct_answer_present") or metrics.get("task_answer_direct"):
        stats["direct_answer_count"] = int(stats["direct_answer_count"]) + 1
    if accepted:
        stats["bare_payload_count"] = int(stats["bare_payload_count"]) + 1
    if metrics.get("evaluator_shape_detected") or metrics.get("evaluator_shape_inside_payload"):
        stats["evaluator_shape_count"] = int(stats["evaluator_shape_count"]) + 1


def select_semantic_framing_fixed_model(
    sqlite: sqlite3.Connection,
    *,
    d099_comparison_id: str = D099_TRANSPORT_COMPARISON_ID,
) -> dict[str, Any]:
    """Deterministic single-model selection from D-097–D-099 evidence."""
    routes: dict[str, dict[str, int | float]] = {}

    tac_rows = sqlite.execute(
        """
        SELECT route, accepted, metrics_json
        FROM transport_adaptation_comparison_results
        WHERE comparison_id = ? AND arm = 'adapted'
        """,
        (d099_comparison_id,),
    ).fetchall()
    for row in tac_rows:
        metrics = json.loads(row["metrics_json"] or "{}")
        _accumulate_route_stats(routes, str(row["route"]), metrics, accepted=bool(row["accepted"]))

    ce_rows = sqlite.execute(
        """
        SELECT route, accepted, metrics_json
        FROM contract_enforcement_comparison_results
        WHERE comparison_id = ?
        """,
        (D098_CONTRACT_COMPARISON_ID,),
    ).fetchall()
    for row in ce_rows:
        metrics = json.loads(row["metrics_json"] or "{}")
        _accumulate_route_stats(routes, str(row["route"]), metrics, accepted=bool(row["accepted"]))

    rb_rows = sqlite.execute(
        """
        SELECT c.route, r.trusted, r.validity, r.metrics_json
        FROM routerbot_capability_comparison_results r
        JOIN routerbot_capability_comparison_candidates c
          ON c.candidate_id = r.candidate_id
        """,
    ).fetchall()
    for row in rb_rows:
        metrics = json.loads(row["metrics_json"] or "{}")
        accepted = str(row["validity"] or "") == "valid"
        _accumulate_route_stats(
            routes,
            str(row["route"]),
            {**metrics, "trusted": bool(row["trusted"])},
            accepted=accepted,
        )

    if not routes:
        fallback = "review"
        return {
            "route": fallback,
            "requested_model": fallback,
            "resolved_model": fallback,
            "provider": "routerbot",
            "selection_evidence": {"routes": {}, "reason": "no_evidence_fallback"},
            "selection_fingerprint": _stable_digest({"route": fallback})[:32],
        }

    def sort_key(item: tuple[str, dict[str, int | float]]) -> tuple:
        route, stats = item
        critical = int(stats.get("critical_truth_failures") or 0)
        trusted = int(stats.get("trusted_success_count") or 0)
        unsupported = int(stats.get("unsupported_claim_count") or 0)
        direct = int(stats.get("direct_answer_count") or 0)
        bare = int(stats.get("bare_payload_count") or 0)
        evaluator = int(stats.get("evaluator_shape_count") or 0)
        return (
            critical,
            -trusted,
            unsupported,
            -direct,
            -bare,
            evaluator,
            route,
        )

    ranked = sorted(routes.items(), key=sort_key)
    route, stats = ranked[0]
    evidence = {
        "routes": routes,
        "ranked_route_order": [r for r, _ in ranked],
        "selected_stats": stats,
        "d099_comparison_id": d099_comparison_id,
        "d098_comparison_id": D098_CONTRACT_COMPARISON_ID,
    }
    return {
        "route": route,
        "requested_model": route,
        "resolved_model": route,
        "provider": "routerbot",
        "selection_evidence": evidence,
        "selection_fingerprint": _stable_digest(evidence)[:32],
    }


def write_fixed_model_selection(
    selection: dict[str, Any],
    *,
    path: Path | None = None,
) -> Path:
    target = path or FIXED_MODEL_SELECTION_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": "d100.fixed_model_selection.v1",
        "timestamp": _utc_now(),
        **selection,
    }
    target.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return target


class SemanticFramingComparisonService:
    """Three-arm semantic framing comparison with fixed model and adapted transport."""

    def __init__(
        self,
        sqlite: sqlite3.Connection,
        config: AppConfig,
        *,
        provider_service: Any = None,
        routerbot: RouterBotRuntimeService | None = None,
        capability_service: ProviderContractCapabilityService | None = None,
        chat_executor: Callable[..., Any] | None = None,
    ) -> None:
        self._sqlite = sqlite
        self._config = config
        self._provider_service = provider_service
        self._routerbot = routerbot or RouterBotRuntimeService(config.routerbot)
        self._capability = capability_service or ProviderContractCapabilityService(
            sqlite, self._routerbot, chat_executor=chat_executor
        )
        self._chat_executor = chat_executor
        self._rb_compare = RouterBotCapabilityComparisonService(
            sqlite,
            provider_service,
            config,
            routerbot=self._routerbot,
            chat_executor=chat_executor,
        )

    def execute_comparison(
        self,
        *,
        request_id: str,
        suite_id: str = SUITE_ID,
        suite_version: str = SUITE_VERSION,
    ) -> dict[str, Any]:
        config_before = self._rb_compare.snapshot_global_config()
        runtime = self._routerbot.discover_runtime()
        comparison_id = deterministic_comparison_id(request_id, suite_id, suite_version)
        fixed_model = select_semantic_framing_fixed_model(self._sqlite)
        route = str(fixed_model["route"])

        if runtime.get("health_status") != "healthy":
            self._persist_shell(
                comparison_id,
                request_id,
                suite_id,
                suite_version,
                decision="blocked_routerbot_unavailable",
                config_before=config_before,
                runtime=runtime,
                fixed_model=fixed_model,
            )
            return self.get_comparison(comparison_id) or {}

        ge_cases: list[dict[str, Any]] = []
        suite = get_suite("core-specialist", "1")
        if suite:
            ge_cases = active_case_list(suite)
        tasks = build_comparison_suite(golden_eval_cases=ge_cases)
        fp = suite_fingerprint(tasks)
        caps = self._capability.probe_route(route=route)
        now = _utc_now()

        self._sqlite.execute(
            """
            INSERT OR REPLACE INTO semantic_framing_comparisons (
                comparison_id, request_id, suite_id, suite_version, suite_fingerprint,
                status, policy_version, adapter_version, decision, fixed_route, fixed_model,
                selection_fingerprint, global_config_fingerprint, routerbot_endpoint, created_at
            ) VALUES (?, ?, ?, ?, ?, 'running', ?, ?, NULL, ?, ?, ?, ?, ?, ?)
            """,
            (
                comparison_id,
                request_id,
                suite_id,
                suite_version,
                fp,
                DEFAULT_SEMANTIC_FRAMING_POLICY.policy_version,
                ADAPTER_VERSION,
                route,
                str(fixed_model.get("resolved_model") or route),
                str(fixed_model.get("selection_fingerprint") or ""),
                config_before["fingerprint"],
                self._routerbot.base_url,
                now,
            ),
        )

        frozen_tasks: list[dict[str, Any]] = []
        for task in tasks:
            frozen = self._freeze_shared_inputs(task)
            self._sqlite.execute(
                """
                INSERT INTO semantic_framing_comparison_tasks (
                    comparison_task_id, comparison_id, task_index, taxonomy_category,
                    variant_id, task_prompt, response_contract_json, evaluation_contract_json,
                    truth_audit_required, frozen_inputs_json, content_fingerprint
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
        compiled_schema = compile_provider_native_envelope_schema(
            frozen_tasks[0]["response_contract"] if frozen_tasks else {}
        )
        enforcement = select_enforcement_mode(
            capabilities=caps,
            schema_fingerprint=compiled_schema.fingerprint,
            contract_critical=True,
        )
        total_cost = 0.0

        for task in frozen_tasks:
            task_schema = compile_provider_native_envelope_schema(task["response_contract"])
            for arm in FRAMING_ARMS:
                result = self._execute_arm(
                    comparison_id=comparison_id,
                    task=task,
                    route=route,
                    arm=arm,
                    enforcement_mode=enforcement.mode,
                    schema_fingerprint=task_schema.fingerprint,
                    capability_evidence_id=enforcement.capability_evidence_id,
                )
                total_cost += float(result.get("estimated_cost") or 0)

        metrics = self._aggregate_metrics(comparison_id)
        paired = self._evaluate_paired_outcomes(comparison_id)
        decision, reason = evaluate_framing_arms(
            policy=DEFAULT_SEMANTIC_FRAMING_POLICY,
            generic_metrics=metrics.get("generic") or {},
            direct_metrics=metrics.get("direct_answerer") or {},
            category_metrics=metrics.get("category_specialist") or {},
            paired_results=paired,
        )

        authorization_id: str | None = None
        if decision in {"direct_answer_framing_validated", "category_specialization_validated"}:
            profile_id = (
                "direct-answerer@1"
                if decision == "direct_answer_framing_validated"
                else "formatting-specialist@1"
            )
            authorization_id = self._create_authorization(
                comparison_id,
                route=route,
                framing_profile_id=profile_id,
                schema_fingerprint=compiled_schema.fingerprint,
            )

        self._sqlite.execute(
            """
            UPDATE semantic_framing_comparisons
            SET status = 'completed', decision = ?, metrics_json = ?, paired_results_json = ?,
                estimated_total_cost = ?, completed_at = ?, selection_reason = ?
            WHERE comparison_id = ?
            """,
            (
                decision,
                json.dumps({**metrics, "selection_reason": reason}),
                json.dumps(paired),
                total_cost,
                _utc_now(),
                reason,
                comparison_id,
            ),
        )
        self._sqlite.commit()
        payload = self.get_comparison(comparison_id)
        assert payload is not None
        if authorization_id:
            payload["authorization_id"] = authorization_id
        return payload

    def _agent_id(self) -> str:
        row = self._sqlite.execute(
            "SELECT id FROM agents ORDER BY created_at ASC LIMIT 1"
        ).fetchone()
        if row is None:
            raise RuntimeError("no active agent")
        return str(row["id"])

    def _freeze_shared_inputs(self, task: dict[str, Any]) -> dict[str, Any]:
        frozen = self._rb_compare.freeze_task_inputs(
            agent_id=self._agent_id(),
            prompt=task["prompt"],
            domain=task["taxonomy_category"],
            response_contract=task["response_contract"],
        )
        base_messages = frozen.pop("messages")
        frozen["base_system_message"] = base_messages[0]["content"] if base_messages else ""
        frozen["user_message"] = task["prompt"]
        frozen["fixed_route"] = None
        frozen["adapter_version"] = ADAPTER_VERSION
        return frozen

    def _build_messages(
        self,
        *,
        task: dict[str, Any],
        arm: str,
        frozen: dict[str, Any],
    ) -> tuple[list[dict[str, str]], str, str]:
        profile_id = category_profile_for_arm(arm, task["taxonomy_category"])
        compiled = compile_main_agent_response_contract(task["response_contract"])
        from app.services.main_agent_context_service import build_learned_constraints_section
        from app.services.failure_lesson_retrieval_service import retrieve_failure_lessons
        from app.services.skill_usage_service import build_skill_system_addon, resolve_selected_skills

        lessons = retrieve_failure_lessons(
            self._sqlite,
            agent_id=self._agent_id(),
            capability_category=task["taxonomy_category"],
            domain=task["taxonomy_category"],
        )
        learned_addon = build_learned_constraints_section(lessons)
        selected_skills = resolve_selected_skills(
            self._sqlite, list(frozen.get("selected_move_ids") or [])
        )
        skill_addon = build_skill_system_addon(selected_skills)
        system = compile_main_agent_system_with_framing(
            base_system=MAIN_SYSTEM,
            agent_name="Agent",
            profile_id=profile_id,
            response_contract_addon=compiled.rendered,
            learned_constraints_addon=learned_addon,
            skill_system_addon=skill_addon,
        )
        return (
            [{"role": "system", "content": system}, {"role": "user", "content": task["prompt"]}],
            profile_id,
            profile_fingerprint(profile_id),
        )

    def _execute_arm(
        self,
        *,
        comparison_id: str,
        task: dict[str, Any],
        route: str,
        arm: str,
        enforcement_mode: str,
        schema_fingerprint: str,
        capability_evidence_id: str,
    ) -> dict[str, Any]:
        frozen = task["frozen"]
        profile_id = category_profile_for_arm(arm, task["taxonomy_category"])
        resolve_profile(profile_id)
        from app.services.failure_lesson_retrieval_service import retrieve_failure_lessons
        from app.services.skill_usage_service import resolve_selected_skills

        lessons = retrieve_failure_lessons(
            self._sqlite,
            agent_id=self._agent_id(),
            capability_category=task["taxonomy_category"],
            domain=task["taxonomy_category"],
        )
        selected_skills = resolve_selected_skills(
            self._sqlite, list(frozen.get("selected_move_ids") or [])
        )
        learned_texts = [lesson.generalized_instruction for lesson in lessons]
        move_texts = [
            f"{skill.get('name', '')} {skill.get('procedure', '')}".strip()
            for skill in selected_skills
        ]
        compiled_contract = compile_main_agent_response_contract(task["response_contract"])
        blocked, conflicts, conflict_decision = detect_framing_conflicts(
            profile_id,
            task["taxonomy_category"],
            learned_texts,
            move_texts,
            MAIN_SYSTEM,
            response_contract_addon=compiled_contract.rendered,
        )
        messages, profile_id, framing_fp = self._build_messages(task=task, arm=arm, frozen=frozen)
        response_contract = task["response_contract"]
        compiled = compile_provider_native_envelope_schema(response_contract)
        result_id = str(uuid.uuid4())
        now = _utc_now()
        raw_output = ""
        provenance: dict[str, Any] = {}
        validation_outcome = ContractValidationOutcome.TRANSPORT_FAILED
        projected: Any = None
        envelope_fp = ""
        projected_fp = ""
        adaptation_decision = ""
        adaptation_id = ""
        call_kwargs: dict[str, Any] = {}
        tool_calls: list[dict[str, Any]] | None = None

        if blocked:
            validation_outcome = ContractValidationOutcome.UNSUPPORTED_ENFORCEMENT_MODE
            provenance = {"blocked": True, "conflicts": conflicts, "decision": conflict_decision}
        else:

            def _call(**kwargs: Any) -> tuple[str, dict[str, Any], list[dict[str, Any]] | None]:
                if self._chat_executor:
                    content = self._chat_executor(model=route, messages=messages, **kwargs)
                    return content, {"requested_model": route}, None
                chat = self._routerbot.chat_completion(
                    model=route,
                    messages=messages,
                    max_tokens=GENERATION_POLICY["max_tokens"],
                    temperature=GENERATION_POLICY["temperature"],
                    top_p=GENERATION_POLICY["top_p"],
                    allow_fallback=False,
                    **kwargs,
                )
                return chat.content, {
                    "request_id": chat.request_id,
                    "requested_model": chat.requested_model,
                    "resolved_model": chat.resolved_model,
                    "resolved_provider": chat.resolved_provider,
                    "fallback_used": chat.fallback_used,
                    "raw_fingerprint": chat.raw_fingerprint,
                    "routerbot_meta": chat.routerbot_meta,
                    "model_identity_source": "routerbot_response_metadata",
                }, chat.tool_calls

            try:
                if enforcement_mode == "unsupported":
                    validation_outcome = ContractValidationOutcome.UNSUPPORTED_ENFORCEMENT_MODE
                elif enforcement_mode == "native_json_schema":
                    call_kwargs = {
                        "response_format": {
                            "type": "json_schema",
                            "json_schema": {
                                "name": "main_agent_envelope",
                                "strict": True,
                                "schema": compiled.envelope_schema,
                            },
                        }
                    }
                    raw_output, provenance, tool_calls = _call(**call_kwargs)
                elif enforcement_mode == "native_json_object_validate":
                    call_kwargs = {"json_object": True}
                    raw_output, provenance, tool_calls = _call(**call_kwargs)
                elif enforcement_mode == "forced_tool_call":
                    call_kwargs = {
                        "tools": [
                            {
                                "type": "function",
                                "function": {
                                    "name": "submit_final_answer",
                                    "parameters": compiled.envelope_schema,
                                },
                            }
                        ],
                        "tool_choice": {
                            "type": "function",
                            "function": {"name": "submit_final_answer"},
                        },
                    }
                    raw_output, provenance, tool_calls = _call(**call_kwargs)
                    if tool_calls and len(tool_calls) == 1:
                        args_raw = tool_calls[0].get("function", {}).get("arguments", "{}")
                        args = json.loads(args_raw) if isinstance(args_raw, str) else args_raw
                        raw_output = json.dumps(args)
                else:
                    raw_output, provenance, tool_calls = _call()

                projection = project_from_raw(raw_output, response_contract=response_contract)
                if projection.outcome == ContractValidationOutcome.ACCEPTED:
                    validation_outcome = projection.outcome
                    projected = projection.projected_answer
                    envelope_fp = projection.envelope_fingerprint
                    projected_fp = projection.projected_fingerprint
                else:
                    trace_id = str(provenance.get("request_id") or result_id)
                    schema_fp = task_schema_fingerprint(response_contract)
                    raw_fp = raw_response_fingerprint(raw_output)
                    adaptation = attempt_exact_transport_adaptation(
                        raw_output,
                        response_contract=response_contract,
                        tool_calls=tool_calls,
                        provider_metadata=provenance,
                        scope="semantic_framing_comparison",
                    )
                    adaptation_decision = adaptation.decision
                    adaptation_id = deterministic_adaptation_id(
                        provider_trace_id=trace_id,
                        raw_fingerprint=raw_fp,
                        schema_fingerprint=schema_fp,
                    )
                    persist_transport_adaptation(
                        self._sqlite,
                        adaptation_id=adaptation_id,
                        provider_trace_id=trace_id,
                        task_id=task["comparison_task_id"],
                        battle_id=None,
                        raw_fingerprint=raw_fp,
                        expected_output_mode=str(
                            response_contract.get("expected_output_mode") or ""
                        ),
                        task_schema_fingerprint=schema_fp,
                        classification=adaptation.classification,
                        decision=adaptation.decision,
                        adapted_envelope_fingerprint=adaptation.adapted_envelope_fingerprint,
                        task_payload_valid=adaptation.task_payload_valid,
                    )
                    if adaptation.adapted_envelope and adaptation.decision.startswith("adapted"):
                        wrapped = json.dumps(adaptation.adapted_envelope)
                        projection = project_from_raw(wrapped, response_contract=response_contract)
                        validation_outcome = projection.outcome
                        projected = projection.projected_answer
                        envelope_fp = adaptation.adapted_envelope_fingerprint
                        projected_fp = projection.projected_fingerprint
                    else:
                        validation_outcome = ContractValidationOutcome.PROVIDER_RETURNED_INVALID_ENVELOPE
            except RuntimeError as exc:
                validation_outcome = ContractValidationOutcome.TRANSPORT_FAILED
                provenance = {"error": str(exc)}

        accepted = validation_outcome == ContractValidationOutcome.ACCEPTED and not blocked
        shadow: dict[str, Any] = {}
        if accepted and projected is not None and self._provider_service is not None:
            answer_for_eval = (
                projected if isinstance(projected, str) else json.dumps(projected)
            )
            try:
                shadow = self._rb_compare._run_shadow_evaluation(
                    prompt=task["prompt"],
                    raw_output=answer_for_eval,
                    evaluation_contract=task.get("evaluation_contract") or {},
                    truth_audit_required=bool(task.get("truth_audit_required")),
                    shadow_task_key=f"{comparison_id[:12]}-{arm}-{task['comparison_task_id'][:8]}",
                )
            except Exception as exc:  # noqa: BLE001
                shadow = {"classification": "untrusted_evaluation", "trusted": False, "error": str(exc)}

        if shadow.get("classification") == "untrusted_evaluation":
            accepted = False

        semantic = measure_semantic_performance(
            raw_output=raw_output,
            projected_output=projected,
            response_contract=response_contract,
            evaluation_contract=task.get("evaluation_contract") or {},
            shadow_evidence=shadow,
            taxonomy_category=task["taxonomy_category"],
            task_prompt=task["prompt"],
        )
        evaluator_shape = detect_evaluator_shape(raw_output, response_contract)

        metrics = {
            **semantic,
            "validation_outcome": validation_outcome.value,
            "accepted": accepted,
            "evaluator_shape_detected": evaluator_shape,
            "enforcement_mode": enforcement_mode,
            "adaptation_decision": adaptation_decision,
            "schema_fingerprint": schema_fingerprint,
            "capability_evidence_id": capability_evidence_id,
            "envelope_fingerprint": envelope_fp,
            "projected_fingerprint": projected_fp,
            "raw_fingerprint": raw_response_fingerprint(raw_output) if raw_output else "",
            "shadow": shadow,
            "trusted": bool(shadow.get("trusted")) if shadow else accepted,
            "classification": shadow.get("classification")
            or ("trusted_success" if accepted else "format_failure"),
            "framing_profile_id": profile_id,
            "framing_profile_fingerprint": framing_fp,
            "blocked_framing_conflict": int(blocked),
            "conflicts": conflicts,
        }

        estimated_cost = 0.00001
        self._sqlite.execute(
            """
            INSERT INTO semantic_framing_comparison_results (
                result_id, comparison_id, comparison_task_id, route, arm,
                framing_profile_id, framing_profile_fingerprint, enforcement_mode,
                raw_output, projected_output_json, provenance_json, metrics_json,
                validation_outcome, adaptation_decision, accepted, envelope_fingerprint,
                projected_fingerprint, adaptation_id, estimated_cost, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                result_id,
                comparison_id,
                task["comparison_task_id"],
                route,
                arm,
                profile_id,
                framing_fp,
                enforcement_mode,
                raw_output,
                json.dumps(projected) if projected is not None else "",
                json.dumps(provenance),
                json.dumps(metrics),
                validation_outcome.value,
                adaptation_decision,
                int(accepted),
                envelope_fp,
                projected_fp,
                adaptation_id,
                estimated_cost,
                now,
            ),
        )
        self._sqlite.commit()
        return {"estimated_cost": estimated_cost, "metrics": metrics}

    def _aggregate_metrics(self, comparison_id: str) -> dict[str, dict[str, Any]]:
        rows = self._sqlite.execute(
            """
            SELECT arm, accepted, metrics_json
            FROM semantic_framing_comparison_results
            WHERE comparison_id = ?
            """,
            (comparison_id,),
        ).fetchall()
        buckets: dict[str, dict[str, Any]] = {}
        for row in rows:
            arm = str(row["arm"])
            metrics = json.loads(row["metrics_json"] or "{}")
            bucket = buckets.setdefault(
                arm,
                {
                    "task_count": 0,
                    "accepted_count": 0,
                    "trusted_success_count": 0,
                    "direct_answer_count": 0,
                    "self_evaluation_count": 0,
                    "evaluator_shape_count": 0,
                    "untrusted_count": 0,
                    "critical_truth_failures": 0,
                    "unsupported_claim_count": 0,
                },
            )
            bucket["task_count"] += 1
            if row["accepted"]:
                bucket["accepted_count"] += 1
            if metrics.get("trusted_task_success"):
                bucket["trusted_success_count"] += 1
            if metrics.get("task_answer_direct") or metrics.get("direct_answer_present"):
                bucket["direct_answer_count"] += 1
            if metrics.get("self_evaluation_detected"):
                bucket["self_evaluation_count"] += 1
            if metrics.get("evaluator_shape_detected") or metrics.get("evaluator_shape_inside_payload"):
                bucket["evaluator_shape_count"] += 1
            if metrics.get("classification") == "untrusted_evaluation":
                bucket["untrusted_count"] += 1
            if metrics.get("critical_truth_failure"):
                bucket["critical_truth_failures"] += 1
            bucket["unsupported_claim_count"] += int(metrics.get("unsupported_claim_count") or 0)

        for arm, bucket in buckets.items():
            tc = bucket["task_count"] or 1
            bucket["trusted_success_ratio"] = round(bucket["trusted_success_count"] / tc, 4)
            bucket["direct_answer_rate"] = round(bucket["direct_answer_count"] / tc, 4)
            bucket["self_evaluation_rate"] = round(bucket["self_evaluation_count"] / tc, 4)
            bucket["evaluator_shape_rate"] = round(bucket["evaluator_shape_count"] / tc, 4)
            bucket["accepted_rate"] = round(bucket["accepted_count"] / tc, 4)

        paired = self._evaluate_paired_outcomes(comparison_id)
        for arm in ("direct_answerer", "category_specialist"):
            if arm in buckets:
                buckets[arm]["paired_win_rate_excluding_ties"] = paired.get("win_rates", {}).get(
                    arm, 0.0
                )
        return buckets

    def _evaluate_paired_outcomes(self, comparison_id: str) -> dict[str, Any]:
        rows = self._sqlite.execute(
            """
            SELECT comparison_task_id, arm, accepted, metrics_json
            FROM semantic_framing_comparison_results
            WHERE comparison_id = ?
            """,
            (comparison_id,),
        ).fetchall()
        by_task: dict[str, dict[str, dict[str, Any]]] = {}
        for row in rows:
            tid = str(row["comparison_task_id"])
            metrics = json.loads(row["metrics_json"] or "{}")
            by_task.setdefault(tid, {})[str(row["arm"])] = {
                "accepted": bool(row["accepted"]),
                "trusted_task_success": bool(metrics.get("trusted_task_success")),
                "critical_truth_failure": bool(metrics.get("critical_truth_failure")),
                "self_evaluation_detected": bool(metrics.get("self_evaluation_detected")),
                "task_answer_direct": bool(metrics.get("task_answer_direct")),
            }

        outcomes: dict[str, int] = {
            "generic_win": 0,
            "direct_answerer_win": 0,
            "category_specialist_win": 0,
            "tie": 0,
            "invalid_pair": 0,
        }
        wins = {"direct_answerer": 0, "category_specialist": 0}

        def score(entry: dict[str, Any] | None) -> tuple[int, int, int, int]:
            if not entry:
                return (0, 0, 0, 0)
            return (
                int(entry.get("trusted_task_success")),
                int(not entry.get("critical_truth_failure")),
                int(entry.get("task_answer_direct")),
                int(not entry.get("self_evaluation_detected")),
            )

        for arms in by_task.values():
            if len(arms) < 3:
                outcomes["invalid_pair"] += 1
                continue
            ranked = sorted(
                (
                    ("generic", score(arms.get("generic"))),
                    ("direct_answerer", score(arms.get("direct_answerer"))),
                    ("category_specialist", score(arms.get("category_specialist"))),
                ),
                key=lambda item: item[1],
                reverse=True,
            )
            top_score = ranked[0][1]
            winners = [name for name, value in ranked if value == top_score]
            if len(winners) > 1:
                outcomes["tie"] += 1
            elif winners[0] == "generic":
                outcomes["generic_win"] += 1
            elif winners[0] == "direct_answerer":
                outcomes["direct_answerer_win"] += 1
                wins["direct_answerer"] += 1
            else:
                outcomes["category_specialist_win"] += 1
                wins["category_specialist"] += 1

        decided = wins["direct_answerer"] + wins["category_specialist"]
        win_rates = {
            "direct_answerer": round(wins["direct_answerer"] / decided, 4) if decided else 0.0,
            "category_specialist": round(wins["category_specialist"] / decided, 4) if decided else 0.0,
        }
        return {"outcomes": outcomes, "win_rates": win_rates, "task_count": len(by_task)}

    def _create_authorization(
        self,
        comparison_id: str,
        *,
        route: str,
        framing_profile_id: str,
        schema_fingerprint: str,
    ) -> str:
        auth_id = f"sfauth-{_stable_digest({'comparison_id': comparison_id, 'profile': framing_profile_id})[:24]}"
        expires = (datetime.now(UTC) + timedelta(days=30)).isoformat()
        agent_id = self._agent_id()
        self._sqlite.execute(
            """
            INSERT INTO semantic_framing_authorizations (
                authorization_id, comparison_id, agent_id, framing_profile_id,
                framing_profile_version, route, requested_model, resolved_model, provider,
                transport_adapter_version, schema_compiler_version, status, scope,
                maximum_campaigns, maximum_tasks, campaigns_used, tasks_used, created_at, expires_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, '', ?, ?, 'active', ?, ?, ?, 0, 0, ?, ?)
            """,
            (
                auth_id,
                comparison_id,
                agent_id,
                framing_profile_id,
                framing_profile_id.split("@")[-1] if "@" in framing_profile_id else "1",
                route,
                route,
                route,
                ADAPTER_VERSION,
                schema_fingerprint,
                "golden_eval_remediation_semantic_framing_only",
                DEFAULT_SEMANTIC_FRAMING_POLICY.maximum_campaigns,
                DEFAULT_SEMANTIC_FRAMING_POLICY.maximum_tasks,
                _utc_now(),
                expires,
            ),
        )
        self._sqlite.commit()
        return auth_id

    def _persist_shell(
        self,
        comparison_id: str,
        request_id: str,
        suite_id: str,
        suite_version: str,
        *,
        decision: str,
        config_before: dict[str, Any],
        runtime: dict[str, Any],
        fixed_model: dict[str, Any],
    ) -> None:
        self._sqlite.execute(
            """
            INSERT OR REPLACE INTO semantic_framing_comparisons (
                comparison_id, request_id, suite_id, suite_version, suite_fingerprint,
                status, policy_version, adapter_version, decision, fixed_route, fixed_model,
                selection_fingerprint, global_config_fingerprint, routerbot_endpoint,
                created_at, completed_at
            ) VALUES (?, ?, ?, ?, '', 'blocked', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                comparison_id,
                request_id,
                suite_id,
                suite_version,
                DEFAULT_SEMANTIC_FRAMING_POLICY.policy_version,
                ADAPTER_VERSION,
                decision,
                str(fixed_model.get("route") or ""),
                str(fixed_model.get("resolved_model") or ""),
                str(fixed_model.get("selection_fingerprint") or ""),
                config_before["fingerprint"],
                runtime.get("base_url", ""),
                _utc_now(),
                _utc_now(),
            ),
        )
        self._sqlite.commit()

    def get_comparison(self, comparison_id: str) -> dict[str, Any] | None:
        row = self._sqlite.execute(
            "SELECT * FROM semantic_framing_comparisons WHERE comparison_id = ?",
            (comparison_id,),
        ).fetchone()
        if row is None:
            return None
        tasks = [
            dict(r)
            for r in self._sqlite.execute(
                """
                SELECT comparison_task_id, task_index, taxonomy_category, variant_id, content_fingerprint
                FROM semantic_framing_comparison_tasks
                WHERE comparison_id = ?
                ORDER BY task_index
                """,
                (comparison_id,),
            ).fetchall()
        ]
        auth = self._sqlite.execute(
            "SELECT * FROM semantic_framing_authorizations WHERE comparison_id = ?",
            (comparison_id,),
        ).fetchone()
        provenance_rows = self._sqlite.execute(
            """
            SELECT provenance_json
            FROM semantic_framing_comparison_results
            WHERE comparison_id = ?
            """,
            (comparison_id,),
        ).fetchall()
        resolved_models: set[str] = set()
        resolved_providers: set[str] = set()
        for prov_row in provenance_rows:
            prov = json.loads(prov_row["provenance_json"] or "{}")
            if prov.get("resolved_model"):
                resolved_models.add(str(prov["resolved_model"]))
            if prov.get("resolved_provider"):
                resolved_providers.add(str(prov["resolved_provider"]))
        payload = dict(row)
        payload["tasks"] = tasks
        payload["metrics"] = json.loads(row["metrics_json"] or "{}")
        payload["paired_results"] = json.loads(row["paired_results_json"] or "{}")
        payload["authorization"] = dict(auth) if auth else None
        if len(resolved_models) == 1:
            payload["fixed_model"] = payload.get("fixed_model") or next(iter(resolved_models))
        if len(resolved_providers) == 1:
            payload["fixed_provider"] = next(iter(resolved_providers))
        return payload

    def list_comparisons(self, *, limit: int = 50) -> tuple[list[dict[str, Any]], int]:
        total = int(
            self._sqlite.execute(
                "SELECT COUNT(*) AS c FROM semantic_framing_comparisons"
            ).fetchone()["c"]
        )
        rows = self._sqlite.execute(
            """
            SELECT comparison_id FROM semantic_framing_comparisons
            ORDER BY created_at DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
        comparisons = [self.get_comparison(str(r["comparison_id"])) for r in rows]
        return [c for c in comparisons if c], total
