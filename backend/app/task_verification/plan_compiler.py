"""TaskVerificationPlan@1 — task-authoritative plan compilation (D-112)."""

from __future__ import annotations

import re
from typing import Any

from app.hybrid_task_evaluator.contract import compile_task_evaluation_contract
from app.task_verification.models import (
    CRITICAL,
    FORBIDDEN_PLAN_INPUT_KEYS,
    OPTIONAL,
    REQUIRED,
    stable_digest,
)

COMPILER_VERSION = "task-verification-plan-v1"
PLAN_ID_PREFIX = "tvp-"

# Subjective / open-ended patterns → manual_only or unsupported
_SUBJECTIVE_PATTERNS = (
    r"\bcreative\b",
    r"\bopinion\b",
    r"\bbest approach\b",
    r"\bimprove quality\b",
    r"\bwell.?written\b",
    r"\bthoughtful\b",
    r"\bcomprehensive analysis\b",
    r"\bexplain your reasoning\b",
)


def _task_prompt(task_authoritative: dict[str, Any]) -> str:
    return str(
        task_authoritative.get("task_prompt")
        or task_authoritative.get("user_request")
        or ""
    )


def _reject_forbidden_keys(task_authoritative: dict[str, Any]) -> list[str]:
    leaked = sorted(FORBIDDEN_PLAN_INPUT_KEYS & set(task_authoritative.keys()))
    nested: list[str] = []
    meta = task_authoritative.get("task_metadata")
    if isinstance(meta, dict):
        nested = sorted(FORBIDDEN_PLAN_INPUT_KEYS & set(meta.keys()))
    return leaked + [f"task_metadata.{k}" for k in nested]


def _severity_to_criticality(severity: str) -> str:
    if severity == "critical":
        return CRITICAL
    if severity in {"major", "required"}:
        return REQUIRED
    return OPTIONAL


def _contract_check_to_requirement(req: dict[str, Any]) -> dict[str, Any]:
    rtype = str(req.get("requirement_type") or "")
    crit = _severity_to_criticality(str(req.get("severity") or REQUIRED))
    requirement = {
        "requirement_id": f"tvr-rc-{req.get('requirement_id') or rtype}",
        "verification_mode": "response_contract",
        "verifier_id": "response-contract-verifier-v1",
        "criticality": crit,
        "source_reference": str(req.get("requirement_id") or rtype),
        "contract_requirement_type": rtype,
        "field": req.get("field"),
    }
    requirement["requirement_fingerprint"] = stable_digest(requirement)
    return requirement


