"""Remediation taxonomy registry (D-093)."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from app.remediation.taxonomy import formatting, simple_factual

_REGISTRY: dict[str, dict[str, Any]] = {
    formatting.CATEGORY_ID: formatting.CATEGORY_DEFINITION,
    simple_factual.CATEGORY_ID: simple_factual.CATEGORY_DEFINITION,
}


def get_category(category_id: str) -> dict[str, Any] | None:
    definition = _REGISTRY.get(category_id)
    return deepcopy(definition) if definition is not None else None


def list_categories() -> list[dict[str, Any]]:
    return [deepcopy(defn) for defn in _REGISTRY.values()]
