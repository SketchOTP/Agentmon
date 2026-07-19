"""Deployment preflight + task eligibility (D-117D / D-117E)."""

from __future__ import annotations

from typing import Any

from app.exact_response_authority_canary.eligibility import (
    preflight_task_eligibility as canary_preflight_task_eligibility,
)
from app.exact_response_authority_canary.models import (
    CANDIDATE_READY_LIMITED as D116_CANDIDATE_READY,
    TERMINAL_VALIDATED as D116_TERMINAL_VALIDATED,
)
from app.exact_response_authority_trial.eligibility import (
    bound_architecture_versions as trial_bound_architecture_versions,
    preflight_readiness as trial_preflight_readiness,
)
from app.exact_response_authority_trial.models import (
    TERMINAL_VALIDATED as D115_TERMINAL_VALIDATED,
)
from app.exact_response_limited_production.models import (
    ARCHITECTURE_VERSION,
    D116_ARCHITECTURE_VERSION,
    DEPLOYMENT_INACTIVE,
    ELIGIBLE_EXACT_RESPONSE_CONTRACT,
    INELIGIBLE_EXTERNAL_STATE,
    INELIGIBLE_INCOMPLETE_CONTRACT,
    INELIGIBLE_MISSING_CONTRACT,
    INELIGIBLE_MIXED,
    INELIGIBLE_OPEN_ENDED,
    INELIGIBLE_PROFILE_MISMATCH,
    INELIGIBLE_SEMANTIC,
    INELIGIBLE_SUBJECTIVE,
    INELIGIBLE_UNSUPPORTED_NORMALIZATION,
    PREFLIGHT_BLOCKED_ADAPTER_DRIFT,
    PREFLIGHT_BLOCKED_ARCHITECTURE_DRIFT,
    PREFLIGHT_BLOCKED_CANARY_INVALID,
    PREFLIGHT_BLOCKED_CANDIDATE_NOT_READY,
    PREFLIGHT_BLOCKED_EVIDENCE_INTEGRITY,
    PREFLIGHT_BLOCKED_PROVENANCE_INTEGRITY,
    PREFLIGHT_BLOCKED_READINESS_STALE,
    PREFLIGHT_BLOCKED_TRIAL_INVALID,
    PREFLIGHT_BLOCKED_UNRESOLVED_DISAGREEMENT,
    PREFLIGHT_ELIGIBLE,
    PRODUCTION_AUTHORITY_STATUS,
    PROFILE_ID,
)

_CANARY_TASK_MAP = {
    "eligible_exact_response_contract": ELIGIBLE_EXACT_RESPONSE_CONTRACT,
    "ineligible_open_ended": INELIGIBLE_OPEN_ENDED,
    "ineligible_subjective": INELIGIBLE_SUBJECTIVE,
    "ineligible_semantic_requirement": INELIGIBLE_SEMANTIC,
    "ineligible_mixed_requirements": INELIGIBLE_MIXED,
    "ineligible_missing_contract": INELIGIBLE_MISSING_CONTRACT,
    "ineligible_unsupported_requirement": INELIGIBLE_UNSUPPORTED_NORMALIZATION,
    "ineligible_wrong_profile": INELIGIBLE_PROFILE_MISMATCH,
}


def bound_architecture_versions() -> dict[str, Any]:
    versions = dict(trial_bound_architecture_versions())
    versions["canary_architecture_version"] = D116_ARCHITECTURE_VERSION
    versions["limited_production_architecture_version"] = ARCHITECTURE_VERSION
    return versions


def preflight_task_eligibility(
    task_authoritative: dict[str, Any],
    *,
    deployment_active: bool = True,
) -> dict[str, Any]:
    """D-117E task eligibility — delegates to canary/trial mapping."""
    if not deployment_active:
        return {
            "decision": DEPLOYMENT_INACTIVE,
            "eligible": False,
            "reasons": ["deployment_inactive"],
            "profile": PROFILE_ID,
        }

    result = canary_preflight_task_eligibility(task_authoritative)
    canary_decision = str(result.get("decision") or "")
    mapped = _CANARY_TASK_MAP.get(canary_decision, INELIGIBLE_UNSUPPORTED_NORMALIZATION)

    semantic_requirements = task_authoritative.get("semantic_requirements") or []
    if semantic_requirements and mapped == ELIGIBLE_EXACT_RESPONSE_CONTRACT:
        mapped = INELIGIBLE_MIXED
    elif semantic_requirements and mapped not in {
        INELIGIBLE_OPEN_ENDED,
        INELIGIBLE_MISSING_CONTRACT,
        INELIGIBLE_PROFILE_MISMATCH,
    }:
        mapped = INELIGIBLE_MIXED

    # External-state hint from task metadata
    metadata = task_authoritative.get("task_metadata") or {}
    if metadata.get("requires_external_state") or metadata.get("external_state"):
        mapped = INELIGIBLE_EXTERNAL_STATE

    # Incomplete contract: missing required exact fields for declared mode
    contract = task_authoritative.get("response_contract") or {}
    mode = str(contract.get("expected_output_mode") or "")
    if mode == "plain_text" and contract.get("required_exact_value") in (None, ""):
        if mapped == ELIGIBLE_EXACT_RESPONSE_CONTRACT:
            mapped = INELIGIBLE_INCOMPLETE_CONTRACT
    if mode == "json" and not contract.get("required_field_values") and not contract.get("required_keys"):
        if mapped == ELIGIBLE_EXACT_RESPONSE_CONTRACT:
            mapped = INELIGIBLE_INCOMPLETE_CONTRACT

    return {
        **result,
        "decision": mapped,
        "eligible": mapped == ELIGIBLE_EXACT_RESPONSE_CONTRACT,
        "canary_decision": canary_decision,
    }


