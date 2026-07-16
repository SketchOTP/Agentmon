"""Three-arm answerability-generation isolation orchestrator (D-103)."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Callable

from app.config import AppConfig
from app.golden_eval.suites import active_case_list, get_suite
from app.remediation.answerability_generation_comparison_suite import (
    SUITE_ID,
    SUITE_VERSION,
    build_comparison_suite,
    suite_fingerprint,
)
from app.remediation.answerability_generation_selection_policy import (
    DEFAULT_ANSWERABILITY_GENERATION_POLICY,
    evaluate_answerability_generation_arms,
)
from app.services.answerability_decision_validation_service import (
    validate_answerability_decision,
)
from app.services.answerability_evaluator_service import evaluate_answerability_decision
from app.services.contract_validation_outcomes import ContractValidationOutcome
from app.services.evidence_selection_validation_service import validate_evidence_selection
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
from app.services.semantic_answer_oracle_scorer import (
    classify_evaluator_concordance,
    score_rendered_answer_against_oracle,
)
from app.services.semantic_answer_payload_validation_service import (
    validate_semantic_answer_payload,
)
from app.services.semantic_answer_representation import PACKET_VERSION
from app.services.semantic_framing_comparison_service import select_semantic_framing_fixed_model
from app.services.semantic_micro_answer_renderer_service import render_semantic_answer_payload
from app.services.semantic_micro_operations import (
    ANSWERABILITY_ID,
    ANSWERABILITY_VERSION,
    ANSWER_PAYLOAD_ID,
    ANSWER_PAYLOAD_VERSION,
    MICRO_RENDERER_VERSION,
    REQUIRED_ANSWER_PAYLOAD_FIELDS,
    REQUIRED_ANSWERABILITY_FIELDS,
    answer_payload_fingerprint,
    answerability_decision_fingerprint,
    answerability_decision_json_schema,
    rendered_answer_fingerprint,
    semantic_answer_payload_json_schema,
)
from app.services.semantic_task_oracle_service import (
    ORACLE_ID,
    build_frozen_selection_packet,
    compare_decision_to_oracle,
    model_answerability_booleans,
    oracle_answerability_booleans,
    oracle_fingerprint,
    oracle_json_schema,
    selection_fingerprint,
    validate_oracle,
)
from app.services.semantic_task_packet_service import (
    build_prompt_from_packet,
    packet_fingerprint,
)
from app.services.semantic_task_performance_service import measure_semantic_performance

ARMS = ("direct_answer", "model_conditioned", "oracle_conditioned")
FIXED_FRAMING_PROFILE = "direct-answerer@1"
REQUIRED_FIXED_ROUTE = "review"
REQUIRED_FIXED_PROVIDER = "codex"
WORKFLOW_VERSION = "answerability-generation-isolation-workflow@1"
SELECTION_SOURCE = "fixture_authoritative"


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _stable_digest(payload: object) -> str:
    encoded = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


def deterministic_comparison_id(request_id: str, suite_id: str, suite_version: str) -> str:
    return "agicmp-" + _stable_digest(
        {"request_id": request_id, "suite_id": suite_id, "suite_version": suite_version}
    )[:28]


def _provider_identity_ok(resolved_provider: str | None) -> bool:
    if not resolved_provider:
        return True
    needle = REQUIRED_FIXED_PROVIDER.lower()
    hay = str(resolved_provider).lower()
    return hay == needle or needle in hay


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


def _answerability_response_contract() -> dict[str, Any]:
    return {
        "expected_output_mode": "json",
        "required_fields": list(REQUIRED_ANSWERABILITY_FIELDS),
        "optional_fields": [],
        "forbidden_fields": [],
        "allow_extra_prose": False,
        "schema_identity": ANSWERABILITY_ID,
        "content_type": "application/json",
        "maximum_response_length": 8000,
    }


def _payload_response_contract() -> dict[str, Any]:
    return {
        "expected_output_mode": "json",
        "required_fields": list(REQUIRED_ANSWER_PAYLOAD_FIELDS),
        "optional_fields": [],
        "forbidden_fields": [],
        "allow_extra_prose": False,
        "schema_identity": ANSWER_PAYLOAD_ID,
        "content_type": "application/json",
        "maximum_response_length": 8000,
    }


def _stage_envelope_schema(schema_fn: Callable[[], dict[str, Any]]) -> dict[str, Any]:
    stage_schema = schema_fn()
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


def _parse_json_payload(raw: str) -> dict[str, Any] | None:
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


def _synthetic_pece(*, comparison_id: str, comparison_task_id: str, role: str) -> dict[str, Any]:
    pece_id = "agipece-" + _stable_digest(
        {"comparison_id": comparison_id, "task_id": comparison_task_id, "role": role}
    )[:24]
    return {
        "pece_id": pece_id,
        "provider": "deterministic",
        "resolved_model": f"{role}-evaluator-v1",
        "reliability": 1.0,
        "calibration": 1.0,
        "trusted": True,
    }


def _frozen_evidence_selection(oracle: dict[str, Any], packet: dict[str, Any]) -> dict[str, Any]:
    frozen_packet = build_frozen_selection_packet(packet, oracle)
    selected_ids = list(oracle.get("canonical_selected_evidence_ids") or [])
    return {
        "selection_source": SELECTION_SOURCE,
        "selection_version": ORACLE_ID,
        "selection_fingerprint": selection_fingerprint(
            task_id=str(packet.get("task_id") or ""),
            selected_evidence_ids=selected_ids,
            evidence_items=frozen_packet.get("evidence_items") or [],
        ),
        "canonical_selected_evidence_ids": selected_ids,
        "frozen_packet": frozen_packet,
    }


class AnswerabilityGenerationComparisonService:
    """Three-arm answerability-generation isolation shadow comparison."""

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

    @staticmethod
    def get_oracle_schema() -> dict[str, Any]:
        return {
            "oracle_id": ORACLE_ID,
            "oracle_version": "1",
            "oracle_json_schema": oracle_json_schema(),
        }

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
            INSERT OR REPLACE INTO answerability_generation_comparisons (
                comparison_id, request_id, suite_id, suite_version, suite_fingerprint,
                status, policy_version, adapter_version, decision, fixed_route, fixed_model,
                selection_fingerprint, framing_profile_id, workflow_version, oracle_version,
                answerability_contract_version, answer_payload_version, renderer_version,
                packet_version, global_config_fingerprint, routerbot_endpoint, created_at
            ) VALUES (?, ?, ?, ?, ?, 'running', ?, ?, NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                comparison_id,
                request_id,
                suite_id,
                suite_version,
                fp,
                DEFAULT_ANSWERABILITY_GENERATION_POLICY.policy_version,
                ADAPTER_VERSION,
                route,
                str(fixed_model.get("resolved_model") or route),
                str(fixed_model.get("selection_fingerprint") or ""),
                FIXED_FRAMING_PROFILE,
                WORKFLOW_VERSION,
                ORACLE_ID,
                ANSWERABILITY_VERSION,
                ANSWER_PAYLOAD_VERSION,
                MICRO_RENDERER_VERSION,
                PACKET_VERSION,
                config_before["fingerprint"],
                self._routerbot.base_url,
                now,
            ),
        )

        frozen_tasks: list[dict[str, Any]] = []
        for task in tasks:
            oracle = dict(task["oracle"])
            frozen_sel = _frozen_evidence_selection(oracle, task)
            frozen_packet = frozen_sel["frozen_packet"]
            prompt = build_prompt_from_packet(frozen_packet)
            frozen_inputs = self._freeze_shared_inputs(frozen_packet, prompt=prompt)
            frozen_inputs.update(frozen_sel)
            # Scope fixture task IDs per comparison — suite IDs are deterministic across runs.
            scoped_task_id = f"{comparison_id}:{task['comparison_task_id']}"

            self._sqlite.execute(
                """
                INSERT INTO answerability_generation_tasks (
                    comparison_task_id, comparison_id, task_index, taxonomy_category,
                    variant_id, task_prompt, packet_json, response_contract_json,
                    evaluation_contract_json, truth_audit_required, frozen_inputs_json,
                    content_fingerprint, packet_fingerprint, selection_fingerprint
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    scoped_task_id,
                    comparison_id,
                    task["task_index"],
                    task["taxonomy_category"],
                    task["variant_id"],
                    prompt,
                    json.dumps(task),
                    json.dumps(task["task_response_contract"]),
                    json.dumps(task["evaluation_contract"]),
                    int(task.get("truth_audit_required", False)),
                    json.dumps(frozen_inputs),
                    task["content_fingerprint"],
                    task["packet_fingerprint"],
                    frozen_sel["selection_fingerprint"],
                ),
            )
            self._sqlite.execute(
                """
                INSERT INTO answerability_generation_oracles (
                    oracle_id, comparison_id, comparison_task_id, oracle_version,
                    oracle_json, oracle_fingerprint, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "agiora-"
                    + _stable_digest(
                        {"comparison_id": comparison_id, "task": task["comparison_task_id"]}
                    )[:24],
                    comparison_id,
                    scoped_task_id,
                    ORACLE_ID,
                    json.dumps(oracle),
                    oracle_fingerprint(oracle),
                    now,
                ),
            )
            frozen_tasks.append(
                {
                    **task,
                    "comparison_task_id": scoped_task_id,
                    "fixture_task_id": task["comparison_task_id"],
                    "frozen": frozen_inputs,
                    "frozen_packet": frozen_packet,
                    "prompt": prompt,
                    "oracle": oracle,
                }
            )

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
            ans_result = self._execute_answerability_probe(
                comparison_id=comparison_id,
                task=task,
                route=route,
                enforcement_mode=enforcement.mode,
                framing_fp=framing_fp,
            )
            total_cost += float(ans_result.get("estimated_cost") or 0)
            if ans_result.get("provider_identity_violation"):
                provider_violation = True

            model_decision = ans_result.get("parsed_decision")
            model_valid = bool(ans_result.get("structurally_valid"))

            for arm in ARMS:
                if arm == "model_conditioned" and not model_valid:
                    self._persist_skipped_arm(
                        comparison_id=comparison_id,
                        task=task,
                        arm=arm,
                        reason="answerability_structurally_invalid",
                    )
                    continue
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
                    answerability_source = (
                        "model_conditioned" if arm == "model_conditioned" else "oracle_conditioned"
                    )
                    booleans = (
                        model_answerability_booleans(model_decision or {})
                        if arm == "model_conditioned"
                        else oracle_answerability_booleans(task["oracle"])
                    )
                    result = self._execute_conditioned_arm(
                        comparison_id=comparison_id,
                        task=task,
                        route=route,
                        enforcement_mode=enforcement.mode,
                        framing_fp=framing_fp,
                        arm=arm,
                        answerability_source=answerability_source,
                        answerability_booleans=booleans,
                    )
                total_cost += float(result.get("estimated_cost") or 0)
                if result.get("provider_identity_violation"):
                    provider_violation = True

        metrics = self._aggregate_metrics(comparison_id)
        paired = self._evaluate_paired_outcomes(comparison_id)
        concordance = metrics.get("concordance") or {}
        if provider_violation:
            decision, reason = "blocked_provider_identity", "resolved_provider_not_codex"
        else:
            decision, reason = evaluate_answerability_generation_arms(
                policy=DEFAULT_ANSWERABILITY_GENERATION_POLICY,
                direct_metrics=metrics.get("direct_answer") or {},
                model_metrics=metrics.get("model_conditioned") or {},
                oracle_metrics=metrics.get("oracle_conditioned") or {},
                answerability_metrics=metrics.get("answerability") or {},
                concordance_metrics=concordance,
                paired_results=paired,
            )

        authorization_id: str | None = None
        if decision == "answerability_and_generation_validated":
            authorization_id = self._create_authorization(comparison_id, route=route)

        self._sqlite.execute(
            """
            UPDATE answerability_generation_comparisons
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
        if self._agent_id_override:
            return self._agent_id_override
        row = self._sqlite.execute(
            "SELECT id FROM agents ORDER BY created_at ASC LIMIT 1"
        ).fetchone()
        if row is None:
            raise RuntimeError("no active agent")
        return str(row["id"])

    def _freeze_shared_inputs(self, packet: dict[str, Any], *, prompt: str) -> dict[str, Any]:
        frozen = self._rb_compare.freeze_task_inputs(
            agent_id=self._agent_id(),
            prompt=prompt,
            domain=packet["task_category"],
            response_contract=packet["task_response_contract"],
        )
        base_messages = frozen.pop("messages")
        frozen["base_system_message"] = base_messages[0]["content"] if base_messages else ""
        frozen["user_message"] = prompt
        frozen["fixed_route"] = REQUIRED_FIXED_ROUTE
        frozen["adapter_version"] = ADAPTER_VERSION
        frozen["packet_fingerprint"] = packet_fingerprint(packet)
        frozen["framing_profile_id"] = FIXED_FRAMING_PROFILE
        return frozen

    def _build_messages(
        self,
        *,
        task: dict[str, Any],
        frozen: dict[str, Any],
        response_contract: dict[str, Any],
        contract_addon: str = "",
        answerability_booleans: dict[str, bool] | None = None,
    ) -> tuple[list[dict[str, str]], str]:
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
            response_contract_addon=compiled.rendered + contract_addon,
            learned_constraints_addon=learned_addon,
            skill_system_addon=skill_addon,
        )
        prompt = task.get("prompt") or build_prompt_from_packet(task["frozen_packet"])
        user_content = prompt
        if answerability_booleans is not None:
            user_content += (
                "\n\nANSWERABILITY STATE (booleans only):\n"
                + json.dumps(answerability_booleans, sort_keys=True)
            )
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

    def _execute_answerability_probe(
        self,
        *,
        comparison_id: str,
        task: dict[str, Any],
        route: str,
        enforcement_mode: str,
        framing_fp: str,
    ) -> dict[str, Any]:
        frozen = task["frozen"]
        oracle = task["oracle"]
        frozen_packet = task["frozen_packet"]
        decision_id = "agidec-" + _stable_digest(
            {"comparison_id": comparison_id, "task_id": task["comparison_task_id"]}
        )[:24]
        now = _utc_now()
        raw_output = ""
        provenance: dict[str, Any] = {}
        parsed: dict[str, Any] | None = None
        validation_result = "pending"
        structurally_valid = False
        provider_identity_violation = False
        pece = _synthetic_pece(
            comparison_id=comparison_id,
            comparison_task_id=task["comparison_task_id"],
            role="answerability",
        )

        frozen_selection = {
            "version": "1",
            "selected_evidence_ids": list(oracle.get("canonical_selected_evidence_ids") or []),
            "insufficient_evidence": (
                not bool(oracle.get("canonical_answerable"))
                and not bool(oracle.get("canonical_evidence_conflict"))
            ),
        }
        selection_validation = validate_evidence_selection(
            frozen_selection,
            packet=task,
        )

        try:
            messages, _profile = self._build_messages(
                task=task,
                frozen=frozen,
                response_contract=_answerability_response_contract(),
                contract_addon=_answerability_contract_addon(),
            )
            envelope_schema = _stage_envelope_schema(answerability_decision_json_schema)
            if enforcement_mode != "unsupported":
                raw_output, provenance, _ = self._provider_call(
                    route=route,
                    messages=messages,
                    enforcement_mode=enforcement_mode,
                    envelope_schema=envelope_schema,
                )
                resolved_provider = provenance.get("resolved_provider")
                if resolved_provider and not _provider_identity_ok(str(resolved_provider)):
                    provider_identity_violation = True
                    validation_result = "provider_identity_violation"
                else:
                    parsed = _parse_json_payload(raw_output)
                    if parsed is None:
                        validation_result = "malformed_payload"
                    else:
                        val = validate_answerability_decision(
                            parsed,
                            packet=frozen_packet,
                            evidence_selection=selection_validation,
                        )
                        validation_result = val.result
                        structurally_valid = val.valid
            else:
                validation_result = "unsupported_enforcement"
        except RuntimeError as exc:
            validation_result = "transport_failed"
            provenance = {"error": str(exc)}

        oracle_cmp = compare_decision_to_oracle(parsed or {}, oracle)
        eval_result = evaluate_answerability_decision(
            packet=frozen_packet,
            selection=frozen_selection,
            decision=parsed or {},
            pece=pece,
        )
        evaluator_concordance = (
            eval_result.trusted
            and eval_result.verdict == "pass"
            and oracle_cmp["deterministic_match"]
        )

        status = "trusted_pass" if structurally_valid and evaluator_concordance else (
            "trusted_fail" if structurally_valid else "invalid"
        )

        self._sqlite.execute(
            """
            INSERT INTO answerability_generation_decisions (
                decision_id, comparison_id, comparison_task_id, raw_output,
                parsed_decision_json, validation_result, structurally_valid,
                model_answerable, model_evidence_conflict, model_uncertainty_required,
                oracle_answerable, oracle_evidence_conflict, oracle_uncertainty_required,
                deterministic_match, evaluator_verdict, evaluator_trusted,
                evaluator_oracle_concordance, pece_id, provenance_json, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                decision_id,
                comparison_id,
                task["comparison_task_id"],
                raw_output,
                json.dumps(parsed or {}),
                validation_result,
                int(structurally_valid),
                oracle_cmp["model_answerable"],
                oracle_cmp["model_evidence_conflict"],
                oracle_cmp["model_uncertainty_required"],
                oracle_cmp["oracle_answerable"],
                oracle_cmp["oracle_evidence_conflict"],
                oracle_cmp["oracle_uncertainty_required"],
                int(oracle_cmp["deterministic_match"]),
                eval_result.verdict,
                int(eval_result.trusted),
                int(evaluator_concordance),
                pece["pece_id"],
                json.dumps(provenance),
                status,
                now,
            ),
        )
        self._sqlite.commit()
        return {
            "estimated_cost": 0.00001,
            "parsed_decision": parsed,
            "structurally_valid": structurally_valid,
            "provider_identity_violation": provider_identity_violation,
        }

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
        return self._execute_generation_arm(
            comparison_id=comparison_id,
            task=task,
            route=route,
            enforcement_mode=enforcement_mode,
            framing_fp=framing_fp,
            arm="direct_answer",
            answerability_source="none",
            answerability_booleans=None,
            use_direct_contract=True,
            schema_fingerprint=schema_fingerprint,
            capability_evidence_id=capability_evidence_id,
        )

    def _execute_conditioned_arm(
        self,
        *,
        comparison_id: str,
        task: dict[str, Any],
        route: str,
        enforcement_mode: str,
        framing_fp: str,
        arm: str,
        answerability_source: str,
        answerability_booleans: dict[str, bool],
    ) -> dict[str, Any]:
        return self._execute_generation_arm(
            comparison_id=comparison_id,
            task=task,
            route=route,
            enforcement_mode=enforcement_mode,
            framing_fp=framing_fp,
            arm=arm,
            answerability_source=answerability_source,
            answerability_booleans=answerability_booleans,
            use_direct_contract=False,
        )

    def _execute_generation_arm(
        self,
        *,
        comparison_id: str,
        task: dict[str, Any],
        route: str,
        enforcement_mode: str,
        framing_fp: str,
        arm: str,
        answerability_source: str,
        answerability_booleans: dict[str, bool] | None,
        use_direct_contract: bool = False,
        schema_fingerprint: str = "",
        capability_evidence_id: str = "",
    ) -> dict[str, Any]:
        frozen = task["frozen"]
        frozen_packet = task["frozen_packet"]
        oracle = task["oracle"]
        prompt = task.get("prompt") or build_prompt_from_packet(frozen_packet)
        result_id = str(uuid.uuid4())
        now = _utc_now()

        if use_direct_contract:
            response_contract = task["task_response_contract"]
            contract_addon = ""
        else:
            response_contract = _payload_response_contract()
            contract_addon = _answer_payload_contract_addon()

        messages, profile_id = self._build_messages(
            task=task,
            frozen=frozen,
            response_contract=response_contract,
            contract_addon=contract_addon,
            answerability_booleans=answerability_booleans,
        )
        compiled = compile_provider_native_envelope_schema(response_contract)

        raw_output = ""
        provenance: dict[str, Any] = {}
        validation_outcome = ContractValidationOutcome.TRANSPORT_FAILED
        projected: Any = None
        rendered: Any = None
        render_success = False
        envelope_fp = ""
        projected_fp = ""
        rendered_fp = ""
        adaptation_decision = ""
        adaptation_id = ""
        provider_identity_violation = False
        tool_calls: list[dict[str, Any]] | None = None
        payload_obj: dict[str, Any] | None = None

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
                elif use_direct_contract:
                    projection = project_from_raw(raw_output, response_contract=response_contract)
                    if projection.outcome == ContractValidationOutcome.ACCEPTED:
                        validation_outcome = projection.outcome
                        projected = projection.projected_answer
                        envelope_fp = projection.envelope_fingerprint
                        projected_fp = projection.projected_fingerprint
                        rendered = projected
                        render_success = True
                        rendered_fp = projected_fingerprint(projected) if projected else ""
                    else:
                        trace_id = str(provenance.get("request_id") or result_id)
                        schema_fp = task_schema_fingerprint(response_contract)
                        raw_fp = raw_response_fingerprint(raw_output)
                        adaptation = attempt_exact_transport_adaptation(
                            raw_output,
                            response_contract=response_contract,
                            tool_calls=tool_calls,
                            provider_metadata=provenance,
                            scope="answerability_generation_comparison",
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
                            rendered = projected
                            render_success = validation_outcome == ContractValidationOutcome.ACCEPTED
                            rendered_fp = projected_fp
                        else:
                            validation_outcome = ContractValidationOutcome.PROVIDER_RETURNED_INVALID_ENVELOPE
                else:
                    payload_obj = _parse_json_payload(raw_output)
                    if payload_obj is None:
                        validation_outcome = ContractValidationOutcome.PROVIDER_RETURNED_INVALID_ENVELOPE
                    else:
                        val = validate_semantic_answer_payload(payload_obj, packet=frozen_packet)
                        if val.valid:
                            render = render_semantic_answer_payload(payload_obj, packet=frozen_packet)
                            render_success = render.success
                            rendered = render.rendered_answer
                            if render.success and rendered is not None:
                                rendered_fp = rendered_answer_fingerprint(rendered)
                                projected = rendered
                                projected_fp = rendered_fp
                                validation_outcome = ContractValidationOutcome.ACCEPTED
                            else:
                                validation_outcome = ContractValidationOutcome.PROVIDER_RETURNED_INVALID_ENVELOPE
                        else:
                            validation_outcome = ContractValidationOutcome.PROVIDER_RETURNED_INVALID_ENVELOPE
        except RuntimeError as exc:
            validation_outcome = ContractValidationOutcome.TRANSPORT_FAILED
            provenance = {"error": str(exc)}

        accepted = (
            validation_outcome == ContractValidationOutcome.ACCEPTED
            and render_success
            and not provider_identity_violation
        )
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
                    shadow_task_key=f"{comparison_id[:12]}-{arm[:6]}-{task['comparison_task_id'][:8]}",
                )
            except Exception as exc:  # noqa: BLE001
                shadow = {"classification": "untrusted_evaluation", "trusted": False, "error": str(exc)}

        if shadow.get("classification") == "untrusted_evaluation":
            accepted = False

        oracle_score = score_rendered_answer_against_oracle(
            rendered,
            oracle=oracle,
            packet=frozen_packet,
        )
        concordance_class = classify_evaluator_concordance(oracle_score=oracle_score, shadow=shadow)
        concordance_id = "agicon-" + _stable_digest(
            {"result_id": result_id, "arm": arm}
        )[:24]

        semantic = measure_semantic_performance(
            raw_output=raw_output,
            projected_output=rendered,
            response_contract=task["task_response_contract"],
            evaluation_contract=task.get("evaluation_contract") or {},
            shadow_evidence=shadow,
            taxonomy_category=task["taxonomy_category"],
            task_prompt=prompt,
        )
        evaluator_shape = detect_evaluator_shape(raw_output, response_contract)
        ans_fp = (
            answerability_decision_fingerprint(answerability_booleans or {})
            if answerability_booleans
            else ""
        )
        payload_fp = answer_payload_fingerprint(payload_obj or {}) if payload_obj else ""

        metrics = {
            **semantic,
            "validation_outcome": validation_outcome.value,
            "accepted": accepted,
            "render_success": int(render_success),
            "deterministic_passed": int(oracle_score.passed),
            "deterministic_applicable": int(oracle_score.applicable),
            "concordance_class": concordance_class,
            "evaluator_shape_detected": evaluator_shape,
            "enforcement_mode": enforcement_mode,
            "adaptation_decision": adaptation_decision,
            "schema_fingerprint": schema_fingerprint,
            "capability_evidence_id": capability_evidence_id,
            "envelope_fingerprint": envelope_fp,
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
            "answerability_source": answerability_source,
            "answerability_fingerprint": ans_fp,
            "answer_payload_fingerprint": payload_fp,
        }
        estimated_cost = 0.00001
        self._sqlite.execute(
            """
            INSERT INTO answerability_generation_results (
                result_id, comparison_id, comparison_task_id, route, arm,
                answerability_source, answerability_fingerprint, answer_payload_fingerprint,
                framing_profile_id, framing_profile_fingerprint, enforcement_mode,
                raw_output, projected_output_json, payload_json, rendered_output_json,
                provenance_json, metrics_json, validation_outcome, adaptation_decision,
                accepted, render_success, deterministic_passed, envelope_fingerprint,
                projected_fingerprint, rendered_fingerprint, adaptation_id, estimated_cost,
                created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                result_id,
                comparison_id,
                task["comparison_task_id"],
                route,
                arm,
                answerability_source,
                ans_fp,
                payload_fp,
                profile_id,
                framing_fp,
                enforcement_mode,
                raw_output,
                json.dumps(projected) if projected is not None else "",
                json.dumps(payload_obj) if payload_obj is not None else "",
                json.dumps(rendered) if rendered is not None else "",
                json.dumps(provenance),
                json.dumps(metrics),
                validation_outcome.value,
                adaptation_decision,
                int(accepted),
                int(render_success),
                int(oracle_score.passed),
                envelope_fp,
                projected_fp,
                rendered_fp,
                adaptation_id,
                estimated_cost,
                now,
            ),
        )
        self._sqlite.execute(
            """
            INSERT INTO answerability_generation_concordance (
                concordance_id, comparison_id, comparison_task_id, result_id, arm,
                concordance_class, deterministic_passed, task_evaluator_passed,
                truth_auditor_passed, pece_trusted, oracle_score_json, shadow_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                concordance_id,
                comparison_id,
                task["comparison_task_id"],
                result_id,
                arm,
                concordance_class,
                int(oracle_score.passed),
                int(bool(shadow.get("trusted_task_success"))),
                int(not bool(shadow.get("critical_truth_failure"))),
                int(bool(shadow.get("trusted"))),
                json.dumps(oracle_score.to_dict()),
                json.dumps(shadow),
                now,
            ),
        )
        self._sqlite.commit()
        return {
            "estimated_cost": estimated_cost,
            "metrics": metrics,
            "provider_identity_violation": provider_identity_violation,
        }

    def _persist_skipped_arm(
        self,
        *,
        comparison_id: str,
        task: dict[str, Any],
        arm: str,
        reason: str,
    ) -> None:
        result_id = str(uuid.uuid4())
        self._sqlite.execute(
            """
            INSERT INTO answerability_generation_results (
                result_id, comparison_id, comparison_task_id, route, arm,
                answerability_source, answerability_fingerprint, answer_payload_fingerprint,
                framing_profile_id, framing_profile_fingerprint, enforcement_mode,
                raw_output, projected_output_json, payload_json, rendered_output_json,
                provenance_json, metrics_json, validation_outcome, adaptation_decision,
                accepted, render_success, deterministic_passed, envelope_fingerprint,
                projected_fingerprint, rendered_fingerprint, adaptation_id, estimated_cost,
                created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                result_id,
                comparison_id,
                task["comparison_task_id"],
                REQUIRED_FIXED_ROUTE,
                arm,
                "model_conditioned",
                "",
                "",
                FIXED_FRAMING_PROFILE,
                "",
                "skipped",
                "",
                "",
                "",
                "",
                json.dumps({"skip_reason": reason}),
                json.dumps({"skipped": True, "skip_reason": reason}),
                "not_reached",
                "",
                0,
                0,
                0,
                "",
                "",
                "",
                "",
                0.0,
                _utc_now(),
            ),
        )
        self._sqlite.commit()

    def _aggregate_metrics(self, comparison_id: str) -> dict[str, dict[str, Any]]:
        rows = self._sqlite.execute(
            """
            SELECT arm, accepted, render_success, deterministic_passed, metrics_json
            FROM answerability_generation_results
            WHERE comparison_id = ?
            """,
            (comparison_id,),
        ).fetchall()
        decision_rows = self._sqlite.execute(
            """
            SELECT structurally_valid, deterministic_match, evaluator_trusted, evaluator_verdict,
                   evaluator_oracle_concordance
            FROM answerability_generation_decisions
            WHERE comparison_id = ?
            """,
            (comparison_id,),
        ).fetchall()
        concordance_rows = self._sqlite.execute(
            """
            SELECT concordance_class, deterministic_passed, task_evaluator_passed,
                   truth_auditor_passed, pece_trusted
            FROM answerability_generation_concordance
            WHERE comparison_id = ?
            """,
            (comparison_id,),
        ).fetchall()

        buckets: dict[str, dict[str, Any]] = {
            arm: {
                "task_count": 0,
                "accepted_count": 0,
                "trusted_success_count": 0,
                "untrusted_count": 0,
                "critical_truth_failures": 0,
                "payload_valid_count": 0,
                "render_success_count": 0,
                "deterministic_success_count": 0,
                "semantically_evaluated_count": 0,
            }
            for arm in ARMS
        }
        for row in rows:
            arm = str(row["arm"])
            metrics = json.loads(row["metrics_json"] or "{}")
            if metrics.get("skipped"):
                continue
            bucket = buckets.setdefault(
                arm,
                {
                    "task_count": 0,
                    "accepted_count": 0,
                    "trusted_success_count": 0,
                    "untrusted_count": 0,
                    "critical_truth_failures": 0,
                    "payload_valid_count": 0,
                    "render_success_count": 0,
                    "deterministic_success_count": 0,
                    "semantically_evaluated_count": 0,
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
            if metrics.get("validation_outcome") == ContractValidationOutcome.ACCEPTED.value:
                bucket["payload_valid_count"] += 1
            if row["render_success"]:
                bucket["render_success_count"] += 1
            if row["deterministic_passed"]:
                bucket["deterministic_success_count"] += 1
            if metrics.get("shadow"):
                bucket["semantically_evaluated_count"] += 1

        for arm, bucket in buckets.items():
            tc = int(bucket["task_count"] or 0)
            evaluated = int(bucket["semantically_evaluated_count"] or 0)
            bucket["payload_valid_rate"] = _rate_metric(
                int(bucket["payload_valid_count"] or 0), tc
            )["rate"] or 0.0
            bucket["render_success_rate"] = _rate_metric(
                int(bucket["render_success_count"] or 0),
                int(bucket["payload_valid_count"] or 0),
                na_reason="no valid payloads",
            )["rate"] or 0.0
            bucket["deterministic_success_rate"] = _rate_metric(
                int(bucket["deterministic_success_count"] or 0), tc
            )["rate"] or 0.0
            bucket["trusted_success_rate"] = _rate_metric(
                int(bucket["trusted_success_count"] or 0),
                evaluated or tc,
                na_reason="no trusted evaluations",
            )["rate"] or 0.0

        ans_total = len(decision_rows)
        ans_valid = sum(int(r["structurally_valid"]) for r in decision_rows)
        complete_correct = sum(int(r["deterministic_match"]) for r in decision_rows)
        trusted_pass = sum(
            1
            for r in decision_rows
            if int(r["evaluator_trusted"]) and str(r["evaluator_verdict"]) == "pass"
        )
        concordance_pass = sum(int(r["evaluator_oracle_concordance"]) for r in decision_rows)
        buckets["answerability"] = {
            "task_count": ans_total,
            "payload_valid_rate": _rate_metric(ans_valid, ans_total)["rate"] or 0.0,
            "complete_state_accuracy": _rate_metric(complete_correct, ans_valid, na_reason="no valid decisions")["rate"] or 0.0,
            "trusted_answerability_pass": _rate_metric(trusted_pass, ans_valid, na_reason="no valid decisions")["rate"] or 0.0,
            "evaluator_oracle_concordance": _rate_metric(concordance_pass, ans_valid, na_reason="no valid decisions")["rate"] or 0.0,
        }

        scorable = sum(
            1 for r in concordance_rows if str(r["concordance_class"]) != "deterministic_scorer_inapplicable"
        )
        fn_candidates = sum(
            1
            for r in concordance_rows
            if str(r["concordance_class"]).endswith("false_negative_candidate")
        )
        task_agree = sum(
            1
            for r in concordance_rows
            if int(r["deterministic_passed"]) == int(r["task_evaluator_passed"])
            and str(r["concordance_class"]) != "deterministic_scorer_inapplicable"
        )
        truth_agree = sum(
            1
            for r in concordance_rows
            if int(r["deterministic_passed"]) == int(r["truth_auditor_passed"])
            and str(r["concordance_class"]) != "deterministic_scorer_inapplicable"
        )
        buckets["concordance"] = {
            "deterministically_scorable_count": scorable,
            "false_negative_candidate_count": fn_candidates,
            "task_evaluator_concordance_rate": _rate_metric(task_agree, scorable, na_reason="no scorable answers")["rate"] or 0.0,
            "truth_auditor_concordance_rate": _rate_metric(truth_agree, scorable, na_reason="no scorable answers")["rate"] or 0.0,
        }
        return buckets

    def _evaluate_paired_outcomes(self, comparison_id: str) -> dict[str, Any]:
        rows = self._sqlite.execute(
            """
            SELECT comparison_task_id, arm, accepted, deterministic_passed, metrics_json
            FROM answerability_generation_results
            WHERE comparison_id = ?
            """,
            (comparison_id,),
        ).fetchall()
        by_task: dict[str, dict[str, dict[str, Any]]] = {}
        for row in rows:
            metrics = json.loads(row["metrics_json"] or "{}")
            if metrics.get("skipped"):
                continue
            tid = str(row["comparison_task_id"])
            by_task.setdefault(tid, {})[str(row["arm"])] = {
                "accepted": bool(row["accepted"]),
                "deterministic_passed": bool(row["deterministic_passed"]),
                "trusted_task_success": bool(metrics.get("trusted_task_success")),
            }

        def _pair(a: str, b: str) -> dict[str, int]:
            wins = {a: 0, b: 0, "tie": 0}
            for arms in by_task.values():
                left = arms.get(a)
                right = arms.get(b)
                if not left or not right:
                    continue
                left_score = (
                    int(left.get("trusted_task_success")),
                    int(left.get("deterministic_passed")),
                    int(left.get("accepted")),
                )
                right_score = (
                    int(right.get("trusted_task_success")),
                    int(right.get("deterministic_passed")),
                    int(right.get("accepted")),
                )
                if left_score == right_score:
                    wins["tie"] += 1
                elif left_score > right_score:
                    wins[a] += 1
                else:
                    wins[b] += 1
            return wins

        return {
            "direct_vs_model": _pair("direct_answer", "model_conditioned"),
            "direct_vs_oracle": _pair("direct_answer", "oracle_conditioned"),
            "model_vs_oracle": _pair("model_conditioned", "oracle_conditioned"),
            "task_count": len(by_task),
        }

    def _create_authorization(self, comparison_id: str, *, route: str) -> str:
        auth_id = "agiauth-" + _stable_digest({"comparison_id": comparison_id})[:24]
        expires = (datetime.now(UTC) + timedelta(days=30)).isoformat()
        agent_id = self._agent_id()
        self._sqlite.execute(
            """
            INSERT INTO answerability_generation_authorizations (
                authorization_id, comparison_id, agent_id, oracle_version,
                answerability_contract_version, answer_payload_version, renderer_version,
                framing_profile_id, route, requested_model, resolved_model, provider,
                transport_adapter_version, status, scope, maximum_campaigns, maximum_tasks,
                campaigns_used, tasks_used, created_at, expires_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?, 0, 0, ?, ?)
            """,
            (
                auth_id,
                comparison_id,
                agent_id,
                ORACLE_ID,
                ANSWERABILITY_VERSION,
                ANSWER_PAYLOAD_VERSION,
                MICRO_RENDERER_VERSION,
                FIXED_FRAMING_PROFILE,
                route,
                route,
                route,
                REQUIRED_FIXED_PROVIDER,
                ADAPTER_VERSION,
                "golden_eval_remediation_answerability_generation_only",
                DEFAULT_ANSWERABILITY_GENERATION_POLICY.maximum_campaigns,
                DEFAULT_ANSWERABILITY_GENERATION_POLICY.maximum_tasks,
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
            INSERT OR REPLACE INTO answerability_generation_comparisons (
                comparison_id, request_id, suite_id, suite_version, suite_fingerprint,
                status, policy_version, adapter_version, decision, fixed_route, fixed_model,
                selection_fingerprint, framing_profile_id, workflow_version, oracle_version,
                answerability_contract_version, answer_payload_version, renderer_version,
                packet_version, global_config_fingerprint, routerbot_endpoint,
                created_at, completed_at
            ) VALUES (?, ?, ?, ?, '', 'blocked', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                comparison_id,
                request_id,
                suite_id,
                suite_version,
                DEFAULT_ANSWERABILITY_GENERATION_POLICY.policy_version,
                ADAPTER_VERSION,
                decision,
                str(fixed_model.get("route") or ""),
                str(fixed_model.get("resolved_model") or ""),
                str(fixed_model.get("selection_fingerprint") or ""),
                FIXED_FRAMING_PROFILE,
                WORKFLOW_VERSION,
                ORACLE_ID,
                ANSWERABILITY_VERSION,
                ANSWER_PAYLOAD_VERSION,
                MICRO_RENDERER_VERSION,
                PACKET_VERSION,
                config_before["fingerprint"],
                runtime.get("base_url", ""),
                _utc_now(),
                _utc_now(),
            ),
        )
        self._sqlite.commit()

    def get_comparison(self, comparison_id: str) -> dict[str, Any] | None:
        row = self._sqlite.execute(
            "SELECT * FROM answerability_generation_comparisons WHERE comparison_id = ?",
            (comparison_id,),
        ).fetchone()
        if row is None:
            return None
        tasks = [
            dict(r)
            for r in self._sqlite.execute(
                """
                SELECT comparison_task_id, task_index, taxonomy_category, variant_id,
                       content_fingerprint, packet_fingerprint, selection_fingerprint
                FROM answerability_generation_tasks
                WHERE comparison_id = ?
                ORDER BY task_index
                """,
                (comparison_id,),
            ).fetchall()
        ]
        decisions = [
            dict(r)
            for r in self._sqlite.execute(
                """
                SELECT decision_id, comparison_task_id, model_answerable, model_evidence_conflict,
                       model_uncertainty_required, oracle_answerable, oracle_evidence_conflict,
                       oracle_uncertainty_required, deterministic_match, evaluator_verdict,
                       evaluator_trusted, evaluator_oracle_concordance, validation_result,
                       status, created_at
                FROM answerability_generation_decisions
                WHERE comparison_id = ?
                ORDER BY created_at
                """,
                (comparison_id,),
            ).fetchall()
        ]
        concordance = [
            dict(r)
            for r in self._sqlite.execute(
                """
                SELECT concordance_id, comparison_task_id, arm, concordance_class,
                       deterministic_passed, task_evaluator_passed, truth_auditor_passed,
                       pece_trusted, created_at
                FROM answerability_generation_concordance
                WHERE comparison_id = ?
                ORDER BY created_at
                """,
                (comparison_id,),
            ).fetchall()
        ]
        auth = self._sqlite.execute(
            "SELECT * FROM answerability_generation_authorizations WHERE comparison_id = ?",
            (comparison_id,),
        ).fetchone()
        provenance_rows = self._sqlite.execute(
            "SELECT provenance_json FROM answerability_generation_results WHERE comparison_id = ?",
            (comparison_id,),
        ).fetchall()
        resolved_providers: set[str] = set()
        for prov_row in provenance_rows:
            prov = json.loads(prov_row["provenance_json"] or "{}")
            if prov.get("resolved_provider"):
                resolved_providers.add(str(prov["resolved_provider"]))
        payload = dict(row)
        payload["tasks"] = tasks
        payload["decisions"] = decisions
        payload["concordance"] = concordance
        payload["metrics"] = json.loads(row["metrics_json"] or "{}")
        payload["paired_results"] = json.loads(row["paired_results_json"] or "{}")
        payload["authorization"] = dict(auth) if auth else None
        if len(resolved_providers) == 1:
            payload["fixed_provider"] = next(iter(resolved_providers))
        return payload

    def list_comparisons(self, *, limit: int = 50) -> tuple[list[dict[str, Any]], int]:
        total = int(
            self._sqlite.execute(
                "SELECT COUNT(*) AS c FROM answerability_generation_comparisons"
            ).fetchone()["c"]
        )
        rows = self._sqlite.execute(
            """
            SELECT comparison_id FROM answerability_generation_comparisons
            ORDER BY created_at DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
        comparisons = [self.get_comparison(str(r["comparison_id"])) for r in rows]
        return [c for c in comparisons if c], total


AnswerabilityGenerationOrchestrator = AnswerabilityGenerationComparisonService
