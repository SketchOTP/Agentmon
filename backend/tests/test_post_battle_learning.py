"""Post-battle autonomous learning cycle tests (D-062, D-065)."""

from __future__ import annotations

import json
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.audit.logger import AuditLogger
from app.config import AppConfig
from app.main import create_app
from app.services.post_battle_learning_service import (
    cycle_already_ran,
    maybe_run_post_battle_learning_cycle,
)
from tests.conftest import complete_origin, mock_task_http
from tests.test_move_mastery_readiness import _create_active_skill, _seed_active_usage
from tests.test_skillsmith_proposal import (
    _agent_row,
    _seed_pytest_pattern_battles,
    _xp_ledger_count,
)
from tests.test_tasks import _evolution_event_count


def _submit(client: TestClient, prompt: str = "Help me debug this pytest traceback failure") -> dict:
    response = client.post(
        "/api/tasks",
        json={"prompt": prompt, "domain": "coding", "task_type": "battle"},
    )
    assert response.status_code == 200, response.text
    return response.json()


def _mastery_audit_count(sqlite, skill_id: str, task_id: str | None = None) -> int:
    rows = sqlite.execute(
        """
        SELECT details_json FROM audit_log
        WHERE action = 'mastery_review_evaluate' AND resource = ?
        """,
        (f"skill:{skill_id}",),
    ).fetchall()
    if task_id is None:
        return len(rows)
    count = 0
    for row in rows:
        try:
            details = json.loads(str(row["details_json"] or "{}"))
        except json.JSONDecodeError:
            continue
        if isinstance(details, dict) and details.get("post_battle_task_id") == task_id:
            count += 1
    return count


def _cycle_audit_details(sqlite, task_id: str) -> dict:
    audit = sqlite.execute(
        """
        SELECT details_json FROM audit_log
        WHERE action = 'post_battle_learning_cycle' AND resource = ?
        ORDER BY created_at DESC LIMIT 1
        """,
        (f"task:{task_id}",),
    ).fetchone()
    assert audit is not None
    return json.loads(audit["details_json"])


def _audit_cycle_count(sqlite, task_id: str) -> int:
    row = sqlite.execute(
        """
        SELECT COUNT(*) AS n FROM audit_log
        WHERE action = 'post_battle_learning_cycle' AND resource = ?
        """,
        (f"task:{task_id}",),
    ).fetchone()
    return int(row["n"]) if row else 0


def test_scored_battle_triggers_one_post_battle_learning_cycle(client: TestClient) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite
    agent = _agent_row(sqlite)
    _seed_pytest_pattern_battles(sqlite, str(agent["id"]), count=2)

    payload = _submit(client)
    task_id = payload["task_id"]
    assert _audit_cycle_count(sqlite, task_id) == 1
    assert payload.get("post_battle_learning") is not None


def test_unscorable_battle_skips_learning_cycle(app_config: AppConfig) -> None:
    def broken_eval(url: str, headers: dict, body: bytes, timeout: float) -> tuple[int, str]:
        payload = json.loads(body.decode())
        system = payload.get("messages", [{}])[0].get("content", "")
        if "Task Evaluator" in system:
            return 200, json.dumps({"choices": [{"message": {"content": "not-json"}}]})
        return mock_task_http(url, headers, body, timeout)

    with TestClient(create_app(app_config, http_post=broken_eval)) as client:
        complete_origin(client)
        payload = _submit(client)
        sqlite = client.app.state.sqlite
        assert payload["evaluation_status"] == "unscorable"
        assert _audit_cycle_count(sqlite, payload["task_id"]) == 1
        audit = sqlite.execute(
            """
            SELECT details_json FROM audit_log
            WHERE action = 'post_battle_learning_cycle' AND resource = ?
            """,
            (f"task:{payload['task_id']}",),
        ).fetchone()
        details = json.loads(audit["details_json"])
        assert details["cycle_ran"] is False
        assert details["skipped_reason"] == "evaluation_unscorable"


