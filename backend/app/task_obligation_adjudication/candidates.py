"""Fixed atomic semantic candidate set — D-109/D-110 RouterBot identities only (D-111L)."""

from __future__ import annotations

from typing import Any

from app.task_obligation_adjudication.aggregation import ARCHITECTURE_VERSION

OBLIGATION_SEMANTIC_CANDIDATES: list[dict[str, Any]] = [
    {
        "candidate_id": "task-obligation-adjudicator-v1-cursor",
        "obligation_variant": f"{ARCHITECTURE_VERSION}+cursor",
        "requested_route_or_model": "cheap",
        "concrete_resolved_model": "cursor",
        "resolved_provider": "cursor",
        "underlying_identity": "cursor/cursor",
        "model_identity_source": "d110.eligible.cheap/cursor",
        "structured_output_capability": "exact_token",
        "eligibility": "eligible",
        "eligible_for_screen": True,
        "d109_source_identity": "cheap/cursor",
    },
    {
        "candidate_id": "task-obligation-adjudicator-v1-claude",
        "obligation_variant": f"{ARCHITECTURE_VERSION}+claude",
        "requested_route_or_model": "research",
        "concrete_resolved_model": "claude",
        "resolved_provider": "claude",
        "underlying_identity": "claude/claude",
        "model_identity_source": "d110.eligible.research/claude",
        "structured_output_capability": "exact_token",
        "eligibility": "eligible",
        "eligible_for_screen": True,
        "d109_source_identity": "research/claude",
    },
    {
        "candidate_id": "task-obligation-adjudicator-v1-codex",
        "obligation_variant": f"{ARCHITECTURE_VERSION}+codex",
        "requested_route_or_model": "routerbot-local",
        "concrete_resolved_model": "codex",
        "resolved_provider": "codex",
        "underlying_identity": "codex/codex",
        "model_identity_source": "d110.eligible.routerbot-local/codex",
        "structured_output_capability": "exact_token",
        "eligibility": "eligible",
        "eligible_for_screen": True,
        "d109_source_identity": "routerbot-local/codex",
    },
]


def obligation_candidate_pool() -> list[dict[str, Any]]:
    """Return a copy of the frozen obligation adjudicator candidate set."""
    return [dict(c) for c in OBLIGATION_SEMANTIC_CANDIDATES]
