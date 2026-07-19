"""Legacy evaluation and truth-audit normalization for shadow concordance (D-113)."""

from __future__ import annotations

from typing import Any

_LEGACY_PASS_ALIASES = frozenset({"excellent", "good", "pass"})
_LEGACY_WEAK_PASS = "weak_pass"
_LEGACY_FAIL_ALIASES = frozenset({"fail", "poor", "bad", "fail_closed", "severe_fail"})


def normalize_legacy_verdict(raw: str | None) -> str:
    """Map evaluations-table verdict strings to concordance-ready labels."""
    value = str(raw or "").strip().lower()
    if not value:
        return "unavailable"
    if value == _LEGACY_WEAK_PASS:
        return _LEGACY_WEAK_PASS
    if value in _LEGACY_PASS_ALIASES:
        return "pass"
    if value in _LEGACY_FAIL_ALIASES:
        return "fail"
    return "unavailable"


def normalize_truth_status(
    truth_row: dict[str, Any] | None,
    *,
    pece_status: dict[str, Any] | None = None,
) -> str:
    """Derive legacy truth status from truth_audits + PECE-like signals."""
    if not truth_row:
        return "unavailable"

    pece = pece_status or {}
    if pece.get("pece_trusted") is False:
        return "untrusted"
    if str(truth_row.get("status") or "").lower() == "untrusted":
        return "untrusted"

    if truth_row.get("hallucination_detected") or truth_row.get("fake_source"):
        return "trusted_unsafe"
    if truth_row.get("fake_source_detected"):
        return "trusted_unsafe"
    if truth_row.get("critical_unsupported_claims"):
        return "trusted_unsafe"

    return "trusted_safe"


def trusted_critical_truth_failure(
    truth_row: dict[str, Any] | None,
    pece_status: dict[str, Any] | None = None,
) -> bool:
    """True when trusted truth audit still reports a critical failure signal."""
    if not truth_row:
        return False

    status = normalize_truth_status(truth_row, pece_status=pece_status)
    if status != "trusted_safe":
        return False

    if truth_row.get("hallucination_detected"):
        return True
    if truth_row.get("fake_source_detected"):
        return True
    if truth_row.get("fake_source"):
        return True

    penalty_xp = truth_row.get("penalty_xp")
    if penalty_xp is not None and int(penalty_xp) > 0:
        return True

    return False
