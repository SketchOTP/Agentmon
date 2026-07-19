"""Canary preflight + task eligibility (D-116D / D-116E) — wraps D-115."""

from __future__ import annotations

from typing import Any

from app.exact_response_authority_trial.eligibility import (
    bound_architecture_versions as trial_bound_architecture_versions,
    preflight_readiness as trial_preflight_readiness,
    preflight_task_eligibility as trial_preflight_task_eligibility,
)
from app.exact_response_authority_trial.models import (
    CANDIDATE_READY as D115_CANDIDATE_READY,
    ELIGIBLE as TRIAL_ELIGIBLE,
    INELIGIBLE_MISSING_CONTRACT as TRIAL_INELIGIBLE_MISSING_CONTRACT,
    INELIGIBLE_MIXED as TRIAL_INELIGIBLE_MIXED,
    INELIGIBLE_OPEN_ENDED as TRIAL_INELIGIBLE_OPEN_ENDED,
    INELIGIBLE_SEMANTIC as TRIAL_INELIGIBLE_SEMANTIC,
    INELIGIBLE_SUBJECTIVE as TRIAL_INELIGIBLE_SUBJECTIVE,
    INELIGIBLE_UNSUPPORTED as TRIAL_INELIGIBLE_UNSUPPORTED,
    INELIGIBLE_WRONG_PROFILE as TRIAL_INELIGIBLE_WRONG_PROFILE,
    PRODUCTION_AUTHORITY_STATUS as D115_PRODUCTION_AUTHORITY_STATUS,
    TERMINAL_VALIDATED as D115_TERMINAL_VALIDATED,
)
from app.exact_response_authority_canary.models import (
    ARCHITECTURE_VERSION,
    ELIGIBLE_EXACT_RESPONSE_CONTRACT,
    INELIGIBLE_MISSING_CONTRACT,
    INELIGIBLE_MIXED,
    INELIGIBLE_OPEN_ENDED,
    INELIGIBLE_SEMANTIC,
    INELIGIBLE_SUBJECTIVE,
    INELIGIBLE_UNSUPPORTED,
    INELIGIBLE_WRONG_PROFILE,
    PREFLIGHT_BLOCKED_ARCHITECTURE_VERSION_CHANGED,
    PREFLIGHT_BLOCKED_CANDIDATE_MISSING,
    PREFLIGHT_BLOCKED_CANDIDATE_NOT_READY,
    PREFLIGHT_BLOCKED_EVIDENCE_INTEGRITY,
    PREFLIGHT_BLOCKED_PROVENANCE_INTEGRITY,
    PREFLIGHT_BLOCKED_READINESS_MISSING,
    PREFLIGHT_BLOCKED_READINESS_STALE,
    PREFLIGHT_BLOCKED_TRIAL_MISSING,
    PREFLIGHT_BLOCKED_TRIAL_NOT_VALIDATED,
    PREFLIGHT_ELIGIBLE,
    PROFILE_ID,
    PRODUCTION_AUTHORITY_STATUS,
)

_TASK_DECISION_MAP = {
    TRIAL_ELIGIBLE: ELIGIBLE_EXACT_RESPONSE_CONTRACT,
    TRIAL_INELIGIBLE_OPEN_ENDED: INELIGIBLE_OPEN_ENDED,
    TRIAL_INELIGIBLE_SUBJECTIVE: INELIGIBLE_SUBJECTIVE,
    TRIAL_INELIGIBLE_SEMANTIC: INELIGIBLE_SEMANTIC,
    TRIAL_INELIGIBLE_MIXED: INELIGIBLE_MIXED,
    TRIAL_INELIGIBLE_MISSING_CONTRACT: INELIGIBLE_MISSING_CONTRACT,
    TRIAL_INELIGIBLE_UNSUPPORTED: INELIGIBLE_UNSUPPORTED,
    TRIAL_INELIGIBLE_WRONG_PROFILE: INELIGIBLE_WRONG_PROFILE,
}


def bound_architecture_versions() -> dict[str, Any]:
    versions = dict(trial_bound_architecture_versions())
    versions["canary_architecture_version"] = ARCHITECTURE_VERSION
    return versions


def preflight_task_eligibility(task_authoritative: dict[str, Any]) -> dict[str, Any]:
    """D-116E task eligibility — delegates to D-115 and maps decision names."""
    result = trial_preflight_task_eligibility(task_authoritative)
    trial_decision = str(result.get("decision") or "")
    mapped = _TASK_DECISION_MAP.get(trial_decision, INELIGIBLE_UNSUPPORTED)
    return {
        **result,
        "decision": mapped,
        "eligible": mapped == ELIGIBLE_EXACT_RESPONSE_CONTRACT,
        "trial_decision": trial_decision,
    }