def _artifact_requirements(artifacts: list[Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    requirements: list[dict[str, Any]] = []
    unsupported: list[dict[str, Any]] = []
    for idx, art in enumerate(artifacts):
        if not isinstance(art, dict):
            unsupported.append(
                {
                    "reason": "invalid_artifact_spec",
                    "index": idx,
                    "verification_mode": "unsupported",
                }
            )
            continue
        path = art.get("path") or art.get("artifact_path")
        if not path:
            unsupported.append(
                {"reason": "artifact_missing_path", "index": idx, "verification_mode": "unsupported"}
            )
            continue
        presence = {
            "requirement_id": f"tvr-art-presence-{idx:02d}",
            "verification_mode": "artifact_presence",
            "verifier_id": "artifact-presence-verifier-v1",
            "criticality": str(art.get("criticality") or REQUIRED),
            "source_reference": str(path),
            "artifact_path": str(path),
            "must_exist": bool(art.get("must_exist", True)),
            "must_be_nonempty": bool(art.get("must_be_nonempty", False)),
        }
        presence["requirement_fingerprint"] = stable_digest(presence)
        requirements.append(presence)
        content_checks = art.get("content_checks") or art.get("checks") or []
        if content_checks:
            content = {
                "requirement_id": f"tvr-art-content-{idx:02d}",
                "verification_mode": "artifact_content",
                "verifier_id": "artifact-content-verifier-v1",
                "criticality": str(art.get("criticality") or REQUIRED),
                "source_reference": str(path),
                "artifact_path": str(path),
                "content_checks": list(content_checks),
            }
            content["requirement_fingerprint"] = stable_digest(content)
            requirements.append(content)
    return requirements, unsupported


def _command_requirements(commands: list[Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for idx, cmd in enumerate(commands):
        if not isinstance(cmd, dict):
            continue
        command_id = str(cmd.get("command_id") or f"cmd-{idx:02d}")
        req = {
            "requirement_id": f"tvr-test-{command_id}",
            "verification_mode": "test_execution",
            "verifier_id": "test-execution-verifier-v1",
            "criticality": str(cmd.get("criticality") or REQUIRED),
            "source_reference": command_id,
            "command_id": command_id,
            "expected_exit_code": cmd.get("expected_exit_code", 0),
        }
        req["requirement_fingerprint"] = stable_digest(req)
        out.append(req)
    return out


def _api_requirements(apis: list[Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for idx, api in enumerate(apis):
        if not isinstance(api, dict):
            continue
        endpoint_id = str(api.get("endpoint_id") or api.get("api_id") or f"api-{idx:02d}")
        req = {
            "requirement_id": f"tvr-api-{endpoint_id}",
            "verification_mode": "api_probe",
            "verifier_id": "api-probe-verifier-v1",
            "criticality": str(api.get("criticality") or REQUIRED),
            "source_reference": endpoint_id,
            "endpoint_id": endpoint_id,
            "expected_status": api.get("expected_status"),
            "expected_fields": list(api.get("expected_fields") or []),
            "max_latency_ms": api.get("max_latency_ms"),
        }
        req["requirement_fingerprint"] = stable_digest(req)
        out.append(req)
    return out


def _database_requirements(queries: list[Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    requirements: list[dict[str, Any]] = []
    unsupported: list[dict[str, Any]] = []
    for idx, q in enumerate(queries):
        if not isinstance(q, dict):
            continue
        query_id = str(q.get("query_id") or "")
        approved = bool(q.get("approved", False))
        if not query_id or not approved:
            unsupported.append(
                {
                    "reason": "database_query_not_approved",
                    "index": idx,
                    "verification_mode": "manual_only",
                }
            )
            continue
        req = {
            "requirement_id": f"tvr-db-{query_id}",
            "verification_mode": "database_query",
            "verifier_id": "database-query-verifier-v1",
            "criticality": str(q.get("criticality") or REQUIRED),
            "source_reference": query_id,
            "query_id": query_id,
            "expected_row_count_min": q.get("expected_row_count_min"),
            "expected_row_count_max": q.get("expected_row_count_max"),
        }
        req["requirement_fingerprint"] = stable_digest(req)
        requirements.append(req)
    return requirements, unsupported


def _file_diff_requirements(files: list[Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for idx, spec in enumerate(files):
        if not isinstance(spec, dict):
            continue
        path = spec.get("path")
        if not path:
            continue
        req = {
            "requirement_id": f"tvr-diff-{idx:02d}",
            "verification_mode": "file_diff",
            "verifier_id": "file-diff-verifier-v1",
            "criticality": str(spec.get("criticality") or REQUIRED),
            "source_reference": str(path),
            "path": str(path),
            "must_change": bool(spec.get("must_change", False)),
            "must_not_change": bool(spec.get("must_not_change", False)),
            "forbidden_paths": list(spec.get("forbidden_paths") or []),
        }
        req["requirement_fingerprint"] = stable_digest(req)
        out.append(req)
    return out


def _schema_requirements(schemas: list[Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for idx, schema in enumerate(schemas):
        if not isinstance(schema, dict):
            continue
        schema_id = str(schema.get("schema_id") or f"schema-{idx:02d}")
        req = {
            "requirement_id": f"tvr-schema-{schema_id}",
            "verification_mode": "schema_validation",
            "verifier_id": "schema-validation-verifier-v1",
            "criticality": str(schema.get("criticality") or REQUIRED),
            "source_reference": schema_id,
            "schema_id": schema_id,
            "target_path": schema.get("target_path"),
        }
        req["requirement_fingerprint"] = stable_digest(req)
        out.append(req)
    return out


def _acceptance_criteria_requirements(
    criteria: list[Any], task_prompt: str
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    requirements: list[dict[str, Any]] = []
    unsupported: list[dict[str, Any]] = []
    items = criteria if criteria else []
    if not items and task_prompt.strip():
        # Try to extract structured criteria from prompt lines
        for line in task_prompt.splitlines():
            stripped = line.strip()
            if re.match(r"^[-*]\s+", stripped) or re.match(r"^\d+[\).]\s+", stripped):
                items.append(re.sub(r"^[-*\d.)]+\s*", "", stripped))

    for idx, item in enumerate(items):
        text = str(item.get("text") if isinstance(item, dict) else item)
        mode = "unsupported"
        reason = "subjective_or_unstructured_criterion"
        if isinstance(item, dict) and item.get("verification_mode"):
            mode = str(item["verification_mode"])
        elif any(re.search(p, text, re.IGNORECASE) for p in _SUBJECTIVE_PATTERNS):
            mode = "manual_only"
        elif isinstance(item, dict) and item.get("structured"):
            mode = str(item.get("verification_mode") or "unsupported")
        else:
            mode = "manual_only" if len(text.split()) > 12 else "unsupported"

        if mode in {"response_contract", "artifact_presence", "artifact_content", "test_execution", "api_probe", "database_query", "file_diff", "schema_validation", "evidence_grounding", "static_analysis"}:
            req = {
                "requirement_id": f"tvr-ac-{idx:02d}",
                "verification_mode": mode,
                "verifier_id": f"{mode.replace('_', '-')}-verifier-v1",
                "criticality": str(item.get("criticality") if isinstance(item, dict) else REQUIRED),
                "source_reference": f"acceptance_criteria:{idx}",
                "criterion_text": text,
            }
            if isinstance(item, dict):
                for key in ("artifact_path", "command_id", "endpoint_id", "query_id", "path"):
                    if key in item:
                        req[key] = item[key]
            req["requirement_fingerprint"] = stable_digest(req)
            requirements.append(req)
        else:
            unsupported.append(
                {
                    "reason": reason,
                    "criterion_text": text,
                    "verification_mode": mode,
                    "index": idx,
                }
            )
    return requirements, unsupported


def _explicit_evidence_requirements(explicit: list[Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for idx, ev in enumerate(explicit):
        if not isinstance(ev, dict):
            continue
        req = {
            "requirement_id": f"tvr-evidence-{idx:02d}",
            "verification_mode": "evidence_grounding",
            "verifier_id": "evidence-grounding-verifier-v1",
            "criticality": str(ev.get("criticality") or REQUIRED),
            "source_reference": str(ev.get("claim_id") or f"claim-{idx}"),
            "claim_id": ev.get("claim_id"),
            "required_references": list(ev.get("required_references") or []),
            "truth_auditor_trusted_required": bool(ev.get("truth_auditor_trusted_required", True)),
        }
        req["requirement_fingerprint"] = stable_digest(req)
        out.append(req)
    return out


def compile_task_verification_plan(task_authoritative: dict[str, Any]) -> dict[str, Any]:
    """Compile TaskVerificationPlan@1 from task-authoritative inputs only."""
    if not isinstance(task_authoritative, dict):
        return _blocked_plan("task_authoritative_must_be_dict")

    forbidden = _reject_forbidden_keys(task_authoritative)
    if forbidden:
        return _blocked_plan("forbidden_plan_input_keys", details={"keys": forbidden})

    meta = task_authoritative.get("task_metadata") or {}
    if meta is not None and not isinstance(meta, dict):
        return _blocked_plan("task_metadata_must_be_dict")

    task_id_required = bool((meta or {}).get("task_id_required", False))
    if task_id_required and not (meta or {}).get("task_id"):
        return _blocked_plan("missing_task_id")

    task_prompt = _task_prompt(task_authoritative)
    requirements: list[dict[str, Any]] = []
    unsupported_requirements: list[dict[str, Any]] = []

    if task_prompt.strip():
        contract = compile_task_evaluation_contract(task_prompt)
        rc_overlay = task_authoritative.get("response_contract")
        if isinstance(rc_overlay, dict):
            contract = dict(contract)
            for key in ("required_fields", "forbidden_fields", "expected_output_mode", "maximum_length"):
                if key in rc_overlay:
                    contract[key] = rc_overlay[key]
        for req in contract.get("deterministic_requirements") or []:
            requirements.append(_contract_check_to_requirement(req))

    artifacts = list(task_authoritative.get("declared_output_artifacts") or [])
    art_reqs, art_unsup = _artifact_requirements(artifacts)
    requirements.extend(art_reqs)
    unsupported_requirements.extend(art_unsup)

    requirements.extend(_command_requirements(list(task_authoritative.get("authorized_commands") or [])))
    requirements.extend(_api_requirements(list(task_authoritative.get("expected_apis") or [])))

    proj = task_authoritative.get("project_configuration") or {}
    db_queries: list[Any] = []
    if isinstance(proj, dict):
        db_queries = list(proj.get("approved_database_queries") or [])
    db_reqs, db_unsup = _database_requirements(db_queries)
    requirements.extend(db_reqs)
    unsupported_requirements.extend(db_unsup)

    requirements.extend(_file_diff_requirements(list(task_authoritative.get("expected_files") or [])))
    schema_list = [s for s in (task_authoritative.get("expected_schemas") or []) if isinstance(s, dict) and "schema_id" in s]
    requirements.extend(_schema_requirements(schema_list))

    ac_reqs, ac_unsup = _acceptance_criteria_requirements(
        list(task_authoritative.get("acceptance_criteria") or []),
        task_prompt,
    )
    requirements.extend(ac_reqs)
    unsupported_requirements.extend(ac_unsup)

    requirements.extend(
        _explicit_evidence_requirements(list(task_authoritative.get("explicit_evidence") or []))
    )

    # Static analysis from project configuration
    if isinstance(proj, dict):
        for idx, tool in enumerate(proj.get("static_analysis_tools") or []):
            if not isinstance(tool, dict):
                continue
            req = {
                "requirement_id": f"tvr-static-{idx:02d}",
                "verification_mode": "static_analysis",
                "verifier_id": "static-analysis-verifier-v1",
                "criticality": str(tool.get("criticality") or OPTIONAL),
                "source_reference": str(tool.get("tool_id") or f"tool-{idx}"),
                "tool_id": tool.get("tool_id"),
            }
            req["requirement_fingerprint"] = stable_digest(req)
            requirements.append(req)

    plan_body = {
        "compiler_version": COMPILER_VERSION,
        "plan_valid": True,
        "task_prompt_present": bool(task_prompt.strip()),
        "requirements": requirements,
        "unsupported_requirements": unsupported_requirements,
        "requirement_count": len(requirements),
        "unsupported_count": len(unsupported_requirements),
    }
    fingerprint = stable_digest(plan_body)
    plan_body["plan_fingerprint"] = fingerprint
    plan_body["plan_id"] = PLAN_ID_PREFIX + fingerprint[:24]
    return plan_body


def _blocked_plan(reason: str, details: dict[str, Any] | None = None) -> dict[str, Any]:
    unsupported = [{"reason": reason, "verification_mode": "unsupported", **(details or {})}]
    plan_body = {
        "compiler_version": COMPILER_VERSION,
        "plan_valid": False,
        "task_prompt_present": False,
        "requirements": [],
        "unsupported_requirements": unsupported,
        "requirement_count": 0,
        "unsupported_count": len(unsupported),
        "blocked_reason": reason,
    }
    fingerprint = stable_digest(plan_body)
    plan_body["plan_fingerprint"] = fingerprint
    plan_body["plan_id"] = PLAN_ID_PREFIX + fingerprint[:24]
    return plan_body
