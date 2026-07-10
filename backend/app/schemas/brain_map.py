"""Brain Map API models."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class BrainMapNode(BaseModel):
    id: str
    label: str
    display_name: str
    properties: dict[str, Any] = Field(default_factory=dict)


class BrainMapEdge(BaseModel):
    source: str
    target: str
    rel_type: str
    properties: dict[str, Any] = Field(default_factory=dict)


class BrainMapResponse(BaseModel):
    nodes: list[BrainMapNode] = Field(default_factory=list)
    edges: list[BrainMapEdge] = Field(default_factory=list)
