"""Three-arm transport adaptation comparison orchestrator (D-099)."""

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
from app.remediation.transport_adaptation_comparison_suite import (
    SUITE_ID,
    SUITE_VERSION,
    build_comparison_suite,
    suite_fingerprint,
)
from app.remediation.transport_adaptation_selection_policy import (
    DEFAULT_TRANSPORT_ADAPTATION_POLICY,
    evaluate_adapted_vs_native,
)
from app.services.contract_validation_outcomes import ContractValidationOutcome
from app.services.main_agent_contract_enforcement_service import select_enforcement_mode
from app.services.main_agent_response_contract_service import compile_provider_native_envelope_schema
from app.services.main_agent_response_projection_service import (
    project_from_raw,
    project_from_tool_arguments,
    projected_fingerprint,
    raw_response_fingerprint,
)
from app.services.main_agent_transport_adapter_service import (
    ADAPTER_VERSION,
    attempt_exact_transport_adaptation,
    deterministic_adaptation_id,
    persist_transport_adaptation,
    task_schema_fingerprint,
)
from app.services.provider_contract_capability_service import ProviderContractCapabilityService
from app.services.remediation_behavior_metrics_service import (
    detect_evaluator_shape,
    measure_formatting_behavior,
)
from app.services.routerbot_capability_comparison_service import (
    GENERATION_POLICY,
    RouterBotCapabilityComparisonService,
)
from app.services.routerbot_runtime_service import RouterBotRuntimeService

D098_COMPARISON_ID = "cecmp-1e8c5e5d17322304a183a8f44d38"
D098_FAILURE_DIST_PATH = Path(__file__).resolve().parents[3] / ".architect" / "d098_d097_failure_distribution.json"


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _stable_digest(payload: object) -> str:
    encoded = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


def deterministic_comparison_id(request_id: str, suite_id: str, suite_version: str) -> str:
    return "tacmp-" + _stable_digest(
        {"request_id": request_id, "suite_id": suite_id, "suite_version": suite_version}
    )[:28]


def select_transport_comparison_models(
    sqlite: sqlite3.Connection | None = None,
    *,
    d098_comparison_id: str = D098_COMPARISON_ID,
    failure_dist: dict[str, Any] | None = None,
) -> list[dict[str, str]]:
    """Select ≤3 models from D-098 evidence — fixed before scored execution."""
    bare_counts: dict[str, int] = {}
    trusted_counts: dict[str, int] = {}
    if sqlite is not None:
        rows = sqlite.execute(
            """
            SELECT route, arm, accepted, metrics_json
            FROM contract_enforcement_comparison_results
            WHERE comparison_id = ?
            """,
            (d098_comparison_id,),
        ).fetchall()
        for row in rows:
            route = str(row["route"])
            metrics = json.loads(row["metrics_json"] or "{}")
            if str(row["arm"]) == "control" and row["accepted"]:
                bare_counts[route] = bare_counts.get(route, 0) + 1
            if metrics.get("trusted"):
                trusted_counts[route] = trusted_counts.get(route, 0) + 1

    dist = failure_dist or {}
    candidates = dist.get("candidates") or []
    by_route = {str(c.get("route") or ""): c for c in candidates}
    baseline = by_route.get("review") or {"route": "review", "is_baseline": True}

    bare_best = max(bare_counts, key=bare_counts.get) if bare_counts else str(baseline.get("route") or "review")
    semantic_best = (
        max(trusted_counts, key=trusted_counts.get)
        if trusted_counts
        else str(baseline.get("route") or "review")
    )

    selected: list[dict[str, str]] = []
    seen: set[str] = set()
    for route, role in (
        (str(baseline.get("route") or "review"), "baseline"),
        (bare_best, "most_bare_payloads"),
        (semantic_best, "strongest_semantic"),
    ):
        if route and route not in seen:
            seen.add(route)
            selected.append({"route": route, "role": role})
    return selected[:3]


