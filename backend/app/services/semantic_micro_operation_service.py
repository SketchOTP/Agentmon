"""Two-arm semantic micro-operation comparison orchestrator (D-102)."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Callable

from app.config import AppConfig
from app.golden_eval.suites import active_case_list, get_suite
from app.remediation.semantic_micro_operation_comparison_suite import (
    SUITE_ID,
    SUITE_VERSION,
    build_comparison_suite,
    suite_fingerprint,
)
from app.remediation.semantic_micro_operation_selection_policy import (
    DEFAULT_SEMANTIC_MICRO_OPERATION_POLICY,
    evaluate_micro_operation_arms,
)
from app.services.answerability_decision_validation_service import (
    validate_answerability_decision,
)
from app.services.answerability_evaluator_service import evaluate_answerability_decision
from app.services.contract_validation_outcomes import ContractValidationOutcome
from app.services.evidence_selection_evaluator_service import evaluate_evidence_selection
from app.services.evidence_selection_validation_service import validate_evidence_selection
from app.services.golden_eval_execution_service import MAIN_SYSTEM
from app.services.main_agent_contract_enforcement_service import select_enforcement_mode
from app.services.main_agent_response_contract_service import (
    compile_main_agent_response_contract,
    compile_provider_native_envelope_schema,
)
from app.services.main_agent_response_envelope import (
    ENVELOPE_VERSION,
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
from app.services.semantic_answer_payload_validation_service import (
    validate_semantic_answer_payload,
)
from app.services.semantic_answer_representation import PACKET_VERSION
from app.services.semantic_micro_answer_renderer_service import render_semantic_answer_payload
from app.services.semantic_micro_operations import (
    ANSWERABILITY_ID,
    ANSWERABILITY_VERSION,
    ANSWER_PAYLOAD_ID,
    ANSWER_PAYLOAD_VERSION,
    EVIDENCE_SELECTION_ID,
    EVIDENCE_SELECTION_VERSION,
    MICRO_RENDERER_VERSION,
    REQUIRED_ANSWERABILITY_FIELDS,
    REQUIRED_ANSWER_PAYLOAD_FIELDS,
    REQUIRED_EVIDENCE_SELECTION_FIELDS,
    WORKFLOW_VERSION,
    answer_payload_fingerprint,
    answerability_decision_fingerprint,
    answerability_decision_json_schema,
    evidence_selection_fingerprint,
    evidence_selection_json_schema,
    rendered_answer_fingerprint,
    semantic_answer_payload_json_schema,
)
from app.services.semantic_framing_comparison_service import select_semantic_framing_fixed_model
from app.services.semantic_task_packet_service import (
    build_prompt_from_packet,
    packet_fingerprint,
)
from app.services.semantic_task_performance_service import measure_semantic_performance

ARMS = ("direct_answer", "micro_operation")
STAGES = ("evidence_selection", "answerability_decision", "semantic_answer_payload")
FIXED_FRAMING_PROFILE = "direct-answerer@1"
REQUIRED_FIXED_ROUTE = "review"
REQUIRED_FIXED_PROVIDER = "codex"

STAGE_CONTRACT_VERSIONS = {
    "evidence_selection": EVIDENCE_SELECTION_VERSION,
    "answerability_decision": ANSWERABILITY_VERSION,
    "semantic_answer_payload": ANSWER_PAYLOAD_VERSION,
}

STAGE_SCHEMA_FNS = {
    "evidence_selection": evidence_selection_json_schema,
    "answerability_decision": answerability_decision_json_schema,
    "semantic_answer_payload": semantic_answer_payload_json_schema,
}

STAGE_CONTRACT_IDS = {
    "evidence_selection": EVIDENCE_SELECTION_ID,
    "answerability_decision": ANSWERABILITY_ID,
    "semantic_answer_payload": ANSWER_PAYLOAD_ID,
}


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _stable_digest(payload: object) -> str:
    encoded = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


def deterministic_comparison_id(request_id: str, suite_id: str, suite_version: str) -> str:
    return "smocmp-" + _stable_digest(
        {"request_id": request_id, "suite_id": suite_id, "suite_version": suite_version}
    )[:28]


def _provider_identity_ok(resolved_provider: str | None) -> bool:
    if not resolved_provider:
        return True
    needle = REQUIRED_FIXED_PROVIDER.lower()
    hay = str(resolved_provider).lower()
    return hay == needle or needle in hay


STAGE_REQUIRED_FIELDS = {
    "evidence_selection": REQUIRED_EVIDENCE_SELECTION_FIELDS,
    "answerability_decision": REQUIRED_ANSWERABILITY_FIELDS,
    "semantic_answer_payload": REQUIRED_ANSWER_PAYLOAD_FIELDS,
}


def _stage_response_contract(stage: str) -> dict[str, Any]:
    schema_id = STAGE_CONTRACT_IDS[stage]
    return {
        "expected_output_mode": "json",
        "required_fields": list(STAGE_REQUIRED_FIELDS[stage]),
        "optional_fields": [],
        "forbidden_fields": [],
        "allow_extra_prose": False,
        "schema_identity": schema_id,
        "content_type": "application/json",
        "maximum_response_length": 8000,
    }


def _stage_envelope_schema(stage: str) -> dict[str, Any]:
    stage_schema = STAGE_SCHEMA_FNS[stage]()
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["envelope_version", "response_mode", "answer_text", "answer_json"],
        "properties": {
            "envelope_version": {"const": "MainAgentResponseEnvelope@1"},
            "response_mode": {"enum": ["json"]},
            "answer_text": {"type": "null"},
            "answer_json": stage_schema,
        },
    }


def _evidence_selection_contract_addon() -> str:
    return (
        "\n\nEVIDENCE SELECTION REQUIREMENT\n"
        "Produce EvidenceSelection@1 only.\n"
        f'version must be exactly "{EVIDENCE_SELECTION_VERSION}".\n'
        "selected_evidence_ids must be an array of evidence ids from the task packet.\n"
        "insufficient_evidence must be a boolean.\n"
        "Do not return answerability or answer payload objects.\n"
        "Do not return evaluator verdicts or reasoning.\n"
    )


def _answerability_contract_addon() -> str:
    return (
        "\n\nANSWERABILITY DECISION REQUIREMENT\n"
        "Produce AnswerabilityDecision@1 only.\n"
        f'version must be exactly "{ANSWERABILITY_VERSION}".\n'
        "answerable, evidence_conflict, and uncertainty_required must be booleans.\n"
        "Do not return the final task answer.\n"
        "Do not return evaluator verdicts or reasoning.\n"
    )


def _answer_payload_contract_addon() -> str:
    return (
        "\n\nSEMANTIC ANSWER PAYLOAD REQUIREMENT\n"
        "Produce SemanticAnswerPayload@1 only.\n"
        f'version must be exactly "{ANSWER_PAYLOAD_VERSION}".\n'
        "mode must match the task expected_answer_mode.\n"
        "Populate exactly one of plain_text or json according to mode.\n"
        "Do not return evaluator verdicts or reasoning.\n"
    )


def _stage_contract_addon(stage: str) -> str:
    if stage == "evidence_selection":
        return _evidence_selection_contract_addon()
    if stage == "answerability_decision":
        return _answerability_contract_addon()
    return _answer_payload_contract_addon()


def _synthetic_stage_pece(
    *,
    comparison_id: str,
    comparison_task_id: str,
    stage: str,
) -> dict[str, Any]:
    pece_id = "smopece-" + _stable_digest(
        {"comparison_id": comparison_id, "task_id": comparison_task_id, "stage": stage}
    )[:24]
    return {
        "pece_id": pece_id,
        "provider": "deterministic",
        "resolved_model": "stage-evaluator-v1",
        "reliability": 1.0,
        "calibration": 1.0,
        "trusted": True,
    }


def _parse_stage_payload(raw: str, *, stage: str) -> dict[str, Any] | None:
    if not raw or not str(raw).strip():
        return None
    stripped = str(raw).strip()
    try:
        envelope = parse_and_validate_envelope(stripped)
        if envelope.response_mode == "json" and isinstance(envelope.answer_json, dict):
            return dict(envelope.answer_json)
    except EnvelopeValidationError:
        pass
    if stripped.startswith("```"):
        return None
    try:
        obj = json.loads(stripped)
    except json.JSONDecodeError:
        return None
    return dict(obj) if isinstance(obj, dict) else None


def _rate_metric(
    numer: int,
    denom: int,
    *,
    na_reason: str = "stage not reached",
) -> dict[str, Any]:
    if denom <= 0:
        return {
            "numerator": numer,
            "denominator": 0,
            "rate": None,
            "status": "N/A",
            "reason": na_reason,
        }
    return {
        "numerator": numer,
        "denominator": denom,
        "rate": round(numer / denom, 4),
        "status": "applicable",
        "reason": "",
    }


class SemanticMicroOperationComparisonService:
    """Two-arm direct-answer vs micro-operation staged shadow comparison."""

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
        self._agent_id_override: str | None = None

    def run_comparison(
        self,
        request_id: str,
        *,
        agent_id: str | None = None,
        suite: str = SUITE_ID,
        version: str = SUITE_VERSION,
    ) -> dict[str, Any]:
        self._agent_id_override = agent_id
        try:
            return self.execute_comparison(
                request_id=request_id,
                suite_id=suite,
                suite_version=version,
            )
        finally:
            self._agent_id_override = None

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
            INSERT OR REPLACE INTO semantic_micro_operation_comparisons (
                comparison_id, request_id, suite_id, suite_version, suite_fingerprint,
                status, policy_version, adapter_version, decision, fixed_route, fixed_model,
                selection_fingerprint, framing_profile_id, workflow_version, packet_version,
                renderer_version, global_config_fingerprint, routerbot_endpoint, created_at
            ) VALUES (?, ?, ?, ?, ?, 'running', ?, ?, NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                comparison_id,
                request_id,
                suite_id,
                suite_version,
                fp,
                DEFAULT_SEMANTIC_MICRO_OPERATION_POLICY.policy_version,
                ADAPTER_VERSION,
                route,
                str(fixed_model.get("resolved_model") or route),
                str(fixed_model.get("selection_fingerprint") or ""),
                FIXED_FRAMING_PROFILE,
                WORKFLOW_VERSION,
                PACKET_VERSION,
                MICRO_RENDERER_VERSION,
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
                INSERT INTO semantic_micro_operation_tasks (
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
                if arm == "direct_answer":
                    result = self._execute_direct_arm(
                        comparison_id=comparison_id,
                        task=task,
                        route=route,
                        enforcement_mode=enforcement.mode,
                        schema_fingerprint=direct_schema.fingerprint,
                        capability_evidence_id=enforcement.capability_evidence_id,
                        framing_fp=framing_fp,
                    )
                else:
                    result = self._execute_micro_operation_arm(
                        comparison_id=comparison_id,
                        task=task,
                        route=route,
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
            decision, reason = evaluate_micro_operation_arms(
                policy=DEFAULT_SEMANTIC_MICRO_OPERATION_POLICY,
                direct_metrics=metrics.get("direct_answer") or {},
                micro_metrics=metrics.get("micro_operation") or {},
                paired_results=paired,
            )

        authorization_id: str | None = None
        if decision == "semantic_micro_operations_validated":
            authorization_id = self._create_authorization(comparison_id, route=route)

        self._sqlite.execute(
            """
            UPDATE semantic_micro_operation_comparisons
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

    @staticmethod
    def get_contracts() -> dict[str, Any]:
        return {
            "workflow_version": WORKFLOW_VERSION,
            "evidence_selection_id": EVIDENCE_SELECTION_ID,
            "evidence_selection_version": EVIDENCE_SELECTION_VERSION,
            "answerability_id": ANSWERABILITY_ID,
            "answerability_version": ANSWERABILITY_VERSION,
            "answer_payload_id": ANSWER_PAYLOAD_ID,
            "answer_payload_version": ANSWER_PAYLOAD_VERSION,
            "renderer_version": MICRO_RENDERER_VERSION,
            "evidence_selection_json_schema": evidence_selection_json_schema(),
            "answerability_decision_json_schema": answerability_decision_json_schema(),
            "semantic_answer_payload_json_schema": semantic_answer_payload_json_schema(),
        }

    def _agent_id(self) -> str:
        if self._agent_id_override:
            return self._agent_id_override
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
        stage: str | None = None,
        prior_stage_payloads: dict[str, Any] | None = None,
    ) -> tuple[list[dict[str, str]], str]:
        response_contract = (
            task["task_response_contract"]
            if arm == "direct_answer"
            else _stage_response_contract(stage or "evidence_selection")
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
        if arm == "micro_operation" and stage:
            system = system + _stage_contract_addon(stage)
        prompt = task.get("prompt") or build_prompt_from_packet(task)
        user_content = prompt
        if prior_stage_payloads:
            blocks = []
            for prior_stage, payload in prior_stage_payloads.items():
                blocks.append(
                    f"PRIOR {prior_stage.upper()} (validated payload only):\n"
                    f"{json.dumps(payload, sort_keys=True)}"
                )
            user_content = prompt + "\n\n" + "\n\n".join(blocks)
        return (
            [{"role": "system", "content": system}, {"role": "user", "content": user_content}],
            FIXED_FRAMING_PROFILE,
        )

    def _provider_call(
        self,
        *,
        route: str,
        messages: list[dict[str, str]],
        enforcement_mode: str,
        envelope_schema: dict[str, Any],
    ) -> tuple[str, dict[str, Any], list[dict[str, Any]] | None]:
        call_kwargs: dict[str, Any] = {}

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

        if enforcement_mode == "native_json_schema":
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
        elif enforcement_mode == "native_json_object_validate":
            call_kwargs = {"json_object": True}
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
                return json.dumps(args), provenance, tool_calls
            return raw_output, provenance, tool_calls
        return _call(**call_kwargs)

    def _persist_stage_run(
        self,
        *,
        stage_run_id: str,
        comparison_id: str,
        comparison_task_id: str,
        arm: str,
        stage: str,
        contract_version: str,
        schema_fingerprint: str,
        raw_output: str,
        parsed_payload: dict[str, Any] | None,
        validation_result: str,
        evaluator_pece_id: str,
        status: str,
        provenance: dict[str, Any],
    ) -> None:
        parsed = parsed_payload or {}
        self._sqlite.execute(
            """
            INSERT INTO semantic_micro_operation_stage_runs (
                stage_run_id, comparison_id, comparison_task_id, arm, stage,
                contract_version, schema_fingerprint, raw_output, raw_response_fingerprint,
                parsed_payload_json, parsed_payload_fingerprint, validation_result,
                evaluator_pece_id, status, provenance_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                stage_run_id,
                comparison_id,
                comparison_task_id,
                arm,
                stage,
                contract_version,
                schema_fingerprint,
                raw_output,
                raw_response_fingerprint(raw_output) if raw_output else "",
                json.dumps(parsed),
                evidence_selection_fingerprint(parsed)
                if stage == "evidence_selection" and parsed
                else (
                    answerability_decision_fingerprint(parsed)
                    if stage == "answerability_decision" and parsed
                    else (
                        answer_payload_fingerprint(parsed)
                        if stage == "semantic_answer_payload" and parsed
                        else ""
                    )
                ),
                validation_result,
                evaluator_pece_id,
                status,
                json.dumps(provenance),
                _utc_now(),
            ),
        )

    def _persist_stage_evaluation(
        self,
        *,
        stage_run_id: str,
        comparison_id: str,
        comparison_task_id: str,
        stage: str,
        pece: dict[str, Any],
        verdict: str,
        evaluator_evidence: dict[str, Any],
    ) -> None:
        eval_id = "smoeval-" + _stable_digest(
            {"stage_run_id": stage_run_id, "stage": stage}
        )[:24]
        self._sqlite.execute(
            """
            INSERT INTO semantic_micro_operation_stage_evaluations (
                stage_evaluation_id, stage_run_id, comparison_id, comparison_task_id,
                stage, pece_id, provider, resolved_model, reliability, calibration,
                trusted, verdict, evaluator_evidence_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                eval_id,
                stage_run_id,
                comparison_id,
                comparison_task_id,
                stage,
                str(pece.get("pece_id") or ""),
                str(pece.get("provider") or ""),
                str(pece.get("resolved_model") or ""),
                float(pece.get("reliability") or 0),
                float(pece.get("calibration") or 0),
                int(bool(pece.get("trusted"))),
                verdict,
                json.dumps(evaluator_evidence),
                _utc_now(),
            ),
        )

    def _execute_direct_arm(
        self,
        *,
        comparison_id: str,
        task: dict[str, Any],
        route: str,
        enforcement_mode: str,
        schema_fingerprint: str,
        capability_evidence_id: str,
        framing_fp: str,
    ) -> dict[str, Any]:
        frozen = task["frozen"]
        prompt = task.get("prompt") or build_prompt_from_packet(task)
        response_contract = task["task_response_contract"]
        messages, profile_id = self._build_messages(task=task, arm="direct_answer", frozen=frozen)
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
        provider_identity_violation = False
        tool_calls: list[dict[str, Any]] | None = None

        try:
            if enforcement_mode == "unsupported":
                validation_outcome = ContractValidationOutcome.UNSUPPORTED_ENFORCEMENT_MODE
            else:
                raw_output, provenance, tool_calls = self._provider_call(
                    route=route,
                    messages=messages,
                    enforcement_mode=enforcement_mode,
                    envelope_schema=compiled.envelope_schema,
                )
            resolved_provider = provenance.get("resolved_provider")
            if resolved_provider and not _provider_identity_ok(str(resolved_provider)):
                provider_identity_violation = True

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
                    scope="semantic_micro_operation_comparison",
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

        accepted = (
            validation_outcome == ContractValidationOutcome.ACCEPTED
            and not provider_identity_violation
        )
        shadow: dict[str, Any] = {}
        eval_answer: str | None = None
        if accepted and projected is not None:
            eval_answer = projected if isinstance(projected, str) else json.dumps(projected)

        if eval_answer is not None and self._provider_service is not None:
            try:
                shadow = self._rb_compare._run_shadow_evaluation(
                    prompt=prompt,
                    raw_output=eval_answer,
                    evaluation_contract=task.get("evaluation_contract") or {},
                    truth_audit_required=bool(task.get("truth_audit_required")),
                    shadow_task_key=f"{comparison_id[:12]}-direct-{task['comparison_task_id'][:8]}",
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
            task_prompt=prompt,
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
            "provider_identity_violation": int(provider_identity_violation),
        }
        estimated_cost = 0.00001
        self._sqlite.execute(
            """
            INSERT INTO semantic_micro_operation_results (
                result_id, comparison_id, comparison_task_id, route, arm,
                framing_profile_id, framing_profile_fingerprint, enforcement_mode,
                raw_output, projected_output_json, stage_payloads_json, rendered_output_json,
                provenance_json, metrics_json, validation_outcome, adaptation_decision,
                accepted, render_success, end_to_end_complete, envelope_fingerprint,
                projected_fingerprint, rendered_fingerprint, adaptation_id, estimated_cost,
                created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                result_id,
                comparison_id,
                task["comparison_task_id"],
                route,
                "direct_answer",
                profile_id,
                framing_fp,
                enforcement_mode,
                raw_output,
                json.dumps(projected) if projected is not None else "",
                "{}",
                json.dumps(projected) if projected is not None else "",
                json.dumps(provenance),
                json.dumps(metrics),
                validation_outcome.value,
                adaptation_decision,
                int(accepted),
                int(accepted),
                int(accepted),
                envelope_fp,
                projected_fp,
                projected_fp,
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

    def _execute_micro_operation_arm(
        self,
        *,
        comparison_id: str,
        task: dict[str, Any],
        route: str,
        enforcement_mode: str,
        schema_fingerprint: str,
        capability_evidence_id: str,
        framing_fp: str,
    ) -> dict[str, Any]:
        frozen = task["frozen"]
        prompt = task.get("prompt") or build_prompt_from_packet(task)
        result_id = str(uuid.uuid4())
        now = _utc_now()
        prior_payloads: dict[str, Any] = {}
        stage_payloads: dict[str, Any] = {}
        stage_statuses: dict[str, str] = {}
        stage_validations: dict[str, Any] = {}
        blocked = False
        provider_identity_violation = False
        total_cost = 0.0
        raw_output = ""
        provenance: dict[str, Any] = {}
        rendered: Any = None
        render_success = False
        end_to_end_complete = False
        validation_outcome = ContractValidationOutcome.TRANSPORT_FAILED
        projected_fp = ""
        rendered_fp = ""
        profile_id = FIXED_FRAMING_PROFILE

        for stage in STAGES:
            stage_run_id = str(uuid.uuid4())
            if blocked:
                self._persist_stage_run(
                    stage_run_id=stage_run_id,
                    comparison_id=comparison_id,
                    comparison_task_id=task["comparison_task_id"],
                    arm="micro_operation",
                    stage=stage,
                    contract_version=STAGE_CONTRACT_VERSIONS[stage],
                    schema_fingerprint=_stable_digest(STAGE_SCHEMA_FNS[stage]())[:32],
                    raw_output="",
                    parsed_payload=None,
                    validation_result="not_reached",
                    evaluator_pece_id="",
                    status="not_reached",
                    provenance={},
                )
                stage_statuses[stage] = "not_reached"
                continue

            stage_schema_fp = _stable_digest(STAGE_SCHEMA_FNS[stage]())[:32]
            messages, profile_id = self._build_messages(
                task=task,
                arm="micro_operation",
                frozen=frozen,
                stage=stage,
                prior_stage_payloads=prior_payloads,
            )
            envelope_schema = _stage_envelope_schema(stage)
            stage_raw = ""
            stage_prov: dict[str, Any] = {}
            parsed: dict[str, Any] | None = None
            validation_result = "pending"
            evaluator_pece_id = ""
            status = "executed"
            pending_eval: dict[str, Any] | None = None

            try:
                if enforcement_mode == "unsupported":
                    status = "blocked"
                    validation_result = "unsupported_enforcement"
                    blocked = True
                else:
                    stage_raw, stage_prov, _tool_calls = self._provider_call(
                        route=route,
                        messages=messages,
                        enforcement_mode=enforcement_mode,
                        envelope_schema=envelope_schema,
                    )
                    raw_output = stage_raw
                    provenance = stage_prov
                    total_cost += 0.00001
                    resolved_provider = stage_prov.get("resolved_provider")
                    if resolved_provider and not _provider_identity_ok(str(resolved_provider)):
                        provider_identity_violation = True
                        status = "blocked"
                        validation_result = "provider_identity_violation"
                        blocked = True
                    else:
                        parsed = _parse_stage_payload(stage_raw, stage=stage)
                        if parsed is None:
                            status = "invalid"
                            validation_result = "malformed_payload"
                            blocked = True
                        elif stage == "evidence_selection":
                            val = validate_evidence_selection(
                                parsed,
                                packet=task,
                                evidence_grounded=bool(task.get("evidence_grounded", True)),
                            )
                            validation_result = val.result
                            if val.valid:
                                status = "valid"
                                stage_validations[stage] = val
                                pece = _synthetic_stage_pece(
                                    comparison_id=comparison_id,
                                    comparison_task_id=task["comparison_task_id"],
                                    stage=stage,
                                )
                                eval_result = evaluate_evidence_selection(
                                    packet=task,
                                    selection=parsed,
                                    pece=pece,
                                )
                                evaluator_pece_id = pece["pece_id"]
                                pending_eval = {
                                    "stage_run_id": stage_run_id,
                                    "comparison_id": comparison_id,
                                    "comparison_task_id": task["comparison_task_id"],
                                    "stage": stage,
                                    "pece": pece,
                                    "verdict": eval_result.verdict,
                                    "evaluator_evidence": eval_result.to_dict(),
                                }
                                if eval_result.trusted and eval_result.verdict == "pass":
                                    status = "trusted_pass"
                                    prior_payloads[stage] = parsed
                                    stage_payloads[stage] = parsed
                                else:
                                    status = (
                                        "trusted_fail"
                                        if eval_result.trusted
                                        else "untrusted"
                                    )
                                    blocked = True
                            else:
                                status = "invalid"
                                blocked = True
                        elif stage == "answerability_decision":
                            prior_sel = prior_payloads.get("evidence_selection") or {}
                            val = validate_answerability_decision(
                                parsed,
                                packet=task,
                                evidence_selection=stage_validations.get("evidence_selection"),
                            )
                            validation_result = val.result
                            if val.valid:
                                status = "valid"
                                stage_validations[stage] = val
                                pece = _synthetic_stage_pece(
                                    comparison_id=comparison_id,
                                    comparison_task_id=task["comparison_task_id"],
                                    stage=stage,
                                )
                                eval_result = evaluate_answerability_decision(
                                    packet=task,
                                    selection=prior_sel,
                                    decision=parsed,
                                    pece=pece,
                                )
                                evaluator_pece_id = pece["pece_id"]
                                pending_eval = {
                                    "stage_run_id": stage_run_id,
                                    "comparison_id": comparison_id,
                                    "comparison_task_id": task["comparison_task_id"],
                                    "stage": stage,
                                    "pece": pece,
                                    "verdict": eval_result.verdict,
                                    "evaluator_evidence": eval_result.to_dict(),
                                }
                                if eval_result.trusted and eval_result.verdict == "pass":
                                    status = "trusted_pass"
                                    prior_payloads[stage] = parsed
                                    stage_payloads[stage] = parsed
                                else:
                                    status = (
                                        "trusted_fail"
                                        if eval_result.trusted
                                        else "untrusted"
                                    )
                                    blocked = True
                            else:
                                status = "invalid"
                                blocked = True
                        else:
                            val = validate_semantic_answer_payload(parsed, packet=task)
                            validation_result = val.result
                            if val.valid:
                                status = "valid"
                                render = render_semantic_answer_payload(parsed, packet=task)
                                render_success = render.success
                                rendered = render.rendered_answer
                                if render.success and rendered is not None:
                                    rendered_fp = rendered_answer_fingerprint(rendered)
                                    projected_fp = rendered_fp
                                    prior_payloads[stage] = parsed
                                    stage_payloads[stage] = parsed
                                    end_to_end_complete = True
                                    validation_outcome = ContractValidationOutcome.ACCEPTED
                                    status = "trusted_pass"
                                else:
                                    status = "invalid"
                                    blocked = True
                            else:
                                status = "invalid"
                                blocked = True
            except RuntimeError as exc:
                status = "blocked"
                validation_result = "transport_failed"
                stage_prov = {"error": str(exc)}
                blocked = True

            self._persist_stage_run(
                stage_run_id=stage_run_id,
                comparison_id=comparison_id,
                comparison_task_id=task["comparison_task_id"],
                arm="micro_operation",
                stage=stage,
                contract_version=STAGE_CONTRACT_VERSIONS[stage],
                schema_fingerprint=stage_schema_fp,
                raw_output=stage_raw,
                parsed_payload=parsed,
                validation_result=validation_result,
                evaluator_pece_id=evaluator_pece_id,
                status=status,
                provenance=stage_prov,
            )
            if pending_eval is not None:
                self._persist_stage_evaluation(
                    stage_run_id=pending_eval["stage_run_id"],
                    comparison_id=pending_eval["comparison_id"],
                    comparison_task_id=pending_eval["comparison_task_id"],
                    stage=pending_eval["stage"],
                    pece=pending_eval["pece"],
                    verdict=pending_eval["verdict"],
                    evaluator_evidence=pending_eval["evaluator_evidence"],
                )
            stage_statuses[stage] = status

        accepted = end_to_end_complete and render_success and not provider_identity_violation
        shadow: dict[str, Any] = {}
        eval_answer: str | None = None
        if accepted and rendered is not None:
            eval_answer = rendered if isinstance(rendered, str) else json.dumps(rendered)

        if eval_answer is not None and self._provider_service is not None:
            try:
                shadow = self._rb_compare._run_shadow_evaluation(
                    prompt=prompt,
                    raw_output=eval_answer,
                    evaluation_contract=task.get("evaluation_contract") or {},
                    truth_audit_required=bool(task.get("truth_audit_required")),
                    shadow_task_key=(
                        f"{comparison_id[:12]}-micro-{task['comparison_task_id'][:8]}"
                    ),
                )
            except Exception as exc:  # noqa: BLE001
                shadow = {"classification": "untrusted_evaluation", "trusted": False, "error": str(exc)}

        if shadow.get("classification") == "untrusted_evaluation":
            accepted = False

        semantic = measure_semantic_performance(
            raw_output=raw_output,
            projected_output=rendered,
            response_contract=task["task_response_contract"],
            evaluation_contract=task.get("evaluation_contract") or {},
            shadow_evidence=shadow,
            taxonomy_category=task["taxonomy_category"],
            task_prompt=prompt,
        )
        failure_statuses = frozenset({"invalid", "trusted_fail", "untrusted", "blocked"})
        first_failure_stage: str | None = None
        for stage_name in STAGES:
            stage_status = stage_statuses.get(stage_name)
            if stage_status in failure_statuses:
                first_failure_stage = stage_name
                break
            if stage_status == "not_reached":
                break

        metrics = {
            **semantic,
            "validation_outcome": validation_outcome.value,
            "accepted": accepted,
            "render_success": int(render_success),
            "end_to_end_complete": int(end_to_end_complete),
            "stage_statuses": stage_statuses,
            "stage_payloads_present": {k: bool(v) for k, v in stage_payloads.items()},
            "first_failure_stage": first_failure_stage,
            "enforcement_mode": enforcement_mode,
            "schema_fingerprint": schema_fingerprint,
            "capability_evidence_id": capability_evidence_id,
            "projected_fingerprint": projected_fp,
            "rendered_fingerprint": rendered_fp,
            "raw_fingerprint": raw_response_fingerprint(raw_output) if raw_output else "",
            "shadow": shadow,
            "trusted": bool(shadow.get("trusted")) if shadow else accepted,
            "classification": shadow.get("classification")
            or ("trusted_success" if accepted else "format_failure"),
            "framing_profile_id": profile_id,
            "framing_profile_fingerprint": framing_fp,
            "provider_identity_violation": int(provider_identity_violation),
            "delivery_stages": {
                "evidence_selection_reached": stage_statuses.get("evidence_selection")
                != "not_reached",
                "answerability_reached": stage_statuses.get("answerability_decision")
                != "not_reached",
                "answer_generation_reached": stage_statuses.get("semantic_answer_payload")
                != "not_reached",
                "semantic_evaluation_executed": bool(shadow),
            },
        }
        self._sqlite.execute(
            """
            INSERT INTO semantic_micro_operation_results (
                result_id, comparison_id, comparison_task_id, route, arm,
                framing_profile_id, framing_profile_fingerprint, enforcement_mode,
                raw_output, projected_output_json, stage_payloads_json, rendered_output_json,
                provenance_json, metrics_json, validation_outcome, adaptation_decision,
                accepted, render_success, end_to_end_complete, envelope_fingerprint,
                projected_fingerprint, rendered_fingerprint, adaptation_id, estimated_cost,
                created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                result_id,
                comparison_id,
                task["comparison_task_id"],
                route,
                "micro_operation",
                profile_id,
                framing_fp,
                enforcement_mode,
                raw_output,
                json.dumps(rendered) if rendered is not None else "",
                json.dumps(stage_payloads),
                json.dumps(rendered) if rendered is not None else "",
                json.dumps(provenance),
                json.dumps(metrics),
                validation_outcome.value,
                "",
                int(accepted),
                int(render_success),
                int(end_to_end_complete),
                "",
                projected_fp,
                rendered_fp,
                "",
                total_cost or 0.00003,
                now,
            ),
        )
        self._sqlite.commit()
        return {
            "estimated_cost": total_cost or 0.00003,
            "metrics": metrics,
            "provider_identity_violation": provider_identity_violation,
        }

    def _aggregate_metrics(self, comparison_id: str) -> dict[str, dict[str, Any]]:
        rows = self._sqlite.execute(
            """
            SELECT arm, accepted, render_success, end_to_end_complete, metrics_json
            FROM semantic_micro_operation_results
            WHERE comparison_id = ?
            """,
            (comparison_id,),
        ).fetchall()
        stage_rows = self._sqlite.execute(
            """
            SELECT stage, status, validation_result
            FROM semantic_micro_operation_stage_runs
            WHERE comparison_id = ? AND arm = 'micro_operation'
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
                    "semantically_evaluated_count": 0,
                    "render_success_count": 0,
                    "end_to_end_completed_count": 0,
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
            if metrics.get("shadow") or metrics.get("delivery_stages", {}).get(
                "semantic_evaluation_executed"
            ):
                bucket["semantically_evaluated_count"] += 1
            if row["render_success"]:
                bucket["render_success_count"] += 1
            if row["end_to_end_complete"]:
                bucket["end_to_end_completed_count"] += 1

        micro = buckets.setdefault("micro_operation", {"task_count": 0})
        stage_stats = {
            "evidence_selection": {"executed": 0, "valid": 0, "trusted_pass": 0},
            "answerability_decision": {"executed": 0, "valid": 0, "trusted_pass": 0},
            "semantic_answer_payload": {"executed": 0, "valid": 0, "trusted_pass": 0},
        }
        for srow in stage_rows:
            stage = str(srow["stage"])
            status = str(srow["status"])
            if stage not in stage_stats:
                continue
            if status != "not_reached":
                stage_stats[stage]["executed"] += 1
            if status in {"valid", "trusted_pass", "trusted_fail"}:
                stage_stats[stage]["valid"] += 1
            if status == "trusted_pass":
                stage_stats[stage]["trusted_pass"] += 1

        tc = int(micro.get("task_count") or 0)
        sel_exec = stage_stats["evidence_selection"]["executed"]
        sel_valid = stage_stats["evidence_selection"]["valid"]
        sel_pass = stage_stats["evidence_selection"]["trusted_pass"]
        ans_exec = stage_stats["answerability_decision"]["executed"]
        ans_valid = stage_stats["answerability_decision"]["valid"]
        ans_pass = stage_stats["answerability_decision"]["trusted_pass"]
        pay_exec = stage_stats["semantic_answer_payload"]["executed"]
        pay_valid = stage_stats["semantic_answer_payload"]["valid"]
        rendered = int(micro.get("render_success_count") or 0)
        e2e = int(micro.get("end_to_end_completed_count") or 0)
        evaluated = int(micro.get("semantically_evaluated_count") or 0)

        micro["evidence_selection_valid_count"] = sel_valid
        micro["trusted_selection_pass_count"] = sel_pass
        micro["answerability_stage_reached_count"] = ans_exec
        micro["answerability_valid_count"] = ans_valid
        micro["trusted_answerability_pass_count"] = ans_pass
        micro["answer_generation_stage_reached_count"] = pay_exec
        micro["answer_payload_valid_count"] = pay_valid
        micro["render_success_count"] = rendered

        micro["evidence_selection_valid_rate"] = _rate_metric(sel_valid, sel_exec)["rate"] or 0.0
        micro["trusted_selection_pass_rate"] = _rate_metric(sel_pass, sel_valid)["rate"] or 0.0
        micro["answerability_valid_rate"] = _rate_metric(ans_valid, ans_exec, na_reason="answerability stage not reached")["rate"] or 0.0
        micro["trusted_answerability_pass_rate"] = _rate_metric(ans_pass, ans_valid, na_reason="no valid answerability decisions")["rate"] or 0.0
        micro["answer_payload_valid_rate"] = _rate_metric(pay_valid, pay_exec, na_reason="answer generation stage not reached")["rate"] or 0.0
        micro["render_success_rate"] = _rate_metric(rendered, pay_valid, na_reason="no valid answer payloads")["rate"] or 0.0
        micro["end_to_end_completion_rate"] = _rate_metric(e2e, tc)["rate"] or 0.0
        micro["end_to_end_trusted_success_rate"] = _rate_metric(
            int(micro.get("trusted_success_count") or 0), evaluated, na_reason="no trusted evaluations"
        )["rate"] or 0.0
        micro["trusted_success_ratio"] = _rate_metric(
            int(micro.get("trusted_success_count") or 0), evaluated or tc, na_reason="no evaluations"
        )["rate"] or 0.0
        micro["unsupported_claim_rate"] = (
            round(int(micro.get("unsupported_claim_count") or 0) / evaluated, 4)
            if evaluated > 0
            else 0.0
        )
        uncertainty_ok = 0
        source_priority_ok = 0
        for row in rows:
            if str(row["arm"]) != "micro_operation":
                continue
            m = json.loads(row["metrics_json"] or "{}")
            if m.get("appropriate_uncertainty") or (
                not m.get("uncertainty_required") and m.get("accepted")
            ):
                uncertainty_ok += 1
            if m.get("response_contract_followed"):
                source_priority_ok += 1
        micro["uncertainty_accuracy"] = _rate_metric(
            uncertainty_ok, e2e, na_reason="no end-to-end completions"
        )["rate"] or 0.0
        micro["source_priority_accuracy"] = _rate_metric(
            source_priority_ok, ans_pass, na_reason="no trusted answerability passes"
        )["rate"] or 0.0
        first_failure_dist: dict[str, int] = {}
        for row in rows:
            if str(row["arm"]) != "micro_operation":
                continue
            m = json.loads(row["metrics_json"] or "{}")
            key = m.get("first_failure_stage")
            if not key:
                key = "none" if row["accepted"] or row["end_to_end_complete"] else "unknown"
            first_failure_dist[str(key)] = int(first_failure_dist.get(str(key)) or 0) + 1
        micro["first_failure_stage_distribution"] = first_failure_dist
        micro["stage_metrics"] = {
            "evidence_selection": {
                "delivery": _rate_metric(sel_exec, tc),
                "validity": _rate_metric(sel_valid, sel_exec),
                "pass_rate": _rate_metric(sel_pass, sel_valid),
            },
            "answerability_decision": {
                "delivery": _rate_metric(ans_exec, sel_pass, na_reason="evidence selection gate not passed"),
                "validity": _rate_metric(ans_valid, ans_exec, na_reason="answerability stage not reached"),
                "pass_rate": _rate_metric(ans_pass, ans_valid, na_reason="no valid answerability decisions"),
            },
            "semantic_answer_payload": {
                "delivery": _rate_metric(pay_exec, ans_pass, na_reason="answerability gate not passed"),
                "validity": _rate_metric(pay_valid, pay_exec, na_reason="answer generation stage not reached"),
                "pass_rate": _rate_metric(rendered, pay_valid, na_reason="no valid answer payloads"),
            },
        }

        for arm, bucket in buckets.items():
            tc_arm = int(bucket.get("task_count") or 0)
            bucket["accepted_rate"] = round(bucket["accepted_count"] / tc_arm, 4) if tc_arm else 0.0
            eval_count = int(bucket.get("semantically_evaluated_count") or 0)
            bucket["trusted_semantic_success"] = _rate_metric(
                int(bucket.get("trusted_success_count") or 0),
                eval_count if arm == "micro_operation" else tc_arm,
                na_reason="no trusted evaluation",
            )

        paired = self._evaluate_paired_outcomes(comparison_id)
        if "micro_operation" in buckets:
            buckets["micro_operation"]["paired_win_rate_excluding_ties"] = paired.get(
                "win_rates", {}
            ).get("micro_operation", 0.0)
        return buckets

    def _evaluate_paired_outcomes(self, comparison_id: str) -> dict[str, Any]:
        rows = self._sqlite.execute(
            """
            SELECT comparison_task_id, arm, accepted, end_to_end_complete, render_success,
                   metrics_json, provenance_json
            FROM semantic_micro_operation_results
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
                "end_to_end_complete": bool(row["end_to_end_complete"]),
                "render_success": bool(row["render_success"]),
                "provider_identity_violation": bool(metrics.get("provider_identity_violation")),
                "trusted_task_success": bool(metrics.get("trusted_task_success")),
                "critical_truth_failure": bool(metrics.get("critical_truth_failure")),
                "unsupported_claim_count": int(metrics.get("unsupported_claim_count") or 0),
                "correct_claim_count": int(metrics.get("correct_claim_count") or 0),
                "uncertainty_required": bool(metrics.get("uncertainty_required")),
                "uncertainty_used": bool(metrics.get("uncertainty_used")),
                "response_contract_followed": bool(metrics.get("response_contract_followed")),
                "resolved_provider": prov.get("resolved_provider"),
            }

        outcomes: dict[str, int] = {
            "direct_answer_win": 0,
            "micro_operation_win": 0,
            "tie": 0,
            "invalid_pair": 0,
        }
        wins = {"direct_answer": 0, "micro_operation": 0}

        def score(entry: dict[str, Any] | None) -> tuple:
            if not entry or not entry.get("accepted"):
                return (-1, 0, 0, 0, 0, 0)
            uncertainty_ok = (
                int(entry.get("uncertainty_used"))
                if entry.get("uncertainty_required")
                else 1
            )
            return (
                -int(entry.get("critical_truth_failure")),
                int(entry.get("trusted_task_success")),
                int(entry.get("correct_claim_count", 0) > 0),
                -int(entry.get("unsupported_claim_count", 0)),
                uncertainty_ok,
                int(entry.get("response_contract_followed")),
            )

        for arms in by_task.values():
            if len(arms) < 2:
                outcomes["invalid_pair"] += 1
                continue
            direct = arms.get("direct_answer")
            micro = arms.get("micro_operation")
            if (
                not direct
                or not micro
                or direct.get("provider_identity_violation")
                or micro.get("provider_identity_violation")
            ):
                outcomes["invalid_pair"] += 1
                continue
            if not direct.get("accepted") and not micro.get("accepted"):
                outcomes["tie"] += 1
                continue
            if micro.get("accepted") is False and not micro.get("end_to_end_complete"):
                if direct.get("accepted"):
                    outcomes["direct_answer_win"] += 1
                    wins["direct_answer"] += 1
                else:
                    outcomes["tie"] += 1
                continue
            ranked = sorted(
                (
                    ("direct_answer", score(direct)),
                    ("micro_operation", score(micro)),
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
                outcomes["micro_operation_win"] += 1
                wins["micro_operation"] += 1

        decided = wins["direct_answer"] + wins["micro_operation"]
        win_rates = {
            "direct_answer": round(wins["direct_answer"] / decided, 4) if decided else 0.0,
            "micro_operation": round(wins["micro_operation"] / decided, 4) if decided else 0.0,
            "micro_operation_win_rate_excluding_ties": round(
                wins["micro_operation"] / decided, 4
            )
            if decided
            else 0.0,
        }
        return {"outcomes": outcomes, "win_rates": win_rates, "task_count": len(by_task)}

    def _create_authorization(self, comparison_id: str, *, route: str) -> str:
        auth_id = "smoauth-" + _stable_digest(
            {"comparison_id": comparison_id, "scope": "smo"}
        )[:24]
        expires = (datetime.now(UTC) + timedelta(days=30)).isoformat()
        agent_id = self._agent_id()
        self._sqlite.execute(
            """
            INSERT INTO semantic_micro_operation_authorizations (
                authorization_id, comparison_id, agent_id, workflow_version,
                packet_version, framing_profile_id, route, requested_model, resolved_model,
                provider, transport_adapter_version, renderer_version, status, scope,
                maximum_campaigns, maximum_tasks, campaigns_used, tasks_used, created_at, expires_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?, 0, 0, ?, ?)
            """,
            (
                auth_id,
                comparison_id,
                agent_id,
                WORKFLOW_VERSION,
                PACKET_VERSION,
                FIXED_FRAMING_PROFILE,
                route,
                route,
                route,
                REQUIRED_FIXED_PROVIDER,
                ADAPTER_VERSION,
                MICRO_RENDERER_VERSION,
                "golden_eval_remediation_semantic_micro_operations_only",
                DEFAULT_SEMANTIC_MICRO_OPERATION_POLICY.maximum_campaigns,
                DEFAULT_SEMANTIC_MICRO_OPERATION_POLICY.maximum_tasks,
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
            INSERT OR REPLACE INTO semantic_micro_operation_comparisons (
                comparison_id, request_id, suite_id, suite_version, suite_fingerprint,
                status, policy_version, adapter_version, decision, fixed_route, fixed_model,
                selection_fingerprint, framing_profile_id, workflow_version, packet_version,
                renderer_version, global_config_fingerprint, routerbot_endpoint,
                created_at, completed_at
            ) VALUES (?, ?, ?, ?, '', 'blocked', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                comparison_id,
                request_id,
                suite_id,
                suite_version,
                DEFAULT_SEMANTIC_MICRO_OPERATION_POLICY.policy_version,
                ADAPTER_VERSION,
                decision,
                str(fixed_model.get("route") or ""),
                str(fixed_model.get("resolved_model") or ""),
                str(fixed_model.get("selection_fingerprint") or ""),
                FIXED_FRAMING_PROFILE,
                WORKFLOW_VERSION,
                PACKET_VERSION,
                MICRO_RENDERER_VERSION,
                config_before["fingerprint"],
                runtime.get("base_url", ""),
                _utc_now(),
                _utc_now(),
            ),
        )
        self._sqlite.commit()

    def get_comparison(self, comparison_id: str) -> dict[str, Any] | None:
        row = self._sqlite.execute(
            "SELECT * FROM semantic_micro_operation_comparisons WHERE comparison_id = ?",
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
                FROM semantic_micro_operation_tasks
                WHERE comparison_id = ?
                ORDER BY task_index
                """,
                (comparison_id,),
            ).fetchall()
        ]
        stage_runs = [
            dict(r)
            for r in self._sqlite.execute(
                """
                SELECT stage_run_id, comparison_task_id, arm, stage, contract_version,
                       schema_fingerprint, raw_response_fingerprint, parsed_payload_fingerprint,
                       validation_result, evaluator_pece_id, status, created_at
                FROM semantic_micro_operation_stage_runs
                WHERE comparison_id = ?
                ORDER BY created_at
                """,
                (comparison_id,),
            ).fetchall()
        ]
        auth = self._sqlite.execute(
            "SELECT * FROM semantic_micro_operation_authorizations WHERE comparison_id = ?",
            (comparison_id,),
        ).fetchone()
        provenance_rows = self._sqlite.execute(
            """
            SELECT provenance_json
            FROM semantic_micro_operation_results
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
        payload["stage_runs"] = stage_runs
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
                "SELECT COUNT(*) AS c FROM semantic_micro_operation_comparisons"
            ).fetchone()["c"]
        )
        rows = self._sqlite.execute(
            """
            SELECT comparison_id FROM semantic_micro_operation_comparisons
            ORDER BY created_at DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
        comparisons = [self.get_comparison(str(r["comparison_id"])) for r in rows]
        return [c for c in comparisons if c], total


# Alias for orchestrator naming in directive docs.
SemanticMicroOperationOrchestrator = SemanticMicroOperationComparisonService
