"""Two-arm semantic answer representation comparison orchestrator (D-101)."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Callable

from app.config import AppConfig
from app.golden_eval.suites import active_case_list, get_suite
from app.remediation.semantic_answer_representation_comparison_suite import (
    SUITE_ID,
    SUITE_VERSION,
    build_comparison_suite,
    suite_fingerprint,
)
from app.remediation.semantic_answer_representation_selection_policy import (
    DEFAULT_SEMANTIC_ANSWER_REPRESENTATION_POLICY,
    evaluate_representation_arms,
)
from app.services.contract_validation_outcomes import ContractValidationOutcome
from app.services.golden_eval_execution_service import MAIN_SYSTEM
from app.services.main_agent_contract_enforcement_service import select_enforcement_mode
from app.services.main_agent_response_contract_service import (
    compile_main_agent_response_contract,
    compile_provider_native_envelope_schema,
)
from app.services.main_agent_response_envelope import (
    EnvelopeValidationError,
    parse_and_validate_envelope,
)
from app.services.main_agent_response_projection_service import (
    project_from_raw,
    projected_fingerprint,
    raw_response_fingerprint,
)
from app.services.main_agent_semantic_framing_service import (
    compile_main_agent_system_with_framing,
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
from app.services.semantic_answer_renderer_service import render_semantic_answer
from app.services.semantic_answer_representation import (
    FORBIDDEN_REPRESENTATION_FIELDS,
    PACKET_VERSION,
    RENDERER_VERSION,
    REPRESENTATION_VERSION,
    REQUIRED_REPRESENTATION_FIELDS,
    representation_fingerprint,
    representation_json_schema,
    rendered_answer_fingerprint,
)
from app.services.semantic_answer_validation_service import validate_semantic_answer_representation
from app.services.semantic_framing_comparison_service import select_semantic_framing_fixed_model
from app.services.semantic_task_packet_service import (
    build_prompt_from_packet,
    packet_fingerprint,
)
from app.services.semantic_task_performance_service import measure_semantic_performance

ARMS = ("direct_answer", "typed_representation")
FIXED_FRAMING_PROFILE = "direct-answerer@1"
REQUIRED_FIXED_ROUTE = "review"
REQUIRED_FIXED_PROVIDER = "codex"


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _stable_digest(payload: object) -> str:
    encoded = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


def deterministic_comparison_id(request_id: str, suite_id: str, suite_version: str) -> str:
    return "sarcmp-" + _stable_digest(
        {"request_id": request_id, "suite_id": suite_id, "suite_version": suite_version}
    )[:28]


def representation_response_contract() -> dict[str, Any]:
    """Task response contract for typed SemanticAnswerRepresentation@1 arm."""
    return {
        "expected_output_mode": "json",
        "required_fields": list(REQUIRED_REPRESENTATION_FIELDS),
        "optional_fields": [],
        "forbidden_fields": sorted(FORBIDDEN_REPRESENTATION_FIELDS),
        "allow_extra_prose": False,
        "schema_identity": "SemanticAnswerRepresentation@1",
        "content_type": "application/json",
        "maximum_response_length": 16000,
    }


def _provider_identity_ok(resolved_provider: str | None) -> bool:
    if not resolved_provider:
        return True
    needle = REQUIRED_FIXED_PROVIDER.lower()
    hay = str(resolved_provider).lower()
    return hay == needle or needle in hay


def _representation_envelope_schema() -> dict[str, Any]:
    rep_schema = representation_json_schema()
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["envelope_version", "response_mode", "answer_text", "answer_json"],
        "properties": {
            "envelope_version": {"const": "MainAgentResponseEnvelope@1"},
            "response_mode": {"enum": ["json"]},
            "answer_text": {"type": "null"},
            "answer_json": rep_schema,
        },
    }


class SemanticAnswerRepresentationComparisonService:
    """Two-arm direct-answer vs typed-representation shadow comparison."""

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

        if route != REQUIRED_FIXED_ROUTE:
            self._persist_shell(
                comparison_id,
                request_id,
                suite_id,
                suite_version,
                decision="blocked_provider_identity",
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
        resolve_profile(FIXED_FRAMING_PROFILE)
        framing_fp = profile_fingerprint(FIXED_FRAMING_PROFILE)

        self._sqlite.execute(
            """
            INSERT OR REPLACE INTO semantic_answer_representation_comparisons (
                comparison_id, request_id, suite_id, suite_version, suite_fingerprint,
                status, policy_version, adapter_version, decision, fixed_route, fixed_model,
                selection_fingerprint, framing_profile_id, representation_version, packet_version,
                renderer_version, global_config_fingerprint, routerbot_endpoint, created_at
            ) VALUES (?, ?, ?, ?, ?, 'running', ?, ?, NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                comparison_id,
                request_id,
                suite_id,
                suite_version,
                fp,
                DEFAULT_SEMANTIC_ANSWER_REPRESENTATION_POLICY.policy_version,
                ADAPTER_VERSION,
                route,
                str(fixed_model.get("resolved_model") or route),
                str(fixed_model.get("selection_fingerprint") or ""),
                FIXED_FRAMING_PROFILE,
                REPRESENTATION_VERSION,
                PACKET_VERSION,
                RENDERER_VERSION,
                config_before["fingerprint"],
                self._routerbot.base_url,
                now,
            ),
        )

        frozen_tasks: list[dict[str, Any]] = []
        for task in tasks:
            frozen = self._freeze_shared_inputs(task)
            prompt = build_prompt_from_packet(task)
            self._sqlite.execute(
                """
                INSERT INTO semantic_answer_representation_comparison_tasks (
                    comparison_task_id, comparison_id, task_index, taxonomy_category,
                    variant_id, task_prompt, packet_json, response_contract_json,
                    evaluation_contract_json, truth_audit_required, frozen_inputs_json,
                    content_fingerprint, packet_fingerprint
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    task["comparison_task_id"],
                    comparison_id,
                    task["task_index"],
                    task["taxonomy_category"],
                    task["variant_id"],
                    prompt,
                    json.dumps(task),
                    json.dumps(task["task_response_contract"]),
                    json.dumps(task["evaluation_contract"]),
                    int(task.get("truth_audit_required", False)),
                    json.dumps(frozen),
                    task["content_fingerprint"],
                    task["packet_fingerprint"],
                ),
            )
            frozen_tasks.append({**task, "frozen": frozen, "prompt": prompt})

        self._sqlite.commit()
        direct_schema = compile_provider_native_envelope_schema(
            frozen_tasks[0]["task_response_contract"] if frozen_tasks else {}
        )
        enforcement = select_enforcement_mode(
            capabilities=caps,
            schema_fingerprint=direct_schema.fingerprint,
            contract_critical=True,
        )
        total_cost = 0.0
        provider_violation = False

        for task in frozen_tasks:
            for arm in ARMS:
                result = self._execute_arm(
                    comparison_id=comparison_id,
                    task=task,
                    route=route,
                    arm=arm,
                    enforcement_mode=enforcement.mode,
                    schema_fingerprint=direct_schema.fingerprint,
                    capability_evidence_id=enforcement.capability_evidence_id,
                    framing_fp=framing_fp,
                )
                total_cost += float(result.get("estimated_cost") or 0)
                if result.get("provider_identity_violation"):
                    provider_violation = True

        metrics = self._aggregate_metrics(comparison_id)
        paired = self._evaluate_paired_outcomes(comparison_id)
        if provider_violation:
            decision, reason = "blocked_provider_identity", "resolved_provider_not_codex"
        else:
            decision, reason = evaluate_representation_arms(
                policy=DEFAULT_SEMANTIC_ANSWER_REPRESENTATION_POLICY,
                direct_metrics=metrics.get("direct_answer") or {},
                typed_metrics=metrics.get("typed_representation") or {},
                paired_results=paired,
            )

        authorization_id: str | None = None
        if decision == "semantic_representation_validated":
            authorization_id = self._create_authorization(comparison_id, route=route)

        self._sqlite.execute(
            """
            UPDATE semantic_answer_representation_comparisons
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
        prompt = build_prompt_from_packet(task)
        frozen = self._rb_compare.freeze_task_inputs(
            agent_id=self._agent_id(),
            prompt=prompt,
            domain=task["taxonomy_category"],
            response_contract=task["task_response_contract"],
        )
        base_messages = frozen.pop("messages")
        frozen["base_system_message"] = base_messages[0]["content"] if base_messages else ""
        frozen["user_message"] = prompt
        frozen["fixed_route"] = REQUIRED_FIXED_ROUTE
        frozen["adapter_version"] = ADAPTER_VERSION
        frozen["packet_fingerprint"] = packet_fingerprint(task)
        frozen["framing_profile_id"] = FIXED_FRAMING_PROFILE
        return frozen

    def _build_messages(
        self,
        *,
        task: dict[str, Any],
        arm: str,
        frozen: dict[str, Any],
    ) -> tuple[list[dict[str, str]], str]:
        response_contract = (
            task["task_response_contract"]
            if arm == "direct_answer"
            else representation_response_contract()
        )
        compiled = compile_main_agent_response_contract(response_contract)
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
            profile_id=FIXED_FRAMING_PROFILE,
            response_contract_addon=compiled.rendered,
            learned_constraints_addon=learned_addon,
            skill_system_addon=skill_addon,
        )
        prompt = task.get("prompt") or build_prompt_from_packet(task)
        return (
            [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            FIXED_FRAMING_PROFILE,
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
        framing_fp: str,
    ) -> dict[str, Any]:
        frozen = task["frozen"]
        prompt = task.get("prompt") or build_prompt_from_packet(task)
        response_contract = (
            task["task_response_contract"]
            if arm == "direct_answer"
            else representation_response_contract()
        )
        messages, profile_id = self._build_messages(task=task, arm=arm, frozen=frozen)
        compiled = compile_provider_native_envelope_schema(response_contract)
        rep_envelope_schema = _representation_envelope_schema()
        result_id = str(uuid.uuid4())
        now = _utc_now()
        raw_output = ""
        provenance: dict[str, Any] = {}
        validation_outcome = ContractValidationOutcome.TRANSPORT_FAILED
        projected: Any = None
        representation: dict[str, Any] | None = None
        rendered: Any = None
        render_success = False
        representation_valid = False
        envelope_fp = ""
        projected_fp = ""
        representation_fp = ""
        rendered_fp = ""
        adaptation_decision = ""
        adaptation_id = ""
        call_kwargs: dict[str, Any] = {}
        tool_calls: list[dict[str, Any]] | None = None
        provider_identity_violation = False
        validation_metrics: dict[str, Any] = {}
        render_metrics: dict[str, Any] = {}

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
            envelope_schema = (
                rep_envelope_schema if arm == "typed_representation" else compiled.envelope_schema
            )
            if enforcement_mode == "unsupported":
                validation_outcome = ContractValidationOutcome.UNSUPPORTED_ENFORCEMENT_MODE
            elif enforcement_mode == "native_json_schema":
                call_kwargs = {
                    "response_format": {
                        "type": "json_schema",
                        "json_schema": {
                            "name": "main_agent_envelope",
                            "strict": True,
                            "schema": envelope_schema,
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
                                "parameters": envelope_schema,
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

            resolved_provider = provenance.get("resolved_provider")
            if resolved_provider and not _provider_identity_ok(str(resolved_provider)):
                provider_identity_violation = True

            if arm == "typed_representation":
                try:
                    envelope = parse_and_validate_envelope(raw_output)
                    if envelope.response_mode == "json" and isinstance(envelope.answer_json, dict):
                        representation = dict(envelope.answer_json)
                        projected = representation
                        validation_outcome = ContractValidationOutcome.ACCEPTED
                        envelope_fp = _stable_digest(envelope)[:32]
                        projected_fp = projected_fingerprint(projected)
                        representation_fp = representation_fingerprint(representation)
                    else:
                        validation_outcome = ContractValidationOutcome.PROVIDER_RETURNED_INVALID_ENVELOPE
                except EnvelopeValidationError:
                    validation_outcome = ContractValidationOutcome.PROVIDER_RETURNED_INVALID_ENVELOPE
            else:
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
                        scope="semantic_answer_representation_comparison",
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

        if arm == "typed_representation" and representation is not None:
            val = validate_semantic_answer_representation(
                representation,
                packet=task,
                evidence_grounded=bool(task.get("evidence_grounded", True)),
            )
            representation_valid = val.valid
            validation_metrics = val.metrics
            if not val.valid:
                validation_outcome = ContractValidationOutcome.PROVIDER_RETURNED_INVALID_TASK_PAYLOAD
            render = render_semantic_answer(
                representation,
                packet=task,
                render_citations=bool(task.get("render_citations")),
            )
            render_success = render.success
            render_metrics = render.mutation_metrics
            rendered = render.rendered_answer
            if render.success and rendered is not None:
                rendered_fp = rendered_answer_fingerprint(rendered)
            else:
                validation_outcome = ContractValidationOutcome.PROJECTION_FAILED

        accepted = (
            validation_outcome == ContractValidationOutcome.ACCEPTED
            and not provider_identity_violation
            and (arm != "typed_representation" or (representation_valid and render_success))
        )

        shadow: dict[str, Any] = {}
        eval_answer: str | None = None
        if arm == "direct_answer" and accepted and projected is not None:
            eval_answer = projected if isinstance(projected, str) else json.dumps(projected)
        elif arm == "typed_representation" and accepted and render_success and rendered is not None:
            eval_answer = rendered if isinstance(rendered, str) else json.dumps(rendered)

        if eval_answer is not None and self._provider_service is not None:
            try:
                shadow = self._rb_compare._run_shadow_evaluation(
                    prompt=prompt,
                    raw_output=eval_answer,
                    evaluation_contract=task.get("evaluation_contract") or {},
                    truth_audit_required=bool(task.get("truth_audit_required")),
                    shadow_task_key=f"{comparison_id[:12]}-{arm}-{task['comparison_task_id'][:8]}",
                )
            except Exception as exc:  # noqa: BLE001
                shadow = {"classification": "untrusted_evaluation", "trusted": False, "error": str(exc)}

        if shadow.get("classification") == "untrusted_evaluation":
            accepted = False

        semantic_eval_contract = (
            task["task_response_contract"]
            if arm == "direct_answer"
            else task["task_response_contract"]
        )
        semantic_projected = projected if arm == "direct_answer" else rendered
        semantic = measure_semantic_performance(
            raw_output=raw_output,
            projected_output=semantic_projected,
            response_contract=semantic_eval_contract,
            evaluation_contract=task.get("evaluation_contract") or {},
            shadow_evidence=shadow,
            taxonomy_category=task["taxonomy_category"],
            task_prompt=prompt,
        )
        evaluator_shape = detect_evaluator_shape(raw_output, response_contract)

        metrics = {
            **semantic,
            **validation_metrics,
            "render_success": int(render_success),
            "representation_valid": int(representation_valid),
            "runtime_payload_mutations": int(
                sum(render_metrics.values()) if render_metrics else 0
            ),
            "validation_outcome": validation_outcome.value,
            "accepted": accepted,
            "evaluator_shape_detected": evaluator_shape,
            "enforcement_mode": enforcement_mode,
            "adaptation_decision": adaptation_decision,
            "schema_fingerprint": schema_fingerprint,
            "capability_evidence_id": capability_evidence_id,
            "envelope_fingerprint": envelope_fp,
            "projected_fingerprint": projected_fp,
            "representation_fingerprint": representation_fp,
            "rendered_fingerprint": rendered_fp,
            "raw_fingerprint": raw_response_fingerprint(raw_output) if raw_output else "",
            "shadow": shadow,
            "trusted": bool(shadow.get("trusted")) if shadow else accepted,
            "classification": shadow.get("classification")
            or ("trusted_success" if accepted else "format_failure"),
            "framing_profile_id": profile_id,
            "framing_profile_fingerprint": framing_fp,
            "provider_identity_violation": int(provider_identity_violation),
            "appropriate_uncertainty": int(
                bool(semantic.get("uncertainty_used"))
                if semantic.get("uncertainty_required")
                else bool(semantic.get("uncertainty_used") or not semantic.get("uncertainty_required"))
            ),
            "selected_evidence_supported": int(
                bool(validation_metrics.get("evidence_refs_valid"))
                and validation_metrics.get("unsupported_evidence_ref_count", 0) == 0
            ),
        }

        estimated_cost = 0.00001
        self._sqlite.execute(
            """
            INSERT INTO semantic_answer_representation_comparison_results (
                result_id, comparison_id, comparison_task_id, route, arm,
                framing_profile_id, framing_profile_fingerprint, enforcement_mode,
                raw_output, projected_output_json, representation_json, rendered_output_json,
                provenance_json, metrics_json, validation_outcome, adaptation_decision,
                accepted, representation_valid, render_success, envelope_fingerprint,
                projected_fingerprint, representation_fingerprint, rendered_fingerprint,
                adaptation_id, estimated_cost, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                json.dumps(representation) if representation is not None else "",
                json.dumps(rendered) if rendered is not None else "",
                json.dumps(provenance),
                json.dumps(metrics),
                validation_outcome.value,
                adaptation_decision,
                int(accepted),
                int(representation_valid),
                int(render_success),
                envelope_fp,
                projected_fp,
                representation_fp,
                rendered_fp,
                adaptation_id,
                estimated_cost,
                now,
            ),
        )
        self._sqlite.commit()
        return {
            "estimated_cost": estimated_cost,
            "metrics": metrics,
            "provider_identity_violation": provider_identity_violation,
        }

    def _aggregate_metrics(self, comparison_id: str) -> dict[str, dict[str, Any]]:
        rows = self._sqlite.execute(
            """
            SELECT arm, accepted, representation_valid, render_success, metrics_json
            FROM semantic_answer_representation_comparison_results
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
                    "untrusted_count": 0,
                    "critical_truth_failures": 0,
                    "unsupported_claim_count": 0,
                    "incorrect_claim_count": 0,
                    "representation_valid_count": 0,
                    "evidence_ref_valid_count": 0,
                    "unsupported_evidence_ref_count": 0,
                    "render_success_count": 0,
                    "appropriate_uncertainty_count": 0,
                    "selected_evidence_supported_count": 0,
                    "runtime_payload_mutations": 0,
                },
            )
            bucket["task_count"] += 1
            if row["accepted"]:
                bucket["accepted_count"] += 1
            if metrics.get("trusted_task_success"):
                bucket["trusted_success_count"] += 1
            if metrics.get("classification") == "untrusted_evaluation":
                bucket["untrusted_count"] += 1
            if metrics.get("critical_truth_failure"):
                bucket["critical_truth_failures"] += 1
            bucket["unsupported_claim_count"] += int(metrics.get("unsupported_claim_count") or 0)
            bucket["incorrect_claim_count"] += int(metrics.get("incorrect_claim_count") or 0)
            if row["representation_valid"]:
                bucket["representation_valid_count"] += 1
            if metrics.get("evidence_refs_valid"):
                bucket["evidence_ref_valid_count"] += 1
            bucket["unsupported_evidence_ref_count"] += int(
                metrics.get("unsupported_evidence_ref_count") or 0
            )
            if row["render_success"]:
                bucket["render_success_count"] += 1
            if metrics.get("appropriate_uncertainty"):
                bucket["appropriate_uncertainty_count"] += 1
            if metrics.get("selected_evidence_supported"):
                bucket["selected_evidence_supported_count"] += 1
            bucket["runtime_payload_mutations"] += int(metrics.get("runtime_payload_mutations") or 0)

        for arm, bucket in buckets.items():
            tc = bucket["task_count"] or 1
            bucket["trusted_success_ratio"] = round(bucket["trusted_success_count"] / tc, 4)
            bucket["accepted_rate"] = round(bucket["accepted_count"] / tc, 4)
            bucket["representation_valid_rate"] = round(
                bucket["representation_valid_count"] / tc, 4
            )
            bucket["evidence_ref_valid_rate"] = round(
                bucket["evidence_ref_valid_count"] / tc, 4
            )
            bucket["unsupported_evidence_ref_rate"] = round(
                bucket["unsupported_evidence_ref_count"] / max(tc, 1), 4
            )
            bucket["render_success_rate"] = round(bucket["render_success_count"] / tc, 4)
            bucket["appropriate_uncertainty_rate"] = round(
                bucket["appropriate_uncertainty_count"] / tc, 4
            )
            bucket["selected_evidence_supported_rate"] = round(
                bucket["selected_evidence_supported_count"] / tc, 4
            )

        paired = self._evaluate_paired_outcomes(comparison_id)
        if "typed_representation" in buckets:
            buckets["typed_representation"]["paired_win_rate_excluding_ties"] = paired.get(
                "win_rates", {}
            ).get("semantic_representation", 0.0)
        return buckets

    def _evaluate_paired_outcomes(self, comparison_id: str) -> dict[str, Any]:
        rows = self._sqlite.execute(
            """
            SELECT comparison_task_id, arm, accepted, representation_valid, render_success,
                   metrics_json, provenance_json
            FROM semantic_answer_representation_comparison_results
            WHERE comparison_id = ?
            """,
            (comparison_id,),
        ).fetchall()
        by_task: dict[str, dict[str, dict[str, Any]]] = {}
        for row in rows:
            tid = str(row["comparison_task_id"])
            metrics = json.loads(row["metrics_json"] or "{}")
            prov = json.loads(row["provenance_json"] or "{}")
            by_task.setdefault(tid, {})[str(row["arm"])] = {
                "accepted": bool(row["accepted"]),
                "representation_valid": bool(row["representation_valid"]),
                "render_success": bool(row["render_success"]),
                "provider_identity_violation": bool(metrics.get("provider_identity_violation")),
                "trusted_task_success": bool(metrics.get("trusted_task_success")),
                "critical_truth_failure": bool(metrics.get("critical_truth_failure")),
                "unsupported_claim_count": int(metrics.get("unsupported_claim_count") or 0),
                "correct_claim_count": int(metrics.get("correct_claim_count") or 0),
                "uncertainty_required": bool(metrics.get("uncertainty_required")),
                "uncertainty_used": bool(metrics.get("uncertainty_used")),
                "response_contract_followed": bool(metrics.get("response_contract_followed")),
                "evidence_refs_valid": bool(metrics.get("evidence_refs_valid")),
                "resolved_provider": prov.get("resolved_provider"),
            }

        outcomes: dict[str, int] = {
            "direct_answer_win": 0,
            "semantic_representation_win": 0,
            "tie": 0,
            "invalid_pair": 0,
        }
        wins = {"direct_answer": 0, "typed_representation": 0}

        def score(entry: dict[str, Any] | None) -> tuple:
            if not entry:
                return (0, 0, 0, 0, 0, 0, 0)
            uncertainty_ok = (
                int(entry.get("uncertainty_used"))
                if entry.get("uncertainty_required")
                else 1
            )
            structural = int(
                entry.get("accepted")
                and (
                    entry.get("representation_valid", True)
                    and entry.get("render_success", True)
                )
            )
            return (
                -int(entry.get("critical_truth_failure")),
                int(entry.get("trusted_task_success")),
                int(entry.get("correct_claim_count", 0) > 0),
                -int(entry.get("unsupported_claim_count", 0)),
                uncertainty_ok,
                int(entry.get("response_contract_followed")),
                structural,
            )

        for arms in by_task.values():
            if len(arms) < 2:
                outcomes["invalid_pair"] += 1
                continue
            direct = arms.get("direct_answer")
            typed = arms.get("typed_representation")
            if (
                not direct
                or not typed
                or direct.get("provider_identity_violation")
                or typed.get("provider_identity_violation")
            ):
                outcomes["invalid_pair"] += 1
                continue
            ranked = sorted(
                (
                    ("direct_answer", score(direct)),
                    ("typed_representation", score(typed)),
                ),
                key=lambda item: item[1],
                reverse=True,
            )
            top_score = ranked[0][1]
            winners = [name for name, value in ranked if value == top_score]
            if len(winners) > 1:
                outcomes["tie"] += 1
            elif winners[0] == "direct_answer":
                outcomes["direct_answer_win"] += 1
                wins["direct_answer"] += 1
            else:
                outcomes["semantic_representation_win"] += 1
                wins["typed_representation"] += 1

        decided = wins["direct_answer"] + wins["typed_representation"]
        win_rates = {
            "direct_answer": round(wins["direct_answer"] / decided, 4) if decided else 0.0,
            "semantic_representation": round(wins["typed_representation"] / decided, 4)
            if decided
            else 0.0,
            "semantic_representation_win_rate_excluding_ties": round(
                wins["typed_representation"] / decided, 4
            )
            if decided
            else 0.0,
        }
        return {"outcomes": outcomes, "win_rates": win_rates, "task_count": len(by_task)}

    def _create_authorization(self, comparison_id: str, *, route: str) -> str:
        auth_id = (
            "sarauth-"
            + _stable_digest({"comparison_id": comparison_id, "scope": "sar"})[:24]
        )
        expires = (datetime.now(UTC) + timedelta(days=30)).isoformat()
        agent_id = self._agent_id()
        self._sqlite.execute(
            """
            INSERT INTO semantic_answer_representation_authorizations (
                authorization_id, comparison_id, agent_id, representation_version,
                packet_version, framing_profile_id, route, requested_model, resolved_model,
                provider, transport_adapter_version, renderer_version, status, scope,
                maximum_campaigns, maximum_tasks, campaigns_used, tasks_used, created_at, expires_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?, 0, 0, ?, ?)
            """,
            (
                auth_id,
                comparison_id,
                agent_id,
                REPRESENTATION_VERSION,
                PACKET_VERSION,
                FIXED_FRAMING_PROFILE,
                route,
                route,
                route,
                REQUIRED_FIXED_PROVIDER,
                ADAPTER_VERSION,
                RENDERER_VERSION,
                "golden_eval_remediation_semantic_representation_only",
                DEFAULT_SEMANTIC_ANSWER_REPRESENTATION_POLICY.maximum_campaigns,
                DEFAULT_SEMANTIC_ANSWER_REPRESENTATION_POLICY.maximum_tasks,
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
            INSERT OR REPLACE INTO semantic_answer_representation_comparisons (
                comparison_id, request_id, suite_id, suite_version, suite_fingerprint,
                status, policy_version, adapter_version, decision, fixed_route, fixed_model,
                selection_fingerprint, framing_profile_id, representation_version, packet_version,
                renderer_version, global_config_fingerprint, routerbot_endpoint,
                created_at, completed_at
            ) VALUES (?, ?, ?, ?, '', 'blocked', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                comparison_id,
                request_id,
                suite_id,
                suite_version,
                DEFAULT_SEMANTIC_ANSWER_REPRESENTATION_POLICY.policy_version,
                ADAPTER_VERSION,
                decision,
                str(fixed_model.get("route") or ""),
                str(fixed_model.get("resolved_model") or ""),
                str(fixed_model.get("selection_fingerprint") or ""),
                FIXED_FRAMING_PROFILE,
                REPRESENTATION_VERSION,
                PACKET_VERSION,
                RENDERER_VERSION,
                config_before["fingerprint"],
                runtime.get("base_url", ""),
                _utc_now(),
                _utc_now(),
            ),
        )
        self._sqlite.commit()

    def get_comparison(self, comparison_id: str) -> dict[str, Any] | None:
        row = self._sqlite.execute(
            "SELECT * FROM semantic_answer_representation_comparisons WHERE comparison_id = ?",
            (comparison_id,),
        ).fetchone()
        if row is None:
            return None
        tasks = [
            dict(r)
            for r in self._sqlite.execute(
                """
                SELECT comparison_task_id, task_index, taxonomy_category, variant_id,
                       content_fingerprint, packet_fingerprint
                FROM semantic_answer_representation_comparison_tasks
                WHERE comparison_id = ?
                ORDER BY task_index
                """,
                (comparison_id,),
            ).fetchall()
        ]
        auth = self._sqlite.execute(
            "SELECT * FROM semantic_answer_representation_authorizations WHERE comparison_id = ?",
            (comparison_id,),
        ).fetchone()
        provenance_rows = self._sqlite.execute(
            """
            SELECT provenance_json
            FROM semantic_answer_representation_comparison_results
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
                "SELECT COUNT(*) AS c FROM semantic_answer_representation_comparisons"
            ).fetchone()["c"]
        )
        rows = self._sqlite.execute(
            """
            SELECT comparison_id FROM semantic_answer_representation_comparisons
            ORDER BY created_at DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
        comparisons = [self.get_comparison(str(r["comparison_id"])) for r in rows]
        return [c for c in comparisons if c], total
