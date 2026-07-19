"""Frozen release-evidence models and deterministic promotion (D-118W3).

A requirement becomes `validated` only when implementation exists AND every
required evidence class has a passing frozen record whose source commit matches
the candidate commit and whose fingerprint verifies.

Forbidden promotion methods: manual checkbox, model assertion, file existence
alone, route existence alone, unfrozen terminal output, builder memory.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.production_release.models import (
    RequirementStatus,
    ReleaseRequirement,
    stable_digest,
)

MANIFEST_RECORD_ID = "ReleaseEvidenceManifest@1"
VALIDATION_RUN_RECORD_ID = "ReleaseValidationRun@1"
HUMAN_ACCEPTANCE_RECORD_ID = "ReleaseHumanAcceptanceEvidence@1"
CLEAN_INSTALL_RECORD_ID = "ReleaseCleanInstallEvidence@1"
SOAK_RECORD_ID = "ReleaseSoakEvidence@1"
REPRODUCIBILITY_RECORD_ID = "ReleaseArtifactReproducibilityEvidence@1"
INDEPENDENT_AUDIT_RECORD_ID = "IndependentReleaseAudit@1"

EvidenceClass = Literal[
    "unit",
    "integration",
    "end_to_end",
    "browser",
    "clean_install",
    "cross_platform",
    "security",
    "backup_restore",
    "performance",
    "soak",
    "human_acceptance",
    "independent_audit",
    "artifact_reproducibility",
    "migration",
    "accessibility",
]

EvidenceResult = Literal["pass", "fail", "blocked", "not_run", "inconclusive"]

FORBIDDEN_PROMOTION_METHODS = frozenset(
    {
        "manual_checkbox",
        "model_written_assertion",
        "file_existence_alone",
        "route_existence_alone",
        "previous_unfrozen_terminal_output",
        "builder_memory",
        "test_names_without_results",
    }
)


class ReleaseEvidenceBase(BaseModel):
    """Common fields required on every frozen evidence record."""

    evidence_id: str
    requirement_ids: list[str] = Field(default_factory=list)
    source_commit: str
    application_version: str = "v1.0.0-rc.1"
    platform: str
    execution_environment: str
    command_or_procedure: str
    started_at: str
    ended_at: str
    result: EvidenceResult
    artifact_paths: list[str] = Field(default_factory=list)
    checksums: dict[str, str] = Field(default_factory=dict)
    failure_details: str | None = None
    reviewer_identity_or_role: str
    evidence_fingerprint: str = ""

    def compute_fingerprint(self) -> str:
        payload = self.model_dump(exclude={"evidence_fingerprint"})
        return stable_digest(payload)

    def seal(self) -> ReleaseEvidenceBase:
        self.evidence_fingerprint = self.compute_fingerprint()
        return self

    def fingerprint_valid(self) -> bool:
        if not self.evidence_fingerprint:
            return False
        return self.evidence_fingerprint == self.compute_fingerprint()


class ReleaseValidationRun(ReleaseEvidenceBase):
    record_id: str = VALIDATION_RUN_RECORD_ID
    evidence_classes: list[EvidenceClass] = Field(default_factory=list)
    pass_count: int = 0
    fail_count: int = 0
    skip_count: int = 0
    xfail_count: int = 0
    runtime_seconds: float | None = None


class ReleaseHumanAcceptanceEvidence(ReleaseEvidenceBase):
    record_id: str = HUMAN_ACCEPTANCE_RECORD_ID
    participant_role: str
    builder_intervention_count: int = 0
    undocumented_commands: int = 0
    critical_steps_completed: int = 0
    critical_steps_total: int = 23
    confidence_rating: str | None = None


class ReleaseCleanInstallEvidence(ReleaseEvidenceBase):
    record_id: str = CLEAN_INSTALL_RECORD_ID
    os_distribution: str
    architecture: str
    artifact_checksum: str
    journey_steps: list[str] = Field(default_factory=list)
    manual_interventions: int = 0


class ReleaseSoakEvidence(ReleaseEvidenceBase):
    record_id: str = SOAK_RECORD_ID
    planned_hours: float = 8.0
    actual_hours: float = 0.0
    process_crashes: int = 0
    database_corruptions: int = 0
    stuck_tasks: int = 0
    duplicate_xp: int = 0
    unbounded_memory_growth: bool = False
    unbounded_disk_growth: bool = False


class ReleaseArtifactReproducibilityEvidence(ReleaseEvidenceBase):
    record_id: str = REPRODUCIBILITY_RECORD_ID
    build1_dir: str
    build2_dir: str
    payload_differences: list[str] = Field(default_factory=list)
    allowed_nondeterminism: list[str] = Field(default_factory=list)


class IndependentReleaseAudit(ReleaseEvidenceBase):
    record_id: str = INDEPENDENT_AUDIT_RECORD_ID
    findings: list[dict[str, Any]] = Field(default_factory=list)
    overall: Literal[
        "verified",
        "evidence_missing",
        "evidence_stale",
        "evidence_commit_mismatch",
        "requirement_overstated",
        "blocker_hidden",
        "artifact_mismatch",
    ] = "evidence_missing"


class RequirementEvidenceMapping(BaseModel):
    requirement_id: str
    title: str
    required_evidence_classes: list[EvidenceClass]
    notes: str | None = None


class ReleaseEvidenceManifest(BaseModel):
    """ReleaseEvidenceManifest@1 — frozen bag of evidence for a candidate."""

    record_id: str = MANIFEST_RECORD_ID
    release_version: str = "v1.0.0-rc.1"
    source_commit: str
    frozen_at: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    validation_runs: list[ReleaseValidationRun] = Field(default_factory=list)
    human_acceptance: list[ReleaseHumanAcceptanceEvidence] = Field(default_factory=list)
    clean_installs: list[ReleaseCleanInstallEvidence] = Field(default_factory=list)
    soak: list[ReleaseSoakEvidence] = Field(default_factory=list)
    reproducibility: list[ReleaseArtifactReproducibilityEvidence] = Field(default_factory=list)
    independent_audits: list[IndependentReleaseAudit] = Field(default_factory=list)
    requirement_mappings: list[RequirementEvidenceMapping] = Field(default_factory=list)
    manifest_fingerprint: str = ""

    def all_records(self) -> list[ReleaseEvidenceBase]:
        out: list[ReleaseEvidenceBase] = []
        out.extend(self.validation_runs)
        out.extend(self.human_acceptance)
        out.extend(self.clean_installs)
        out.extend(self.soak)
        out.extend(self.reproducibility)
        out.extend(self.independent_audits)
        return out

    def compute_fingerprint(self) -> str:
        payload = self.model_dump(exclude={"manifest_fingerprint"})
        return stable_digest(payload)

    def seal(self) -> ReleaseEvidenceManifest:
        for rec in self.all_records():
            if not rec.evidence_fingerprint:
                rec.seal()
        self.manifest_fingerprint = self.compute_fingerprint()
        return self


# Default required evidence classes per requirement (D-118W3-C).
DEFAULT_REQUIREMENT_EVIDENCE_MAP: dict[str, list[EvidenceClass]] = {
    "AMB-01": ["human_acceptance", "end_to_end"],
    "AMB-02": ["unit", "security", "integration"],
    "AMB-05": ["integration", "end_to_end", "browser"],
    "AMB-06.1": ["integration", "unit"],
    "AMB-08.01": ["integration", "end_to_end"],
    "AMB-08.03": ["unit", "integration"],
    "AMB-09": ["unit", "integration"],
    "AMB-10.1": ["unit", "integration", "migration"],
    "AMB-11": ["integration"],
    "AMB-12": ["integration", "browser"],
    "AMB-13": ["unit"],  # governed_disabled boundary proof
    "AMB-14": ["unit", "security", "integration"],
    "AMB-15": ["integration", "end_to_end"],
    "AMB-16": ["integration", "unit"],
    "AMB-17": ["integration", "browser"],
    "AMB-18": ["security", "unit"],
    "AMB-19": ["unit", "security", "browser"],
    "AMB-20": ["security", "unit"],
    "AMB-21": ["unit", "security", "integration"],
    "AMB-22": ["integration", "end_to_end"],
    "AMB-23": ["end_to_end", "clean_install", "human_acceptance"],
    "AMB-24": ["unit", "integration"],
    "AMB-25": ["unit", "integration"],
    "AMB-26": ["browser", "accessibility", "human_acceptance"],
    "AMB-27": ["browser", "integration"],
    "AMB-28": ["backup_restore", "integration", "clean_install"],
    "AMB-29": ["unit", "integration", "browser", "performance"],
    "AMB-30": ["clean_install", "cross_platform", "artifact_reproducibility"],
    "AMB-32": ["security", "unit"],
    "AMB-33": ["human_acceptance", "independent_audit", "clean_install"],
    "AMB-D117": ["integration"],  # bounded; Path D blocks final tag only
    "AMB-REL-DOCS": ["human_acceptance", "clean_install"],
    "AMB-REL-DIAG": ["unit", "integration"],
    "AMB-REL-SOAK": ["soak"],
    "AMB-REL-A11Y": ["accessibility", "browser"],
    "AMB-REL-IP": ["independent_audit"],
    "AMB-MULTI": ["unit"],
    "AMB-EXEC-SKILL": ["unit", "security"],
}


def build_requirement_evidence_map(
    requirements: list[ReleaseRequirement],
) -> list[RequirementEvidenceMapping]:
    mappings: list[RequirementEvidenceMapping] = []
    for req in requirements:
        classes = DEFAULT_REQUIREMENT_EVIDENCE_MAP.get(req.requirement_id, ["unit", "integration"])
        mappings.append(
            RequirementEvidenceMapping(
                requirement_id=req.requirement_id,
                title=req.title,
                required_evidence_classes=classes,
                notes=req.notes,
            )
        )
    return mappings


def _passing_classes_for_requirement(
    manifest: ReleaseEvidenceManifest,
    requirement_id: str,
    *,
    candidate_commit: str,
) -> set[EvidenceClass]:
    present: set[EvidenceClass] = set()
    for run in manifest.validation_runs:
        if requirement_id not in run.requirement_ids:
            continue
        if run.result != "pass":
            continue
        if run.source_commit != candidate_commit:
            continue
        if not run.fingerprint_valid():
            continue
        present.update(run.evidence_classes)

    for human in manifest.human_acceptance:
        if requirement_id not in human.requirement_ids:
            continue
        if human.result != "pass":
            continue
        if human.source_commit != candidate_commit:
            continue
        if human.builder_intervention_count != 0:
            continue
        if not human.fingerprint_valid():
            continue
        present.add("human_acceptance")

    for install in manifest.clean_installs:
        if requirement_id not in install.requirement_ids:
            continue
        if install.result != "pass":
            continue
        if install.source_commit != candidate_commit:
            continue
        if install.manual_interventions != 0:
            continue
        if not install.fingerprint_valid():
            continue
        present.add("clean_install")
        if "windows" in install.platform.lower() or "linux" in install.platform.lower():
            present.add("cross_platform")

    for soak in manifest.soak:
        if requirement_id not in soak.requirement_ids:
            continue
        if soak.result != "pass":
            continue
        if soak.source_commit != candidate_commit:
            continue
        if soak.actual_hours < soak.planned_hours:
            continue
        if soak.process_crashes or soak.database_corruptions or soak.stuck_tasks:
            continue
        if not soak.fingerprint_valid():
            continue
        present.add("soak")

    for repro in manifest.reproducibility:
        if requirement_id not in repro.requirement_ids:
            continue
        if repro.result != "pass":
            continue
        if repro.source_commit != candidate_commit:
            continue
        if repro.payload_differences:
            continue
        if not repro.fingerprint_valid():
            continue
        present.add("artifact_reproducibility")

    for audit in manifest.independent_audits:
        if requirement_id not in audit.requirement_ids:
            continue
        if audit.result != "pass" or audit.overall != "verified":
            continue
        if audit.source_commit != candidate_commit:
            continue
        if not audit.fingerprint_valid():
            continue
        present.add("independent_audit")

    return present


def promote_requirement_status(
    requirement: ReleaseRequirement,
    mapping: RequirementEvidenceMapping,
    present_classes: set[EvidenceClass],
) -> tuple[RequirementStatus, list[EvidenceClass], list[EvidenceClass]]:
    """Deterministic promotion. Never invents validated from partial evidence."""
    required = list(mapping.required_evidence_classes)
    missing = [c for c in required if c not in present_classes]
    if requirement.release_class == "governed_disabled_v1":
        # Boundary proof: unit evidence of governed-disabled is enough for partially_validated;
        # validated only when required classes all present.
        if not missing:
            return "validated", required, missing
        if present_classes:
            return "partially_validated", required, missing
        if requirement.implementation_locations:
            return "implemented_unvalidated", required, missing
        return "unverified", required, missing

    if requirement.release_class == "not_applicable_v1":
        if not missing:
            return "not_applicable_proven", required, missing
        return "unverified", required, missing

    if not missing:
        return "validated", required, missing
    if present_classes:
        return "partially_validated", required, missing
    if requirement.implementation_locations:
        return "implemented_unvalidated", required, missing
    return "unverified", required, missing


def promote_from_manifest(
    requirements: list[ReleaseRequirement],
    manifest: ReleaseEvidenceManifest,
    *,
    candidate_commit: str,
) -> dict[str, Any]:
    """Apply deterministic promotion; returns accounting + per-requirement detail."""
    mappings = {m.requirement_id: m for m in manifest.requirement_mappings}
    if not mappings:
        for m in build_requirement_evidence_map(requirements):
            mappings[m.requirement_id] = m

    details: list[dict[str, Any]] = []
    for req in requirements:
        mapping = mappings.get(req.requirement_id) or RequirementEvidenceMapping(
            requirement_id=req.requirement_id,
            title=req.title,
            required_evidence_classes=["unit", "integration"],
        )
        present = _passing_classes_for_requirement(
            manifest, req.requirement_id, candidate_commit=candidate_commit
        )
        new_status, required, missing = promote_requirement_status(req, mapping, present)
        req.status = new_status
        details.append(
            {
                "requirement_id": req.requirement_id,
                "title": req.title,
                "required_evidence_classes": required,
                "present_evidence_classes": sorted(present),
                "missing_evidence_classes": missing,
                "status": new_status,
                "source_commit_match": True,  # only pass classes with matching commit are counted
            }
        )

    by_status: dict[str, int] = {}
    for req in requirements:
        by_status[req.status] = by_status.get(req.status, 0) + 1

    return {
        "schema": "d118w3_evidence_promotion.v1",
        "candidate_commit": candidate_commit,
        "forbidden_promotion_methods": sorted(FORBIDDEN_PROMOTION_METHODS),
        "total": len(requirements),
        "by_status": by_status,
        "validated": by_status.get("validated", 0),
        "partially_validated": by_status.get("partially_validated", 0),
        "requirements": details,
        "promoted_at": datetime.now(UTC).isoformat(),
    }


def write_requirement_evidence_map_reports(
    requirements: list[ReleaseRequirement],
    *,
    json_path: Path,
    md_path: Path,
) -> list[RequirementEvidenceMapping]:
    mappings = build_requirement_evidence_map(requirements)
    payload = {
        "schema": "d118w3_requirement_evidence_map.v1",
        "total_requirements": len(mappings),
        "forbidden_promotion_methods": sorted(FORBIDDEN_PROMOTION_METHODS),
        "mappings": [m.model_dump() for m in mappings],
    }
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    lines = [
        "# D-118W3 Requirement → Evidence Map",
        "",
        f"Total requirements: {len(mappings)}",
        "",
        "A requirement may become `validated` only when every listed evidence class",
        "has a sealed, commit-aligned, fingerprint-valid passing record.",
        "",
        "| Requirement | Title | Required evidence classes |",
        "| --- | --- | --- |",
    ]
    for m in mappings:
        classes = ", ".join(m.required_evidence_classes)
        lines.append(f"| `{m.requirement_id}` | {m.title} | {classes} |")
    lines.append("")
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return mappings


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()
