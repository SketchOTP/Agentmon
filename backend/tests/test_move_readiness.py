"""Move lifecycle readiness tests (D-055)."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from app.schemas.moves import MoveSkillUsage
from app.services.move_readiness_service import compute_move_readiness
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


def test_no_usage_returns_unproven() -> None:
    readiness = compute_move_readiness(_usage())
    assert readiness.label == "unproven"
    assert "No battle usage" in readiness.reason


def test_low_usage_returns_testing() -> None:
    readiness = compute_move_readiness(_usage(usage_count=2, helped_count=1))
    assert readiness.label == "testing"
    assert "2 uses" in readiness.reason
    assert "not enough evidence" in readiness.reason


def test_strong_helped_ratio_returns_reliable_after_threshold() -> None:
    below = compute_move_readiness(_usage(usage_count=4, helped_count=4))
    assert below.label == "testing"

    ready = compute_move_readiness(_usage(usage_count=8, helped_count=7))
    assert ready.label == "reliable"
    assert "8 uses" in ready.reason
    assert "7 helped" in ready.reason
    assert "0 hurt" in ready.reason


def test_high_hurt_count_returns_harmful() -> None:
    readiness = compute_move_readiness(_usage(usage_count=5, helped_count=1, hurt_count=2))
    assert readiness.label == "harmful"
    assert "hurt" in readiness.reason.lower()


def test_high_irrelevant_count_returns_needs_review() -> None:
    readiness = compute_move_readiness(
        _usage(
            usage_count=4,
            helped_count=1,
            irrelevant_count=3,
            last_used_at=datetime.now(UTC).isoformat(),
        )
    )
    assert readiness.label == "needs_review"
    assert "irrelevant" in readiness.reason.lower()


def test_dormant_when_last_use_is_old() -> None:
    old = (datetime.now(UTC) - timedelta(days=45)).isoformat()
    readiness = compute_move_readiness(
        _usage(usage_count=3, helped_count=2, last_used_at=old),
        now=datetime.now(UTC),
    )
    assert readiness.label == "dormant"
    assert "No recent usage" in readiness.reason


def test_readiness_is_pure_no_sqlite_writes() -> None:
    """Readiness helper must not touch the database."""
    before = compute_move_readiness.__module__
    compute_move_readiness(_usage(usage_count=10, helped_count=9))
    assert compute_move_readiness.__module__ == before


def test_moves_api_includes_readiness_without_mutating_skills(client: TestClient) -> None:
    complete_origin(client)
    create = client.post(
        "/api/moves",
        json={
            "name": "Readiness Probe",
            "purpose": "Probe readiness labels.",
            "domain": "general",
            "procedure": "Step one",
        },
    )
    assert create.status_code == 201, create.text
    skill_id = create.json()["id"]
    client.patch(f"/api/moves/{skill_id}", json={"status": "probation"})

    before = client.get("/api/moves")
    assert before.status_code == 200, before.text
    skill_before = next(item for item in before.json()["skills"] if item["id"] == skill_id)
    assert skill_before["readiness_label"] == "unproven"
    assert "readiness_reason" in skill_before

    sqlite: sqlite3.Connection = client.app.state.sqlite  # type: ignore[attr-defined]
    row = sqlite.execute(
        "SELECT status, trust_level FROM skills WHERE id = ?", (skill_id,)
    ).fetchone()
    assert row is not None
    status_after = row["status"]
    trust_after = row["trust_level"]

    after = client.get("/api/moves")
    assert after.status_code == 200
    skill_after = next(item for item in after.json()["skills"] if item["id"] == skill_id)
    assert skill_after["readiness_label"] == "unproven"

    row_after = sqlite.execute(
        "SELECT status, trust_level FROM skills WHERE id = ?", (skill_id,)
    ).fetchone()
    assert row_after is not None
    assert row_after["status"] == status_after
    assert row_after["trust_level"] == trust_after


def test_moves_api_readiness_does_not_write_xp_ledger(client: TestClient) -> None:
    complete_origin(client)
    create = client.post(
        "/api/moves",
        json={
            "name": "XP Safe",
            "purpose": "Ensure readiness is read-only.",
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
