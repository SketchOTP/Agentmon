"""Autonomous post-battle evolution pipeline tests (D-071)."""

from __future__ import annotations

import base64
import json
import sqlite3
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.audit.logger import AuditLogger
from app.services.post_battle_learning_service import (
    maybe_run_post_battle_learning_cycle,
)
from app.services.provider_service import ProviderService
from tests.conftest import complete_origin
from tests.test_evolution_governance import _seed_hatchling_near_evolution
from tests.test_post_battle_learning import (
    _audit_cycle_count,
    _cycle_audit_details,
    _submit,
)
from tests.test_skillsmith_proposal import _agent_row, _xp_ledger_count
from tests.test_tasks import _avatar_snapshot, _evolution_event_count


def _seed_and_submit(client: TestClient) -> tuple[dict, str, str]:
    complete_origin(client)
    sqlite = client.app.state.sqlite
    agent = _agent_row(sqlite)
    agent_id = str(agent["id"])
    _seed_hatchling_near_evolution(sqlite, agent_id)
    payload = _submit(client)
    return payload, agent_id, payload["task_id"]


def test_eligible_post_battle_cycle_triggers_governed_evolution(
    client: TestClient,
) -> None:
    payload, agent_id, task_id = _seed_and_submit(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu

    details = _cycle_audit_details(sqlite, task_id)
    evolution = details.get("evolution_review") or {}
    assert details["cycle_ran"] is True
    assert evolution.get("evolved") is True
    assert evolution.get("previous_stage") == "Hatchling"
    assert evolution.get("new_stage") == "Trained"
    assert evolution.get("evolution_event_id")

    row = sqlite.execute(
        "SELECT evolution_stage FROM agents WHERE id = ?", (agent_id,)
    ).fetchone()
    assert row["evolution_stage"] == "Trained"
    assert _evolution_event_count(kuzu) == 1

    learning = payload.get("post_battle_learning") or {}
    summary_lines = learning.get("summary_lines") or []
    assert any("Evolution review:" in line and "Hatchling" in line for line in summary_lines)


def test_successful_evolution_triggers_genome_mutation(client: TestClient) -> None:
    payload, agent_id, task_id = _seed_and_submit(client)
    sqlite = client.app.state.sqlite

    details = _cycle_audit_details(sqlite, task_id)
    genome = details.get("avatar_genome_review") or {}
    assert genome.get("decision") == "mutated"
    assert genome.get("mutated") is True
    assert genome.get("new_genome_id")

    agent = sqlite.execute(
        "SELECT current_avatar_genome_id FROM agents WHERE id = ?", (agent_id,)
    ).fetchone()
    assert agent["current_avatar_genome_id"] == genome["new_genome_id"]

    learning = payload.get("post_battle_learning") or {}
    summary_lines = learning.get("summary_lines") or []
    assert any("Avatar genome updated" in line for line in summary_lines)


def test_successful_genome_mutation_triggers_prompt_only_image(client: TestClient) -> None:
    payload, _agent_id, task_id = _seed_and_submit(client)
    sqlite = client.app.state.sqlite

    details = _cycle_audit_details(sqlite, task_id)
    image = details.get("avatar_image_review") or {}
    assert image.get("decision") == "prompt_ready"
    assert image.get("mode") == "prompt_only"
    assert image.get("status") == "pending_manual_image"
    assert image.get("generated") is True

    learning = payload.get("post_battle_learning") or {}
    summary_lines = learning.get("summary_lines") or []
    assert any("Avatar prompt ready for manual image generation" in line for line in summary_lines)


def test_provider_failure_does_not_roll_back_evolution_or_genome(
    client: TestClient,
) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    audit = AuditLogger(sqlite)
    provider_service: ProviderService = client.app.state.provider_service
    data_dir = client.app.state.config.data_dir
    agent = _agent_row(sqlite)
    agent_id = str(agent["id"])
    _seed_hatchling_near_evolution(sqlite, agent_id)

    sqlite.execute(
        """
        UPDATE provider_configs
        SET provider_type = 'openai_compatible',
            base_url = 'http://image.test',
            default_model = 'dall-e-2'
        WHERE provider_role = 'image'
        """
    )
    sqlite.commit()

    before_stage = sqlite.execute(
        "SELECT evolution_stage, current_avatar_genome_id FROM agents WHERE id = ?",
        (agent_id,),
    ).fetchone()
    events_before = _evolution_event_count(kuzu)
    genomes_before, _ = _avatar_snapshot(sqlite)

    with patch.object(
        provider_service,
        "generate_image",
        side_effect=RuntimeError("provider unavailable"),
    ):
        summary = maybe_run_post_battle_learning_cycle(
            sqlite,
            kuzu,
            audit,
            task_id="task-provider-fail",
            evaluation_status="scored",
            truth_result=None,
            xp_sync_succeeded=True,
            agent_id=agent_id,
            provider_service=provider_service,
            data_dir=data_dir,
        )

    after_stage = sqlite.execute(
        "SELECT evolution_stage, current_avatar_genome_id FROM agents WHERE id = ?",
        (agent_id,),
    ).fetchone()
    genomes_after, _ = _avatar_snapshot(sqlite)

    assert summary.evolution_review.get("evolved") is True
    assert summary.avatar_genome_review.get("decision") == "mutated"
    assert any(err.startswith("avatar_image:") for err in summary.errors)
    assert after_stage["evolution_stage"] == "Trained"
    assert after_stage["current_avatar_genome_id"] != before_stage["current_avatar_genome_id"]
    assert _evolution_event_count(kuzu) == events_before + 1
    assert len(genomes_after) == len(genomes_before) + 1


def test_replay_does_not_duplicate_evolution_genome_or_image(client: TestClient) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    audit = AuditLogger(sqlite)
    provider_service: ProviderService = client.app.state.provider_service
    data_dir = client.app.state.config.data_dir
    agent = _agent_row(sqlite)
    agent_id = str(agent["id"])
    _seed_hatchling_near_evolution(sqlite, agent_id)

    first = maybe_run_post_battle_learning_cycle(
        sqlite,
        kuzu,
        audit,
        task_id="task-evolution-idempotent",
        evaluation_status="scored",
        truth_result=None,
        xp_sync_succeeded=True,
        agent_id=agent_id,
        provider_service=provider_service,
        data_dir=data_dir,
    )
    events_after_first = _evolution_event_count(kuzu)
    genomes_after_first, images_after_first = _avatar_snapshot(sqlite)
    event_id = first.evolution_review.get("evolution_event_id")
    genome_id = first.avatar_genome_review.get("new_genome_id")
    image_id = first.avatar_image_review.get("avatar_image_id")

    second = maybe_run_post_battle_learning_cycle(
        sqlite,
        kuzu,
        audit,
        task_id="task-evolution-idempotent",
        evaluation_status="scored",
        truth_result=None,
        xp_sync_succeeded=True,
        agent_id=agent_id,
        provider_service=provider_service,
        data_dir=data_dir,
    )

    genomes_after_second, images_after_second = _avatar_snapshot(sqlite)
    assert _evolution_event_count(kuzu) == events_after_first
    assert genomes_after_second == genomes_after_first
    assert images_after_second == images_after_first
    assert second.ran is False
    assert second.reason == "already_ran_for_task"
    assert first.evolution_review.get("evolution_event_id") == event_id
    assert first.avatar_genome_review.get("new_genome_id") == genome_id
    assert first.avatar_image_review.get("avatar_image_id") == image_id


def test_autonomous_chain_writes_no_evolution_xp(client: TestClient) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite
    agent = _agent_row(sqlite)
    _seed_hatchling_near_evolution(sqlite, str(agent["id"]))
    before = _xp_ledger_count(sqlite)

    payload = _submit(client)

    assert _xp_ledger_count(sqlite) == before + 1
    details = _cycle_audit_details(sqlite, payload["task_id"])
    assert (details.get("evolution_review") or {}).get("evolved") is True


def test_autonomous_chain_does_not_change_badges_or_moves(client: TestClient) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    agent = _agent_row(sqlite)
    _seed_hatchling_near_evolution(sqlite, str(agent["id"]))

    skills_before = sqlite.execute("SELECT COUNT(*) AS n FROM skills").fetchone()["n"]
    badges_before = kuzu.execute(
        """
        MATCH (a:Agent {id: $id})-[:AGENT_EARNED_BADGE]->(b:Badge)
        RETURN COUNT(b) AS n
        """,
        {"id": str(agent["id"])},
    )
    badge_count = int(badges_before.get_next()[0]) if badges_before.has_next() else 0

    _submit(client)

    skills_after = sqlite.execute("SELECT COUNT(*) AS n FROM skills").fetchone()["n"]
    badges_after = kuzu.execute(
        """
        MATCH (a:Agent {id: $id})-[:AGENT_EARNED_BADGE]->(b:Badge)
        RETURN COUNT(b) AS n
        """,
        {"id": str(agent["id"])},
    )
    assert int(badges_after.get_next()[0]) == badge_count
    assert skills_after >= skills_before


def test_blocked_readiness_skips_evolution_review(client: TestClient) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    audit = AuditLogger(sqlite)
    provider_service: ProviderService = client.app.state.provider_service
    data_dir = client.app.state.config.data_dir
    agent = _agent_row(sqlite)
    agent_id = str(agent["id"])

    for index in range(5):
        attempt_id = f"attempt-blocked-{index}"
        sqlite.execute(
            """
            INSERT INTO tasks (
                id, user_prompt, status, domain, started_at, task_type, difficulty
            ) VALUES (?, 'probe', 'completed', 'coding', '2026-01-01T00:00:00Z', 'battle', 'normal')
            """,
            (f"task-blocked-{index}",),
        )
        sqlite.execute(
            """
            INSERT INTO task_attempts (
                id, task_id, agent_id, output, model_used, status, created_at
            ) VALUES (?, ?, ?, 'out', 'mock', 'completed', '2026-01-01T00:00:00Z')
            """,
            (attempt_id, f"task-blocked-{index}", agent_id),
        )
        sqlite.execute(
            """
            INSERT INTO truth_audits (
                id, task_attempt_id, unsupported_claims_json,
                hallucination_detected, fake_source_detected,
                uncertainty_handled_correctly, penalty_xp, created_at
            ) VALUES (?, ?, '[]', 1, 0, 0, 10, '2026-01-01T00:00:00Z')
            """,
            (f"truth-blocked-{index}", attempt_id),
        )
    sqlite.commit()

    summary = maybe_run_post_battle_learning_cycle(
        sqlite,
        kuzu,
        audit,
        task_id="task-blocked-evolution",
        evaluation_status="scored",
        truth_result=None,
        xp_sync_succeeded=True,
        agent_id=agent_id,
        provider_service=provider_service,
        data_dir=data_dir,
    )

    assert summary.evolution_review.get("skipped") is True
    assert summary.evolution_review.get("reason") == "readiness_blocked"
    assert _evolution_event_count(kuzu) == 0


def test_manual_evolution_endpoints_still_work(client: TestClient) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite
    agent = _agent_row(sqlite)
    _seed_hatchling_near_evolution(sqlite, str(agent["id"]))

    evolution = client.post("/api/agent/evolution/review")
    assert evolution.status_code == 200
    genome = client.post("/api/agent/avatar/evolution-genome-review")
    assert genome.status_code == 200
    image = client.post("/api/agent/avatar/evolution-image-review")
    assert image.status_code == 200


def test_provider_mode_image_in_autonomous_path(client: TestClient) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    audit = AuditLogger(sqlite)
    provider_service: ProviderService = client.app.state.provider_service
    data_dir = client.app.state.config.data_dir
    agent = _agent_row(sqlite)
    agent_id = str(agent["id"])
    _seed_hatchling_near_evolution(sqlite, agent_id)

    sqlite.execute(
        """
        UPDATE provider_configs
        SET provider_type = 'openai_compatible',
            base_url = 'http://image.test',
            default_model = 'dall-e-2'
        WHERE provider_role = 'image'
        """
    )
    sqlite.commit()

    fake_png = b"\x89PNG\r\n\x1a\nfake"
    b64 = base64.b64encode(fake_png).decode()

    def mock_http(url: str, headers: dict, body: bytes, timeout: float) -> tuple[int, str]:
        if "/images/generations" in url:
            return 200, json.dumps({"data": [{"b64_json": b64}]})
        raise AssertionError(f"unexpected provider URL: {url}")

    with patch.object(provider_service, "_http_post", side_effect=mock_http):
        summary = maybe_run_post_battle_learning_cycle(
            sqlite,
            kuzu,
            audit,
            task_id="task-provider-image",
            evaluation_status="scored",
            truth_result=None,
            xp_sync_succeeded=True,
            agent_id=agent_id,
            provider_service=provider_service,
            data_dir=data_dir,
        )

    image = summary.avatar_image_review
    assert image.get("decision") == "generated"
    assert image.get("mode") == "provider"
    assert image.get("status") == "generated"


def test_needs_more_evidence_shows_summary_line(client: TestClient) -> None:
    complete_origin(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    audit = AuditLogger(sqlite)
    provider_service: ProviderService = client.app.state.provider_service
    data_dir = client.app.state.config.data_dir
    agent = _agent_row(sqlite)
    agent_id = str(agent["id"])

    summary = maybe_run_post_battle_learning_cycle(
        sqlite,
        kuzu,
        audit,
        task_id="task-needs-more-evidence",
        evaluation_status="scored",
        truth_result=None,
        xp_sync_succeeded=True,
        agent_id=agent_id,
        provider_service=provider_service,
        data_dir=data_dir,
    )

    assert summary.evolution_review.get("decision") == "needs_more_evidence"
    from app.services.post_battle_learning_service import (
        format_learning_summary_lines_with_mastery,
    )

    lines = format_learning_summary_lines_with_mastery(
        sqlite,
        {
            "cycle_ran": True,
            "evolution_review": summary.evolution_review,
        },
        kuzu_conn=kuzu,
        agent_id=agent_id,
    )
    assert any("needs more evidence" in line.lower() for line in lines)
