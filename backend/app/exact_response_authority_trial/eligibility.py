"""Eligibility and D-114 readiness preflight (D-115C / D-115D)."""

from __future__ import annotations

import re
from typing import Any

from app.exact_response_authority_trial.contract import (
    ALLOWED_OUTPUT_MODES,
    SUBJECTIVE_MARKERS,
    compile_exact_response_authority_contract,
)
from app.exact_response_authority_trial.models import (
    AGGREGATION_POLICY_VERSION,
    D114_ARCHITECTURE_VERSION,
    D114_POLICY_VERSION,
    D114_READY_STATE,
    ELIGIBLE,
    EVIDENCE_SCHEMA_VERSION,
    INELIGIBLE_MISSING_CONTRACT,
    INELIGIBLE_MIXED,
    INELIGIBLE_OPEN_ENDED,
    INELIGIBLE_SEMANTIC,
    INELIGIBLE_SUBJECTIVE,
    INELIGIBLE_UNSUPPORTED,
    INELIGIBLE_WRONG_PROFILE,
    PLAN_COMPILER_VERSION,
    PREFLIGHT_BLOCKED_ARCHITECTURE_VERSION_CHANGED,
    PREFLIGHT_BLOCKED_EVIDENCE_INTEGRITY,
    PREFLIGHT_BLOCKED_PROFILE_NOT_READY,
    PREFLIGHT_BLOCKED_READINESS_MISSING,
    PREFLIGHT_BLOCKED_READINESS_STALE,
    PREFLIGHT_BLOCKED_UNRESOLVED_DISAGREEMENT,
    PREFLIGHT_ELIGIBLE,
    PROFILE_ID,
    PROFILE_VERSION,
    RESPONSE_CONTRACT_ADAPTER_ID,
    RESPONSE_CONTRACT_ADAPTER_VERSION,
)
from app.hybrid_task_evaluator.contract import SEMANTIC_REQUIREMENT_TYPES

_OPEN_ENDED_PATTERNS = (
    r"\bopen[- ]ended\b",
    r"\banalyz\w+\b",
    r"\bresearch\b",
    r"\bdiscuss\b",
    r"\bcompare and contrast\b",
    r"\bwhat do you think\b",
)