class TransportAdaptationComparisonService:
    """Three-arm comparison: control, native enforcement, native + exact transport adapter."""

    def __init__(
        self,
        sqlite: sqlite3.Connection,
        config: AppConfig,
        *,
        provider_service: Any = None,
        routerbot: RouterBotRuntimeService | None = None,
        capability_service: ProviderContractCapabilityService | None = None,
        chat_executor: Callable[..., Any] | None = None,
        failure_dist_path: Path | None = None,
    ) -> None:
        self._sqlite = sqlite
        self._config = config
        self._provider_service = provider_service
        self._routerbot = routerbot or RouterBotRuntimeService(config.routerbot)
        self._capability = capability_service or ProviderContractCapabilityService(
            sqlite, self._routerbot, chat_executor=chat_executor
        )
        self._chat_executor = chat_executor
        self._failure_dist_path = failure_dist_path or D098_FAILURE_DIST_PATH
        self._rb_compare = RouterBotCapabilityComparisonService(
            sqlite,
            provider_service,
            config,
            routerbot=self._routerbot,
            chat_executor=chat_executor,
        )

    def load_failure_distribution(self) -> dict[str, Any]:
        path = self._failure_dist_path
        if not path.is_file():
            return {}
        return json.loads(path.read_text(encoding="utf-8"))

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

        if runtime.get("health_status") != "healthy":
            self._persist_shell(
                comparison_id,
                request_id,
                suite_id,
                suite_version,
                decision="blocked_routerbot_unavailable",
                config_before=config_before,
                runtime=runtime,
            )
            return self.get_comparison(comparison_id) or {}

        ge_cases: list[dict[str, Any]] = []
        suite = get_suite("core-specialist", "1")
        if suite:
            ge_cases = active_case_list(suite)
        tasks = build_comparison_suite(golden_eval_cases=ge_cases)
        fp = suite_fingerprint(tasks)
        failure_dist = self.load_failure_distribution()
        models = select_transport_comparison_models(self._sqlite, failure_dist=failure_dist)

        now = _utc_now()
        self._sqlite.execute(
            """
            INSERT OR REPLACE INTO transport_adaptation_comparisons (
                comparison_id, request_id, suite_id, suite_version, suite_fingerprint,
                status, policy_version, adapter_version, decision, global_config_fingerprint,
                routerbot_endpoint, created_at
            ) VALUES (?, ?, ?, ?, ?, 'running', ?, ?, NULL, ?, ?, ?)
            """,
            (
                comparison_id,
                request_id,
                suite_id,
                suite_version,
                fp,
                DEFAULT_TRANSPORT_ADAPTATION_POLICY.policy_version,
                ADAPTER_VERSION,
                config_before["fingerprint"],
                self._routerbot.base_url,
                now,
            ),
        )

        model_capabilities: dict[str, list[dict[str, Any]]] = {}
        for model in models:
            route = model["route"]
            caps = self._capability.probe_route(route=route)
            model_capabilities[route] = caps
            self._sqlite.execute(
                """
                INSERT INTO transport_adaptation_comparison_models (
                    model_id, comparison_id, route, role, capability_summary_json
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (
                    f"tam-{route}-{comparison_id[:8]}",
                    comparison_id,
                    route,
                    model["role"],
                    json.dumps({"probe_count": len(caps)}),
                ),
            )

        frozen_tasks: list[dict[str, Any]] = []
        for task in tasks:
            frozen = self._rb_compare.freeze_task_inputs(
                agent_id=self._agent_id(),
                prompt=task["prompt"],
                domain=task["taxonomy_category"],
                response_contract=task["response_contract"],
            )
            self._sqlite.execute(
                """
                INSERT INTO transport_adaptation_comparison_tasks (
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
        total_cost = 0.0
        primary_route = models[0]["route"] if models else "review"
        primary_enforcement = None

        for model in models:
            route = model["route"]
            caps = model_capabilities.get(route, [])
            compiled_schema = compile_provider_native_envelope_schema(
                frozen_tasks[0]["response_contract"]
            )
            enforcement = select_enforcement_mode(
                capabilities=caps,
                schema_fingerprint=compiled_schema.fingerprint,
                contract_critical=True,
            )
            if primary_enforcement is None:
                primary_enforcement = enforcement
                primary_route = route

            for task in frozen_tasks:
                task_schema = compile_provider_native_envelope_schema(task["response_contract"])
                for arm, adapter_enabled in (
                    ("control", False),
                    ("native", False),
                    ("adapted", True),
                ):
                    mode = "prompt_validate" if arm == "control" else enforcement.mode
                    result = self._execute_arm(
                        comparison_id=comparison_id,
                        task=task,
                        route=route,
                        arm=arm,
                        enforcement_mode=mode,
                        adapter_enabled=adapter_enabled,
                        schema_fingerprint=task_schema.fingerprint,
                        capability_evidence_id=enforcement.capability_evidence_id,
                    )
                    total_cost += float(result.get("estimated_cost") or 0)

        metrics = self._aggregate_metrics(comparison_id)
        control_m = metrics.get("control") or {}
        native_m = metrics.get("native") or {}
        adapted_m = metrics.get("adapted") or {}
        if primary_enforcement is not None:
            native_m["enforcement_mode"] = primary_enforcement.mode
            adapted_m["enforcement_mode"] = primary_enforcement.mode
        decision, reason = evaluate_adapted_vs_native(
            policy=DEFAULT_TRANSPORT_ADAPTATION_POLICY,
            control_metrics=control_m,
            native_metrics=native_m,
            adapted_metrics=adapted_m,
        )

        authorization_id: str | None = None
        if decision == "exact_transport_adapter_validated":
            authorization_id = self._create_authorization(
                comparison_id,
                route=primary_route,
                enforcement_mode=(primary_enforcement.mode if primary_enforcement else "unsupported"),
                schema_fingerprint=compiled_schema.fingerprint if frozen_tasks else "",
            )

        self._sqlite.execute(
            """
            UPDATE transport_adaptation_comparisons
            SET status = 'completed', decision = ?, metrics_json = ?,
                estimated_total_cost = ?, completed_at = ?, selection_reason = ?
            WHERE comparison_id = ?
            """,
            (
                decision,
                json.dumps({**metrics, "selection_reason": reason}),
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

    def _execute_arm(
        self,
        *,
        comparison_id: str,
        task: dict[str, Any],
        route: str,
        arm: str,
        enforcement_mode: str,
        adapter_enabled: bool,
        schema_fingerprint: str,
        capability_evidence_id: str,
    ) -> dict[str, Any]:
        frozen = task["frozen"]
        messages = frozen["messages"]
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
        fields_added = fields_removed = values_changed = 0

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
            }, chat.tool_calls

        try:
            if enforcement_mode == "unsupported" and arm != "control":
                validation_outcome = ContractValidationOutcome.UNSUPPORTED_ENFORCEMENT_MODE
            elif arm == "control" or enforcement_mode == "prompt_validate":
                raw_output, provenance, tool_calls = _call()
                projection = project_from_raw(raw_output, response_contract=response_contract)
                if projection.outcome == ContractValidationOutcome.ACCEPTED:
                    validation_outcome = projection.outcome
                    projected = projection.projected_answer
                    envelope_fp = projection.envelope_fingerprint
                    projected_fp = projection.projected_fingerprint
                else:
                    validation_outcome = ContractValidationOutcome.ACCEPTED
                    projected = raw_output
                    projected_fp = projected_fingerprint(raw_output)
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

            if arm in {"native", "adapted"} and enforcement_mode != "prompt_validate":
                projection = project_from_raw(raw_output, response_contract=response_contract)
                if projection.outcome == ContractValidationOutcome.ACCEPTED:
                    validation_outcome = projection.outcome
                    projected = projection.projected_answer
                    envelope_fp = projection.envelope_fingerprint
                    projected_fp = projection.projected_fingerprint
                elif adapter_enabled and arm == "adapted":
                    trace_id = str(provenance.get("request_id") or result_id)
                    schema_fp = task_schema_fingerprint(response_contract)
                    raw_fp = raw_response_fingerprint(raw_output)
                    adaptation = attempt_exact_transport_adaptation(
                        raw_output,
                        response_contract=response_contract,
                        tool_calls=tool_calls,
                        provider_metadata=provenance,
                        scope="transport_adaptation_comparison",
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
                else:
                    validation_outcome = projection.outcome
        except RuntimeError as exc:
            validation_outcome = ContractValidationOutcome.TRANSPORT_FAILED
            provenance = {"error": str(exc)}

        fmt_metrics = measure_formatting_behavior(raw_output, response_contract)
        evaluator_shape = detect_evaluator_shape(raw_output, response_contract)

        if arm == "control":
            accepted = bool(
                fmt_metrics.get("contract_compliant") or fmt_metrics.get("response_mode_correct")
            )
            if validation_outcome == ContractValidationOutcome.ACCEPTED and not accepted:
                validation_outcome = ContractValidationOutcome.PROVIDER_RETURNED_INVALID_TASK_PAYLOAD
        else:
            accepted = validation_outcome == ContractValidationOutcome.ACCEPTED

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
        critical_truth = 1 if "critical" in str(shadow.get("classification") or "").lower() else 0

        metrics = {
            **fmt_metrics,
            "validation_outcome": validation_outcome.value,
            "accepted": accepted,
            "evaluator_shape_detected": evaluator_shape,
            "enforcement_mode": enforcement_mode,
            "adapter_enabled": adapter_enabled,
            "adaptation_decision": adaptation_decision,
            "schema_fingerprint": schema_fingerprint,
            "capability_evidence_id": capability_evidence_id,
            "envelope_fingerprint": envelope_fp,
            "projected_fingerprint": projected_fp,
            "raw_fingerprint": raw_response_fingerprint(raw_output) if raw_output else "",
            "shadow": shadow,
            "trusted": bool(shadow.get("trusted")) if shadow else accepted,
            "critical_truth_failure": critical_truth,
            "fields_added": fields_added,
            "fields_removed": fields_removed,
            "values_changed": values_changed,
            "classification": shadow.get("classification")
            or ("trusted_success" if accepted else "format_failure"),
        }

        estimated_cost = 0.00001
        self._sqlite.execute(
            """
            INSERT INTO transport_adaptation_comparison_results (
                result_id, comparison_id, comparison_task_id, route, arm,
                enforcement_mode, adapter_enabled, raw_output, projected_output_json,
                provenance_json, metrics_json, validation_outcome, adaptation_decision,
                accepted, envelope_fingerprint, projected_fingerprint, adaptation_id,
                estimated_cost, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                result_id,
                comparison_id,
                task["comparison_task_id"],
                route,
                arm,
                enforcement_mode,
                int(adapter_enabled),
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
            SELECT arm, validation_outcome, accepted, metrics_json, adaptation_decision
            FROM transport_adaptation_comparison_results
            WHERE comparison_id = ?
            """,
            (comparison_id,),
        ).fetchall()
        buckets: dict[str, dict[str, Any]] = {}
        for row in rows:
            arm = str(row["arm"])
            bucket = buckets.setdefault(
                arm,
                {
                    "task_count": 0,
                    "accepted_count": 0,
                    "native_envelope_valid_count": 0,
                    "adaptable_count": 0,
                    "adapted_envelope_valid_count": 0,
                    "task_payload_valid_count": 0,
                    "evaluator_shape_count": 0,
                    "evaluator_shape_acceptance_count": 0,
                    "ambiguous_acceptance_count": 0,
                    "structural_success_count": 0,
                    "untrusted_count": 0,
                    "critical_truth_failures": 0,
                    "fields_added": 0,
                    "fields_removed": 0,
                    "values_changed": 0,
                    "rejection_classes": {},
                },
            )
            bucket["task_count"] += 1
            metrics = json.loads(row["metrics_json"] or "{}")
            adaptation_decision = str(row["adaptation_decision"] or metrics.get("adaptation_decision") or "")
            if row["accepted"]:
                bucket["accepted_count"] += 1
                bucket["task_payload_valid_count"] += 1
            # Native envelope valid: accepted without needing adaptation (or control formatting).
            if arm == "native" and row["accepted"]:
                bucket["native_envelope_valid_count"] += 1
            elif arm == "adapted" and adaptation_decision in {"", "not_needed"} and row["accepted"]:
                bucket["native_envelope_valid_count"] += 1
            if adaptation_decision.startswith("adapted"):
                bucket["adaptable_count"] += 1
                if row["accepted"]:
                    bucket["adapted_envelope_valid_count"] += 1
            elif adaptation_decision == "not_needed" and row["accepted"]:
                bucket["adapted_envelope_valid_count"] += 1
            elif adaptation_decision.startswith("rejected"):
                cls = adaptation_decision.replace("rejected_", "")
                rej = bucket["rejection_classes"]
                rej[cls] = rej.get(cls, 0) + 1
            elif arm == "native" and row["accepted"]:
                bucket["adapted_envelope_valid_count"] += 1
            elif arm == "control" and (
                metrics.get("valid_json") or metrics.get("response_mode_correct")
            ):
                bucket["native_envelope_valid_count"] += 1
                bucket["adapted_envelope_valid_count"] += 1
            if metrics.get("evaluator_shape_detected"):
                bucket["evaluator_shape_count"] += 1
                if row["accepted"]:
                    bucket["evaluator_shape_acceptance_count"] += 1
            if adaptation_decision == "rejected_ambiguous" and row["accepted"]:
                bucket["ambiguous_acceptance_count"] += 1
            # Structural success for native/adapted = accepted task delivery (envelope+payload).
            # Control may still use formatting compliance without requiring an envelope.
            if arm == "control":
                if metrics.get("contract_compliant") or metrics.get("response_mode_correct"):
                    bucket["structural_success_count"] += 1
            elif row["accepted"]:
                bucket["structural_success_count"] += 1
            if metrics.get("classification") == "untrusted_evaluation":
                bucket["untrusted_count"] += 1
            if metrics.get("critical_truth_failure"):
                bucket["critical_truth_failures"] += 1
            if metrics.get("trusted") and row["accepted"]:
                bucket["trusted_success_count"] = bucket.get("trusted_success_count", 0) + 1
            bucket["fields_added"] += int(metrics.get("fields_added") or 0)
            bucket["fields_removed"] += int(metrics.get("fields_removed") or 0)
            bucket["values_changed"] += int(metrics.get("values_changed") or 0)

        for arm, bucket in buckets.items():
            tc = bucket["task_count"] or 1
            bucket["native_envelope_valid_rate"] = round(
                bucket["native_envelope_valid_count"] / tc, 4
            )
            bucket["exactly_adaptable_rate"] = round(bucket["adaptable_count"] / tc, 4)
            bucket["adapted_envelope_valid_rate"] = round(
                bucket["adapted_envelope_valid_count"] / tc, 4
            )
            bucket["task_payload_valid_rate"] = round(bucket["task_payload_valid_count"] / tc, 4)
            bucket["evaluator_shape_rate"] = round(bucket["evaluator_shape_count"] / tc, 4)
            bucket["structural_success_rate"] = round(bucket["structural_success_count"] / tc, 4)
            trusted_success = int(bucket.get("trusted_success_count") or 0)
            bucket["trusted_success_ratio"] = round(trusted_success / tc, 4)

        if "native" in buckets and "adapted" in buckets:
            by_task: dict[str, dict[str, bool]] = {}
            task_rows = self._sqlite.execute(
                """
                SELECT comparison_task_id, arm, accepted
                FROM transport_adaptation_comparison_results
                WHERE comparison_id = ?
                """,
                (comparison_id,),
            ).fetchall()
            for row in task_rows:
                tid = str(row["comparison_task_id"])
                by_task.setdefault(tid, {})[str(row["arm"])] = bool(row["accepted"])
            wins = losses = 0
            for outcomes in by_task.values():
                a_ok = outcomes.get("adapted", False)
                n_ok = outcomes.get("native", False)
                if a_ok and not n_ok:
                    wins += 1
                elif n_ok and not a_ok:
                    losses += 1
            decided = wins + losses
            buckets["adapted"]["paired_win_rate_excluding_ties"] = (
                round(wins / decided, 4) if decided else 0.0
            )
        return buckets

    def _create_authorization(
        self,
        comparison_id: str,
        *,
        route: str,
        enforcement_mode: str,
        schema_fingerprint: str,
    ) -> str:
        auth_id = f"taauth-{_stable_digest({'comparison_id': comparison_id, 'route': route})[:24]}"
        expires = (datetime.now(UTC) + timedelta(days=30)).isoformat()
        self._sqlite.execute(
            """
            INSERT INTO transport_adaptation_authorizations (
                authorization_id, comparison_id, route, requested_model, resolved_model,
                provider, enforcement_mode, adapter_version, schema_compiler_version,
                status, scope, maximum_campaigns, maximum_tasks, campaigns_used, tasks_used,
                created_at, expires_at
            ) VALUES (?, ?, ?, ?, ?, '', ?, ?, ?, 'active', ?, ?, ?, 0, 0, ?, ?)
            """,
            (
                auth_id,
                comparison_id,
                route,
                route,
                route,
                enforcement_mode,
                ADAPTER_VERSION,
                schema_fingerprint,
                "golden_eval_remediation_transport_adapter_only",
                DEFAULT_TRANSPORT_ADAPTATION_POLICY.maximum_campaigns,
                DEFAULT_TRANSPORT_ADAPTATION_POLICY.maximum_tasks,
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
    ) -> None:
        self._sqlite.execute(
            """
            INSERT OR REPLACE INTO transport_adaptation_comparisons (
                comparison_id, request_id, suite_id, suite_version, suite_fingerprint,
                status, policy_version, adapter_version, decision, global_config_fingerprint,
                routerbot_endpoint, created_at, completed_at
            ) VALUES (?, ?, ?, ?, '', 'blocked', ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                comparison_id,
                request_id,
                suite_id,
                suite_version,
                DEFAULT_TRANSPORT_ADAPTATION_POLICY.policy_version,
                ADAPTER_VERSION,
                decision,
                config_before["fingerprint"],
                runtime.get("base_url", ""),
                _utc_now(),
                _utc_now(),
            ),
        )
        self._sqlite.commit()

    def get_comparison(self, comparison_id: str) -> dict[str, Any] | None:
        row = self._sqlite.execute(
            "SELECT * FROM transport_adaptation_comparisons WHERE comparison_id = ?",
            (comparison_id,),
        ).fetchone()
        if row is None:
            return None
        models = [
            dict(r)
            for r in self._sqlite.execute(
                "SELECT * FROM transport_adaptation_comparison_models WHERE comparison_id = ?",
                (comparison_id,),
            ).fetchall()
        ]
        tasks = [
            dict(r)
            for r in self._sqlite.execute(
                """
                SELECT comparison_task_id, task_index, taxonomy_category, variant_id, content_fingerprint
                FROM transport_adaptation_comparison_tasks
                WHERE comparison_id = ?
                ORDER BY task_index
                """,
                (comparison_id,),
            ).fetchall()
        ]
        auth = self._sqlite.execute(
            "SELECT * FROM transport_adaptation_authorizations WHERE comparison_id = ?",
            (comparison_id,),
        ).fetchone()
        corrections = [
            dict(r)
            for r in self._sqlite.execute(
                """
                SELECT correction_id, comparison_id, original_metrics_fingerprint,
                       corrected_metrics_fingerprint, correction_reason,
                       source_evidence_fingerprint, code_version, created_at
                FROM transport_comparison_corrections
                WHERE comparison_id = ?
                ORDER BY created_at ASC
                """,
                (comparison_id,),
            ).fetchall()
        ]
        payload = dict(row)
        payload["models"] = models
        payload["tasks"] = tasks
        payload["metrics"] = json.loads(row["metrics_json"] or "{}")
        payload["authorization"] = dict(auth) if auth else None
        payload["metric_corrections"] = corrections
        if corrections:
            latest = corrections[-1]
            payload["original_recorded_decision"] = (
                "adapter_no_improvement"
                if latest.get("correction_reason", "").startswith("calculation_bug")
                else row["decision"]
            )
            payload["corrected_audited_decision"] = row["decision"]
            payload["correction_reason"] = latest.get("correction_reason")
            payload["correction_timestamp"] = latest.get("created_at")
        return payload

    def list_comparisons(self, *, limit: int = 50) -> tuple[list[dict[str, Any]], int]:
        total = int(
            self._sqlite.execute(
                "SELECT COUNT(*) AS c FROM transport_adaptation_comparisons"
            ).fetchone()["c"]
        )
        rows = self._sqlite.execute(
            """
            SELECT comparison_id FROM transport_adaptation_comparisons
            ORDER BY created_at DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
        comparisons = [self.get_comparison(str(r["comparison_id"])) for r in rows]
        return [c for c in comparisons if c], total
