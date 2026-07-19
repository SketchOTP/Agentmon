"""ReleaseRequirement@1 and related production-release models (D-118)."""

from __future__ import annotations

import hashlib
import json
from typing import Any, Literal

from pydantic import BaseModel, Field

ARCHITECTURE_VERSION = "agentmon-v1-production-release-v1"
CONTRACT_ID = "AgentMonV1ReleaseContract@1"
REQUIREMENT_RECORD_ID = "ReleaseRequirement@1"
EVIDENCE_RECORD_ID = "ReleaseEvidence@1"
BLOCKER_RECORD_ID = "ReleaseBlocker@1"
DISPOSITION_RECORD_ID = "ReleaseCapabilityDisposition@1"
CANDIDATE_RECORD_ID = "ProductionReleaseCandidate@1"
DECISION_RECORD_ID = "ProductionReleaseDecision@1"

RELEASE_VERSION_RC = "v1.0.0-rc.1"
RELEASE_VERSION_V1 = "v1.0.0"

ReleaseClass = Literal[
    "release_required_active",
    "release_required_bounded",
    "release_required_boundary",
    "governed_disabled_v1",
    "not_applicable_v1",
]

RequirementStatus = Literal[
    "unverified",
    "implemented_unvalidated",
    "validated",
    "partially_validated",
    "blocked",
    "not_applicable_proven",
]

DispositionKind = Literal[
    "release_active",
    "release_active_with_bounded_scope",
    "release_boundary_present_governed_disabled",
    "not_applicable_with_proof",
    "release_blocked",
]

BlockerSeverity = Literal["P0", "P1", "P2", "P3"]

DECISION_PRODUCTION_RELEASED = "AGENTMON_V1_PRODUCTION_RELEASED"
DECISION_RELEASE_CANDIDATE_QUALIFIED = "AGENTMON_V1_RELEASE_CANDIDATE_QUALIFIED"
DECISION_BLOCKED_D117_PENDING = "AGENTMON_V1_BLOCKED_D117_PENDING"
DECISION_BLOCKED_MASTER_BRIEF_GAP = "AGENTMON_V1_BLOCKED_MASTER_BRIEF_GAP"
DECISION_BLOCKED_INSTALLATION = "AGENTMON_V1_BLOCKED_INSTALLATION"
DECISION_BLOCKED_CROSS_PLATFORM = "AGENTMON_V1_BLOCKED_CROSS_PLATFORM"
DECISION_BLOCKED_BACKUP_RESTORE = "AGENTMON_V1_BLOCKED_BACKUP_RESTORE"
DECISION_BLOCKED_SECURITY = "AGENTMON_V1_BLOCKED_SECURITY"
DECISION_BLOCKED_PROVIDER = "AGENTMON_V1_BLOCKED_PROVIDER"
DECISION_BLOCKED_BRAIN_INTEGRITY = "AGENTMON_V1_BLOCKED_BRAIN_INTEGRITY"
DECISION_BLOCKED_RELIABILITY = "AGENTMON_V1_BLOCKED_RELIABILITY"
DECISION_BLOCKED_HUMAN_ACCEPTANCE = "AGENTMON_V1_BLOCKED_HUMAN_ACCEPTANCE"
DECISION_BLOCKED_RELEASE_ARTIFACT = "AGENTMON_V1_BLOCKED_RELEASE_ARTIFACT"
DECISION_BLOCKED_UNRESOLVED_P0 = "AGENTMON_V1_BLOCKED_UNRESOLVED_P0"
DECISION_BLOCKED_UNRESOLVED_P1 = "AGENTMON_V1_BLOCKED_UNRESOLVED_P1"

TERMINAL_DECISIONS = frozenset(
    {
        DECISION_PRODUCTION_RELEASED,
        DECISION_RELEASE_CANDIDATE_QUALIFIED,
        DECISION_BLOCKED_D117_PENDING,
        DECISION_BLOCKED_MASTER_BRIEF_GAP,
        DECISION_BLOCKED_INSTALLATION,
        DECISION_BLOCKED_CROSS_PLATFORM,
        DECISION_BLOCKED_BACKUP_RESTORE,
        DECISION_BLOCKED_SECURITY,
        DECISION_BLOCKED_PROVIDER,
        DECISION_BLOCKED_BRAIN_INTEGRITY,
        DECISION_BLOCKED_RELIABILITY,
        DECISION_BLOCKED_HUMAN_ACCEPTANCE,
        DECISION_BLOCKED_RELEASE_ARTIFACT,
        DECISION_BLOCKED_UNRESOLVED_P0,
        DECISION_BLOCKED_UNRESOLVED_P1,
    }
)