def preflight_task_eligibility(task_authoritative: dict[str, Any]) -> dict[str, Any]:
    """Decide whether a task is fully eligible for exact-response authority."""
    reasons: list[str] = []
    prompt = str(
        task_authoritative.get("task_prompt")
        or task_authoritative.get("user_request")
        or ""
    ).lower()

    profile = str(
        task_authoritative.get("verification_profile")
        or (task_authoritative.get("task_metadata") or {}).get("verification_profile")
        or PROFILE_ID
    )
    if profile != PROFILE_ID:
        return {
            "decision": INELIGIBLE_WRONG_PROFILE,
            "eligible": False,
            "reasons": [f"profile:{profile}"],
            "contract": None,
        }

    for marker in SUBJECTIVE_MARKERS:
        if marker in prompt:
            return {
                "decision": INELIGIBLE_SUBJECTIVE,
                "eligible": False,
                "reasons": [f"subjective:{marker}"],
                "contract": None,
            }

    for pat in _OPEN_ENDED_PATTERNS:
        if re.search(pat, prompt, flags=re.IGNORECASE):
            return {
                "decision": INELIGIBLE_OPEN_ENDED,
                "eligible": False,
                "reasons": [f"open_ended:{pat}"],
                "contract": None,
            }

    semantic_reqs = list(task_authoritative.get("semantic_requirements") or [])
    if not semantic_reqs:
        meta = task_authoritative.get("task_metadata")
        if isinstance(meta, dict):
            semantic_reqs = list(meta.get("semantic_requirements") or [])
    for req in semantic_reqs:
        rtype = str(req.get("requirement_type") if isinstance(req, dict) else req)
        if rtype in SEMANTIC_REQUIREMENT_TYPES or rtype.startswith("semantic_"):
            # Mixed: any semantic critical/required blocks full authority
            crit = str((req.get("criticality") if isinstance(req, dict) else "") or "critical")
            if crit in {"critical", "required", "major", ""}:
                return {
                    "decision": INELIGIBLE_MIXED
                    if task_authoritative.get("response_contract")
                    else INELIGIBLE_SEMANTIC,
                    "eligible": False,
                    "reasons": [f"semantic:{rtype}"],
                    "contract": None,
                }

    unsupported = list(task_authoritative.get("unsupported_requirements") or [])
    if unsupported:
        return {
            "decision": INELIGIBLE_UNSUPPORTED,
            "eligible": False,
            "reasons": ["unsupported_required_requirement"],
            "contract": None,
        }

    try:
        contract = compile_exact_response_authority_contract(task_authoritative)
    except (TypeError, ValueError) as exc:
        return {
            "decision": INELIGIBLE_MISSING_CONTRACT,
            "eligible": False,
            "reasons": [str(exc)],
            "contract": None,
        }

    if not contract.get("expected_output_mode") in ALLOWED_OUTPUT_MODES:
        return {
            "decision": INELIGIBLE_UNSUPPORTED,
            "eligible": False,
            "reasons": ["bad_output_mode"],
            "contract": None,
        }

    # Must have complete deterministic requirements
    mode = contract["expected_output_mode"]
    if mode == "plain_text" and contract.get("required_exact_value") is None:
        if contract.get("required_line_count") is None and not contract.get("required_fields"):
            reasons.append("plain_text_missing_exact_or_line_contract")
    if mode == "json" and not contract.get("required_fields") and not contract.get(
        "required_field_values"
    ):
        reasons.append("json_missing_required_fields")

    if reasons:
        return {
            "decision": INELIGIBLE_MISSING_CONTRACT,
            "eligible": False,
            "reasons": reasons,
            "contract": contract,
        }

    return {
        "decision": ELIGIBLE,
        "eligible": True,
        "reasons": [],
        "contract": contract,
    }


def bound_architecture_versions() -> dict[str, Any]:
    return {
        "profile": PROFILE_ID,
        "profile_version": PROFILE_VERSION,
        "plan_compiler_version": PLAN_COMPILER_VERSION,
        "aggregation_policy_version": AGGREGATION_POLICY_VERSION,
        "evidence_schema_version": EVIDENCE_SCHEMA_VERSION,
        "adapter_id": RESPONSE_CONTRACT_ADAPTER_ID,
        "adapter_version": RESPONSE_CONTRACT_ADAPTER_VERSION,
        "d114_architecture_version": D114_ARCHITECTURE_VERSION,
        "d114_policy_version": D114_POLICY_VERSION,
    }


