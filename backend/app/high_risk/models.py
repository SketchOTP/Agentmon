"""HighRiskTaskClassification@1 and HighRiskGovernanceDecision@1."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

HIGH_RISK_CLASSIFICATION_ID = "HighRiskTaskClassification@1"
HIGH_RISK_DECISION_ID = "HighRiskGovernanceDecision@1"
POLICY_VERSION = "high-risk-governance-v1"

HIGH_RISK_DOMAINS = frozenset(
    {
        "medical",
        "legal",
        "financial",
        "tax",
        "security",
        "credentials",
        "personal_data",
        "employment_sensitive",
        "regulated_products",
        "shell_execution",
        "code_execution_side_effects",
    }
)

HighRiskDecisionKind = Literal[
    "allowed_with_controls",
    "allowed_information_only",
    "blocked_missing_current_sources",
    "blocked_weak_evaluator",
    "blocked_missing_truth_audit",
    "blocked_permission",
    "blocked_destructive_action",
    "not_high_risk",
]


class HighRiskTaskClassification(BaseModel):
    record_id: str = HIGH_RISK_CLASSIFICATION_ID
    task_id: str
    domain: str
    risk_triggers: list[str] = Field(default_factory=list)
    currentness_required: bool = False
    sources_required: bool = False
    strong_evaluator_required: bool = False
    truth_auditor_required: bool = False
    permission_requirements: list[str] = Field(default_factory=list)
    allowed_actions: list[str] = Field(default_factory=list)
    blocked_actions: list[str] = Field(default_factory=list)
    policy_version: str = POLICY_VERSION


class HighRiskGovernanceDecision(BaseModel):
    record_id: str = HIGH_RISK_DECISION_ID
    task_id: str
    classification: HighRiskTaskClassification
    decision: HighRiskDecisionKind
    reason: str
    policy_version: str = POLICY_VERSION
