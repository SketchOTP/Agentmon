"""Kill switch evaluation for exact-response limited production (D-117Q)."""

from __future__ import annotations

from typing import Any

from app.exact_response_limited_production.models import (
    KILL_SWITCH_ARMED,
    KILL_SWITCH_COMPLETED_WITHOUT_TRIGGER,
    KILL_SWITCH_NOT_APPLICABLE,
    KILL_SWITCH_TRIGGERED_AUTOMATIC,
    KILL_SWITCH_TRIGGERED_OPERATOR,
    TERMINAL_ARTIFACT_DIVERGENCE,
    TERMINAL_CONSEQUENCE_VIOLATION,
    TERMINAL_DISAGREEMENT_UNRESOLVED,
    TERMINAL_FALSE_FAIL,
    TERMINAL_FALSE_PASS,
    TERMINAL_PROFILE_VIOLATION,
    TERMINAL_PROVENANCE_FAILED,
    TERMINAL_TRUTH_CONFLICT,
)


def evaluate_kill_triggers(
    *,
    metrics: dict[str, Any],
    disagreements: list[dict[str, Any]] | None = None,
    rollback_reason: str | None = None,
) -> dict[str, Any]:
    """Return kill-switch trigger evaluation for automatic deployment disable."""
    triggers: list[str] = []
    if int(metrics.get("false_authoritative_pass_count") or 0) > 0:
        triggers.append("false_authoritative_pass")
    if int(metrics.get("false_authoritative_fail_count") or 0) > 0:
        triggers.append("false_authoritative_fail")
    if int(metrics.get("profile_violation_count") or 0) > 0:
        triggers.append("profile_misassignment")
    if int(metrics.get("consumer_artifact_divergence_count") or 0) > 0:
        triggers.append("consumer_artifact_divergence")
    if float(metrics.get("provenance_integrity_rate") or 1.0) < 1.0:
        triggers.append("canonical_response_mismatch")
    if int(metrics.get("stale_evidence_accepted_count") or 0) > 0:
        triggers.append("stale_evidence_accepted")
    if int(metrics.get("attempt_mismatch_accepted_count") or 0) > 0:
        triggers.append("attempt_mismatch_accepted")
    if int(metrics.get("unresolved_evidence_conflict_count") or 0) > 0:
        triggers.append("conflicting_evidence_accepted")
    if int(metrics.get("unresolved_disagreement_count") or 0) > 0:
        triggers.append("unresolved_disagreement")
    if int(metrics.get("consequence_policy_violation_count") or 0) > 0:
        triggers.append("unauthorized_consequence_consumption")
    if int(metrics.get("authorization_violation_count") or 0) > 0:
        triggers.append("authorization_reuse")
    if int(metrics.get("historical_outcome_mutation_count") or 0) > 0:
        triggers.append("historical_outcome_mutation")
    if int(metrics.get("global_provider_evaluator_mutation_count") or 0) > 0:
        triggers.append("provider_configuration_mutation")
    if int(metrics.get("truth_conflict_count") or 0) > 0 and int(
        metrics.get("unresolved_disagreement_count") or 0
    ) > 0:
        triggers.append("truth_conflict")
    if rollback_reason:
        triggers.append(f"rollback:{rollback_reason}")

    unresolved = [
        d
        for d in disagreements or []
        if d.get("unresolved") or d.get("classification") == "unresolved"
    ]
    if unresolved:
        triggers.append("unresolved_disagreement")

    should_kill = bool(triggers)
    terminal_hint = None
    if should_kill:
        if "false_authoritative_pass" in triggers:
            terminal_hint = TERMINAL_FALSE_PASS
        elif "false_authoritative_fail" in triggers:
            terminal_hint = TERMINAL_FALSE_FAIL
        elif "profile_misassignment" in triggers:
            terminal_hint = TERMINAL_PROFILE_VIOLATION
        elif "unauthorized_consequence_consumption" in triggers:
            terminal_hint = TERMINAL_CONSEQUENCE_VIOLATION
        elif "consumer_artifact_divergence" in triggers:
            terminal_hint = TERMINAL_ARTIFACT_DIVERGENCE
        elif any(
            t in triggers
            for t in (
                "canonical_response_mismatch",
                "stale_evidence_accepted",
                "attempt_mismatch_accepted",
                "conflicting_evidence_accepted",
            )
        ):
            terminal_hint = TERMINAL_PROVENANCE_FAILED
        elif "unresolved_disagreement" in triggers:
            terminal_hint = TERMINAL_DISAGREEMENT_UNRESOLVED
        elif "truth_conflict" in triggers:
            terminal_hint = TERMINAL_TRUTH_CONFLICT

    return {
        "should_kill": should_kill,
        "triggers": triggers,
        "kill_switch_status": KILL_SWITCH_TRIGGERED_AUTOMATIC if should_kill else KILL_SWITCH_ARMED,
        "terminal_hint": terminal_hint,
    }


def operator_kill_status() -> str:
    return KILL_SWITCH_TRIGGERED_OPERATOR


def initial_kill_switch_status() -> str:
    return KILL_SWITCH_ARMED


def inactive_kill_switch_status() -> str:
    return KILL_SWITCH_NOT_APPLICABLE


def completed_without_trigger_status() -> str:
    return KILL_SWITCH_COMPLETED_WITHOUT_TRIGGER
