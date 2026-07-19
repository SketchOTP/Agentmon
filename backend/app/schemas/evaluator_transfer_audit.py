"""API schemas for evaluator transfer validity audit (D-107)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

NOTICE = (
    "High holdout accuracy does not prove transfer reliability. "
    "No replacement authorization has been issued."
)


class EvaluatorTransferAuditRequest(BaseModel):
    request_id: str
    selection_run: str = "evalcand-2e8221434d3e7c75143f3a66"
    replay_id: str = "agireplay-2c860aeeff19f0334d8ed06e"
    authorization_id: str = "evalcauth-230e9694855d26e3af5d6b26"


class EvaluatorTransferAuditDetail(BaseModel):
    audit_id: str = ""
    request_id: str = ""
    holdout_run_id: str = ""
    replay_id: str = ""
    terminal_decision: str = ""
    pair_transfer_status: str = ""
    te_transfer_classification: str = ""
    ta_transfer_classification: str = ""
    representativeness: str = ""
    pece_trace_complete: bool = False
    pece_trace_completeness: bool = False
    input_parity_classification: str = ""
    transport_parity_classification: str = ""
    input_builder_parity: dict[str, Any] = Field(default_factory=dict)
    transport_parity: dict[str, Any] = Field(default_factory=dict)
    schema_parity: dict[str, Any] = Field(default_factory=dict)
    d105_holdout_performance: dict[str, Any] | None = None
    d106_transfer_behavior: dict[str, Any] | None = None
    holdout_taxonomy_coverage: dict[str, Any] | None = None
    transfer_taxonomy_coverage: dict[str, Any] | None = None
    pair_transfer: dict[str, Any] | None = None
    replacement_authorization: Any = None
    replacement_authorization_status: str = "none"
    notice: str = NOTICE
    created_at: str = ""


class EvaluatorTransferAuditListResponse(BaseModel):
    audits: list[EvaluatorTransferAuditDetail] = Field(default_factory=list)
    notice: str = NOTICE


class EvaluatorPairTransferStatusResponse(BaseModel):
    status_id: str = ""
    pair_selection_id: str = ""
    task_evaluator_candidate_id: str = ""
    truth_auditor_candidate_id: str = ""
    d105_holdout_run_id: str = ""
    d106_replay_id: str = ""
    transfer_audit_id: str = ""
    transfer_status: str = "not_audited"
    blocking_reason: str = ""
    authorization_eligible: bool = False
    replacement_authorization: Any = None
    notice: str = NOTICE
    created_at: str = ""
