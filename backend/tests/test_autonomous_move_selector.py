"""Autonomous move selection tests (D-058)."""

from __future__ import annotations

import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.schemas.moves import MoveSkillUsage
from app.services.autonomous_move_selector_service import select_moves_autonomously
from app.services.move_recommendation_service import _skill
from app.services.skill_usage_service import parse_usage_evaluator_notes
from tests.conftest import complete_origin
from tests.test_skill_usage_telemetry import (
    _agent_growth_row,
    _create_active_skill,
)


def _create_skill_with_name(
    client: TestClient,
    *,
    name: str,
    purpose: str,
    domain: str = "general",
    procedure: str = "1. Follow steps\n2. Answer clearly",
    status: str = "probation",
) -> str:
    create = client.post(
        "/api/moves",
        json={
            "name": name,
            "purpose": purpose,
            "domain": domain,
            "procedure": procedure,
        },
    )
    assert create.status_code == 201, create.text
    skill_id = create.json()["id"]
    if status != "candidate":
        promote = client.patch(f"/api/moves/{skill_id}", json={"status": status})
        assert promote.status_code == 200, promote.text
    return skill_id


def _skill_status(sqlite: sqlite3.Connection, skill_id: str) -> sqlite3.Row:
    return sqlite.execute(
        "SELECT status, trust_level FROM skills WHERE id = ?", (skill_id,)
    ).fetchone()


def test_autonomous_selector_picks_relevant_move() -> None:
    skills = [
        _skill(
            skill_id="debug-move",
            name="Debug Checklist",
            purpose="Step through debugging checklist before answering.",
            domain="coding",
            status="probation",
        ),
        _skill(
            skill_id="recipe-move",
            name="Recipe Formatter",
            purpose="Format cooking steps clearly.",
            domain="cooking",
            status="probation",
        ),
    ]
    selection = select_moves_autonomously(
        prompt="Help me debug this Python traceback",
        task_type="battle",
        task_domain="coding",
        moves=skills,
        slot_capacity=4,
    )
    assert selection.selection_mode == "autonomous"
    assert selection.selected_skill_ids == ["debug-move"]
    assert selection.candidate_reviews


def test_autonomous_selector_selects_none_when_irrelevant() -> None:
    skills = [
        _skill(
            skill_id="recipe-move",
            name="Recipe Formatter",
            purpose="Format cooking steps clearly.",
            domain="cooking",
            status="probation",
        ),
    ]
    selection = select_moves_autonomously(
        prompt="What is the capital of France?",
        task_type="battle",
        task_domain="general",
        moves=skills,
        slot_capacity=4,
    )
    assert selection.selected_skill_ids == []
    assert "No moves matched" in selection.selection_reason


def test_autonomous_selector_excludes_bad_lifecycle_statuses() -> None:
    skills = [
        _skill(
            skill_id="archived",
            name="Debug Archived",
            purpose="debug checklist",
            status="archived",
        ),
        _skill(
            skill_id="rejected",
            name="Debug Rejected",
            purpose="debug checklist",
            status="rejected",
        ),
    ]
    selection = select_moves_autonomously(
        prompt="debug this failure",
        task_type="battle",
        task_domain="coding",
        moves=skills,
        slot_capacity=4,
    )
    assert selection.selected_skill_ids == []


def test_autonomous_selector_penalizes_negative_telemetry() -> None:
    low_negative = _skill(
        skill_id="low-neg",
        name="Debug Move",
        purpose="debug checklist",
        status="probation",
        usage=MoveSkillUsage(hurt_count=0, irrelevant_count=0, usage_count=3, helped_count=2),
    )
    high_negative = _skill(
        skill_id="high-neg",
        name="Debug Move Alt",
        purpose="debug checklist",
        status="probation",
        usage=MoveSkillUsage(hurt_count=3, irrelevant_count=2, usage_count=5),
    )
    selection = select_moves_autonomously(
        prompt="debug checklist issue",
        task_type="battle",
        task_domain="coding",
        moves=[high_negative, low_negative],
        slot_capacity=1,
    )
    assert selection.selected_skill_ids == ["low-neg"]


