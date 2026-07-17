"""Evaluator candidate discovery and Main Agent independence (D-105E/F/G/H).

Route aliases alone are not concrete model identity. Concrete identity is the
(resolved_model, resolved_provider) pair from RouterBot response metadata.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from typing import Any, Callable

MAIN_AGENT_ROUTE = "review"
MAIN_AGENT_PROVIDER = "codex"
MAIN_AGENT_IDENTITY = f"{MAIN_AGENT_ROUTE}/{MAIN_AGENT_PROVIDER}"

STUB_CANDIDATE_ID = "cand-local-stub"
STUB_RESOLVED_MODEL = "local-model"
STUB_RESOLVED_PROVIDER = "local"

INDEPENDENCE_INDEPENDENT = "independent_model"
INDEPENDENCE_SAME_PROVIDER = "same_provider_distinct_model"
INDEPENDENCE_SAME_UNDERLYING = "same_underlying_model"
INDEPENDENCE_UNVERIFIABLE = "identity_unverifiable"

STRUCTURED_OUTPUT_MODES = (
    "native_strict_schema",
    "forced_tool_call",
    "native_json_object_plus_validation",
    "prompt_json_plus_validation",
)


def _stable_digest(payload: object) -> str:
    encoded = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


@dataclass(frozen=True)
class EvaluatorCandidate:
    """One concretely identified evaluator candidate."""

    candidate_id: str
    requested_route_or_model: str
    concrete_resolved_model: str
    resolved_provider: str
    model_identity_source: str
    structured_output_mode: str
    context_capacity: int
    independence_class: str
    roles_tested: tuple[str, ...] = ("task_evaluator", "truth_auditor")
    is_stub: bool = False
    is_negative_control: bool = False
    eligible: bool = True
    exclusion_reason: str = ""
    estimated_calls: int = 0
    estimated_tokens: int = 0
    estimated_cost: float = 0.0

    @property
    def underlying_key(self) -> str:
        return f"{self.concrete_resolved_model}/{self.resolved_provider}"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class DiscoveryResult:
    routerbot_health: str
    routerbot_endpoint: str
    available_routes: list[str]
    available_models: list[dict[str, str]]
    main_agent_identity: dict[str, str]
    candidates: list[EvaluatorCandidate] = field(default_factory=list)
    catalog_fingerprint: str = ""
    blocked_reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "routerbot_health": self.routerbot_health,
            "routerbot_endpoint": self.routerbot_endpoint,
            "available_routes": self.available_routes,
            "available_models": self.available_models,
            "main_agent_identity": self.main_agent_identity,
            "candidates": [c.to_dict() for c in self.candidates],
            "catalog_fingerprint": self.catalog_fingerprint,
            "blocked_reason": self.blocked_reason,
        }


def classify_independence(
    *,
    resolved_model: str,
    resolved_provider: str,
    main_model: str = MAIN_AGENT_ROUTE,
    main_provider: str = MAIN_AGENT_PROVIDER,
) -> str:
    """Classify candidate independence from the Main Agent concrete identity."""
    model = (resolved_model or "").strip()
    provider = (resolved_provider or "").strip()
    if not model or not provider or provider in {"unknown", "unverifiable"}:
        return INDEPENDENCE_UNVERIFIABLE
    if model == main_model and provider == main_provider:
        return INDEPENDENCE_SAME_UNDERLYING
    if provider == main_provider and model != main_model:
        return INDEPENDENCE_SAME_PROVIDER
    return INDEPENDENCE_INDEPENDENT


def authorization_allowed(independence_class: str) -> bool:
    return independence_class in {INDEPENDENCE_INDEPENDENT, INDEPENDENCE_SAME_PROVIDER}


def local_stub_candidate() -> EvaluatorCandidate:
    return EvaluatorCandidate(
        candidate_id=STUB_CANDIDATE_ID,
        requested_route_or_model=STUB_RESOLVED_MODEL,
        concrete_resolved_model=STUB_RESOLVED_MODEL,
        resolved_provider=STUB_RESOLVED_PROVIDER,
        model_identity_source="provider_service.local_stub",
        structured_output_mode="prompt_json_plus_validation",
        context_capacity=8192,
        independence_class=classify_independence(
            resolved_model=STUB_RESOLVED_MODEL,
            resolved_provider=STUB_RESOLVED_PROVIDER,
        ),
        is_stub=True,
        is_negative_control=True,
        eligible=True,
    )


ProbeFn = Callable[[str], dict[str, Any]]


def probe_route_identity(runtime: Any, route: str) -> dict[str, Any]:
    """Probe one RouterBot route for concrete model/provider identity."""
    result = runtime.chat_completion(
        model=route,
        messages=[{"role": "user", "content": "Reply with exactly: ok"}],
        max_tokens=4,
        temperature=0.0,
        allow_fallback=False,
    )
    return {
        "requested_route": route,
        "resolved_model": str(result.resolved_model or ""),
        "resolved_provider": str(result.resolved_provider or ""),
        "fallback_used": bool(result.fallback_used),
        "latency_ms": float(result.latency_ms),
        "identity_source": "routerbot.response.model+routerbot.provider",
        "routerbot_meta": dict(result.routerbot_meta or {}),
    }


def discover_evaluator_candidates(
    runtime: Any,
    *,
    max_stronger: int = 3,
    include_stub: bool = True,
    probe_fn: ProbeFn | None = None,
    skip_live_probe: bool = False,
    preprobed: dict[str, dict[str, Any]] | None = None,
) -> DiscoveryResult:
    """Discover up to 3 stronger candidates + local stub negative control.

    Finalizes selection before screening. De-duplicates by underlying
    (resolved_model, resolved_provider). Excludes Main Agent same-underlying
    from the stronger set used for authorization (may still be listed as
    ineligible for auth).
    """
    try:
        runtime_info = runtime.discover_runtime()
        models = list(runtime_info.get("available_models") or [])
        routes = list(runtime_info.get("configured_route_names") or [])
        health = str(runtime_info.get("health_status") or "unknown")
        endpoint = str(runtime_info.get("base_url") or "")
    except Exception as exc:  # noqa: BLE001 — discovery must report blocker
        result = DiscoveryResult(
            routerbot_health="unavailable",
            routerbot_endpoint="",
            available_routes=[],
            available_models=[],
            main_agent_identity={
                "route": MAIN_AGENT_ROUTE,
                "provider": MAIN_AGENT_PROVIDER,
                "identity": MAIN_AGENT_IDENTITY,
            },
            blocked_reason=f"blocked_routerbot_unavailable:{exc}",
        )
        if include_stub:
            result.candidates = [local_stub_candidate()]
        return result

    main_agent = {
        "route": MAIN_AGENT_ROUTE,
        "provider": MAIN_AGENT_PROVIDER,
        "identity": MAIN_AGENT_IDENTITY,
    }
    result = DiscoveryResult(
        routerbot_health=health,
        routerbot_endpoint=endpoint,
        available_routes=routes,
        available_models=models,
        main_agent_identity=main_agent,
    )
    if health != "healthy":
        result.blocked_reason = "blocked_routerbot_unavailable"
        if include_stub:
            result.candidates = [local_stub_candidate()]
        return result

    candidates: list[EvaluatorCandidate] = []
    if include_stub:
        candidates.append(local_stub_candidate())

    # Prefer non-Main-Agent routes; probe for concrete provider identity.
    probe_order = [r for r in ("cheap", "research", "fallback", "routerbot-local") if r in {m["id"] for m in models} or r in routes]
    # Also consider any other available model ids not already listed.
    for m in models:
        mid = m.get("id") or ""
        if mid and mid not in probe_order and mid != MAIN_AGENT_ROUTE:
            probe_order.append(mid)

    seen_underlying: set[str] = set()
    if include_stub:
        seen_underlying.add(local_stub_candidate().underlying_key)

    stronger = 0
    probe = probe_fn or (lambda route: probe_route_identity(runtime, route))
    for route in probe_order:
        if stronger >= max_stronger:
            break
        if skip_live_probe and (preprobed is None or route not in preprobed):
            # Without a concrete probe, route alias alone is unverifiable.
            cand = EvaluatorCandidate(
                candidate_id=f"cand-{route}",
                requested_route_or_model=route,
                concrete_resolved_model="",
                resolved_provider="",
                model_identity_source="route_alias_only",
                structured_output_mode="native_json_object_plus_validation",
                context_capacity=8192,
                independence_class=INDEPENDENCE_UNVERIFIABLE,
                eligible=False,
                exclusion_reason="route_alias_insufficient_without_probe",
            )
            candidates.append(cand)
            continue
        try:
            identity = (preprobed or {}).get(route) or probe(route)
        except Exception as exc:  # noqa: BLE001
            candidates.append(
                EvaluatorCandidate(
                    candidate_id=f"cand-{route}",
                    requested_route_or_model=route,
                    concrete_resolved_model="",
                    resolved_provider="",
                    model_identity_source="probe_failed",
                    structured_output_mode="native_json_object_plus_validation",
                    context_capacity=8192,
                    independence_class=INDEPENDENCE_UNVERIFIABLE,
                    eligible=False,
                    exclusion_reason=f"probe_failed:{exc}",
                )
            )
            continue

        resolved_model = str(identity.get("resolved_model") or "")
        resolved_provider = str(identity.get("resolved_provider") or "")
        # Route alias alone (model==route, provider missing) is not concrete.
        if not resolved_model or not resolved_provider:
            candidates.append(
                EvaluatorCandidate(
                    candidate_id=f"cand-{route}",
                    requested_route_or_model=route,
                    concrete_resolved_model=resolved_model,
                    resolved_provider=resolved_provider,
                    model_identity_source=str(identity.get("identity_source") or "incomplete"),
                    structured_output_mode="native_json_object_plus_validation",
                    context_capacity=8192,
                    independence_class=INDEPENDENCE_UNVERIFIABLE,
                    eligible=False,
                    exclusion_reason="identity_missing",
                )
            )
            continue
        if identity.get("fallback_used"):
            candidates.append(
                EvaluatorCandidate(
                    candidate_id=f"cand-{route}",
                    requested_route_or_model=route,
                    concrete_resolved_model=resolved_model,
                    resolved_provider=resolved_provider,
                    model_identity_source=str(identity.get("identity_source") or ""),
                    structured_output_mode="native_json_object_plus_validation",
                    context_capacity=8192,
                    independence_class=classify_independence(
                        resolved_model=resolved_model, resolved_provider=resolved_provider
                    ),
                    eligible=False,
                    exclusion_reason="uncontrolled_fallback",
                )
            )
            continue

        indep = classify_independence(
            resolved_model=resolved_model, resolved_provider=resolved_provider
        )
        underlying = f"{resolved_model}/{resolved_provider}"
        if underlying in seen_underlying:
            candidates.append(
                EvaluatorCandidate(
                    candidate_id=f"cand-{route}-dup",
                    requested_route_or_model=route,
                    concrete_resolved_model=resolved_model,
                    resolved_provider=resolved_provider,
                    model_identity_source=str(identity.get("identity_source") or ""),
                    structured_output_mode="native_json_object_plus_validation",
                    context_capacity=8192,
                    independence_class=indep,
                    eligible=False,
                    exclusion_reason="duplicate_underlying_model",
                )
            )
            continue

        # Same underlying as Main Agent: comparison allowed, auth prohibited.
        eligible = indep != INDEPENDENCE_UNVERIFIABLE
        exclusion = ""
        if indep == INDEPENDENCE_SAME_UNDERLYING:
            # Still countable as a stronger comparison candidate, but auth blocked later.
            exclusion = "same_underlying_as_main_agent"
        if route == MAIN_AGENT_ROUTE and indep == INDEPENDENCE_SAME_UNDERLYING:
            # Prefer other distinct candidates for the 3 stronger slots.
            candidates.append(
                EvaluatorCandidate(
                    candidate_id=f"cand-{route}",
                    requested_route_or_model=route,
                    concrete_resolved_model=resolved_model,
                    resolved_provider=resolved_provider,
                    model_identity_source=str(identity.get("identity_source") or ""),
                    structured_output_mode="native_json_object_plus_validation",
                    context_capacity=32768,
                    independence_class=indep,
                    eligible=False,
                    exclusion_reason=exclusion or "main_agent_route",
                )
            )
            seen_underlying.add(underlying)
            continue

        seen_underlying.add(underlying)
        stronger += 1
        candidates.append(
            EvaluatorCandidate(
                candidate_id=f"cand-{route}-{resolved_provider}",
                requested_route_or_model=route,
                concrete_resolved_model=resolved_model,
                resolved_provider=resolved_provider,
                model_identity_source=str(
                    identity.get("identity_source") or "routerbot.response.model+routerbot.provider"
                ),
                structured_output_mode="prompt_json_plus_validation",
                context_capacity=32768,
                independence_class=indep,
                eligible=eligible,
                exclusion_reason=exclusion,
            )
        )

    result.candidates = candidates
    eligible_stronger = [c for c in candidates if c.eligible and not c.is_stub]
    if not eligible_stronger:
        result.blocked_reason = "blocked_no_distinct_evaluator_candidate"
    result.catalog_fingerprint = _stable_digest(
        [{"id": c.candidate_id, "underlying": c.underlying_key} for c in candidates]
    )
    return result


def freeze_candidate_manifest(
    candidates: list[EvaluatorCandidate],
    *,
    screening_cases: int,
    holdout_cases: int,
    repeat_count: int = 2,
) -> dict[str, Any]:
    """Freeze candidate manifest before scored screening (D-105J)."""
    frozen: list[dict[str, Any]] = []
    for cand in candidates:
        calls = screening_cases * 2 * repeat_count  # both roles
        if cand.eligible or cand.is_stub:
            est_calls = calls
        else:
            est_calls = 0
        row = cand.to_dict()
        row["estimated_calls"] = est_calls
        row["estimated_tokens"] = est_calls * 800
        row["estimated_cost"] = round(est_calls * 0.002, 6)
        row["roles_tested"] = list(cand.roles_tested)
        frozen.append(row)
    return {
        "schema_version": "d105.evaluator_candidate_manifest.v1",
        "frozen_before_screening": True,
        "main_agent_identity": MAIN_AGENT_IDENTITY,
        "screening_cases": screening_cases,
        "holdout_cases": holdout_cases,
        "repeat_count": repeat_count,
        "candidates": frozen,
        "manifest_fingerprint": _stable_digest(frozen),
    }