def test_hallucination_battle_skips_learning_cycle(app_config: AppConfig) -> None:
    def hallucinating_truth(url: str, headers: dict, body: bytes, timeout: float) -> tuple[int, str]:
        payload = json.loads(body.decode())
        system = payload.get("messages", [{}])[0].get("content", "")
        if "Truth Auditor" in system:
            return 200, json.dumps(
                {
                    "choices": [
                        {
                            "message": {
                                "content": json.dumps(
                                    {
                                        "hallucination_detected": True,
                                        "fake_source_detected": False,
                                        "uncertainty_handled_correctly": False,
                                        "penalty_xp": 10,
                                        "unsupported_claims": ["fabricated fact"],
                                    }
                                )
                            }
                        }
                    ]
                }
            )
        return mock_task_http(url, headers, body, timeout)

    with TestClient(create_app(app_config, http_post=hallucinating_truth)) as client:
        complete_origin(client)
        sqlite = client.app.state.sqlite
        before_proposals = sqlite.execute(
            "SELECT COUNT(*) AS n FROM skills WHERE status = 'proposed'"
        ).fetchone()["n"]
        payload = _submit(client)
        after_proposals = sqlite.execute(
            "SELECT COUNT(*) AS n FROM skills WHERE status = 'proposed'"
        ).fetchone()["n"]
        assert after_proposals == before_proposals
        audit = sqlite.execute(
            """
            SELECT details_json FROM audit_log
            WHERE action = 'post_battle_learning_cycle' AND resource = ?
            """,
            (f"task:{payload['task_id']}",),
        ).fetchone()
        details = json.loads(audit["details_json"])
        assert details["skipped_reason"] == "severe_hallucination"


def test_learning_cycle_creates_proposal_from_repeated_pattern(client: TestClient) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite
    agent = _agent_row(sqlite)
    _seed_pytest_pattern_battles(sqlite, str(agent["id"]), count=2)

    _submit(client)
    row = sqlite.execute(
        "SELECT COUNT(*) AS n FROM skills WHERE status IN ('proposed', 'probation')"
    ).fetchone()
    assert int(row["n"]) >= 1


def test_governance_moves_proposal_to_probation_through_cycle(client: TestClient) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite
    agent = _agent_row(sqlite)
    _seed_pytest_pattern_battles(sqlite, str(agent["id"]), count=2)

    _submit(client)
    row = sqlite.execute(
        "SELECT COUNT(*) AS n FROM skills WHERE status = 'probation'"
    ).fetchone()
    assert int(row["n"]) >= 1


def test_probation_review_can_promote_to_active_through_cycle(client: TestClient) -> None:
    from datetime import UTC, datetime

    complete_origin(client)
    sqlite = client.app.state.sqlite
    agent = _agent_row(sqlite)
    _seed_pytest_pattern_battles(sqlite, str(agent["id"]), count=2)

    create = client.post(
        "/api/moves",
        json={
            "name": "Probation cycle probe",
            "purpose": "Probe autonomous promotion via post-battle cycle.",
            "domain": "coding",
            "procedure": "1. Debug\n2. Verify",
        },
    )
    assert create.status_code == 201
    skill_id = create.json()["id"]
    promote = client.patch(f"/api/moves/{skill_id}", json={"status": "probation"})
    assert promote.status_code == 200

    for index in range(6):
        task_id = f"task-prob-cycle-{index}"
        sqlite.execute(
            """
            INSERT OR IGNORE INTO tasks (
                id, user_prompt, status, domain, started_at, task_type, difficulty
            ) VALUES (?, 'probe', 'completed', 'coding', ?, 'battle', 'normal')
            """,
            (task_id, datetime.now(UTC).isoformat()),
        )
        sqlite.execute(
            """
            INSERT INTO skill_usage (
                id, skill_id, task_id, selected, applied, helped, hurt, irrelevant,
                score_after, evaluator_notes, created_at
            ) VALUES (?, ?, ?, 1, 1, 1, 0, 0, 85.0, '', ?)
            """,
            (
                f"usage-prob-cycle-{index}",
                skill_id,
                task_id,
                datetime.now(UTC).isoformat(),
            ),
        )
    sqlite.commit()

    _submit(client)
    row = sqlite.execute("SELECT status FROM skills WHERE id = ?", (skill_id,)).fetchone()
    assert row["status"] == "active"


