"""Task Evaluator candidate discovery for reselection (D-109F)."""

from __future__ import annotations

from typing import Any

from app.evaluator_candidate.discovery import discover_evaluator_candidates
from app.task_evaluator_reselection.policy import (
    ELIGIBILITY_DUPLICATE,
    ELIGIBILITY_ELIGIBLE,
    ELIGIBILITY_FALLBACK,
    ELIGIBILITY_INELIGIBLE,
    ELIGIBILITY_PROBE_FAILED,
    ELIGIBILITY_ROUTE_ALIAS,
    ELIGIBILITY_SAME_AS_FAILED,
    ELIGIBILITY_SAME_UNDERLYING_MAIN,
    ELIGIBILITY_UNCONTROLLED_FALLBACK,
    ELIGIBILITY_UNVERIFIABLE,
    FAILED_TE_IDENTITY,
    MAX_DISCOVERED,
    MAX_SCREEN,
)


def _normalize_underlying(model: str, provider: str) -> str:
    return f"{(model or '').strip()}/{(provider or '').strip()}"


def _map_eligibility(
    *,
    underlying: str,
    failed_underlying: str,
    seen_underlying: set[str],
    exclusion_reason: str,
    eligible_flag: bool,
    fallback_used: bool = False,
) -> tuple[str, bool]:
    if underlying and underlying == failed_underlying:
        return ELIGIBILITY_SAME_AS_FAILED, False
    if underlying and underlying in seen_underlying:
        return ELIGIBILITY_DUPLICATE, False
    if fallback_used:
        return ELIGIBILITY_FALLBACK, False
    reason = exclusion_reason or ""
    if reason == "route_alias_insufficient_without_probe":
        return ELIGIBILITY_ROUTE_ALIAS, False
    if reason.startswith("probe_failed"):
        return ELIGIBILITY_PROBE_FAILED, False
    if reason == "identity_missing":
        return ELIGIBILITY_UNVERIFIABLE, False
    if reason == "uncontrolled_fallback":
        return ELIGIBILITY_UNCONTROLLED_FALLBACK, False
    if reason == "duplicate_underlying_model":
        return ELIGIBILITY_DUPLICATE, False
    if reason == "same_underlying_as_main_agent":
        return ELIGIBILITY_SAME_UNDERLYING_MAIN, False
    if not underlying or "/" not in underlying or underlying.endswith("/"):
        return ELIGIBILITY_UNVERIFIABLE, False
    if eligible_flag:
        return ELIGIBILITY_ELIGIBLE, True
    return ELIGIBILITY_INELIGIBLE, False


def discover_task_evaluator_candidates(
    runtime: Any,
    *,
    failed_underlying: str = FAILED_TE_IDENTITY,
    max_discovered: int = MAX_DISCOVERED,
    max_screen: int = MAX_SCREEN,
    skip_live_probe: bool = False,
    preprobed: dict[str, dict[str, Any]] | None = None,
    include_stub: bool = False,
) -> dict[str, Any]:
    """Discover RouterBot TE candidates with D-109E eligibility mapping."""
    discovery = discover_evaluator_candidates(
        runtime,
        max_stronger=max_discovered,
        include_stub=include_stub,
        skip_live_probe=skip_live_probe,
        preprobed=preprobed,
    )
    seen_underlying: set[str] = set()
    mapped: list[dict[str, Any]] = []
    for cand in discovery.candidates[:max_discovered]:
        model = str(cand.concrete_resolved_model or "")
        provider = str(cand.resolved_provider or "")
        underlying = _normalize_underlying(model, provider)
        eligibility, eligible = _map_eligibility(
            underlying=underlying,
            failed_underlying=failed_underlying,
            seen_underlying=seen_underlying,
            exclusion_reason=str(cand.exclusion_reason or ""),
            eligible_flag=bool(cand.eligible and not cand.is_stub),
        )
        if underlying and eligibility not in {
            ELIGIBILITY_DUPLICATE,
            ELIGIBILITY_SAME_AS_FAILED,
        }:
            seen_underlying.add(underlying)
        mapped.append(
            {
                "candidate_id": cand.candidate_id,
                "requested_route_or_model": cand.requested_route_or_model,
                "concrete_resolved_model": model,
                "resolved_provider": provider,
                "underlying_identity": underlying or None,
                "model_identity_source": cand.model_identity_source,
                "route_stability": "stable" if eligibility != ELIGIBILITY_FALLBACK else "fallback",
                "structured_output_capability": cand.structured_output_mode,
                "context_capability": int(cand.context_capacity),
                "availability": "available" if eligible else "listed_ineligible",
                "eligibility": eligibility,
                "eligibility_reason": eligibility,
                "eligible_for_screen": eligible,
                "is_stub": cand.is_stub,
                "independence_class": cand.independence_class,
            }
        )

    eligible_for_screen = [c for c in mapped if c.get("eligible_for_screen")][:max_screen]
    return {
        "routerbot_health": discovery.routerbot_health,
        "routerbot_endpoint": discovery.routerbot_endpoint,
        "blocked_reason": discovery.blocked_reason,
        "catalog_fingerprint": discovery.catalog_fingerprint,
        "candidates": mapped,
        "eligible_for_screen": eligible_for_screen,
        "eligible_count": len(eligible_for_screen),
        "discovered_count": len(mapped),
        "max_discovered": max_discovered,
        "max_screen": max_screen,
        "failed_underlying_excluded": failed_underlying,
    }