def preflight_deployment_eligibility(
    *,
    readiness_row: dict[str, Any] | None,
    trial_row: dict[str, Any] | None,
    canary_row: dict[str, Any] | None,
    deployment_candidate_row: dict[str, Any] | None,
    canary_auth_row: dict[str, Any] | None = None,
    expected_versions: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """D-117D preflight — D-114 + D-115 + D-116 canary + deployment candidate."""
    expected = expected_versions or bound_architecture_versions()

    readiness = trial_preflight_readiness(readiness_row, expected_versions=expected)
    if not readiness_row or not readiness.get("eligible"):
        decision = str(readiness.get("decision") or "blocked_readiness_stale")
        mapped = {
            "blocked_readiness_missing": PREFLIGHT_BLOCKED_READINESS_STALE,
            "blocked_readiness_stale": PREFLIGHT_BLOCKED_READINESS_STALE,
            "blocked_evidence_integrity": PREFLIGHT_BLOCKED_EVIDENCE_INTEGRITY,
            "blocked_architecture_version_changed": PREFLIGHT_BLOCKED_ARCHITECTURE_DRIFT,
        }.get(decision, PREFLIGHT_BLOCKED_READINESS_STALE)
        return {
            **readiness,
            "decision": mapped,
            "eligible": False,
            "canary_id": "",
            "deployment_candidate_id": "",
        }

    if not trial_row:
        return {
            "decision": PREFLIGHT_BLOCKED_TRIAL_INVALID,
            "eligible": False,
            "reasons": ["trial_missing"],
            "readiness_id": readiness.get("readiness_id", ""),
            "trial_id": "",
            "canary_id": "",
            "deployment_candidate_id": "",
            "bound_versions": expected,
        }

    trial_id = str(trial_row.get("trial_id") or "")
    terminal = str(trial_row.get("terminal_decision") or "")
    trial_metrics = trial_row.get("metrics") or {}
    if not isinstance(trial_metrics, dict):
        trial_metrics = {}

    if terminal != D115_TERMINAL_VALIDATED:
        return {
            "decision": PREFLIGHT_BLOCKED_TRIAL_INVALID,
            "eligible": False,
            "reasons": [f"terminal:{terminal}"],
            "readiness_id": readiness.get("readiness_id", ""),
            "trial_id": trial_id,
            "canary_id": "",
            "deployment_candidate_id": "",
            "bound_versions": expected,
        }

    if int(trial_metrics.get("false_authoritative_pass_count") or 0) or int(
        trial_metrics.get("false_authoritative_fail_count") or 0
    ):
        return {
            "decision": PREFLIGHT_BLOCKED_EVIDENCE_INTEGRITY,
            "eligible": False,
            "reasons": ["trial_false_pass_or_fail"],
            "readiness_id": readiness.get("readiness_id", ""),
            "trial_id": trial_id,
            "canary_id": "",
            "deployment_candidate_id": "",
            "bound_versions": expected,
        }

    if float(trial_metrics.get("forward_provenance_integrity_rate") or 0) < 1.0:
        return {
            "decision": PREFLIGHT_BLOCKED_PROVENANCE_INTEGRITY,
            "eligible": False,
            "reasons": ["trial_provenance"],
            "readiness_id": readiness.get("readiness_id", ""),
            "trial_id": trial_id,
            "canary_id": "",
            "deployment_candidate_id": "",
            "bound_versions": expected,
        }

    if not canary_row:
        return {
            "decision": PREFLIGHT_BLOCKED_CANARY_INVALID,
            "eligible": False,
            "reasons": ["canary_missing"],
            "readiness_id": readiness.get("readiness_id", ""),
            "trial_id": trial_id,
            "canary_id": "",
            "deployment_candidate_id": "",
            "bound_versions": expected,
        }

    canary_id = str(canary_row.get("canary_id") or "")
    canary_terminal = str(canary_row.get("terminal_decision") or "")
    canary_metrics = canary_row.get("metrics") or {}
    if not isinstance(canary_metrics, dict):
        canary_metrics = {}

    if canary_terminal != D116_TERMINAL_VALIDATED:
        return {
            "decision": PREFLIGHT_BLOCKED_CANARY_INVALID,
            "eligible": False,
            "reasons": [f"canary_terminal:{canary_terminal}"],
            "readiness_id": readiness.get("readiness_id", ""),
            "trial_id": trial_id,
            "canary_id": canary_id,
            "deployment_candidate_id": "",
            "bound_versions": expected,
        }

    if int(canary_metrics.get("false_authoritative_pass_count") or 0) or int(
        canary_metrics.get("false_authoritative_fail_count") or 0
    ):
        return {
            "decision": PREFLIGHT_BLOCKED_EVIDENCE_INTEGRITY,
            "eligible": False,
            "reasons": ["canary_false_pass_or_fail"],
            "readiness_id": readiness.get("readiness_id", ""),
            "trial_id": trial_id,
            "canary_id": canary_id,
            "deployment_candidate_id": "",
            "bound_versions": expected,
        }

    if float(canary_metrics.get("provenance_integrity_rate") or 0) < 1.0:
        return {
            "decision": PREFLIGHT_BLOCKED_PROVENANCE_INTEGRITY,
            "eligible": False,
            "reasons": ["canary_provenance"],
            "readiness_id": readiness.get("readiness_id", ""),
            "trial_id": trial_id,
            "canary_id": canary_id,
            "deployment_candidate_id": "",
            "bound_versions": expected,
        }

    if int(canary_metrics.get("unresolved_disagreement_count") or 0) > 0:
        return {
            "decision": PREFLIGHT_BLOCKED_UNRESOLVED_DISAGREEMENT,
            "eligible": False,
            "reasons": ["canary_unresolved_disagreement"],
            "readiness_id": readiness.get("readiness_id", ""),
            "trial_id": trial_id,
            "canary_id": canary_id,
            "deployment_candidate_id": "",
            "bound_versions": expected,
        }

    # D-116 authorization must be consumed (not reusable)
    if canary_auth_row is not None:
        auth_status = str(canary_auth_row.get("status") or "")
        if auth_status and auth_status != "consumed":
            return {
                "decision": PREFLIGHT_BLOCKED_CANARY_INVALID,
                "eligible": False,
                "reasons": [f"canary_auth_status:{auth_status}"],
                "readiness_id": readiness.get("readiness_id", ""),
                "trial_id": trial_id,
                "canary_id": canary_id,
                "deployment_candidate_id": "",
                "bound_versions": expected,
            }

    if not deployment_candidate_row:
        return {
            "decision": PREFLIGHT_BLOCKED_CANDIDATE_NOT_READY,
            "eligible": False,
            "reasons": ["deployment_candidate_missing"],
            "readiness_id": readiness.get("readiness_id", ""),
            "trial_id": trial_id,
            "canary_id": canary_id,
            "deployment_candidate_id": "",
            "bound_versions": expected,
        }

    deployment_candidate_id = str(deployment_candidate_row.get("candidate_id") or "")
    candidate_status = str(
        deployment_candidate_row.get("candidate_status")
        or (deployment_candidate_row.get("record") or {}).get("candidate_status")
        or ""
    )
    if candidate_status != D116_CANDIDATE_READY:
        return {
            "decision": PREFLIGHT_BLOCKED_CANDIDATE_NOT_READY,
            "eligible": False,
            "reasons": [f"candidate_status:{candidate_status}"],
            "readiness_id": readiness.get("readiness_id", ""),
            "trial_id": trial_id,
            "canary_id": canary_id,
            "deployment_candidate_id": deployment_candidate_id,
            "bound_versions": expected,
        }

    # Architecture / adapter drift checks against canary bound versions
    canary_record = canary_row.get("record") or {}
    if not isinstance(canary_record, dict):
        canary_record = {}
    canary_arch = str(
        canary_row.get("architecture_version")
        or canary_record.get("architecture_version")
        or D116_ARCHITECTURE_VERSION
    )
    if canary_arch and canary_arch != D116_ARCHITECTURE_VERSION:
        return {
            "decision": PREFLIGHT_BLOCKED_ARCHITECTURE_DRIFT,
            "eligible": False,
            "reasons": [f"canary_arch:{canary_arch}"],
            "readiness_id": readiness.get("readiness_id", ""),
            "trial_id": trial_id,
            "canary_id": canary_id,
            "deployment_candidate_id": deployment_candidate_id,
            "bound_versions": expected,
        }

    bound = dict(expected)
    for key in (
        "plan_compiler_version",
        "aggregation_policy_version",
        "response_contract_adapter_version",
    ):
        if key in bound and key in expected and bound[key] != expected[key]:
            return {
                "decision": PREFLIGHT_BLOCKED_ADAPTER_DRIFT,
                "eligible": False,
                "reasons": [f"drift:{key}"],
                "readiness_id": readiness.get("readiness_id", ""),
                "trial_id": trial_id,
                "canary_id": canary_id,
                "deployment_candidate_id": deployment_candidate_id,
                "bound_versions": expected,
            }

    return {
        "decision": PREFLIGHT_ELIGIBLE,
        "eligible": True,
        "reasons": [],
        "readiness_id": readiness.get("readiness_id", ""),
        "trial_id": trial_id,
        "canary_id": canary_id,
        "deployment_candidate_id": deployment_candidate_id,
        "bound_versions": expected,
        "authority_status": PRODUCTION_AUTHORITY_STATUS,
        "profile": PROFILE_ID,
    }