def preflight_readiness(
    readiness_row: dict[str, Any] | None,
    *,
    expected_versions: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Validate latest D-114 readiness for exact_response_contract before authorization."""
    expected = expected_versions or bound_architecture_versions()
    if not readiness_row:
        return {
            "decision": PREFLIGHT_BLOCKED_READINESS_MISSING,
            "eligible": False,
            "reasons": ["readiness_missing"],
            "readiness_id": "",
            "bound_versions": expected,
        }

    readiness_id = str(readiness_row.get("readiness_id") or "")
    profile_id = str(readiness_row.get("profile_id") or "")
    if profile_id != PROFILE_ID:
        return {
            "decision": PREFLIGHT_BLOCKED_PROFILE_NOT_READY,
            "eligible": False,
            "reasons": [f"wrong_profile:{profile_id}"],
            "readiness_id": readiness_id,
            "bound_versions": expected,
        }

    pos = str(readiness_row.get("positive_authority_state") or "")
    neg = str(readiness_row.get("negative_authority_state") or "")
    overall = str(readiness_row.get("overall_state") or "")
    if pos != D114_READY_STATE or neg != D114_READY_STATE:
        return {
            "decision": PREFLIGHT_BLOCKED_PROFILE_NOT_READY,
            "eligible": False,
            "reasons": [f"pos:{pos}", f"neg:{neg}", f"overall:{overall}"],
            "readiness_id": readiness_id,
            "bound_versions": expected,
        }

    metrics = readiness_row.get("metrics") or {}
    if not isinstance(metrics, dict):
        metrics = {}
    false_pass = int(metrics.get("false_verified_pass_count") or 0)
    false_fail = int(metrics.get("false_verified_fail_count") or 0)
    conflicts = int(metrics.get("conflicting_evidence") or 0)
    if false_pass or false_fail or conflicts:
        return {
            "decision": PREFLIGHT_BLOCKED_EVIDENCE_INTEGRITY,
            "eligible": False,
            "reasons": [
                f"false_pass:{false_pass}",
                f"false_fail:{false_fail}",
                f"conflicts:{conflicts}",
            ],
            "readiness_id": readiness_id,
            "bound_versions": expected,
        }

    if not bool(metrics.get("all_high_severity_disagreements_explained", True)):
        return {
            "decision": PREFLIGHT_BLOCKED_UNRESOLVED_DISAGREEMENT,
            "eligible": False,
            "reasons": ["unresolved_high_severity_disagreement"],
            "readiness_id": readiness_id,
            "bound_versions": expected,
        }

    # Authority currently active must be false (D-114 is recommendation_only)
    authority_status = str(readiness_row.get("authority_status") or "")
    if authority_status not in {"read_only_recommendation", "recommendation_only", ""}:
        if "authorized" in authority_status or authority_status == "production_active":
            return {
                "decision": PREFLIGHT_BLOCKED_PROFILE_NOT_READY,
                "eligible": False,
                "reasons": [f"authority_active:{authority_status}"],
                "readiness_id": readiness_id,
                "bound_versions": expected,
            }

    # Version staleness: profile version + architecture bindings
    profile_version = str(readiness_row.get("profile_version") or "1")
    if profile_version != expected["profile_version"]:
        return {
            "decision": PREFLIGHT_BLOCKED_READINESS_STALE,
            "eligible": False,
            "reasons": [f"profile_version:{profile_version}"],
            "readiness_id": readiness_id,
            "bound_versions": expected,
        }

    policy_version = str(readiness_row.get("policy_version") or "")
    arch = str(
        readiness_row.get("architecture_version")
        or (readiness_row.get("record") or {}).get("architecture_version")
        or D114_ARCHITECTURE_VERSION
    )
    if policy_version and policy_version != expected["d114_policy_version"]:
        return {
            "decision": PREFLIGHT_BLOCKED_ARCHITECTURE_VERSION_CHANGED,
            "eligible": False,
            "reasons": [f"policy_version:{policy_version}"],
            "readiness_id": readiness_id,
            "bound_versions": expected,
        }
    if arch != expected["d114_architecture_version"]:
        return {
            "decision": PREFLIGHT_BLOCKED_ARCHITECTURE_VERSION_CHANGED,
            "eligible": False,
            "reasons": [f"architecture_version:{arch}"],
            "readiness_id": readiness_id,
            "bound_versions": expected,
        }

    # Bound D-112 stack versions recorded on readiness metrics (if present)
    for key, expected_val in (
        ("plan_compiler_version", expected["plan_compiler_version"]),
        ("aggregation_policy_version", expected["aggregation_policy_version"]),
        ("evidence_schema_version", expected["evidence_schema_version"]),
    ):
        observed = metrics.get(key)
        if observed is not None and str(observed) != str(expected_val):
            return {
                "decision": PREFLIGHT_BLOCKED_ARCHITECTURE_VERSION_CHANGED,
                "eligible": False,
                "reasons": [f"{key}:{observed}"],
                "readiness_id": readiness_id,
                "bound_versions": expected,
            }

    return {
        "decision": PREFLIGHT_ELIGIBLE,
        "eligible": True,
        "reasons": [],
        "readiness_id": readiness_id,
        "bound_versions": expected,
        "false_verified_pass_count": false_pass,
        "false_verified_fail_count": false_fail,
        "authority_currently_active": False,
        "profile_version": profile_version,
        "positive_authority_state": pos,
        "negative_authority_state": neg,
    }
