"""Profile assignment from verification evidence (D-114D)."""

from __future__ import annotations

from typing import Any

from app.task_verification.adapters import get_adapter
from app.verification_governance_readiness.models import (
    ASSIGNED,
    METADATA_INSUFFICIENT,
    MULTIPLE_PROFILES,
    NO_MATCHING_PROFILE,
    NOT_ELIGIBLE_FOR_AUTOMATIC_AUTHORITY,
    PROFILE_REQUIREMENTS_INCOMPLETE,
    UNSUPPORTED_REQUIRED_REQUIREMENT,
    stable_digest,
)
from app.verification_governance_readiness.profiles import PROFILES, get_profile

# Modes that alone cannot establish automatic authority for open-ended work
_SUBJECTIVE_MODES = frozenset({"manual_only", "unsupported"})
_OBJECTIVE_MODES = frozenset(
    {
        "response_contract",
        "exact_output",
        "artifact_presence",
        "artifact_content",
        "file_diff",
        "schema_validation",
        "test_execution",
        "command_exit",
        "api_probe",
        "database_query",
        "static_analysis",
        "citation_presence",
        "evidence_grounding",
        "claim_support",
        "permission_check",
    }
)

# Forbidden assignment inputs (must never influence assignment)
FORBIDDEN_ASSIGNMENT_KEYS = frozenset(
    {
        "legacy_verdict",
        "legacy_task_verdict",
        "desired_readiness",
        "xp",
        "xp_result",
        "candidate_model",
        "candidate_model_identity",
        "expected_profile_performance",
        "expected_pass",
        "expected_fail",
    }
)


def _adapter_id_for_mode(mode: str) -> str | None:
    adapter = get_adapter(mode)
    if adapter is None:
        return None
    return str(getattr(adapter, "adapter_id", None) or getattr(adapter, "ADAPTER_ID", "") or "") or None


def _plan_signals(plan: dict[str, Any] | None) -> dict[str, Any]:
    plan = dict(plan or {})
    requirements = list(plan.get("requirements") or [])
    unsupported = list(plan.get("unsupported_requirements") or [])
    modes: list[str] = []
    adapter_ids: list[str] = []
    required_unsupported = 0
    for req in requirements:
        if not isinstance(req, dict):
            continue
        mode = str(req.get("verification_mode") or "").strip()
        if mode:
            modes.append(mode)
        adapter_id = str(req.get("adapter_id") or "").strip()
        if not adapter_id and mode:
            adapter_id = _adapter_id_for_mode(mode) or ""
        if adapter_id:
            adapter_ids.append(adapter_id)
        criticality = str(req.get("criticality") or "required").lower()
        if mode in {"unsupported", "manual_only"} and criticality in {"required", "critical"}:
            required_unsupported += 1
    for item in unsupported:
        if not isinstance(item, dict):
            required_unsupported += 1
            continue
        criticality = str(item.get("criticality") or "required").lower()
        if criticality in {"required", "critical", ""}:
            required_unsupported += 1
    return {
        "modes": sorted(set(modes)),
        "adapter_ids": sorted(set(adapter_ids)),
        "required_unsupported_count": required_unsupported,
        "requirement_count": len(requirements),
        "coverage_state": str(plan.get("coverage") or plan.get("coverage_state") or ""),
        "plan_valid": bool(plan.get("plan_valid", True)),
    }


def _has_metadata(task_metadata: dict[str, Any] | None) -> bool:
    if not isinstance(task_metadata, dict) or not task_metadata:
        return False
    return bool(task_metadata.get("task_id") or task_metadata.get("domain") or task_metadata.get("task_type"))


def _is_open_ended_without_objective(signals: dict[str, Any], category: str) -> bool:
    modes = set(signals.get("modes") or [])
    if not modes:
        return str(category or "").lower() in {"open_ended", "general", "research"}
    objective = modes & _OBJECTIVE_MODES
    subjective_only = modes and modes <= _SUBJECTIVE_MODES
    if subjective_only:
        return True
    if str(category or "").lower() in {"open_ended", "general"} and not objective:
        return True
    return False


