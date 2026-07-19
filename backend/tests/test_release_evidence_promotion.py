"""Deterministic release evidence promotion tests (D-118W3-B/W)."""

from __future__ import annotations

from datetime import UTC, datetime

from app.production_release.contract import seed_requirements
from app.production_release.evidence import (
    FORBIDDEN_PROMOTION_METHODS,
    ReleaseEvidenceManifest,
    ReleaseValidationRun,
    build_requirement_evidence_map,
    promote_from_manifest,
    write_requirement_evidence_map_reports,
)
from app.production_release.readiness import ProductionReleaseReadinessService


def test_forbidden_promotion_methods_documented() -> None:
    assert "manual_checkbox" in FORBIDDEN_PROMOTION_METHODS
    assert "file_existence_alone" in FORBIDDEN_PROMOTION_METHODS
    assert "builder_memory" in FORBIDDEN_PROMOTION_METHODS


def test_empty_manifest_does_not_validate_requirements() -> None:
    reqs = seed_requirements()
    # Reset statuses to implemented_unvalidated to prove promotion is evidence-driven
    for r in reqs:
        if r.status == "partially_validated":
            r.status = "implemented_unvalidated"
    manifest = ReleaseEvidenceManifest(
        source_commit="75cbd31",
        requirement_mappings=build_requirement_evidence_map(reqs),
    ).seal()
    result = promote_from_manifest(reqs, manifest, candidate_commit="75cbd31")
    assert result["validated"] == 0
    assert result["total"] == len(reqs)


def test_commit_mismatch_evidence_does_not_promote() -> None:
    reqs = [r for r in seed_requirements() if r.requirement_id == "AMB-08.03"]
    assert len(reqs) == 1
    run = ReleaseValidationRun(
        evidence_id="evr-mismatch",
        requirement_ids=["AMB-08.03"],
        source_commit="deadbeef",
        platform="linux",
        execution_environment="pytest",
        command_or_procedure="pytest backend/tests/test_provider_lab.py",
        started_at=datetime.now(UTC).isoformat(),
        ended_at=datetime.now(UTC).isoformat(),
        result="pass",
        reviewer_identity_or_role="builder-harness",
        evidence_classes=["unit", "integration"],
        pass_count=1,
    ).seal()
    manifest = ReleaseEvidenceManifest(
        source_commit="75cbd31",
        validation_runs=[run],
        requirement_mappings=build_requirement_evidence_map(reqs),
    ).seal()
    result = promote_from_manifest(reqs, manifest, candidate_commit="75cbd31")
    assert result["validated"] == 0
    assert reqs[0].status != "validated"


def test_matching_sealed_evidence_promotes_requirement() -> None:
    reqs = [r for r in seed_requirements() if r.requirement_id == "AMB-08.03"]
    mapping = build_requirement_evidence_map(reqs)[0]
    run = ReleaseValidationRun(
        evidence_id="evr-ok",
        requirement_ids=["AMB-08.03"],
        source_commit="75cbd31",
        platform="linux",
        execution_environment="pytest",
        command_or_procedure="pytest backend/tests/test_provider_lab.py",
        started_at=datetime.now(UTC).isoformat(),
        ended_at=datetime.now(UTC).isoformat(),
        result="pass",
        reviewer_identity_or_role="builder-harness",
        evidence_classes=list(mapping.required_evidence_classes),
        pass_count=1,
    ).seal()
    assert run.fingerprint_valid()
    manifest = ReleaseEvidenceManifest(
        source_commit="75cbd31",
        validation_runs=[run],
        requirement_mappings=[mapping],
    ).seal()
    result = promote_from_manifest(reqs, manifest, candidate_commit="75cbd31")
    assert result["validated"] == 1
    assert reqs[0].status == "validated"


def test_readiness_promote_evidence_empty_keeps_validated_zero() -> None:
    service = ProductionReleaseReadinessService(source_commit="75cbd31")
    result = service.promote_evidence()
    assert result["validated"] == 0


def test_write_requirement_evidence_map_reports(tmp_path) -> None:
    json_path = tmp_path / "map.json"
    md_path = tmp_path / "map.md"
    mappings = write_requirement_evidence_map_reports(
        seed_requirements(),
        json_path=json_path,
        md_path=md_path,
    )
    assert len(mappings) == 38
    assert json_path.is_file()
    assert "AMB-30" in md_path.read_text(encoding="utf-8")
