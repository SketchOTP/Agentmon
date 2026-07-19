"""Fixed hybrid semantic candidate set from D-109 eligible RouterBot identities (D-110F)."""

from __future__ import annotations

from typing import Any

from app.hybrid_task_evaluator.aggregation import HYBRID_ARCHITECTURE_VERSION

# D-109 screen-eligible identities only — do not broaden.
HYBRID_SEMANTIC_CANDIDATES: list[dict[str, Any]] = [
    {
        "candidate_id": "hybrid-te-v1-cursor",
        "hybrid_variant": f"{HYBRID_ARCHITECTURE_VERSION}+cursor",
        "requested_route_or_model": "cheap",
        "concrete_resolved_model": "cursor",
        "resolved_provider": "cursor",
        "underlying_identity": "cursor/cursor",
        "model_identity_source": "d109.eligible.cheap/cursor",
        "structured_output_capability": "prompt_json_plus_validation",
        "eligibility": "eligible",
        "eligible_for_screen": True,
        "d109_source_identity": "cheap/cursor",
    },
    {
        "candidate_id": "hybrid-te-v1-claude",
        "hybrid_variant": f"{HYBRID_ARCHITECTURE_VERSION}+claude",
        "requested_route_or_model": "research",
        "concrete_resolved_model": "claude",
        "resolved_provider": "claude",
        "underlying_identity": "claude/claude",
        "model_identity_source": "d109.eligible.research/claude",
        "structured_output_capability": "prompt_json_plus_validation",
        "eligibility": "eligible",
        "eligible_for_screen": True,
        "d109_source_identity": "research/claude",
    },
    {
        "candidate_id": "hybrid-te-v1-codex",
        "hybrid_variant": f"{HYBRID_ARCHITECTURE_VERSION}+codex",
        "requested_route_or_model": "routerbot-local",
        "concrete_resolved_model": "codex",
        "resolved_provider": "codex",
        "underlying_identity": "codex/codex",
        "model_identity_source": "d109.eligible.routerbot-local/codex",
        "structured_output_capability": "prompt_json_plus_validation",
        "eligibility": "eligible",
        "eligible_for_screen": True,
        "d109_source_identity": "routerbot-local/codex",
    },
]


def hybrid_candidate_pool() -> list[dict[str, Any]]:
    """Return a deep-ish copy of the frozen hybrid candidate set."""
    return [dict(c) for c in HYBRID_SEMANTIC_CANDIDATES]