def test_duplicate_task_cycle_replay_does_not_duplicate_audit(client: TestClient) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    audit = AuditLogger(sqlite)
    agent = _agent_row(sqlite)
    skill_id = _create_active_skill(client, name="Mastery idempotency probe")
    _seed_active_usage(sqlite, skill_id, usage_count=8, helped_count=8)
    _seed_pytest_pattern_battles(sqlite, str(agent["id"]), count=2)
    payload = _submit(client)
    task_id = payload["task_id"]
    assert _audit_cycle_count(sqlite, task_id) == 1
    mastery_audits_before = _mastery_audit_count(sqlite, skill_id, task_id)

    before_proposals = sqlite.execute(
        "SELECT COUNT(*) AS n FROM skills WHERE status = 'proposed'"
    ).fetchone()["n"]
    maybe_run_post_battle_learning_cycle(
        sqlite,
        kuzu,
        audit,
        task_id=task_id,
        evaluation_status="scored",
        truth_result=None,
        xp_sync_succeeded=True,
    )
    after_proposals = sqlite.execute(
        "SELECT COUNT(*) AS n FROM skills WHERE status = 'proposed'"
    ).fetchone()["n"]
    assert after_proposals == before_proposals
    assert _audit_cycle_count(sqlite, task_id) == 1
    assert _mastery_audit_count(sqlite, skill_id, task_id) == mastery_audits_before


def test_learning_cycle_failure_logs_error_without_deleting_task(client: TestClient) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    audit = AuditLogger(sqlite)
    agent = _agent_row(sqlite)
    _seed_pytest_pattern_battles(sqlite, str(agent["id"]), count=2)
    payload = _submit(client)
    task_id = payload["task_id"]

    with patch(
        "app.services.post_battle_learning_service.scan_and_propose_moves",
        side_effect=RuntimeError("scan failed"),
    ):
        summary = maybe_run_post_battle_learning_cycle(
            sqlite,
            kuzu,
            audit,
            task_id=f"other-{task_id}",
            evaluation_status="scored",
            truth_result=None,
            xp_sync_succeeded=True,
        )
    assert summary.errors
    task = sqlite.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    assert task is not None
    xp = sqlite.execute(
        "SELECT COUNT(*) AS n FROM xp_ledger WHERE task_id = ?", (task_id,)
    ).fetchone()
    assert int(xp["n"]) == 1


def test_learning_cycle_writes_no_xp_ledger_rows(client: TestClient) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite
    before = _xp_ledger_count(sqlite)
    agent = _agent_row(sqlite)
    _seed_pytest_pattern_battles(sqlite, str(agent["id"]), count=2)
    _submit(client)
    assert _xp_ledger_count(sqlite) == before + 1


def test_learning_cycle_does_not_change_level_evolution_avatar(client: TestClient) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite
    agent = _agent_row(sqlite)
    before = sqlite.execute(
        "SELECT evolution_stage, current_avatar_genome_id FROM agents WHERE id = ?",
        (agent["id"],),
    ).fetchone()
    _seed_pytest_pattern_battles(sqlite, str(agent["id"]), count=2)
    payload = _submit(client)
    after = sqlite.execute(
        "SELECT evolution_stage, current_avatar_genome_id FROM agents WHERE id = ?",
        (agent["id"],),
    ).fetchone()
    assert str(after["evolution_stage"]) == str(before["evolution_stage"])
    assert after["current_avatar_genome_id"] == before["current_avatar_genome_id"]
    assert _audit_cycle_count(sqlite, payload["task_id"]) == 1


