"""Response-contract adapter — wraps D-110 deterministic gate (D-112)."""

from __future__ import annotations

from typing import Any

from app.hybrid_task_evaluator.contract import compile_task_evaluation_contract
from app.hybrid_task_evaluator.deterministic_gate import (
    STATUS_FAILED,
    STATUS_PASSED,
    evaluate_deterministic,
)
from app.task_verification.adapters.base import build_evidence
from app.task_verification.models import BLOCKED, INSUFFICIENT, SUPPORTS_FAIL, SUPPORTS_PASS

ADAPTER_ID = "response-contract-verifier-v1"
ADAPTER_VERSION = "1"


class ResponseContractAdapter:
    adapter_id = ADAPTER_ID
    adapter_version = ADAPTER_VERSION
    supported_modes = ("response_contract",)

    def run(self, requirement: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        raw = context.get("raw_response")
        if raw is None:
            return build_evidence(
                requirement=requirement,
                adapter_id=ADAPTER_ID,
                adapter_version=ADAPTER_VERSION,
                status=INSUFFICIENT,
                observations={"reason": "missing_raw_response"},
                context=context,
            )
        if not isinstance(raw, str):
            return build_evidence(
                requirement=requirement,
                adapter_id=ADAPTER_ID,
                adapter_version=ADAPTER_VERSION,
                status=BLOCKED,
                observations={"reason": "raw_response_must_be_str"},
                context=context,
            )

        task_prompt = str(context.get("task_prompt") or "")
        contract = context.get("evaluation_contract")
        if not isinstance(contract, dict):
            contract = compile_task_evaluation_contract(task_prompt) if task_prompt else {}

        gate = evaluate_deterministic(raw, contract)
        rtype = str(requirement.get("contract_requirement_type") or "")
        matched = [
            c
            for c in gate.get("checks") or []
            if str(c.get("requirement_type") or "") == rtype
            or (rtype and str(c.get("check_id") or "").endswith(str(requirement.get("field") or "___")))
        ]
        if not matched and rtype:
            matched = [c for c in gate.get("checks") or [] if rtype in str(c.get("requirement_type") or "")]

        if not matched:
            status = INSUFFICIENT
            obs = {"reason": "no_matching_gate_check", "requirement_type": rtype}
        else:
            failed = any(c.get("status") == STATUS_FAILED for c in matched)
            passed = all(c.get("status") in {STATUS_PASSED, "not_applicable"} for c in matched)
            if failed:
                status = SUPPORTS_FAIL
            elif passed:
                status = SUPPORTS_PASS
            else:
                status = INSUFFICIENT
            obs = {
                "gate_result_id": gate.get("deterministic_result_id"),
                "checks": [
                    {"check_id": c.get("check_id"), "status": c.get("status"), "reason": c.get("reason")}
                    for c in matched
                ],
            }

        return build_evidence(
            requirement=requirement,
            adapter_id=ADAPTER_ID,
            adapter_version=ADAPTER_VERSION,
            status=status,
            observations=obs,
            context=context,
            execution_reference=str(gate.get("deterministic_result_id") or ""),
        )
