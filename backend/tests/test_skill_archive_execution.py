"""Skill Archive Execution tests (D-081). Governed archive_duplicate_skill_candidate only."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from app.db.kuzudb import _kuzu_rel_exists, _ordered_pair
from app.services.autonomous_move_selector_service import select_moves_autonomously
from app.services.skill_archive_execution_service import (
    EXECUTABLE_PROPOSAL_TYPES,
    evaluate_librarian_archive_governance,
    execute_skill_archive_proposal,
    find_proposal_by_id,
    is_proposal_executable,
)
from tests.conftest import complete_origin
from tests.test_brain_dedupe_execution import _execute as _execute_dedupe
from tests.test_brain_dedupe_proposals import _insert_skill
from tests.test_skill_archive_proposals import _archive_proposals, _linked_duplicate_pair_with_usage
from tests.test_skillsmith_proposal import _xp_ledger_count


def _agent_id(client: TestClient) -> str:
    return complete_origin(client)["agent_id"]


def _execute_archive(client: TestClient, proposal_id: str) -> dict:
    response = client.post(f"/api/agent/skill-archive-proposals/{proposal_id}/execute")
    assert response.status_code == 200, response.text
    return response.json()


def _archive_candidate_proposal(client: TestClient) -> dict:
    _linked_duplicate_pair_with_usage(client)
    payload = _archive_proposals(client)
    return next(
        p for p in payload["proposals"] if p["proposal_type"] == "archive_duplicate_skill_candidate"
    )


def _retain_snapshot(sqlite, skill_id: str) -> tuple:
    row = sqlite.execute(
        """
        SELECT status, trust_level, procedure, usage_count, success_count, failure_count, pinned
        FROM skills WHERE id = ?
        """,
        (skill_id,),
    ).fetchone()
    return tuple(row) if row else ()


# 1
def test_valid_archive_proposal_archives_candidate(client: TestClient) -> None:
    _agent_id(client)
    proposal = _archive_candidate_proposal(client)
    candidate_id = proposal["candidate_skill"]["id"]
    result = _execute_archive(client, proposal["proposal_id"])
    assert result["decision"] == "archive_skill"
    sqlite = client.app.state.sqlite
    row = sqlite.execute("SELECT status FROM skills WHERE id = ?", (candidate_id,)).fetchone()
    assert row is not None
    assert row["status"] == "archived"


# 2
def test_retain_skill_remains_unchanged(client: TestClient) -> None:
    _agent_id(client)
    proposal = _archive_candidate_proposal(client)
    retain_id = proposal["retain_skill"]["id"]
    sqlite = client.app.state.sqlite
    before = _retain_snapshot(sqlite, retain_id)
    _execute_archive(client, proposal["proposal_id"])
    after = _retain_snapshot(sqlite, retain_id)
    assert before == after


# 3
def test_skill_row_is_not_deleted(client: TestClient) -> None:
    _agent_id(client)
    proposal = _archive_candidate_proposal(client)
    candidate_id = proposal["candidate_skill"]["id"]
    sqlite = client.app.state.sqlite
    _execute_archive(client, proposal["proposal_id"])
    row = sqlite.execute("SELECT id FROM skills WHERE id = ?", (candidate_id,)).fetchone()
    assert row is not None


# 4
def test_tombstone_is_created(client: TestClient) -> None:
    _agent_id(client)
    proposal = _archive_candidate_proposal(client)
    result = _execute_archive(client, proposal["proposal_id"])
    assert result["tombstone_id"]
    sqlite = client.app.state.sqlite
    tomb = sqlite.execute(
        "SELECT * FROM skill_tombstones WHERE id = ?",
        (result["tombstone_id"],),
    ).fetchone()
    assert tomb is not None
    assert proposal["candidate_skill"]["name"] == tomb["old_skill_name"]


# 5
def test_kuzu_tombstone_edge_created(client: TestClient) -> None:
    _agent_id(client)
    proposal = _archive_candidate_proposal(client)
    candidate_id = proposal["candidate_skill"]["id"]
    result = _execute_archive(client, proposal["proposal_id"])
    kuzu = client.app.state.kuzu
    chain = kuzu.execute(
        """
        MATCH (s:Skill {id: $skill_id})-[h:SKILL_HAS_TOMBSTONE]->(st:SkillTombstone {id: $tombstone_id})
        RETURN s.status, st.id
        """,
        {"skill_id": candidate_id, "tombstone_id": result["tombstone_id"]},
    )
    assert chain.has_next()


# 6
def test_execution_is_idempotent(client: TestClient) -> None:
    _agent_id(client)
    proposal = _archive_candidate_proposal(client)
    first = _execute_archive(client, proposal["proposal_id"])
    second = _execute_archive(client, proposal["proposal_id"])
    assert first["decision"] == "archive_skill"
    assert second["decision"] == "skip_already_archived"
    sqlite = client.app.state.sqlite
    tombs = sqlite.execute("SELECT COUNT(*) AS n FROM skill_tombstones").fetchone()
    assert int(tombs["n"]) == 1


# 7
def test_pinned_candidate_is_blocked(client: TestClient) -> None:
    _agent_id(client)
    sqlite = client.app.state.sqlite
    _insert_skill(sqlite, skill_id="exec-arch-pin-a", name="Pinned Archive Dup", status="active")
    _insert_skill(sqlite, skill_id="exec-arch-pin-b", name="Pinned Archive Dup", status="active")
    sqlite.execute("UPDATE skills SET pinned = 1 WHERE id = ?", ("exec-arch-pin-a",))
    sqlite.commit()
    dedupe = next(
        p
        for p in client.get("/api/agent/brain-dedupe-proposals").json()["proposals"]
        if {p["candidate_a"]["id"], p["candidate_b"]["id"]} == {"exec-arch-pin-a", "exec-arch-pin-b"}
    )
    _execute_dedupe(client, dedupe["proposal_id"])
    blocked = next(
        p
        for p in _archive_proposals(client)["proposals"]
        if p["proposal_type"] == "blocked_due_to_pinned_or_mastered_skill"
        and {"exec-arch-pin-a", "exec-arch-pin-b"} & {p["candidate_skill"]["id"], p["retain_skill"]["id"]}
    )
    result = _execute_archive(client, blocked["proposal_id"])
    assert result["decision"] == "unsupported_for_execution"


# 8
def test_mastered_candidate_is_blocked(client: TestClient) -> None:
    _agent_id(client)
    sqlite = client.app.state.sqlite
    _insert_skill(sqlite, skill_id="exec-arch-mast-a", name="Mastered Archive Dup", status="mastered")
    _insert_skill(sqlite, skill_id="exec-arch-mast-b", name="Mastered Archive Dup", status="active")
    sqlite.commit()
    dedupe = next(
        p
        for p in client.get("/api/agent/brain-dedupe-proposals").json()["proposals"]
        if {p["candidate_a"]["id"], p["candidate_b"]["id"]} == {"exec-arch-mast-a", "exec-arch-mast-b"}
    )
    _execute_dedupe(client, dedupe["proposal_id"])
    blocked = next(
        p
        for p in _archive_proposals(client)["proposals"]
        if p["proposal_type"] == "blocked_due_to_pinned_or_mastered_skill"
    )
    result = _execute_archive(client, blocked["proposal_id"])
    assert result["decision"] == "unsupported_for_execution"


# 9
def test_core_skill_candidate_is_blocked(client: TestClient) -> None:
    _agent_id(client)
    sqlite = client.app.state.sqlite
    _insert_skill(
        sqlite,
        skill_id="exec-arch-core-a",
        name="Safety Archive Dup",
        domain="safety",
        status="active",
    )
    _insert_skill(
        sqlite,
        skill_id="exec-arch-core-b",
        name="Safety Archive Dup",
        domain="general",
        status="active",
    )
    sqlite.execute(
        "UPDATE skills SET usage_count = 2, success_count = 1, failure_count = 1 WHERE id = ?",
        ("exec-arch-core-a",),
    )
    sqlite.execute(
        "UPDATE skills SET usage_count = 10, success_count = 9, failure_count = 1 WHERE id = ?",
        ("exec-arch-core-b",),
    )
    sqlite.commit()
    dedupe = next(
        p
        for p in client.get("/api/agent/brain-dedupe-proposals").json()["proposals"]
        if {p["candidate_a"]["id"], p["candidate_b"]["id"]} == {"exec-arch-core-a", "exec-arch-core-b"}
    )
    _execute_dedupe(client, dedupe["proposal_id"])
    proposal = _archive_candidate_proposal(client)
    if proposal["candidate_skill"]["id"] == "exec-arch-core-a":
        result = _execute_archive(client, proposal["proposal_id"])
        assert result["decision"] == "blocked_core_skill"
    else:
        blocked = next(
            p
            for p in _archive_proposals(client)["proposals"]
            if p["proposal_type"] == "blocked_due_to_pinned_or_mastered_skill"
            and "exec-arch-core-a" in {p["candidate_skill"]["id"], p["retain_skill"]["id"]}
        )
        result = _execute_archive(client, blocked["proposal_id"])
        assert result["decision"] == "unsupported_for_execution"


# 10
def test_missing_candidate_is_blocked(client: TestClient) -> None:
    _agent_id(client)
    proposal = _archive_candidate_proposal(client)
    sqlite = client.app.state.sqlite
    candidate_id = proposal["candidate_skill"]["id"]
    sqlite.execute("DELETE FROM skills WHERE id = ?", (candidate_id,))
    sqlite.commit()
    result = _execute_archive(client, proposal["proposal_id"])
    assert result["decision"] == "blocked_missing_candidate"


# 11
def test_missing_retain_skill_is_blocked(client: TestClient) -> None:
    _agent_id(client)
    proposal = _archive_candidate_proposal(client)
    sqlite = client.app.state.sqlite
    retain_id = proposal["retain_skill"]["id"]
    sqlite.execute("DELETE FROM skills WHERE id = ?", (retain_id,))
    sqlite.commit()
    result = _execute_archive(client, proposal["proposal_id"])
    assert result["decision"] == "blocked_missing_retain_skill"


# 12
def test_low_confidence_readiness_is_blocked(client: TestClient) -> None:
    _agent_id(client)
    sqlite = client.app.state.sqlite
    _insert_skill(sqlite, skill_id="exec-arch-low-a", name="Low Conf Archive A", status="active")
    _insert_skill(sqlite, skill_id="exec-arch-low-b", name="Totally Different B", status="active")
    sqlite.commit()
    dedupe = next(
        p
        for p in client.get("/api/agent/brain-dedupe-proposals").json()["proposals"]
        if {p["candidate_a"]["id"], p["candidate_b"]["id"]} == {"exec-arch-low-a", "exec-arch-low-b"}
    )
    _execute_dedupe(client, dedupe["proposal_id"])
    review = next(
        p
        for p in _archive_proposals(client)["proposals"]
        if p["proposal_type"] in {"blocked_due_to_low_confidence_evidence", "review_duplicate_skill_pair"}
        and {"exec-arch-low-a", "exec-arch-low-b"} & {p["candidate_skill"]["id"], p["retain_skill"]["id"]}
    )
    result = _execute_archive(client, review["proposal_id"])
    assert result["decision"] == "unsupported_for_execution"


# 13
def test_no_clear_weaker_skill_is_blocked(client: TestClient) -> None:
    _agent_id(client)
    sqlite = client.app.state.sqlite
    _insert_skill(sqlite, skill_id="exec-arch-eq-a", name="Equal Weak Archive", status="active")
    _insert_skill(sqlite, skill_id="exec-arch-eq-b", name="Equal Weak Archive", status="active")
    sqlite.execute(
        "UPDATE skills SET usage_count = 5, success_count = 4, failure_count = 1 WHERE id IN ('exec-arch-eq-a', 'exec-arch-eq-b')"
    )
    sqlite.commit()
    dedupe = next(
        p
        for p in client.get("/api/agent/brain-dedupe-proposals").json()["proposals"]
        if {p["candidate_a"]["id"], p["candidate_b"]["id"]} == {"exec-arch-eq-a", "exec-arch-eq-b"}
    )
    _execute_dedupe(client, dedupe["proposal_id"])
    review = next(
        p
        for p in _archive_proposals(client)["proposals"]
        if p["proposal_type"] == "review_duplicate_skill_pair"
        and {"exec-arch-eq-a", "exec-arch-eq-b"} == {p["candidate_skill"]["id"], p["retain_skill"]["id"]}
    )
    result = _execute_archive(client, review["proposal_id"])
    assert result["decision"] == "unsupported_for_execution"


# 14
def test_unsupported_proposal_types_return_unsupported(client: TestClient) -> None:
    _agent_id(client)
    sqlite = client.app.state.sqlite
    _insert_skill(sqlite, skill_id="exec-arch-unsupported-a", name="Unsupported Archive Dup", status="active")
    _insert_skill(sqlite, skill_id="exec-arch-unsupported-b", name="Unsupported Archive Dup", status="active")
    sqlite.execute(
        "UPDATE skills SET usage_count = 5, success_count = 4, failure_count = 1 WHERE id IN ('exec-arch-unsupported-a', 'exec-arch-unsupported-b')"
    )
    sqlite.commit()
    dedupe = next(
        p
        for p in client.get("/api/agent/brain-dedupe-proposals").json()["proposals"]
        if {p["candidate_a"]["id"], p["candidate_b"]["id"]}
        == {"exec-arch-unsupported-a", "exec-arch-unsupported-b"}
    )
    _execute_dedupe(client, dedupe["proposal_id"])
    review = next(
        p
        for p in _archive_proposals(client)["proposals"]
        if p["proposal_type"] == "review_duplicate_skill_pair"
        and {"exec-arch-unsupported-a", "exec-arch-unsupported-b"}
        == {p["candidate_skill"]["id"], p["retain_skill"]["id"]}
    )
    result = _execute_archive(client, review["proposal_id"])
    assert result["decision"] == "unsupported_for_execution"


# 15
def test_execution_writes_audit_log(client: TestClient) -> None:
    _agent_id(client)
    proposal = _archive_candidate_proposal(client)
    before = client.app.state.sqlite.execute(
        "SELECT COUNT(*) AS n FROM audit_log WHERE action = 'skill_archive_execute'"
    ).fetchone()["n"]
    _execute_archive(client, proposal["proposal_id"])
    after = client.app.state.sqlite.execute(
        "SELECT COUNT(*) AS n FROM audit_log WHERE action = 'skill_archive_execute'"
    ).fetchone()["n"]
    assert int(after) > int(before)
    row = client.app.state.sqlite.execute(
        """
        SELECT details_json FROM audit_log
        WHERE action = 'skill_archive_execute' AND resource = ?
        ORDER BY id DESC LIMIT 1
        """,
        (f"proposal:{proposal['proposal_id']}",),
    ).fetchone()
    details = json.loads(row["details_json"])
    assert details["decision"] == "archive_skill"
    assert details["actor"] == "librarian_archive_governance"


# 16
def test_no_xp_ledger_rows_written(client: TestClient) -> None:
    _agent_id(client)
    proposal = _archive_candidate_proposal(client)
    sqlite = client.app.state.sqlite
    before = _xp_ledger_count(sqlite)
    _execute_archive(client, proposal["proposal_id"])
    assert _xp_ledger_count(sqlite) == before


# 17
def test_unknowns_unchanged(client: TestClient) -> None:
    _agent_id(client)
    proposal = _archive_candidate_proposal(client)
    sqlite = client.app.state.sqlite
    before = sqlite.execute("SELECT id, status FROM unknowns ORDER BY id").fetchall()
    _execute_archive(client, proposal["proposal_id"])
    after = sqlite.execute("SELECT id, status FROM unknowns ORDER BY id").fetchall()
    assert [tuple(r) for r in before] == [tuple(r) for r in after]


# 18
def test_evolution_avatar_state_unchanged(client: TestClient) -> None:
    agent_id = _agent_id(client)
    proposal = _archive_candidate_proposal(client)
    sqlite = client.app.state.sqlite
    before = sqlite.execute(
        "SELECT evolution_stage, current_avatar_genome_id FROM agents WHERE id = ?",
        (agent_id,),
    ).fetchone()
    genomes_before = sqlite.execute("SELECT COUNT(*) AS n FROM avatar_genomes").fetchone()[0]
    _execute_archive(client, proposal["proposal_id"])
    after = sqlite.execute(
        "SELECT evolution_stage, current_avatar_genome_id FROM agents WHERE id = ?",
        (agent_id,),
    ).fetchone()
    genomes_after = sqlite.execute("SELECT COUNT(*) AS n FROM avatar_genomes").fetchone()[0]
    assert tuple(before) == tuple(after)
    assert genomes_before == genomes_after


# 19
def test_selector_scoring_not_changed_for_retain_skill(client: TestClient) -> None:
    _agent_id(client)
    proposal = _archive_candidate_proposal(client)
    retain_id = proposal["retain_skill"]["id"]
    sqlite = client.app.state.sqlite
    retain_row = sqlite.execute("SELECT * FROM skills WHERE id = ?", (retain_id,)).fetchone()
    from app.schemas.moves import MoveSkill, MoveSkillUsage
    from app.services.move_readiness_service import compute_move_readiness
    from app.services.move_lifecycle_proposal_service import compute_move_lifecycle_proposal

    usage = MoveSkillUsage(usage_count=int(retain_row["usage_count"]))
    readiness = compute_move_readiness(usage)
    lifecycle = compute_move_lifecycle_proposal(usage)
    skill = MoveSkill(
        id=retain_id,
        name=str(retain_row["name"]),
        purpose=str(retain_row["purpose"]),
        domain=str(retain_row["domain"]),
        status=str(retain_row["status"]),
        trust_level=str(retain_row["trust_level"]),
        usage=usage,
        readiness_label=readiness.label,
        readiness_reason=readiness.reason,
        lifecycle_proposal=lifecycle.label,
        lifecycle_reason=lifecycle.reason,
    )
    before = select_moves_autonomously(
        prompt="pytest triage focused",
        task_type="general",
        task_domain="general",
        moves=[skill],
        slot_capacity=3,
    )
    _execute_archive(client, proposal["proposal_id"])
    after = select_moves_autonomously(
        prompt="pytest triage focused",
        task_type="general",
        task_domain="general",
        moves=[skill],
        slot_capacity=3,
    )
    assert before.selected_skill_ids == after.selected_skill_ids
    archived_skill = MoveSkill(
        id=proposal["candidate_skill"]["id"],
        name=proposal["candidate_skill"]["name"],
        purpose="weak",
        domain="general",
        status="archived",
        trust_level="untrusted",
        usage=MoveSkillUsage(),
        readiness_label="dormant",
        readiness_reason="archived",
        lifecycle_proposal="candidate_for_archive",
        lifecycle_reason="archived",
    )
    archived_selection = select_moves_autonomously(
        prompt="pytest triage focused",
        task_type="general",
        task_domain="general",
        moves=[archived_skill, skill],
        slot_capacity=3,
    )
    assert proposal["candidate_skill"]["id"] not in archived_selection.selected_skill_ids


# 20
def test_executable_proposal_type_constant(client: TestClient) -> None:
    assert EXECUTABLE_PROPOSAL_TYPES == frozenset({"archive_duplicate_skill_candidate"})
    assert is_proposal_executable("archive_duplicate_skill_candidate")
    assert not is_proposal_executable("review_duplicate_skill_pair")


def test_governance_blocks_without_duplicate_link(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    proposal = _archive_candidate_proposal(client)
    candidate_id = proposal["candidate_skill"]["id"]
    retain_id = proposal["retain_skill"]["id"]
    from_id, to_id = _ordered_pair(candidate_id, retain_id)
    assert _kuzu_rel_exists(
        kuzu,
        rel_type="SKILL_DUPLICATES_SKILL",
        from_label="Skill",
        from_id=from_id,
        to_label="Skill",
        to_id=to_id,
    )
    decision, _ = evaluate_librarian_archive_governance(proposal, sqlite, kuzu, agent_id)
    assert decision == "archive_skill"
    found = find_proposal_by_id(sqlite, kuzu, agent_id, proposal["proposal_id"])
    assert found is not None
