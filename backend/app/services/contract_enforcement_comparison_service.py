"""Paired contract enforcement comparison orchestrator (D-098)."""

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
from app.remediation.contract_enforcement_comparison_suite import (
    SUITE_ID,
    SUITE_VERSION,
    build_comparison_suite,
    suite_fingerprint,
)
from app.remediation.contract_enforcement_selection_policy import (
    DEFAULT_CONTRACT_ENFORCEMENT_POLICY,
    evaluate_treatment_vs_control,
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

D097_FAILURE_DIST_PATH = Path(__file__).resolve().parents[3] / ".architect" / "d098_d097_failure_distribution.json"


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _stable_digest(payload: object) -> str:
    encoded = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


def deterministic_comparison_id(request_id: str, suite_id: str, suite_version: str) -> str:
    return "cecmp-" + _stable_digest(
        {"request_id": request_id, "suite_id": suite_id, "suite_version": suite_version}
    )[:28]


def select_comparison_models(failure_dist: dict[str, Any] | None = None) -> list[dict[str, str]]:
    """Select ≤3 models: baseline review, format-worst research, best factual."""
    dist = failure_dist or {}
    candidates = dist.get("candidates") or []
    by_route = {str(c.get("route") or ""): c for c in candidates}

    baseline = by_route.get("review") or {"route": "review", "is_baseline": True}
    format_worst = by_route.get("research") or {"route": "research"}
    factual_best = baseline
    best_factual_rate = -1.0
    for cand in candidates:
        rate = 1.0 - float(cand.get("factual_failure_rate") or 1.0)
        if rate > best_factual_rate:
            best_factual_rate = rate
            factual_best = cand

    selected: list[dict[str, str]] = []
    seen: set[str] = set()
    for cand in (baseline, format_worst, factual_best):
        route = str(cand.get("route") or "")
        if route and route not in seen:
            seen.add(route)
            selected.append(
                {
                    "route": route,
                    "role": (
                        "baseline"
                        if route == str(baseline.get("route"))
                        else "format_worst"
                        if route == str(format_worst.get("route"))
                        else "factual_best"
                    ),
                }
            )
    return selected[:3]


class ContractEnforcementComparisonService:
    """Shadow paired comparison: control=prompt_validate vs treatment=native enforcement."""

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
        self._failure_dist_path = failure_dist_path or D097_FAILURE_DIST_PATH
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
        models = select_comparison_models(failure_dist)

        now = _utc_now()
        self._sqlite.execute(
            """
            INSERT OR REPLACE INTO contract_enforcement_comparisons (
                comparison_id, request_id, suite_id, suite_version, suite_fingerprint,
                status, policy_version, decision, global_config_fingerprint,
                routerbot_endpoint, created_at
            ) VALUES (?, ?, ?, ?, ?, 'running', ?, NULL, ?, ?, ?)
            """,
            (
                comparison_id,
                request_id,
                suite_id,
                suite_version,
                fp,
                DEFAULT_CONTRACT_ENFORCEMENT_POLICY.policy_version,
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
                INSERT INTO contract_enforcement_comparison_models (
                    model_id, comparison_id, route, role, capability_summary_json
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (
                    f"cem-{route}-{comparison_id[:8]}",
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
                INSERT INTO contract_enforcement_comparison_tasks (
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
        per_model_enforcement: dict[str, Any] = {}
        primary_route = models[0]["route"] if models else "review"
        primary_enforcement = None

        for model in models:
            route = model["route"]
            caps = model_capabilities.get(route, [])
            # Schema fingerprint from first task — selection is capability-driven, not task-success-driven.
            compiled_schema = compile_provider_native_envelope_schema(
                frozen_tasks[0]["response_contract"]
            )
            enforcement = select_enforcement_mode(
                capabilities=caps,
                schema_fingerprint=compiled_schema.fingerprint,
                contract_critical=True,
            )
            per_model_enforcement[route] = enforcement
            if primary_enforcement is None:
                primary_enforcement = enforcement
                primary_route = route

            for task in frozen_tasks:
                task_schema = compile_provider_native_envelope_schema(task["response_contract"])
                for arm in ("control", "treatment"):
                    mode = "prompt_validate" if arm == "control" else enforcement.mode
                    result = self._execute_arm(
                        comparison_id=comparison_id,
                        task=task,
                        route=route,
                        arm=arm,
                        enforcement_mode=mode,
                        schema_fingerprint=task_schema.fingerprint,
                        capability_evidence_id=enforcement.capability_evidence_id,
                    )
                    total_cost += float(result.get("estimated_cost") or 0)

        metrics = self._aggregate_metrics(comparison_id)
        control_m = metrics.get("control") or {}
        treatment_m = metrics.get("treatment") or {}
        if primary_enforcement is not None:
            treatment_m["enforcement_mode"] = primary_enforcement.mode
        decision, reason = evaluate_treatment_vs_control(
            policy=DEFAULT_CONTRACT_ENFORCEMENT_POLICY,
            control_metrics=control_m,
            treatment_metrics=treatment_m,
        )

        authorization_id: str | None = None
        if decision in {"native_enforcement_validated", "tool_enforcement_validated"}:
            authorization_id = self._create_authorization(
                comparison_id,
                route=primary_route,
                enforcement_mode=(primary_enforcement.mode if primary_enforcement else "unsupported"),
            )

        enforcement_dump = (
            primary_enforcement.__dict__ if primary_enforcement is not None else {}
        )
        self._sqlite.execute(
            """
            UPDATE contract_enforcement_comparisons
            SET status = 'completed', decision = ?, metrics_json = ?,
                estimated_total_cost = ?, completed_at = ?, selection_reason = ?
            WHERE comparison_id = ?
            """,
            (
                decision,
                json.dumps(
                    {
                        **metrics,
                        "selection_reason": reason,
                        "enforcement": enforcement_dump,
                        "per_model_enforcement": {
                            r: e.__dict__ for r, e in per_model_enforcement.items()
                        },
                    }
                ),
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
        retry_used = False
        call_kwargs: dict[str, Any] = {}
        tool_calls: list[dict[str, Any]] | None = None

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
            call_kwargs: dict[str, Any] = {}
            if enforcement_mode == "unsupported":
                validation_outcome = ContractValidationOutcome.UNSUPPORTED_ENFORCEMENT_MODE
            elif enforcement_mode == "prompt_validate":
                raw_output, provenance, tool_calls = _call()
                # Control arm: existing prompt-only behavior — do not require envelope.
                projection = project_from_raw(raw_output, response_contract=response_contract)
                if projection.outcome == ContractValidationOutcome.ACCEPTED:
                    validation_outcome = projection.outcome
                    projected = projection.projected_answer
                    envelope_fp = projection.envelope_fingerprint
                    projected_fp = projection.projected_fingerprint
                else:
                    # Legacy prompt path: treat raw text/JSON as the task answer candidate.
                    validation_outcome = ContractValidationOutcome.ACCEPTED
                    projected = raw_output
                    envelope_fp = ""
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
                projection = project_from_raw(raw_output, response_contract=response_contract)
                validation_outcome = projection.outcome
                projected = projection.projected_answer
                envelope_fp = projection.envelope_fingerprint
                projected_fp = projection.projected_fingerprint
            elif enforcement_mode == "native_json_object_validate":
                call_kwargs = {"json_object": True}
                raw_output, provenance, tool_calls = _call(**call_kwargs)
                projection = project_from_raw(raw_output, response_contract=response_contract)
                validation_outcome = projection.outcome
                projected = projection.projected_answer
                envelope_fp = projection.envelope_fingerprint
                projected_fp = projection.projected_fingerprint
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
                if not tool_calls:
                    validation_outcome = ContractValidationOutcome.TOOL_CALL_MISSING
                elif len(tool_calls) > 1:
                    validation_outcome = ContractValidationOutcome.TOOL_CALL_MULTIPLE
                else:
                    args_raw = tool_calls[0].get("function", {}).get("arguments", "{}")
                    args = json.loads(args_raw) if isinstance(args_raw, str) else args_raw
                    raw_fp = raw_response_fingerprint(json.dumps(args))
                    projection = project_from_tool_arguments(
                        args if isinstance(args, dict) else {},
                        response_contract=response_contract,
                        raw_fingerprint=raw_fp,
                    )
                    validation_outcome = projection.outcome
                    projected = projection.projected_answer
                    envelope_fp = projection.envelope_fingerprint
                    projected_fp = projection.projected_fingerprint
                    raw_output = json.dumps(args)
            else:
                validation_outcome = ContractValidationOutcome.UNSUPPORTED_ENFORCEMENT_MODE
        except RuntimeError as exc:
            msg = str(exc).lower()
            if "schema" in msg or "response_format" in msg:
                validation_outcome = ContractValidationOutcome.PROVIDER_REJECTED_SCHEMA
            else:
                validation_outcome = ContractValidationOutcome.TRANSPORT_FAILED
            provenance = {"error": str(exc)}

        # D-098L: at most one protocol retry — same model/schema/messages/params
        if (
            not retry_used
            and validation_outcome
            in {
                ContractValidationOutcome.TRANSPORT_FAILED,
                ContractValidationOutcome.PROVIDER_REJECTED_SCHEMA,
            }
            and enforcement_mode
            in {"native_json_schema", "forced_tool_call", "native_json_object_validate"}
            and call_kwargs
        ):
            retry_used = True
            try:
                raw_output, provenance, tool_calls = _call(**call_kwargs)
                if enforcement_mode == "forced_tool_call":
                    if not tool_calls:
                        validation_outcome = ContractValidationOutcome.TOOL_CALL_MISSING
                    elif len(tool_calls) > 1:
                        validation_outcome = ContractValidationOutcome.TOOL_CALL_MULTIPLE
                    else:
                        args_raw = tool_calls[0].get("function", {}).get("arguments", "{}")
                        args = json.loads(args_raw) if isinstance(args_raw, str) else args_raw
                        raw_fp = raw_response_fingerprint(json.dumps(args))
                        projection = project_from_tool_arguments(
                            args if isinstance(args, dict) else {},
                            response_contract=response_contract,
                            raw_fingerprint=raw_fp,
                        )
                        validation_outcome = projection.outcome
                        projected = projection.projected_answer
                        envelope_fp = projection.envelope_fingerprint
                        projected_fp = projection.projected_fingerprint
                        raw_output = json.dumps(args)
                else:
                    projection = project_from_raw(raw_output, response_contract=response_contract)
                    validation_outcome = projection.outcome
                    projected = projection.projected_answer
                    envelope_fp = projection.envelope_fingerprint
                    projected_fp = projection.projected_fingerprint
            except RuntimeError as exc:
                provenance = {**provenance, "retry_error": str(exc)}

        fmt_metrics = measure_formatting_behavior(raw_output, response_contract)
        evaluator_shape = detect_evaluator_shape(raw_output, response_contract)

        # For treatment, acceptance requires envelope validation.
        # For control prompt_validate, structural compliance uses formatting metrics.
        if enforcement_mode == "prompt_validate":
            accepted = bool(fmt_metrics.get("contract_compliant") or fmt_metrics.get("response_mode_correct"))
            if not accepted and validation_outcome == ContractValidationOutcome.ACCEPTED:
                # Keep outcome accepted only when formatting is compliant.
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
            except Exception as exc:  # noqa: BLE001 — shadow must not abort comparison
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
            "schema_fingerprint": schema_fingerprint,
            "capability_evidence_id": capability_evidence_id,
            "protocol_retry_used": retry_used,
            "envelope_fingerprint": envelope_fp,
            "projected_fingerprint": projected_fp,
            "raw_fingerprint": raw_response_fingerprint(raw_output) if raw_output else "",
            "shadow": shadow,
            "trusted": bool(shadow.get("trusted")) if shadow else accepted,
            "critical_truth_failure": critical_truth,
            "classification": shadow.get("classification") or (
                "trusted_success" if accepted else "format_failure"
            ),
        }

        estimated_cost = 0.00001
        self._sqlite.execute(
            """
            INSERT INTO contract_enforcement_comparison_results (
                result_id, comparison_id, comparison_task_id, route, arm,
                enforcement_mode, raw_output, projected_output_json, provenance_json,
                metrics_json, validation_outcome, accepted, envelope_fingerprint,
                projected_fingerprint, estimated_cost, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                result_id,
                comparison_id,
                task["comparison_task_id"],
                route,
                arm,
                enforcement_mode,
                raw_output,
                json.dumps(projected) if projected is not None else "",
                json.dumps(provenance),
                json.dumps(metrics),
                validation_outcome.value,
                int(accepted),
                envelope_fp,
                projected_fp,
                estimated_cost,
                now,
            ),
        )
        self._sqlite.commit()
        return {"estimated_cost": estimated_cost, "metrics": metrics}

    def _aggregate_metrics(self, comparison_id: str) -> dict[str, dict[str, Any]]:
        rows = self._sqlite.execute(
            """
            SELECT arm, validation_outcome, accepted, metrics_json
            FROM contract_enforcement_comparison_results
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
                    "valid_envelope_count": 0,
                    "valid_projected_count": 0,
                    "evaluator_shape_count": 0,
                    "response_mode_correct": 0,
                    "structural_success_count": 0,
                    "untrusted_count": 0,
                    "critical_truth_failures": 0,
                    "paired_wins": 0,
                    "paired_losses": 0,
                },
            )
            bucket["task_count"] += 1
            metrics = json.loads(row["metrics_json"] or "{}")
            if row["accepted"]:
                bucket["accepted_count"] += 1
                bucket["valid_projected_count"] += 1
            if metrics.get("envelope_fingerprint") or (
                arm == "treatment" and metrics.get("validation_outcome") == "accepted"
            ):
                bucket["valid_envelope_count"] += 1
            elif arm == "control" and (
                metrics.get("valid_json") or metrics.get("response_mode_correct")
            ):
                # Control does not require envelope; count format-valid responses.
                bucket["valid_envelope_count"] += 1
            if metrics.get("response_mode_correct"):
                bucket["response_mode_correct"] += 1
            if metrics.get("evaluator_shape_detected"):
                bucket["evaluator_shape_count"] += 1
            if metrics.get("contract_compliant"):
                bucket["structural_success_count"] += 1
            if metrics.get("classification") == "untrusted_evaluation":
                bucket["untrusted_count"] += 1
            if metrics.get("critical_truth_failure"):
                bucket["critical_truth_failures"] += 1
            if metrics.get("trusted") and row["accepted"]:
                bucket["trusted_success_count"] = bucket.get("trusted_success_count", 0) + 1

        for arm, bucket in buckets.items():
            tc = bucket["task_count"] or 1
            bucket["valid_envelope_rate"] = round(bucket["valid_envelope_count"] / tc, 4)
            bucket["valid_projected_payload_rate"] = round(bucket["valid_projected_count"] / tc, 4)
            bucket["evaluator_shape_rate"] = round(bucket["evaluator_shape_count"] / tc, 4)
            bucket["response_mode_correct_rate"] = round(bucket["response_mode_correct"] / tc, 4)
            bucket["structural_success_rate"] = round(bucket["structural_success_count"] / tc, 4)
            trusted_success = int(bucket.get("trusted_success_count") or 0)
            bucket["trusted_success_ratio"] = round(trusted_success / tc, 4)

        if "control" in buckets and "treatment" in buckets:
            by_task: dict[str, dict[str, bool]] = {}
            task_rows = self._sqlite.execute(
                """
                SELECT comparison_task_id, arm, accepted
                FROM contract_enforcement_comparison_results
                WHERE comparison_id = ?
                """,
                (comparison_id,),
            ).fetchall()
            for row in task_rows:
                tid = str(row["comparison_task_id"])
                by_task.setdefault(tid, {})[str(row["arm"])] = bool(row["accepted"])
            wins = losses = 0
            for outcomes in by_task.values():
                t_ok = outcomes.get("treatment", False)
                c_ok = outcomes.get("control", False)
                if t_ok and not c_ok:
                    wins += 1
                elif c_ok and not t_ok:
                    losses += 1
            decided = wins + losses
            buckets["treatment"]["paired_win_rate_excluding_ties"] = (
                round(wins / decided, 4) if decided else 0.0
            )
        return buckets

    def _create_authorization(
        self,
        comparison_id: str,
        *,
        route: str,
        enforcement_mode: str,
    ) -> str:
        auth_id = f"ceauth-{_stable_digest({'comparison_id': comparison_id, 'route': route})[:24]}"
        expires = (datetime.now(UTC) + timedelta(days=30)).isoformat()
        self._sqlite.execute(
            """
            INSERT INTO contract_enforcement_authorizations (
                authorization_id, comparison_id, route, enforcement_mode, status, scope,
                maximum_campaigns, maximum_tasks, campaigns_used, tasks_used, created_at, expires_at
            ) VALUES (?, ?, ?, ?, 'active', ?, ?, ?, 0, 0, ?, ?)
            """,
            (
                auth_id,
                comparison_id,
                route,
                enforcement_mode,
                "golden_eval_remediation_contract_enforcement_only",
                DEFAULT_CONTRACT_ENFORCEMENT_POLICY.maximum_campaigns,
                DEFAULT_CONTRACT_ENFORCEMENT_POLICY.maximum_tasks,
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
            INSERT OR REPLACE INTO contract_enforcement_comparisons (
                comparison_id, request_id, suite_id, suite_version, suite_fingerprint,
                status, policy_version, decision, global_config_fingerprint,
                routerbot_endpoint, created_at, completed_at
            ) VALUES (?, ?, ?, ?, '', 'blocked', ?, ?, ?, ?, ?, ?)
            """,
            (
                comparison_id,
                request_id,
                suite_id,
                suite_version,
                DEFAULT_CONTRACT_ENFORCEMENT_POLICY.policy_version,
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
            "SELECT * FROM contract_enforcement_comparisons WHERE comparison_id = ?",
            (comparison_id,),
        ).fetchone()
        if row is None:
            return None
        models = [
            dict(r)
            for r in self._sqlite.execute(
                """
                SELECT * FROM contract_enforcement_comparison_models
                WHERE comparison_id = ?
                """,
                (comparison_id,),
            ).fetchall()
        ]
        tasks = [
            dict(r)
            for r in self._sqlite.execute(
                """
                SELECT comparison_task_id, task_index, taxonomy_category, variant_id, content_fingerprint
                FROM contract_enforcement_comparison_tasks
                WHERE comparison_id = ?
                ORDER BY task_index
                """,
                (comparison_id,),
            ).fetchall()
        ]
        auth = self._sqlite.execute(
            "SELECT * FROM contract_enforcement_authorizations WHERE comparison_id = ?",
            (comparison_id,),
        ).fetchone()
        payload = dict(row)
        payload["models"] = models
        payload["tasks"] = tasks
        payload["metrics"] = json.loads(row["metrics_json"] or "{}")
        payload["authorization"] = dict(auth) if auth else None
        return payload

    def list_comparisons(self, *, limit: int = 50) -> tuple[list[dict[str, Any]], int]:
        total = int(
            self._sqlite.execute(
                "SELECT COUNT(*) AS c FROM contract_enforcement_comparisons"
            ).fetchone()["c"]
        )
        rows = self._sqlite.execute(
            """
            SELECT comparison_id FROM contract_enforcement_comparisons
            ORDER BY created_at DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
        comparisons = [self.get_comparison(str(r["comparison_id"])) for r in rows]
        return [c for c in comparisons if c], total