def preflight_canary_eligibility(
    *,
    readiness_row: dict[str, Any] | None,
    trial_row: dict[str, Any] | None,
    candidate_row: dict[str, Any] | None,
    expected_versions: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """D-116D preflight — D-114 readiness + D-115 trial + D-115 production candidate."""
    expected = expected_versions or bound_architecture_versions()

    readiness = trial_preflight_readiness(readiness_row, expected_versions=expected)
    if not readiness_row:
        return {
            **readiness,
            "decision": PREFLIGHT_BLOCKED_READINESS_MISSING,
            "eligible": False,
        }
    if readiness.get("decision") == "blocked_readiness_stale":
        return {**readiness, "decision": PREFLIGHT_BLOCKED_READINESS_STALE, "eligible": False}
    if readiness.get("decision") == "blocked_architecture_version_changed":
        return {
            **readiness,
            "decision": PREFLIGHT_BLOCKED_ARCHITECTURE_VERSION_CHANGED,
            "eligible": False,
        }
    if readiness.get("decision") == "blocked_evidence_integrity":
        return {**readiness, "decision": PREFLIGHT_BLOCKED_EVIDENCE_INTEGRITY, "eligible": False}
    if not readiness.get("eligible"):
        decision = str(readiness.get("decision") or "")
        mapped = {
            "blocked_readiness_missing": PREFLIGHT_BLOCKED_READINESS_MISSING,
            "blocked_readiness_stale": PREFLIGHT_BLOCKED_READINESS_STALE,
            "blocked_evidence_integrity": PREFLIGHT_BLOCKED_EVIDENCE_INTEGRITY,
            "blocked_architecture_version_changed": PREFLIGHT_BLOCKED_ARCHITECTURE_VERSION_CHANGED,
        }.get(decision, PREFLIGHT_BLOCKED_READINESS_MISSING)
        return {**readiness, "decision": mapped, "eligible": False}

    if not trial_row:
        return {
            "decision": PREFLIGHT_BLOCKED_TRIAL_MISSING,
            "eligible": False,
            "reasons": ["trial_missing"],
            "readiness_id": readiness.get("readiness_id", ""),
            "trial_id": "",
            "production_candidate_id": "",
            "bound_versions": expected,
        }

    trial_id = str(trial_row.get("trial_id") or "")
    terminal = str(trial_row.get("terminal_decision") or "")
    trial_metrics = trial_row.get("metrics") or {}
    if not isinstance(trial_metrics, dict):
        trial_metrics = {}

    if terminal != D115_TERMINAL_VALIDATED:
        return {
            "decision": PREFLIGHT_BLOCKED_TRIAL_NOT_VALIDATED,
            "eligible": False,
            "reasons": [f"terminal:{terminal}"],
            "readiness_id": readiness.get("readiness_id", ""),
            "trial_id": trial_id,
            "production_candidate_id": "",
            "bound_versions": expected,
        }

    false_pass = int(trial_metrics.get("false_authoritative_pass_count") or 0)
    false_fail = int(trial_metrics.get("false_authoritative_fail_count") or 0)
    if false_pass or false_fail:
        return {
            "decision": PREFLIGHT_BLOCKED_EVIDENCE_INTEGRITY,
            "eligible": False,
            "reasons": [f"trial_false_pass:{false_pass}", f"trial_false_fail:{false_fail}"],
            "readiness_id": readiness.get("readiness_id", ""),
            "trial_id": trial_id,
            "production_candidate_id": "",
            "bound_versions": expected,
        }

    prov_rate = float(trial_metrics.get("forward_provenance_integrity_rate") or 0)
    if prov_rate < 1.0:
        return {
            "decision": PREFLIGHT_BLOCKED_PROVENANCE_INTEGRITY,
            "eligible": False,
            "reasons": [f"trial_provenance_rate:{prov_rate}"],
            "readiness_id": readiness.get("readiness_id", ""),
            "trial_id": trial_id,
            "production_candidate_id": "",
            "bound_versions": expected,
        }

    if not candidate_row:
        return {
            "decision": PREFLIGHT_BLOCKED_CANDIDATE_MISSING,
            "eligible": False,
            "reasons": ["candidate_missing"],
            "readiness_id": readiness.get("readiness_id", ""),
            "trial_id": trial_id,
            "production_candidate_id": "",
            "bound_versions": expected,
        }

    candidate_id = str(candidate_row.get("candidate_id") or "")
    candidate_status = str(
        candidate_row.get("candidate_status")
        or (candidate_row.get("record") or {}).get("candidate_status")
        or ""
    )
    authority_status = str(
        candidate_row.get("authority_status")
        or (candidate_row.get("record") or {}).get("authority_status")
        or D115_PRODUCTION_AUTHORITY_STATUS
    )

    if candidate_status != D115_CANDIDATE_READY:
        return {
            "decision": PREFLIGHT_BLOCKED_CANDIDATE_NOT_READY,
            "eligible": False,
            "reasons": [f"candidate_status:{candidate_status}"],
            "readiness_id": readiness.get("readiness_id", ""),
            "trial_id": trial_id,
            "production_candidate_id": candidate_id,
            "bound_versions": expected,
        }

    if authority_status != D115_PRODUCTION_AUTHORITY_STATUS:
        return {
            "decision": PREFLIGHT_BLOCKED_CANDIDATE_NOT_READY,
            "eligible": False,
            "reasons": [f"authority_status:{authority_status}"],
            "readiness_id": readiness.get("readiness_id", ""),
            "trial_id": trial_id,
            "production_candidate_id": candidate_id,
            "bound_versions": expected,
        }

    return {
        "decision": PREFLIGHT_ELIGIBLE,
        "eligible": True,
        "reasons": [],
        "readiness_id": readiness.get("readiness_id", ""),
        "trial_id": trial_id,
        "production_candidate_id": candidate_id,
        "bound_versions": expected,
        "authority_status": PRODUCTION_AUTHORITY_STATUS,
        "profile": PROFILE_ID,
    }
