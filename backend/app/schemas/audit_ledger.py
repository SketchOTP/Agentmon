"""Audit ledger API models."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class AuditLedgerItem(BaseModel):
    event_kind: Literal["xp_ledger", "audit_log"]
    timestamp: str
    xp_id: str | None = None
    agent_id: str | None = None
    task_id: str | None = None
    event_type: str | None = None
    xp_delta: int | None = None
    reason: str | None = None
    audit_id: int | None = None
    actor: str | None = None
    action: str | None = None
    resource: str | None = None
    outcome: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class AuditLedgerResponse(BaseModel):
    items: list[AuditLedgerItem]
    total: int
