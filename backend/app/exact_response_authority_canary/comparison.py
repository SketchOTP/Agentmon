"""Canary legacy comparison + disagreement classification (D-116O) — reuses D-115."""

from __future__ import annotations

from typing import Any

from app.exact_response_authority_trial.comparison import (
    apply_truth_boundary,
    classify_legacy_comparison,
)
from app.exact_response_authority_canary.models import (
    DISAGREEMENT_AUTH_FAIL_LEGACY_PASS,
    DISAGREEMENT_AUTH_PASS_LEGACY_FAIL,
    DISAGREEMENT_AUTH_UNVERIFIED_LEGACY_FAIL,
    DISAGREEMENT_AUTH_UNVERIFIED_LEGACY_PASS,
    DISAGREEMENT_LEGACY_MISSING,
    DISAGREEMENT_LEGACY_UNTRUSTED,
    DISAGREEMENT_NOT_COMPARABLE,
    DISAGREEMENT_UNRESOLVED,
    HIGH_SEVERITY_DISAGREEMENTS,
)

_LEGACY_TO_CANARY_DISAGREEMENT = {
    "authority_pass_legacy_fail": DISAGREEMENT_AUTH_PASS_LEGACY_FAIL,
    "authority_fail_legacy_pass": DISAGREEMENT_AUTH_FAIL_LEGACY_PASS,
    "authority_unverified_legacy_pass": DISAGREEMENT_AUTH_UNVERIFIED_LEGACY_PASS,
    "authority_unverified_legacy_fail": DISAGREEMENT_AUTH_UNVERIFIED_LEGACY_FAIL,
    "legacy_untrusted": DISAGREEMENT_LEGACY_UNTRUSTED,
    "legacy_missing": DISAGREEMENT_LEGACY_MISSING,
    "not_comparable": DISAGREEMENT_NOT_COMPARABLE,
}


def classify_canary_disagreement(
    *,
    authority_outcome: str,
    legacy_verdict: str | None,
    legacy_trusted: bool | None,
    legacy_missing: bool = False,
    explained: bool = True,
) -> dict[str, Any]:
    """Wrap D-115 legacy comparison with D-116O disagreement labels."""
    comparison = classify_legacy_comparison(
        authority_outcome=authority_outcome,
        legacy_verdict=legacy_verdict,
        legacy_trusted=legacy_trusted,
        legacy_missing=legacy_missing,
    )
    legacy_cls = str(comparison.get("classification") or "")
    disagreement = _LEGACY_TO_CANARY_DISAGREEMENT.get(legacy_cls, DISAGREEMENT_NOT_COMPARABLE)
    if legacy_cls in {"authority_pass_legacy_fail", "authority_fail_legacy_pass"} and not explained:
        disagreement = DISAGREEMENT_UNRESOLVED
    high_severity = disagreement in HIGH_SEVERITY_DISAGREEMENTS
    return {
        **comparison,
        "disagreement_classification": disagreement,
        "high_severity": high_severity,
        "explained": explained,
        "unresolved": disagreement == DISAGREEMENT_UNRESOLVED,
    }


__all__ = [
    "apply_truth_boundary",
    "classify_canary_disagreement",
    "classify_legacy_comparison",
]
