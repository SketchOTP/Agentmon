"""Move lifecycle proposal tests (D-056)."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from app.schemas.moves import MoveSkillUsage
from app.services.move_lifecycle_proposal_service import compute_move_lifecycle_proposal
from tests.conftest import complete_origin


def _usage(
    *,
    usage_count: int = 0,
    helped_count: int = 0,
    hurt_count: int = 0,
    irrelevant_count: int = 0,
    last_used_at: str | None = None,
) -> MoveSkillUsage:
    return MoveSkillUsage(
        usage_count=usage_count,
        helped_count=helped_count,
        hurt_count=hurt_count,
        irrelevant_count=irrelevant_count,
        last_used_at=last_used_at,
    )


def test_unproven_maps_to_keep_unproven() -> None:
    proposal = compute_move_lifecycle_proposal(_usage())
    assert proposal.label == "keep_unproven"
    assert "No battle usage" in proposal.reason


def test_testing_maps_to_continue_testing() -> None:
    proposal = compute_move_lifecycle_proposal(_usage(usage_count=2, helped_count=1))
    assert proposal.label == "continue_testing"
    assert "Only 2 uses" in proposal.reason
    assert "minimum evidence not met" in proposal.reason


def test_reliable_maps_to_candidate_for_promotion() -> None:
    proposal = compute_move_lifecycle_proposal(_usage(usage_count=7, helped_count=6))
    assert proposal.label == "candidate_for_promotion"
    assert "7 uses" in proposal.reason
    assert "6 helped" in proposal.reason
    assert "0 hurt" in proposal.reason


def test_needs_review_maps_to_needs_review() -> None:
    proposal = compute_move_lifecycle_proposal(
        _usage(
            usage_count=4,
            helped_count=1,
            irrelevant_count=3,
            last_used_at=datetime.now(UTC).isoformat(),
        )
    )
    assert proposal.label == "needs_review"
    assert "irrelevant" in proposal.reason.lower()


def test_harmful_maps_to_candidate_for_quarantine() -> None:
    proposal = compute_move_lifecycle_proposal(
        _usage(usage_count=3, helped_count=0, hurt_count=2)
    )
    assert proposal.label == "candidate_for_quarantine"
    assert "3 uses" in proposal.reason
    assert "2 hurt" in proposal.reason


def test_dormant_maps_to_candidate_for_archive() -> None:
    old = (datetime.now(UTC) - timedelta(days=45)).isoformat()
    proposal = compute_move_lifecycle_proposal(
        _usage(usage_count=3, helped_count=2, last_used_at=old),
        now=datetime.now(UTC),
    )
    assert proposal.label == "candidate_for_archive"
    assert "30 days" in proposal.reason


def test_proposal_service_does_not_mutate_skills_status(client: TestClient) -> None:
    complete_origin(client)
    create = client.post(
        "/api/moves",
        json={
            "name": "Proposal Probe",
            "purpose": "Probe lifecycle proposals.",
            "domain": "general",
            "procedure": "Step one",
        },
    )
    assert create.status_code == 201, create.text
    skill_id = create.json()["id"]
    client.patch(f"/api/moves/{skill_id}", json={"status": "probation"})

    sqlite: sqlite3.Connection = client.app.state.sqlite  # type: ignore[attr-defined]
    before = sqlite.execute(
        "SELECT status, trust_level FROM skills WHERE id = ?", (skill_id,)
    ).fetchone()
    assert before is not None

    response = client.get("/api/moves")
    assert response.status_code == 200
    skill = next(item for item in response.json()["skills"] if item["id"] == skill_id)
    assert skill["lifecycle_proposal"] == "keep_unproven"
    assert "lifecycle_proposal_reason" in skill

    after = sqlite.execute(
        "SELECT status, trust_level FROM skills WHERE id = ?", (skill_id,)
    ).fetchone()
    assert after is not None
    assert after["status"] == before["status"]
    assert after["trust_level"] == before["trust_level"]


def test_proposal_service_does_not_write_xp_ledger(client: TestClient) -> None:
    complete_origin(client)
    create = client.post(
        "/api/moves",
        json={
            "name": "XP Safe Proposal",
            "purpose": "Ensure proposals are read-only.",
            "domain": "general",
            "procedure": "noop",
        },
    )
    assert create.status_code == 201, create.text
    skill_id = create.json()["id"]
    client.patch(f"/api/moves/{skill_id}", json={"status": "probation"})

    sqlite: sqlite3.Connection = client.app.state.sqlite  # type: ignore[attr-defined]
    xp_before = sqlite.execute("SELECT COUNT(*) AS n FROM xp_ledger").fetchone()["n"]

    response = client.get("/api/moves")
    assert response.status_code == 200
    assert any(skill["id"] == skill_id for skill in response.json()["skills"])

    xp_after = sqlite.execute("SELECT COUNT(*) AS n FROM xp_ledger").fetchone()["n"]
    assert xp_after == xp_before


def test_proposal_service_does_not_change_evolution_stage(client: TestClient) -> None:
    complete_origin(client)
    create = client.post(
        "/api/moves",
        json={
            "name": "Evolution Safe",
            "purpose": "Ensure proposals skip evolution.",
            "domain": "general",
            "procedure": "noop",
        },
    )
    assert create.status_code == 201, create.text
    skill_id = create.json()["id"]
    client.patch(f"/api/moves/{skill_id}", json={"status": "probation"})

    sqlite: sqlite3.Connection = client.app.state.sqlite  # type: ignore[attr-defined]
    agent_id = sqlite.execute("SELECT id FROM agents ORDER BY created_at ASC LIMIT 1").fetchone()[
        "id"
    ]
    before = sqlite.execute(
        "SELECT evolution_stage FROM agents WHERE id = ?", (agent_id,)
    ).fetchone()
    assert before is not None

    response = client.get("/api/moves")
    assert response.status_code == 200
    assert any(skill["id"] == skill_id for skill in response.json()["skills"])

    after = sqlite.execute(
        "SELECT evolution_stage FROM agents WHERE id = ?", (agent_id,)
    ).fetchone()
    assert after is not None
    assert after["evolution_stage"] == before["evolution_stage"]