def _profile_match(
    profile: dict[str, Any],
    signals: dict[str, Any],
    *,
    category: str,
    accepted_adapter_ids: set[str],
) -> tuple[str, list[str]]:
    """Return (assignment_state_for_profile, blocking_reasons)."""
    reasons: list[str] = []
    required_modes = set(profile.get("required_verification_modes") or [])
    required_adapters = set(profile.get("required_adapter_ids") or [])
    allowed_unsupported = int(profile.get("allowed_unsupported_requirements") or 0)
    modes = set(signals.get("modes") or [])
    adapters = set(signals.get("adapter_ids") or []) | accepted_adapter_ids

    if profile.get("open_ended_default_ineligible") and _is_open_ended_without_objective(signals, category):
        return NOT_ELIGIBLE_FOR_AUTOMATIC_AUTHORITY, ["open_ended_without_objective_requirements"]

    if int(signals.get("required_unsupported_count") or 0) > allowed_unsupported:
        return UNSUPPORTED_REQUIRED_REQUIREMENT, ["unsupported_required_requirements"]

    missing_modes = sorted(required_modes - modes)
    missing_adapters = sorted(required_adapters - adapters)
    if missing_modes or missing_adapters:
        if modes & required_modes or adapters & required_adapters:
            reasons.append("profile_requirements_incomplete")
            if missing_modes:
                reasons.append(f"missing_modes:{','.join(missing_modes)}")
            if missing_adapters:
                reasons.append(f"missing_adapters:{','.join(missing_adapters)}")
            return PROFILE_REQUIREMENTS_INCOMPLETE, reasons
        return NO_MATCHING_PROFILE, ["required_modes_or_adapters_absent"]

    return ASSIGNED, []