NOTICE = (
    "A green test suite alone does not qualify a production release. "
    "Production completion requires installability, ordinary lifecycle proof, "
    "recoverability, security, and non-builder acceptance."
)

FORBIDDEN_CONTROLS = frozenset(
    {
        "waive blocker",
        "mark validated",
        "ignore human gate",
        "ignore restore failure",
        "ignore D-117",
        "make authority permanent",
        "create release despite blocker",
    }
)


class ReleaseRequirement(BaseModel):
    """ReleaseRequirement@1 — one Master Brief obligation for v1 release."""

    record_id: str = REQUIREMENT_RECORD_ID
    requirement_id: str
    source_section: str
    title: str
    requirement_text: str
    release_class: ReleaseClass
    implementation_locations: list[str] = Field(default_factory=list)
    validation_evidence: list[str] = Field(default_factory=list)
    user_surface: list[str] = Field(default_factory=list)
    failure_behavior: str = "fail_closed"
    status: RequirementStatus = "unverified"
    severity_if_missing: BlockerSeverity = "P1"
    notes: str | None = None


class ReleaseEvidence(BaseModel):
    """ReleaseEvidence@1 — executable or human-observed proof."""

    record_id: str = EVIDENCE_RECORD_ID
    evidence_id: str
    requirement_ids: list[str]
    kind: Literal[
        "automated_test",
        "harness",
        "human_acceptance",
        "clean_install",
        "soak",
        "audit",
        "artifact_checksum",
        "runtime_observation",
    ]
    command_or_procedure: str
    result: Literal["pass", "fail", "blocked", "not_run", "inconclusive"]
    commit: str | None = None
    artifact_path: str | None = None
    notes: str | None = None


class ReleaseBlocker(BaseModel):
    """ReleaseBlocker@1 — classified release gap."""

    record_id: str = BLOCKER_RECORD_ID
    blocker_id: str
    severity: BlockerSeverity
    title: str
    requirement_ids: list[str] = Field(default_factory=list)
    status: Literal["open", "accepted_p2", "closed"] = "open"
    rationale: str
    evidence_paths: list[str] = Field(default_factory=list)


class ReleaseCapabilityDisposition(BaseModel):
    """ReleaseCapabilityDisposition@1 — explicit final disposition."""

    record_id: str = DISPOSITION_RECORD_ID
    requirement_id: str
    disposition: DispositionKind
    bounded_scope: str | None = None
    evidence_ids: list[str] = Field(default_factory=list)
    notes: str | None = None


class ProductionReleaseCandidate(BaseModel):
    """ProductionReleaseCandidate@1 — frozen readiness snapshot."""

    record_id: str = CANDIDATE_RECORD_ID
    version: str
    source_commit: str
    architecture_version: str = ARCHITECTURE_VERSION
    coverage_percent: float
    open_p0: int
    open_p1: int
    open_p2: int
    d117_disposition: str
    verdict_eligible: list[str] = Field(default_factory=list)
    notice: str = NOTICE


class ProductionReleaseDecision(BaseModel):
    """ProductionReleaseDecision@1 — terminal release decision."""

    record_id: str = DECISION_RECORD_ID
    decision: str
    version: str | None = None
    source_commit: str | None = None
    tag: str | None = None
    d117_disposition: str
    open_p0_ids: list[str] = Field(default_factory=list)
    open_p1_ids: list[str] = Field(default_factory=list)
    rationale: str
    notice: str = NOTICE


def stable_digest(payload: object) -> str:
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    ).hexdigest()


def disposition_for_status(status: RequirementStatus, release_class: ReleaseClass) -> DispositionKind:
    if release_class == "not_applicable_v1":
        return "not_applicable_with_proof" if status == "not_applicable_proven" else "release_blocked"
    if release_class == "governed_disabled_v1":
        return (
            "release_boundary_present_governed_disabled"
            if status in {"validated", "partially_validated", "implemented_unvalidated"}
            else "release_blocked"
        )
    if status == "validated":
        if release_class == "release_required_bounded":
            return "release_active_with_bounded_scope"
        return "release_active"
    if status == "not_applicable_proven":
        return "not_applicable_with_proof"
    return "release_blocked"


def summarize_counts(requirements: list[ReleaseRequirement]) -> dict[str, Any]:
    counts: dict[str, int] = {}
    for req in requirements:
        counts[req.status] = counts.get(req.status, 0) + 1
    total = len(requirements)
    validated = counts.get("validated", 0) + counts.get("not_applicable_proven", 0)
    return {
        "total": total,
        "by_status": counts,
        "coverage_percent": round((validated / total) * 100, 2) if total else 0.0,
    }