def test_battle_without_skill_ids_autonomously_selects_relevant_move(client: TestClient) -> None:
    complete_origin(client)
    skill_id = _create_skill_with_name(
        client,
        name="Debug Checklist",
        purpose="Step through debugging checklist before answering.",
        domain="coding",
    )

    response = client.post(
        "/api/tasks",
        json={
            "prompt": "Help me debug this Python traceback",
            "task_type": "battle",
            "difficulty": "normal",
            "domain": "coding",
        },
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["selection_mode"] == "autonomous"
    task_id = payload["task_id"]

    sqlite = client.app.state.sqlite
    usage_rows = sqlite.execute(
        "SELECT * FROM skill_usage WHERE task_id = ?", (task_id,)
    ).fetchall()
    assert len(usage_rows) == 1
    assert usage_rows[0]["skill_id"] == skill_id
    notes = parse_usage_evaluator_notes(str(usage_rows[0]["evaluator_notes"]))
    assert notes["selection_mode"] == "autonomous"


def test_battle_without_relevant_moves_selects_none(client: TestClient) -> None:
    complete_origin(client)
    _create_skill_with_name(
        client,
        name="Recipe Formatter",
        purpose="Format cooking steps clearly.",
        domain="cooking",
    )

    response = client.post(
        "/api/tasks",
        json={
            "prompt": "What is the capital of France?",
            "task_type": "battle",
            "difficulty": "normal",
            "domain": "general",
        },
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["selection_mode"] == "autonomous"
    assert payload["move_usage"] == []

    sqlite = client.app.state.sqlite
    count = sqlite.execute(
        "SELECT COUNT(*) AS n FROM skill_usage WHERE task_id = ?",
        (payload["task_id"],),
    ).fetchone()
    assert int(count["n"]) == 0


def test_explicit_skill_ids_operator_forced_override(client: TestClient) -> None:
    complete_origin(client)
    skill_id = _create_active_skill(client)

    response = client.post(
        "/api/tasks",
        json={
            "prompt": "What is 2+2?",
            "task_type": "battle",
            "difficulty": "normal",
            "domain": "general",
            "skill_ids": [skill_id],
        },
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["selection_mode"] == "operator_forced"

    sqlite = client.app.state.sqlite
    row = sqlite.execute(
        "SELECT evaluator_notes FROM skill_usage WHERE task_id = ?",
        (payload["task_id"],),
    ).fetchone()
    notes = parse_usage_evaluator_notes(str(row["evaluator_notes"]))
    assert notes["selection_mode"] == "operator_forced"


def test_autonomous_selection_does_not_add_extra_xp_ledger_rows(client: TestClient) -> None:
    origin = complete_origin(client)
    agent_id = origin["agent_id"]
    _create_skill_with_name(
        client,
        name="Debug Checklist",
        purpose="debug checklist steps",
        domain="coding",
    )
    sqlite = client.app.state.sqlite

    response = client.post(
        "/api/tasks",
        json={
            "prompt": "debug this traceback",
            "task_type": "battle",
            "difficulty": "normal",
            "domain": "coding",
        },
    )
    assert response.status_code == 200, response.text
    task_id = response.json()["task_id"]

    rows = sqlite.execute(
        "SELECT event_type FROM xp_ledger WHERE task_id = ?", (task_id,)
    ).fetchall()
    assert len(rows) == 1
    assert rows[0]["event_type"] == "task_reward"

    agent_rows = sqlite.execute(
        "SELECT COUNT(*) AS n FROM xp_ledger WHERE agent_id = ?", (agent_id,)
    ).fetchone()
    assert int(agent_rows["n"]) == 1


def test_autonomous_selection_does_not_mutate_skill_status(client: TestClient) -> None:
    complete_origin(client)
    skill_id = _create_skill_with_name(
        client,
        name="Debug Checklist",
        purpose="debug checklist",
        domain="coding",
    )
    sqlite = client.app.state.sqlite
    before = _skill_status(sqlite, skill_id)

    response = client.post(
        "/api/tasks",
        json={
            "prompt": "debug checklist failure",
            "task_type": "battle",
            "difficulty": "normal",
            "domain": "coding",
        },
    )
    assert response.status_code == 200, response.text

    after = _skill_status(sqlite, skill_id)
    assert before["status"] == after["status"]
    assert before["trust_level"] == after["trust_level"]


def test_autonomous_selection_does_not_change_evolution_stage(client: TestClient) -> None:
    origin = complete_origin(client)
    agent_id = origin["agent_id"]
    sqlite = client.app.state.sqlite
    _create_skill_with_name(
        client,
        name="Debug Checklist",
        purpose="debug checklist",
        domain="coding",
    )

    before = _agent_growth_row(sqlite, agent_id)
    response = client.post(
        "/api/tasks",
        json={
            "prompt": "debug checklist issue",
            "task_type": "battle",
            "difficulty": "normal",
            "domain": "coding",
        },
    )
    assert response.status_code == 200, response.text
    after = _agent_growth_row(sqlite, agent_id)
    assert before["evolution_stage"] == after["evolution_stage"]


def test_battle_submit_does_not_call_lifecycle_action(client: TestClient, monkeypatch) -> None:
    complete_origin(client)
    _create_skill_with_name(
        client,
        name="Debug Checklist",
        purpose="debug checklist",
        domain="coding",
    )

    called: list[str] = []

    def _forbidden(*_args, **_kwargs):
        called.append("lifecycle")
        raise AssertionError("lifecycle-action must not run during battle submit")

    monkeypatch.setattr(
        "app.services.move_lifecycle_operator_service.execute_operator_lifecycle_action",
        _forbidden,
    )

    response = client.post(
        "/api/tasks",
        json={
            "prompt": "debug checklist issue",
            "task_type": "battle",
            "difficulty": "normal",
            "domain": "coding",
        },
    )
    assert response.status_code == 200, response.text
    assert called == []


def test_archived_move_not_autonomously_selected(client: TestClient) -> None:
    complete_origin(client)
    skill_id = _create_skill_with_name(
        client,
        name="Debug Archived",
        purpose="debug archived checklist",
        domain="coding",
    )
    archive = client.post(
        f"/api/moves/{skill_id}/archive",
        json={"removal_reason": "test", "embedding_hash": "abc123"},
    )
    assert archive.status_code == 200, archive.text

    response = client.post(
        "/api/tasks",
        json={
            "prompt": "debug archived checklist issue",
            "task_type": "battle",
            "difficulty": "normal",
            "domain": "coding",
        },
    )
    assert response.status_code == 200, response.text
    sqlite = client.app.state.sqlite
    count = sqlite.execute(
        "SELECT COUNT(*) AS n FROM skill_usage WHERE task_id = ?",
        (response.json()["task_id"],),
    ).fetchone()
    assert int(count["n"]) == 0


def test_harmful_telemetry_move_not_autonomously_selected(client: TestClient) -> None:
    complete_origin(client)
    skill_id = _create_skill_with_name(
        client,
        name="Debug Move",
        purpose="debug checklist",
        domain="coding",
    )
    sqlite = client.app.state.sqlite
    for index in range(2):
        task_id = f"task-hurt-{index}"
        sqlite.execute(
            """
            INSERT INTO tasks (
                id, user_prompt, task_type, difficulty, domain,
                started_at, status, high_risk_domain
            ) VALUES (?, ?, 'battle', 'normal', 'coding', ?, 'completed', 0)
            """,
            (task_id, "hurt seed", f"2026-01-0{index + 1}T00:00:00+00:00"),
        )
        sqlite.execute(
            """
            INSERT INTO skill_usage (
                id, skill_id, task_id, selected, applied, helped, hurt, irrelevant,
                score_before, score_after, evaluator_notes, created_at
            ) VALUES (?, ?, ?, 1, 1, 0, 1, 0, NULL, 10.0, '', ?)
            """,
            (
                f"usage-hurt-{index}",
                skill_id,
                task_id,
                f"2026-01-0{index + 1}T00:00:00+00:00",
            ),
        )
    sqlite.commit()

    response = client.post(
        "/api/tasks",
        json={
            "prompt": "debug checklist failure",
            "task_type": "battle",
            "difficulty": "normal",
            "domain": "coding",
        },
    )
    assert response.status_code == 200, response.text
    count = sqlite.execute(
        "SELECT COUNT(*) AS n FROM skill_usage WHERE task_id = ? AND skill_id = ?",
        (response.json()["task_id"], skill_id),
    ).fetchone()
    assert int(count["n"]) == 0


def test_task_history_includes_move_usage(client: TestClient) -> None:
    complete_origin(client)
    _create_skill_with_name(
        client,
        name="Debug Checklist",
        purpose="debug checklist steps",
        domain="coding",
    )
    submit = client.post(
        "/api/tasks",
        json={
            "prompt": "debug checklist traceback",
            "task_type": "battle",
            "difficulty": "normal",
            "domain": "coding",
        },
    )
    assert submit.status_code == 200, submit.text
    task_id = submit.json()["task_id"]

    history = client.get("/api/tasks")
    assert history.status_code == 200, history.text
    task = next(item for item in history.json()["tasks"] if item["id"] == task_id)
    assert task["selection_mode"] == "autonomous"
    assert len(task["move_usage"]) >= 1
    assert task["move_usage"][0]["outcome"] in {"helped", "hurt", "irrelevant", "undetermined"}
