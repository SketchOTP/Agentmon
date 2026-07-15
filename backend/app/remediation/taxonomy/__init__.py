"""Remediation taxonomy registry (D-093, D-096)."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from app.remediation.taxonomy import formatting, simple_factual

_REGISTRY: dict[str, dict[str, Any]] = {
    formatting.CATEGORY_ID: formatting.CATEGORY_DEFINITION,
    simple_factual.CATEGORY_ID: simple_factual.CATEGORY_DEFINITION,
}

_ADAPTIVE_REGISTRY: dict[str, dict[str, Any]] = {
    formatting.CATEGORY_ID: formatting.ADAPTIVE_CATEGORY_DEFINITION,
    simple_factual.CATEGORY_ID: simple_factual.ADAPTIVE_CATEGORY_DEFINITION,
}


def get_category(category_id: str, *, adaptive: bool = False) -> dict[str, Any] | None:
    registry = _ADAPTIVE_REGISTRY if adaptive else _REGISTRY
    definition = registry.get(category_id)
    return deepcopy(definition) if definition is not None else None


def list_categories(*, adaptive: bool = False) -> list[dict[str, Any]]:
    registry = _ADAPTIVE_REGISTRY if adaptive else _REGISTRY
    return [deepcopy(defn) for defn in registry.values()]


def list_templates_for_wave(category_id: str, wave: str, *, adaptive: bool = True) -> list[dict[str, Any]]:
    if category_id == formatting.CATEGORY_ID:
        return formatting.list_adaptive_templates(wave=wave) if adaptive else formatting.list_variant_templates(wave=wave)
    if category_id == simple_factual.CATEGORY_ID:
        return simple_factual.list_adaptive_templates(wave=wave) if adaptive else simple_factual.list_variant_templates(wave=wave)
    return []
