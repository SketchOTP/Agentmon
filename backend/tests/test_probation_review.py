"""Probation trial loop and autonomous promotion tests (D-061)."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime

from fastapi.testclient import TestClient

from app.schemas.moves import MoveSkillUsage
from app.services.autonomous_move_selector_service import select_moves_autonomously
from app.services.move_recommendation_service import _skill
from tests.conftest import complete_origin
from tests.test_skillsmith_proposal import _agent_row, _xp_ledger_count


def _create_probation_skill(client: TestClient, name: str = "Probation Probe") -> str:
    complete_origin(client)
    create = client.post(
        "/api/moves",
        json={
            "name": name,
            "purpose": "Probe probation trial governance.",
            "domain": "coding",
            "procedure": "1. Debug step\n2. Verify fix",
        },
    )
    assert create.status_code == 201, create.text
    skill_id = create.json()["id"]
    promote = client.patch(f"/api/moves/{skill_id}", json={"status": "probation"})
    assert promote.status_code == 200, promote.text
    return skill_id


def _probation_review(client: TestClient) -> dict:
    response = client.post("/api/moves/probation/review")
    assert response.status_code == 200, response.text
    return response.json()


def _seed_probation_usage(
    sqlite: sqlite3.Connection,
    skill_id: str,
    *,
    usage_count: int,
    helped_count: int,
    hurt_count: int = 0,
    irrelevant_count: int = 0,
    hallucination_on_index: int | None = None,
) -> None:
    for index in range(usage_count):
        task_id = f"task-prob-{skill_id}-{index}"
        sqlite.execute(
            """
            INSERT OR IGNORE INTO tasks (
                id, user_prompt, status, domain, started_at, task_type, difficulty
            ) VALUES (?, 'probe', 'completed', 'coding', ?, 'battle', 'normal')
            """,
            (task_id, datetime.now(UTC).isoformat()),
        )
        helped = 1 if index < helped_count else 0
        hurt = 0
        irrelevant = 0
        if index >= helped_count and index < helped_count + hurt_count:
            hurt = 1
        elif index >= helped_count + hurt_count:
            irrelevant = 1
        notes = ""
        if hallucination_on_index is not None and index == hallucination_on_index:
            notes = json.dumps(
                {"outcome_notes": "Truth audit flagged hallucination after skill application."},
                separators=(",", ":"),
            )
        sqlite.execute(
            """
            INSERT INTO skill_usage (
                id, skill_id, task_id, selected, applied, helped, hurt, irrelevant,
                score_after, evaluator_notes, created_at
            ) VALUES (?, ?, ?, 1, 1, ?, ?, ?, 85.0, ?, ?)
            """,
            (
                f"usage-prob-{skill_id}-{index}",
                skill_id,
                task_id,
                helped,
                hurt,
                irrelevant,
                notes,
                datetime.now(UTC).isoformat(),
            ),
        )
    sqlite.commit()


def test_probation_with_enough_helped_evidence_becomes_active(client: TestClient) -> None:
    skill_id = _create_probation_skill(client)
    sqlite = client.app.state.sqlite
    _seed_probation_usage(sqlite, skill_id, usage_count=6, helped_count=6)

    payload = _probation_review(client)
    assert payload["promoted_to_active"] >= 1
    row = sqlite.execute("SELECT status FROM skills WHERE id = ?", (skill_id,)).fetchone()
    assert row["status"] == "active"
    decision = next(d for d in payload["decisions"] if d["skill_id"] == skill_id)
    assert decision["librarian_decision"] == "promote_to_active"


def test_probation_with_insufficient_evidence_remains_probation(client: TestClient) -> None:
    skill_id = _create_probation_skill(client, name="Low Evidence Move")
    sqlite = client.app.state.sqlite
    _seed_probation_usage(sqlite, skill_id, usage_count=2, helped_count=2)

    payload = _probation_review(client)
    row = sqlite.execute("SELECT status FROM skills WHERE id = ?", (skill_id,)).fetchone()
    assert row["status"] == "probation"
    decision = next(d for d in payload["decisions"] if d["skill_id"] == skill_id)
    assert decision["librarian_decision"] == "continue_probation"


def test_probation_with_hurt_outcomes_becomes_rejected(client: TestClient) -> None:
    skill_id = _create_probation_skill(client, name="Hurt Move")
    sqlite = client.app.state.sqlite
    _seed_probation_usage(sqlite, skill_id, usage_count=4, helped_count=1, hurt_count=1)

    _probation_review(client)
    row = sqlite.execute("SELECT status FROM skills WHERE id = ?", (skill_id,)).fetchone()
    assert row["status"] == "rejected"


def test_probation_with_repeated_hurt_quarantined(client: TestClient) -> None:
    skill_id = _create_probation_skill(client, name="Quarantine Move")
    sqlite = client.app.state.sqlite
    _seed_probation_usage(sqlite, skill_id, usage_count=4, helped_count=0, hurt_count=3)

    payload = _probation_review(client)
    row = sqlite.execute("SELECT status FROM skills WHERE id = ?", (skill_id,)).fetchone()
    assert row["status"] == "rejected"
    decision = next(d for d in payload["decisions"] if d["skill_id"] == skill_id)
    assert decision["librarian_decision"] == "quarantine_from_probation"


def test_hallucination_associated_probation_cannot_become_active(client: TestClient) -> None:
    skill_id = _create_probation_skill(client, name="Hallucination Move")
    sqlite = client.app.state.sqlite
    _seed_probation_usage(
        sqlite,
        skill_id,
        usage_count=6,
        helped_count=6,
        hallucination_on_index=0,
    )

    _probation_review(client)
    row = sqlite.execute("SELECT status FROM skills WHERE id = ?", (skill_id,)).fetchone()
    assert row["status"] == "rejected"


def test_probation_promotion_writes_audit_log(client: TestClient) -> None:
    skill_id = _create_probation_skill(client, name="Audit Promotion Move")
    sqlite = client.app.state.sqlite
    _seed_probation_usage(sqlite, skill_id, usage_count=6, helped_count=6)
    before = sqlite.execute("SELECT COUNT(*) AS n FROM audit_log").fetchone()["n"]

    _probation_review(client)
    after = sqlite.execute("SELECT COUNT(*) AS n FROM audit_log").fetchone()["n"]
    assert after > before
    row = sqlite.execute(
        """
        SELECT * FROM audit_log
        WHERE action = 'probation_review_evaluate' AND resource = ?
        ORDER BY id DESC LIMIT 1
        """,
        (f"skill:{skill_id}",),
    ).fetchone()
    assert row is not None
    assert row["actor"] == "librarian_probation_review"


def test_probation_review_writes_no_xp_ledger_rows(client: TestClient) -> None:
    skill_id = _create_probation_skill(client, name="No XP Move")
    sqlite = client.app.state.sqlite
    _seed_probation_usage(sqlite, skill_id, usage_count=6, helped_count=6)
    before = _xp_ledger_count(sqlite)

    _probation_review(client)
    assert _xp_ledger_count(sqlite) == before


def test_probation_review_does_not_change_level_evolution_avatar(client: TestClient) -> None:
    skill_id = _create_probation_skill(client, name="Stable Agent Move")
    sqlite = client.app.state.sqlite
    agent_before = _agent_row(sqlite)
    genomes_before = sqlite.execute("SELECT COUNT(*) AS n FROM avatar_genomes").fetchone()["n"]
    _seed_probation_usage(sqlite, skill_id, usage_count=6, helped_count=6)

    _probation_review(client)
    agent_after = _agent_row(sqlite)
    genomes_after = sqlite.execute("SELECT COUNT(*) AS n FROM avatar_genomes").fetchone()["n"]

    assert int(agent_after["level"]) == int(agent_before["level"])
    assert str(agent_after["evolution_stage"]) == str(agent_before["evolution_stage"])
    assert genomes_after == genomes_before


def test_no_probation_move_becomes_mastered(client: TestClient) -> None:
    skill_id = _create_probation_skill(client, name="Not Mastered Move")
    sqlite = client.app.state.sqlite
    _seed_probation_usage(sqlite, skill_id, usage_count=6, helped_count=6)

    _probation_review(client)
    row = sqlite.execute("SELECT status FROM skills WHERE id = ?", (skill_id,)).fetchone()
    assert row["status"] != "mastered"


def test_autonomous_selector_uses_probation_only_with_strong_relevance() -> None:
    probation = _skill(
        skill_id="probation-strong",
        name="Debug failing pytest traceback",
        purpose="Reusable debugging procedure for pytest traceback failures.",
        domain="coding",
        status="probation",
    )
    selection = select_moves_autonomously(
        prompt="debug pytest traceback failure",
        task_type="battle",
        task_domain="coding",
        moves=[probation],
        slot_capacity=4,
    )
    assert selection.selected_skill_ids == ["probation-strong"]

    weak = select_moves_autonomously(
        prompt="what is the capital of france",
        task_type="battle",
        task_domain="general",
        moves=[probation],
        slot_capacity=4,
    )
    assert weak.selected_skill_ids == []


def test_autonomous_selector_prefers_active_over_probation() -> None:
    active = _skill(
        skill_id="active-debug",
        name="Debug failing pytest traceback",
        purpose="Reusable debugging procedure for pytest traceback failures.",
        domain="coding",
        status="active",
        usage=MoveSkillUsage(usage_count=5, helped_count=5),
    )
    probation = _skill(
        skill_id="probation-debug",
        name="Debug failing pytest traceback",
        purpose="Reusable debugging procedure for pytest traceback failures.",
        domain="coding",
        status="probation",
    )
    selection = select_moves_autonomously(
        prompt="debug pytest traceback failure",
        task_type="battle",
        task_domain="coding",
        moves=[probation, active],
        slot_capacity=1,
    )
    assert selection.selected_skill_ids == ["active-debug"]


def test_autonomous_selector_excludes_rejected_probation_moves() -> None:
    rejected = _skill(
        skill_id="rejected-probation",
        name="Debug failing pytest traceback",
        purpose="Reusable debugging procedure.",
        domain="coding",
        status="rejected",
    )
    selection = select_moves_autonomously(
        prompt="debug pytest traceback",
        task_type="battle",
        task_domain="coding",
        moves=[rejected],
        slot_capacity=4,
    )
    assert selection.selected_skill_ids == []


def test_autonomous_selector_excludes_hurt_probation_telemetry() -> None:
    hurt_probation = _skill(
        skill_id="hurt-probation",
        name="Debug failing pytest traceback",
        purpose="Reusable debugging procedure.",
        domain="coding",
        status="probation",
        usage=MoveSkillUsage(hurt_count=1, usage_count=3),
    )
    selection = select_moves_autonomously(
        prompt="debug pytest traceback failure",
        task_type="battle",
        task_domain="coding",
        moves=[hurt_probation],
        slot_capacity=4,
    )
    assert selection.selected_skill_ids == []


def test_list_moves_includes_probation_trial_fields(client: TestClient) -> None:
    skill_id = _create_probation_skill(client, name="Trial Visibility Move")
    sqlite = client.app.state.sqlite
    _seed_probation_usage(sqlite, skill_id, usage_count=3, helped_count=2)

    response = client.get("/api/moves")
    assert response.status_code == 200, response.text
    skill = next(s for s in response.json()["skills"] if s["id"] == skill_id)
    trial = skill["probation_trial"]
    assert trial["trial_evidence_count"] == 3
    assert trial["trial_status"] == "collecting_evidence"
    assert len(trial["evidence_task_ids"]) == 3
