"""D-118 production release readiness unit tests."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.config import AppConfig
from app.main import create_app
from app.production_release.contract import seed_blockers, seed_requirements
from app.production_release.models import (
    DECISION_BLOCKED_UNRESOLVED_P1,
    FORBIDDEN_CONTROLS,
    disposition_for_status,
)
from app.production_release.readiness import ProductionReleaseReadinessService


def test_seed_requirements_cover_master_brief_domains() -> None:
    reqs = seed_requirements()
    ids = {r.requirement_id for r in reqs}
    assert "AMB-28" in ids  # backup/restore
    assert "AMB-D117" in ids
    assert "AMB-26" in ids
    assert len(reqs) >= 30


def test_disposition_never_validated_from_unverified() -> None:
    assert disposition_for_status("unverified", "release_required_active") == "release_blocked"
    assert disposition_for_status("validated", "release_required_active") == "release_active"


def test_open_p0_blocks_production_release() -> None:
    service = ProductionReleaseReadinessService()
    decision = service.decide()
    # Backup P0 closed; remaining open P1s still block production release.
    assert decision.decision == DECISION_BLOCKED_UNRESOLVED_P1
    assert decision.tag is None
    assert decision.open_p0_ids == []
    assert "BLK-P1-HUMAN-ACCEPTANCE" in decision.open_p1_ids or "BLK-P1-SOAK" in decision.open_p1_ids
    assert "BLK-P1-D117-PENDING" in decision.open_p1_ids
    assert "BLK-P1-DASHBOARD-PLACEHOLDERS" not in decision.open_p1_ids
    assert "BLK-P1-HIGH-RISK" not in decision.open_p1_ids


def test_forbidden_controls_documented() -> None:
    assert "waive blocker" in FORBIDDEN_CONTROLS
    assert "make authority permanent" in FORBIDDEN_CONTROLS


def test_freeze_audit_is_deterministic_fingerprint() -> None:
    service = ProductionReleaseReadinessService()
    a = service.freeze_audit()
    b = service.freeze_audit()
    assert a["fingerprint"] == b["fingerprint"]
    assert a["decision"]["decision"] == DECISION_BLOCKED_UNRESOLVED_P1


def test_api_production_release_readiness(tmp_path) -> None:
    config = AppConfig(data_dir=tmp_path / "data")
    app = create_app(config)
    client = TestClient(app)
    r = client.get("/api/agent/production-release-readiness")
    assert r.status_code == 200
    body = r.json()
    assert "green test suite alone does not qualify" in body["notice"].lower()
    assert body["open_blockers"]["P1"] >= 1
    assert body["decision"]["decision"] == DECISION_BLOCKED_UNRESOLVED_P1

    blockers = client.get("/api/agent/production-release-blockers?open_only=true")
    assert blockers.status_code == 200
    assert blockers.json()["count"] >= 1

    audit = client.post("/api/agent/production-release-audits")
    assert audit.status_code == 200
    assert "fingerprint" in audit.json()["audit"]


def test_seed_blockers_include_d117_path_d() -> None:
    ids = {b.blocker_id for b in seed_blockers()}
    assert "BLK-P1-D117-PENDING" in ids
    closed = {b.blocker_id for b in seed_blockers() if b.status == "closed"}
    assert "BLK-P0-BACKUP-RESTORE" in closed
