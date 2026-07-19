"""Immutable domain badge definition registry (D-092)."""

from app.domain_badges.definitions import (
    CANONICAL_BADGE_DEFINITIONS,
    ensure_badge_definitions_seeded,
    get_badge_definition,
    list_active_badge_definitions,
)

__all__ = [
    "CANONICAL_BADGE_DEFINITIONS",
    "ensure_badge_definitions_seeded",
    "get_badge_definition",
    "list_active_badge_definitions",
]
