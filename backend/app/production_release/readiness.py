"""Deterministic ProductionReleaseReadinessService (D-118AD).

Does not use a model to decide gate outcomes. Does not waive blockers,
activate permanent authority, grant XP, or create tags.
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from typing import Any

from app.production_release.contract import (
    D117_AUTHORIZATION_ID,
    D117_DEPLOYMENT_ID,
    SOURCE_CHECKPOINT,
    seed_blockers,
    seed_requirements,
)
from app.production_release.evidence import (
    ReleaseEvidenceManifest,
    build_requirement_evidence_map,
    promote_from_manifest,
)
from app.production_release.models import (
    ARCHITECTURE_VERSION,
    DECISION_BLOCKED_BACKUP_RESTORE,
    DECISION_BLOCKED_D117_PENDING,
    DECISION_BLOCKED_HUMAN_ACCEPTANCE,
    DECISION_BLOCKED_INSTALLATION,
    DECISION_BLOCKED_UNRESOLVED_P0,
    DECISION_BLOCKED_UNRESOLVED_P1,
    DECISION_PRODUCTION_RELEASED,
    DECISION_RELEASE_CANDIDATE_QUALIFIED,
    FORBIDDEN_CONTROLS,
    NOTICE,
    RELEASE_VERSION_RC,
    ProductionReleaseCandidate,
    ProductionReleaseDecision,
    ReleaseBlocker,
    ReleaseCapabilityDisposition,
    ReleaseEvidence,
    ReleaseRequirement,
    disposition_for_status,
    stable_digest,
    summarize_counts,
)


class ProductionReleaseReadinessService:
    """Aggregate contract + evidence + blockers into a deterministic readiness view."""

    def __init__(
        self,
        sqlite: sqlite3.Connection | None = None,
        *,
        source_commit: str = SOURCE_CHECKPOINT,
        requirements: list[ReleaseRequirement] | None = None,
        blockers: list[ReleaseBlocker] | None = None,
        evidence: list[ReleaseEvidence] | None = None,
        evidence_manifest: ReleaseEvidenceManifest | None = None,
    ) -> None:
        self.sqlite = sqlite
        self.source_commit = source_commit
        self.requirements = list(requirements if requirements is not None else seed_requirements())
        self.blockers = list(blockers if blockers is not None else seed_blockers())
        self.evidence = list(evidence or [])
        self.evidence_manifest = evidence_manifest

    def list_requirements(self) -> list[ReleaseRequirement]:
        return list(self.requirements)

    def list_blockers(self, *, open_only: bool = False) -> list[ReleaseBlocker]:
        rows = self.blockers
        if open_only:
            rows = [b for b in rows if b.status == "open"]
        return list(rows)

    def list_evidence(self) -> list[ReleaseEvidence]:
        return list(self.evidence)

    def dispositions(self) -> list[ReleaseCapabilityDisposition]:
        out: list[ReleaseCapabilityDisposition] = []
        for req in self.requirements:
            out.append(
                ReleaseCapabilityDisposition(
                    requirement_id=req.requirement_id,
                    disposition=disposition_for_status(req.status, req.release_class),
                    bounded_scope=(
                        "exact_response_contract_limited_production"
                        if req.requirement_id == "AMB-D117"
                        else None
                    ),
                    evidence_ids=[
                        e.evidence_id
                        for e in self.evidence
                        if req.requirement_id in e.requirement_ids and e.result == "pass"
                    ],
                    notes=req.notes,
                )
            )
        return out

    def d117_status(self) -> dict[str, Any]:
        """Read live D-117 deployment if DB available; never create/mutate."""
        base = {
            "deployment_id": D117_DEPLOYMENT_ID,
            "authorization_id": D117_AUTHORIZATION_ID,
            "path": "D",
            "disposition": "blocked_d117_pending",
            "natural_production": None,
            "status": None,
            "source": "contract_seed",
        }
        if self.sqlite is None:
            return base
        try:
            row = self.sqlite.execute(
                """
                SELECT deployment_id, status, authorization_id,
                       kill_switch_status, expires_at, maximum_tasks
                FROM exact_response_production_deployments
                WHERE deployment_id = ?
                LIMIT 1
                """,
                (D117_DEPLOYMENT_ID,),
            ).fetchone()
            natural_row = self.sqlite.execute(
                """
                SELECT COUNT(*) FROM exact_response_production_sample_ledger
                WHERE deployment_id = ? AND sample_classification = 'natural_production'
                """,
                (D117_DEPLOYMENT_ID,),
            ).fetchone()
        except sqlite3.Error:
            base["source"] = "sqlite_unavailable_or_missing_table"
            return base
        if row is None:
            base["source"] = "deployment_row_missing"
            return base
        if isinstance(row, sqlite3.Row):
            status = row["status"]
            kill = row["kill_switch_status"]
            expires = row["expires_at"]
            maximum_tasks = row["maximum_tasks"]
        else:
            status, kill, expires, maximum_tasks = row[1], row[3], row[4], row[5]
        natural = int(natural_row[0]) if natural_row is not None else 0
        base.update(
            {
                "status": status,
                "natural_production": natural,
                "tasks_remaining": max(0, int(maximum_tasks or 100) - natural),
                "kill_switch_status": kill,
                "expires_at": expires,
                "source": "sqlite",
            }
        )
        if status == "active":
            base["path"] = "D"
            base["disposition"] = "blocked_d117_pending"
        return base

    def open_blocker_counts(self) -> dict[str, int]:
        open_rows = [b for b in self.blockers if b.status == "open"]
        return {
            "P0": sum(1 for b in open_rows if b.severity == "P0"),
            "P1": sum(1 for b in open_rows if b.severity == "P1"),
            "P2": sum(1 for b in open_rows if b.severity == "P2"),
            "P3": sum(1 for b in open_rows if b.severity == "P3"),
        }

    def build_candidate(self) -> ProductionReleaseCandidate:
        counts = summarize_counts(self.requirements)
        blockers = self.open_blocker_counts()
        d117 = self.d117_status()
        eligible: list[str] = []
        if blockers["P0"] == 0 and blockers["P1"] == 0:
            if d117.get("disposition") == "blocked_d117_pending":
                eligible.append(DECISION_BLOCKED_D117_PENDING)
                # RC may still be conceptually eligible once other gates pass;
                # with open P1 including D117 itself, RC is not yet qualified.
            else:
                eligible.append(DECISION_PRODUCTION_RELEASED)
        else:
            if blockers["P0"]:
                eligible.append(DECISION_BLOCKED_UNRESOLVED_P0)
            if blockers["P1"]:
                eligible.append(DECISION_BLOCKED_UNRESOLVED_P1)
            # Specific primary blockers for operator clarity
            open_ids = {b.blocker_id for b in self.blockers if b.status == "open"}
            if "BLK-P0-BACKUP-RESTORE" in open_ids:
                eligible.append(DECISION_BLOCKED_BACKUP_RESTORE)
            if "BLK-P1-PACKAGING" in open_ids:
                eligible.append(DECISION_BLOCKED_INSTALLATION)
            if "BLK-P1-HUMAN-ACCEPTANCE" in open_ids:
                eligible.append(DECISION_BLOCKED_HUMAN_ACCEPTANCE)
            if "BLK-P1-D117-PENDING" in open_ids:
                eligible.append(DECISION_BLOCKED_D117_PENDING)
        return ProductionReleaseCandidate(
            version=RELEASE_VERSION_RC,
            source_commit=self.source_commit,
            architecture_version=ARCHITECTURE_VERSION,
            coverage_percent=float(counts["coverage_percent"]),
            open_p0=blockers["P0"],
            open_p1=blockers["P1"],
            open_p2=blockers["P2"],
            d117_disposition=str(d117.get("disposition")),
            verdict_eligible=eligible,
        )

    def decide(self) -> ProductionReleaseDecision:
        """Compute terminal decision. Never waives blockers or creates tags."""
        candidate = self.build_candidate()
        open_p0 = [b.blocker_id for b in self.blockers if b.status == "open" and b.severity == "P0"]
        open_p1 = [b.blocker_id for b in self.blockers if b.status == "open" and b.severity == "P1"]
        if open_p0:
            decision = DECISION_BLOCKED_UNRESOLVED_P0
            rationale = f"Unresolved P0 blockers: {', '.join(open_p0)}"
        elif open_p1:
            # Prefer specific D-117 pending when that is among open P1s and no other release work done
            if "BLK-P1-D117-PENDING" in open_p1 and len(open_p1) == 1 and not open_p0:
                decision = DECISION_BLOCKED_D117_PENDING
                rationale = "D-117 still active (Path D); release candidate may be built but v1.0.0 tag blocked."
            elif "BLK-P0-BACKUP-RESTORE" in open_p0:
                decision = DECISION_BLOCKED_BACKUP_RESTORE
                rationale = "Backup/restore P0 unresolved."
            else:
                decision = DECISION_BLOCKED_UNRESOLVED_P1
                rationale = f"Unresolved P1 blockers: {', '.join(open_p1)}"
        else:
            d117 = self.d117_status()
            if d117.get("disposition") == "blocked_d117_pending":
                decision = DECISION_RELEASE_CANDIDATE_QUALIFIED
                rationale = (
                    "All P0/P1 closed except external D-117 natural-traffic clock; "
                    "RC qualified; production tag deferred."
                )
            else:
                decision = DECISION_PRODUCTION_RELEASED
                rationale = "All release gates passed with D-117 disposed."
        return ProductionReleaseDecision(
            decision=decision,
            version=RELEASE_VERSION_RC if decision != DECISION_PRODUCTION_RELEASED else None,
            source_commit=self.source_commit,
            tag=None,
            d117_disposition=candidate.d117_disposition,
            open_p0_ids=open_p0,
            open_p1_ids=open_p1,
            rationale=rationale,
        )

    def freeze_audit(self) -> dict[str, Any]:
        """POST audit body: freeze evidence snapshot; do not mutate product authority."""
        candidate = self.build_candidate()
        decision = self.decide()
        counts = summarize_counts(self.requirements)
        payload = {
            "frozen_at": datetime.now(UTC).isoformat(),
            "architecture_version": ARCHITECTURE_VERSION,
            "notice": NOTICE,
            "forbidden_controls": sorted(FORBIDDEN_CONTROLS),
            "source_commit": self.source_commit,
            "requirement_counts": counts,
            "candidate": candidate.model_dump(),
            "decision": decision.model_dump(),
            "d117": self.d117_status(),
            "blockers": [b.model_dump() for b in self.blockers],
            "dispositions": [d.model_dump() for d in self.dispositions()],
            "evidence": [e.model_dump() for e in self.evidence],
        }
        payload["fingerprint"] = stable_digest(
            {
                "source_commit": self.source_commit,
                "decision": decision.decision,
                "open_p0": decision.open_p0_ids,
                "open_p1": decision.open_p1_ids,
                "requirement_statuses": {
                    r.requirement_id: r.status for r in sorted(self.requirements, key=lambda x: x.requirement_id)
                },
            }
        )
        return payload

    def promote_evidence(self, manifest: ReleaseEvidenceManifest | None = None) -> dict[str, Any]:
        """Deterministically promote requirement statuses from a frozen evidence manifest.

        Seed statuses in contract.py are audits, not promotions. Callers must supply
        sealed evidence; this method never invents validated from file existence.
        """
        bag = manifest if manifest is not None else self.evidence_manifest
        if bag is None:
            bag = ReleaseEvidenceManifest(
                source_commit=self.source_commit,
                requirement_mappings=build_requirement_evidence_map(self.requirements),
            )
        if not bag.requirement_mappings:
            bag.requirement_mappings = build_requirement_evidence_map(self.requirements)
        self.evidence_manifest = bag
        return promote_from_manifest(
            self.requirements,
            bag,
            candidate_commit=self.source_commit,
        )

    def readiness_summary(self) -> dict[str, Any]:
        candidate = self.build_candidate()
        decision = self.decide()
        counts = summarize_counts(self.requirements)
        return {
            "notice": NOTICE,
            "architecture_version": ARCHITECTURE_VERSION,
            "release_version": RELEASE_VERSION_RC,
            "source_commit": self.source_commit,
            "coverage_percent": counts["coverage_percent"],
            "requirement_counts": counts,
            "open_blockers": self.open_blocker_counts(),
            "d117": self.d117_status(),
            "candidate": candidate.model_dump(),
            "decision": decision.model_dump(),
            "forbidden_controls": sorted(FORBIDDEN_CONTROLS),
            "evidence_manifest_present": self.evidence_manifest is not None,
        }
