"""Kill switch evaluation for exact-response authority canary (D-116)."""

from __future__ import annotations

from typing import Any

from app.exact_response_authority_canary.models import (
    KILL_SWITCH_ARMED,
    KILL_SWITCH_NOT_APPLICABLE,
    KILL_SWITCH_TRIGGERED_AUTOMATIC,
    KILL_SWITCH_TRIGGERED_OPERATOR,
    TERMINAL_ARTIFACT_DIVERGENCE,
    TERMINAL_DISAGREEMENT_UNRESOLVED,
    TERMINAL_FALSE_FAIL,
    TERMINAL_FALSE_PASS,
    TERMINAL_PROVENANCE_FAILED,
    TERMINAL_TRUTH_CONFLICT,
)


def evaluate_kill_triggers(
    *,
    metrics: dict[str, Any],
    disagreements: list[dict[str, Any]] | None = None,
    rollback_reason: str | None = None,
) -> dict[str, Any]:
    """Return kill-switch trigger evaluation for automatic canary disable."""
    triggers: list[str] = []
    if int(metrics.get("false_authoritative_pass_count") or 0) > 0:
        triggers.append("false_pass")
    if int(metrics.get("false_authoritative_fail_count") or 0) > 0:
        triggers.append("false_fail")
    if int(metrics.get("consumer_artifact_divergence_count") or 0) > 0:
        triggers.append("artifact_divergence")
    if float(metrics.get("provenance_integrity_rate") or 1.0) < 1.0:
        triggers.append("provenance_failure")
    if int(metrics.get("unresolved_disagreement_count") or 0) > 0:
        triggers.append("unresolved_disagreement")
    if int(metrics.get("truth_conflict_count") or 0) > 0:
        triggers.append("truth_conflict")
    if rollback_reason:
        triggers.append(f"rollback:{rollback_reason}")

    unresolved = [
        d
        for d in disagreements or []
        if d.get("unresolved") or d.get("classification") == "disagreement_unresolved"
    ]
    if unresolved:
        triggers.append("unresolved_disagreement")

    should_kill = bool(triggers)
    terminal_hint = None
    if should_kill:
        if "false_pass" in triggers:
            terminal_hint = TERMINAL_FALSE_PASS
        elif "false_fail" in triggers:
            terminal_hint = TERMINAL_FALSE_FAIL
        elif "artifact_divergence" in triggers:
            terminal_hint = TERMINAL_ARTIFACT_DIVERGENCE
        elif "provenance_failure" in triggers:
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