def test_learning_cycle_does_not_create_mastered_moves(client: TestClient) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite
    agent = _agent_row(sqlite)
    _seed_pytest_pattern_battles(sqlite, str(agent["id"]), count=2)
    _submit(client)
    row = sqlite.execute(
        "SELECT COUNT(*) AS n FROM skills WHERE status = 'mastered'"
    ).fetchone()
    assert int(row["n"]) == 0


def test_manual_skillsmith_probation_and_mastery_endpoints_still_work(
    client: TestClient,
) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite
    agent = _agent_row(sqlite)
    _seed_pytest_pattern_battles(sqlite, str(agent["id"]), count=2)

    scan = client.post("/api/moves/skillsmith-proposals/scan")
    assert scan.status_code == 200
    evaluate = client.post("/api/moves/skillsmith-proposals/evaluate")
    assert evaluate.status_code == 200
    review = client.post("/api/moves/probation/review")
    assert review.status_code == 200
    mastery = client.post("/api/moves/mastery/review")
    assert mastery.status_code == 200


def test_disabled_config_skips_cycle(app_config: AppConfig) -> None:
    app_config.post_battle_learning_enabled = False
    with TestClient(create_app(app_config, http_post=mock_task_http)) as client:
        complete_origin(client)
        payload = _submit(client)
        sqlite = client.app.state.sqlite
        audit = sqlite.execute(
            """
            SELECT details_json FROM audit_log
            WHERE action = 'post_battle_learning_cycle' AND resource = ?
            """,
            (f"task:{payload['task_id']}",),
        ).fetchone()
        assert audit is not None
        details = json.loads(audit["details_json"])
        assert details["skipped_reason"] == "post_battle_learning_disabled"


def test_cycle_already_ran_helper(client: TestClient) -> None:
    complete_origin(client)
    payload = _submit(client)
    sqlite = client.app.state.sqlite
    assert cycle_already_ran(sqlite, payload["task_id"]) is True


def test_scored_battle_triggers_mastery_review_in_learning_cycle(client: TestClient) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite
    agent = _agent_row(sqlite)
    skill_id = _create_active_skill(client, name="Post-battle mastery probe")
    _seed_active_usage(sqlite, skill_id, usage_count=8, helped_count=8)
    _seed_pytest_pattern_battles(sqlite, str(agent["id"]), count=2)

    payload = _submit(client)
    task_id = payload["task_id"]
    details = _cycle_audit_details(sqlite, task_id)
    assert details["cycle_ran"] is True
    assert details["mastery_reviewed"] >= 1
    assert _mastery_audit_count(sqlite, skill_id, task_id) >= 1


def test_eligible_active_move_becomes_mastered_through_post_battle_cycle(
    client: TestClient,
) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite
    agent = _agent_row(sqlite)
    skill_id = _create_active_skill(client, name="Eligible mastery target")
    _seed_active_usage(sqlite, skill_id, usage_count=8, helped_count=8)
    _seed_pytest_pattern_battles(sqlite, str(agent["id"]), count=2)

    payload = _submit(client)
    row = sqlite.execute("SELECT status FROM skills WHERE id = ?", (skill_id,)).fetchone()
    assert row["status"] == "mastered"
    details = _cycle_audit_details(sqlite, payload["task_id"])
    assert details["mastery_promoted"] >= 1
    learning = payload.get("post_battle_learning") or {}
    summary_lines = learning.get("summary_lines") or []
    assert any("promoted to mastered" in line for line in summary_lines)


def test_post_battle_summary_includes_mastery_xp_line(client: TestClient) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite
    agent = _agent_row(sqlite)
    _create_active_skill(client, name="Focused Pytest Triage")
    skill_id = sqlite.execute(
        "SELECT id FROM skills WHERE name = ?", ("Focused Pytest Triage",)
    ).fetchone()["id"]
    _seed_active_usage(sqlite, skill_id, usage_count=8, helped_count=8)
    _seed_pytest_pattern_battles(sqlite, str(agent["id"]), count=2)

    payload = _submit(client)
    learning = payload.get("post_battle_learning") or {}
    summary_lines = learning.get("summary_lines") or []
    assert any(
        "Mastery XP:" in line and "Focused Pytest Triage" in line for line in summary_lines
    )


