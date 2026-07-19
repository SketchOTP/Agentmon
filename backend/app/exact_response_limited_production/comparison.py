"""Legacy comparison + disagreement classification (D-117J / D-117K)."""

from __future__ import annotations

from typing import Any

from app.exact_response_authority_trial.comparison import (
    apply_truth_boundary,
    classify_legacy_comparison,
)
from app.exact_response_limited_production.models import (
    DISAGREEMENT_CANONICAL_ARTIFACT_DIVERGENCE,
    DISAGREEMENT_LEGACY_FALSE_FAIL,
    DISAGREEMENT_LEGACY_FALSE_PASS,
    DISAGREEMENT_LEGACY_UNTRUSTED,
    DISAGREEMENT_TRUTH_DIMENSION_DIFFERENCE,
    DISAGREEMENT_UNRESOLVED,
    HIGH_SEVERITY_DISAGREEMENTS,
)

_LEGACY_TO_PRIMARY = {
    "authority_pass_legacy_fail": DISAGREEMENT_LEGACY_FALSE_FAIL,
    "authority_fail_legacy_pass": DISAGREEMENT_LEGACY_FALSE_PASS,
    "authority_unverified_legacy_pass": DISAGREEMENT_LEGACY_FALSE_PASS,
    "authority_unverified_legacy_fail": DISAGREEMENT_LEGACY_FALSE_FAIL,
    "legacy_untrusted": DISAGREEMENT_LEGACY_UNTRUSTED,
    "legacy_missing": DISAGREEMENT_LEGACY_UNTRUSTED,
    "not_comparable": DISAGREEMENT_CANONICAL_ARTIFACT_DIVERGENCE,
}


def classify_production_disagreement(
    *,
    authority_outcome: str,
    legacy_verdict: str | None,
    legacy_trusted: bool | None,
    legacy_missing: bool = False,
    explained: bool = True,
    truth_dimension_difference: bool = False,
    artifact_divergence: bool = False,
) -> dict[str, Any]:
    """Classify disagreement with a single deterministic primary label."""
    comparison = classify_legacy_comparison(
        authority_outcome=authority_outcome,
        legacy_verdict=legacy_verdict,
        legacy_trusted=legacy_trusted,
        legacy_missing=legacy_missing,
    )
    legacy_cls = str(comparison.get("classification") or "")
    disagreement = _LEGACY_TO_PRIMARY.get(legacy_cls, DISAGREEMENT_CANONICAL_ARTIFACT_DIVERGENCE)

    if artifact_divergence:
        disagreement = DISAGREEMENT_CANONICAL_ARTIFACT_DIVERGENCE
    elif truth_dimension_difference:
        disagreement = DISAGREEMENT_TRUTH_DIMENSION_DIFFERENCE
    elif legacy_cls in {"authority_pass_legacy_fail", "authority_fail_legacy_pass"} and not explained:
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
    "classify_legacy_comparison",
    "classify_production_disagreement",
]