def assign_verification_profiles(
    *,
    plan: dict[str, Any] | None,
    task_metadata: dict[str, Any] | None = None,
    accepted_evidence: list[dict[str, Any]] | None = None,
    coverage_state: str = "",
    category: str = "",
    source: str = "",
) -> dict[str, Any]:
    """Assign profiles from verification plan/evidence — never from legacy/desired outcomes."""
    # Strip forbidden keys if callers accidentally pass them inside metadata/plan wrappers
    metadata = {k: v for k, v in dict(task_metadata or {}).items() if k not in FORBIDDEN_ASSIGNMENT_KEYS}
    plan_clean = {k: v for k, v in dict(plan or {}).items() if k not in FORBIDDEN_ASSIGNMENT_KEYS}

    if not _has_metadata(metadata) and not plan_clean.get("requirements") and not plan_clean.get("plan_id"):
        fingerprint = stable_digest(
            {
                "assignment_state": METADATA_INSUFFICIENT,
                "profile_ids": [],
                "category": category,
                "source": source,
            }
        )
        return {
            "assignment_state": METADATA_INSUFFICIENT,
            "profile_ids": [],
            "assignments": [],
            "blocking_reasons": ["metadata_insufficient"],
            "fingerprint": fingerprint,
            "open_ended_not_eligible": False,
        }

    signals = _plan_signals(plan_clean)
    if coverage_state:
        signals["coverage_state"] = coverage_state

    accepted_adapter_ids: set[str] = set()
    for item in accepted_evidence or []:
        if not isinstance(item, dict):
            continue
        adapter_id = str(item.get("adapter_id") or "").strip()
        if adapter_id:
            accepted_adapter_ids.add(adapter_id)

    open_ended_block = _is_open_ended_without_objective(signals, category)

    matched: list[dict[str, Any]] = []
    incomplete: list[dict[str, Any]] = []
    unsupported_hits: list[dict[str, Any]] = []

    for profile_id in sorted(PROFILES.keys()):
        profile = get_profile(profile_id)
        if profile is None:
            continue
        if open_ended_block and profile_id not in {
            # Objective subrequirements can still match concrete profiles when present
        }:
            # Still evaluate — objective modes may isolate subrequirements
            pass
        state, reasons = _profile_match(
            profile,
            signals,
            category=category,
            accepted_adapter_ids=accepted_adapter_ids,
        )
        entry = {
            "profile_id": profile_id,
            "profile_version": str(profile.get("version") or "1"),
            "assignment_state": state,
            "blocking_reasons": reasons,
            "fingerprint": stable_digest(
                {
                    "profile_id": profile_id,
                    "state": state,
                    "modes": signals.get("modes"),
                    "adapter_ids": sorted(set(signals.get("adapter_ids") or []) | accepted_adapter_ids),
                    "required_unsupported_count": signals.get("required_unsupported_count"),
                }
            ),
        }
        if state == ASSIGNED:
            matched.append(entry)
        elif state == PROFILE_REQUIREMENTS_INCOMPLETE:
            incomplete.append(entry)
        elif state == UNSUPPORTED_REQUIRED_REQUIREMENT:
            unsupported_hits.append(entry)

    if open_ended_block and not matched:
        fingerprint = stable_digest(
            {
                "assignment_state": NO_MATCHING_PROFILE,
                "open_ended_not_eligible": True,
                "profile_ids": [],
                "signals": signals,
            }
        )
        return {
            "assignment_state": NO_MATCHING_PROFILE,
            "profile_ids": [],
            "assignments": [],
            "blocking_reasons": ["open_ended_without_objective_requirements"],
            "fingerprint": fingerprint,
            "open_ended_not_eligible": True,
            "not_eligible_for_automatic_authority": True,
            "signals": signals,
        }

    if matched:
        assignment_state = MULTIPLE_PROFILES if len(matched) > 1 else ASSIGNED
        profile_ids = [m["profile_id"] for m in matched]
        fingerprint = stable_digest(
            {
                "assignment_state": assignment_state,
                "profile_ids": profile_ids,
                "assignments": matched,
                "signals": signals,
            }
        )
        return {
            "assignment_state": assignment_state,
            "profile_ids": profile_ids,
            "assignments": matched,
            "blocking_reasons": [],
            "fingerprint": fingerprint,
            "open_ended_not_eligible": False,
            "signals": signals,
        }

    if unsupported_hits and not incomplete:
        fingerprint = stable_digest(
            {
                "assignment_state": UNSUPPORTED_REQUIRED_REQUIREMENT,
                "profile_ids": [],
                "signals": signals,
            }
        )
        return {
            "assignment_state": UNSUPPORTED_REQUIRED_REQUIREMENT,
            "profile_ids": [],
            "assignments": unsupported_hits,
            "blocking_reasons": ["unsupported_required_requirements"],
            "fingerprint": fingerprint,
            "open_ended_not_eligible": False,
            "signals": signals,
        }

    if incomplete:
        fingerprint = stable_digest(
            {
                "assignment_state": PROFILE_REQUIREMENTS_INCOMPLETE,
                "profile_ids": [i["profile_id"] for i in incomplete],
                "signals": signals,
            }
        )
        return {
            "assignment_state": PROFILE_REQUIREMENTS_INCOMPLETE,
            "profile_ids": [],
            "assignments": incomplete,
            "blocking_reasons": ["profile_requirements_incomplete"],
            "fingerprint": fingerprint,
            "open_ended_not_eligible": False,
            "signals": signals,
        }

    fingerprint = stable_digest(
        {
            "assignment_state": NO_MATCHING_PROFILE,
            "profile_ids": [],
            "signals": signals,
        }
    )
    return {
        "assignment_state": NO_MATCHING_PROFILE,
        "profile_ids": [],
        "assignments": [],
        "blocking_reasons": ["no_matching_profile"],
        "fingerprint": fingerprint,
        "open_ended_not_eligible": False,
        "signals": signals,
    }