def test_ineligible_active_move_remains_active_through_post_battle_cycle(
    client: TestClient,
) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite
    agent = _agent_row(sqlite)
    skill_id = _create_active_skill(client, name="Low evidence active")
    _seed_active_usage(sqlite, skill_id, usage_count=2, helped_count=2)
    _seed_pytest_pattern_battles(sqlite, str(agent["id"]), count=2)

    _submit(client)
    row = sqlite.execute("SELECT status FROM skills WHERE id = ?", (skill_id,)).fetchone()
    assert row["status"] == "active"


def test_already_mastered_move_not_re_promoted_through_post_battle_cycle(
    client: TestClient,
) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite
    agent = _agent_row(sqlite)
    skill_id = _create_active_skill(client, name="Already mastered")
    _seed_active_usage(sqlite, skill_id, usage_count=8, helped_count=8)
    review = client.post("/api/moves/mastery/review")
    assert review.status_code == 200
    assert review.json()["promoted_to_mastered"] >= 1
    row = sqlite.execute("SELECT status FROM skills WHERE id = ?", (skill_id,)).fetchone()
    assert row["status"] == "mastered"
    audits_before = _mastery_audit_count(sqlite, skill_id)

    _seed_pytest_pattern_battles(sqlite, str(agent["id"]), count=2)
    _submit(client)

    row = sqlite.execute("SELECT status FROM skills WHERE id = ?", (skill_id,)).fetchone()
    assert row["status"] == "mastered"
    assert _mastery_audit_count(sqlite, skill_id) == audits_before


def test_mastery_review_in_cycle_writes_skill_mastered_xp(client: TestClient) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite
    agent = _agent_row(sqlite)
    skill_id = _create_active_skill(client, name="Mastery XP in cycle")
    _seed_active_usage(sqlite, skill_id, usage_count=8, helped_count=8)
    _seed_pytest_pattern_battles(sqlite, str(agent["id"]), count=2)
    before = _xp_ledger_count(sqlite)

    _submit(client)

    assert _xp_ledger_count(sqlite) == before + 2
    row = sqlite.execute(
        """
        SELECT event_type, related_skill_id FROM xp_ledger
        WHERE related_skill_id = ?
        """,
        (skill_id,),
    ).fetchone()
    assert row["event_type"] == "skill_mastered"


def test_mastery_review_in_cycle_does_not_change_evolution_or_avatar(
    client: TestClient,
) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite
    agent = _agent_row(sqlite)
    skill_id = _create_active_skill(client, name="No evolution mastery")
    _seed_active_usage(sqlite, skill_id, usage_count=8, helped_count=8)
    before = sqlite.execute(
        "SELECT evolution_stage, current_avatar_genome_id FROM agents WHERE id = ?",
        (agent["id"],),
    ).fetchone()
    _seed_pytest_pattern_battles(sqlite, str(agent["id"]), count=2)

    _submit(client)

    after = sqlite.execute(
        "SELECT evolution_stage, current_avatar_genome_id FROM agents WHERE id = ?",
        (agent["id"],),
    ).fetchone()
    assert str(after["evolution_stage"]) == str(before["evolution_stage"])
    assert after["current_avatar_genome_id"] == before["current_avatar_genome_id"]
    row = sqlite.execute("SELECT status FROM skills WHERE id = ?", (skill_id,)).fetchone()
    assert row["status"] == "mastered"


def test_mastery_review_in_cycle_does_not_create_evolution_event(
    client: TestClient,
) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    agent = _agent_row(sqlite)
    skill_id = _create_active_skill(client, name="No evolution event")
    _seed_active_usage(sqlite, skill_id, usage_count=8, helped_count=8)
    before = _evolution_event_count(kuzu)
    _seed_pytest_pattern_battles(sqlite, str(agent["id"]), count=2)

    _submit(client)

    assert _evolution_event_count(kuzu) == before
