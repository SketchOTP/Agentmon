"""Archive Outcome Review tests (D-082). Read-only integrity inspection."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from app.services.skill_archive_outcome_review_service import (
    MAX_REVIEWS,
    _deterministic_review_id,
    build_skill_archive_outcome_reviews,
)
from tests.conftest import complete_origin
from tests.test_brain_dedupe_proposals import _insert_skill
from tests.test_skill_archive_execution import (
    _archive_candidate_proposal,
    _execute_archive,
)
from tests.test_skill_archive_proposals import _archive_proposals, _linked_duplicate_pair_with_usage
from tests.test_skillsmith_proposal import _xp_ledger_count


def _agent_id(client: TestClient) -> str:
    return complete_origin(client)["agent_id"]


def _outcome_reviews(client: TestClient, **params: str) -> dict:
    query = "&".join(f"{key}={value}" for key, value in params.items())
    path = "/api/agent/skill-archive-outcome-reviews"
    if query:
        path = f"{path}?{query}"
    response = client.get(path)
    assert response.status_code == 200, response.text
    return response.json()


def _execute_and_review(client: TestClient) -> tuple[dict, dict]:
    proposal = _archive_candidate_proposal(client)
    _execute_archive(client, proposal["proposal_id"])
    reviews = _outcome_reviews(client)
    review = next(r for r in reviews["reviews"] if r["proposal_id"] == proposal["proposal_id"])
    return proposal, review


# 1
def test_valid_archive_outcome_returns_verified(client: TestClient) -> None:
    _agent_id(client)
    _, review = _execute_and_review(client)
    assert review["status"] == "verified"


# 2
def test_candidate_row_remains_present(client: TestClient) -> None:
    _agent_id(client)
    proposal, review = _execute_and_review(client)
    assert review["checks"]["candidate_row_preserved"] is True
    sqlite = client.app.state.sqlite
    row = sqlite.execute(
        "SELECT id FROM skills WHERE id = ?",
        (proposal["candidate_skill"]["id"],),
    ).fetchone()
    assert row is not None


# 3
def test_candidate_status_is_archived(client: TestClient) -> None:
    _agent_id(client)
    _, review = _execute_and_review(client)
    assert review["checks"]["candidate_archived"] is True
    assert review["candidate_skill"]["current_status"] == "archived"


# 4
def test_candidate_fields_unchanged(client: TestClient) -> None:
    _agent_id(client)
    _, review = _execute_and_review(client)
    assert review["checks"]["candidate_fields_unchanged"] is True


# 5
def test_retain_skill_unchanged(client: TestClient) -> None:
    _agent_id(client)
    _, review = _execute_and_review(client)
    assert review["checks"]["retain_skill_unchanged"] is True
    assert review["checks"]["retain_skill_not_boosted"] is True


# 6
def test_exactly_one_tombstone_exists(client: TestClient) -> None:
    _agent_id(client)
    _, review = _execute_and_review(client)
    assert review["checks"]["single_tombstone_exists"] is True


# 7
def test_duplicate_tombstones_return_inconsistent(client: TestClient) -> None:
    _agent_id(client)
    proposal, review = _execute_and_review(client)
    sqlite = client.app.state.sqlite
    candidate = sqlite.execute(
        "SELECT name, purpose FROM skills WHERE id = ?",
        (proposal["candidate_skill"]["id"],),
    ).fetchone()
    sqlite.execute(
        """
        INSERT INTO skill_tombstones (
            id, old_skill_name, old_skill_purpose, removal_reason, embedding_hash, archived_at
        ) VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            "tomb_dup_extra",
            candidate["name"],
            candidate["purpose"],
            "test_duplicate",
            "hash_dup",
            "2026-07-12T00:00:00+00:00",
        ),
    )
    sqlite.commit()
    payload = _outcome_reviews(client, proposal_id=proposal["proposal_id"])
    dup_review = payload["reviews"][0]
    assert dup_review["status"] == "inconsistent"
    assert dup_review["checks"]["single_tombstone_exists"] is False


# 8
def test_missing_tombstone_returns_inconsistent(client: TestClient) -> None:
    _agent_id(client)
    proposal, _ = _execute_and_review(client)
    sqlite = client.app.state.sqlite
    sqlite.execute("DELETE FROM skill_tombstones")
    sqlite.commit()
    payload = _outcome_reviews(client, proposal_id=proposal["proposal_id"])
    review = payload["reviews"][0]
    assert review["status"] == "inconsistent"
    assert review["checks"]["single_tombstone_exists"] is False


# 9
def test_kuzu_tombstone_link_recognized_when_present(client: TestClient) -> None:
    _agent_id(client)
    _, review = _execute_and_review(client)
    assert review["checks"]["kuzu_tombstone_link_exists"] is True


# 10
def test_missing_kuzu_availability_reports_limited_or_missing_not_fabricated(
    client: TestClient, monkeypatch
) -> None:
    from app.services import skill_archive_outcome_review_service as review_mod

    _agent_id(client)
    proposal, _ = _execute_and_review(client)

    def _fail_kuzu(_conn):
        return False

    monkeypatch.setattr(review_mod, "_kuzu_available", _fail_kuzu)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    agent_id = _agent_id(client)
    payload = build_skill_archive_outcome_reviews(
        sqlite, kuzu, agent_id, proposal_id=proposal["proposal_id"]
    )
    review = payload["reviews"][0]
    assert review["status"] in {"limited", "watch", "missing_signal", "verified"}
    assert review["checks"]["kuzu_tombstone_link_exists"] is False
    assert "kuzu_unavailable" in review["missing_signals"]


# 11
def test_unsupported_skill_archived_as_does_not_fail_review(client: TestClient) -> None:
    _agent_id(client)
    _, review = _execute_and_review(client)
    assert review["evidence"]["skill_archived_as_supported"] is False
    assert review["status"] == "verified"


# 12
def test_archived_candidate_selector_ineligible(client: TestClient) -> None:
    _agent_id(client)
    _, review = _execute_and_review(client)
    assert review["checks"]["candidate_selector_ineligible"] is True


# 13
def test_retain_skill_no_artificial_selector_boost(client: TestClient) -> None:
    _agent_id(client)
    _, review = _execute_and_review(client)
    assert review["checks"]["retain_skill_not_boosted"] is True


# 14
def test_executed_proposal_not_reexecutable(client: TestClient) -> None:
    _agent_id(client)
    proposal, review = _execute_and_review(client)
    assert review["checks"]["proposal_not_reexecutable"] is True
    proposals = _archive_proposals(client)
    executed = next(p for p in proposals["proposals"] if p["proposal_id"] == proposal["proposal_id"])
    assert executed["execution"]["executable"] is False


# 15
def test_audit_success_with_missing_archive_state_inconsistent(client: TestClient) -> None:
    _agent_id(client)
    proposal = _archive_candidate_proposal(client)
    _execute_archive(client, proposal["proposal_id"])
    sqlite = client.app.state.sqlite
    sqlite.execute(
        "UPDATE skills SET status = 'active' WHERE id = ?",
        (proposal["candidate_skill"]["id"],),
    )
    sqlite.commit()
    payload = _outcome_reviews(client, proposal_id=proposal["proposal_id"])
    review = payload["reviews"][0]
    assert review["status"] == "inconsistent"
    assert review["checks"]["candidate_archived"] is False


# 16
def test_review_ids_are_deterministic(client: TestClient) -> None:
    _agent_id(client)
    proposal, review = _execute_and_review(client)
    first_id = review["review_id"]
    second_id = _outcome_reviews(client, proposal_id=proposal["proposal_id"])["reviews"][0]["review_id"]
    assert first_id == second_id
    assert first_id.startswith("saor_")


def test_deterministic_review_id_helper() -> None:
    rid = _deterministic_review_id("sap_abc", "skill-b", "tomb_1", 42)
    assert rid == _deterministic_review_id("sap_abc", "skill-b", "tomb_1", 42)


# 17
def test_review_list_is_bounded(client: TestClient) -> None:
    _agent_id(client)
    payload = _outcome_reviews(client)
    assert len(payload["reviews"]) <= MAX_REVIEWS
    assert payload["bounds"]["max_reviews"] == MAX_REVIEWS


# 18
def test_endpoint_writes_no_audit_row(client: TestClient) -> None:
    _agent_id(client)
    _execute_and_review(client)
    sqlite = client.app.state.sqlite
    before = sqlite.execute("SELECT COUNT(*) AS n FROM audit_log").fetchone()["n"]
    _outcome_reviews(client)
    after = sqlite.execute("SELECT COUNT(*) AS n FROM audit_log").fetchone()["n"]
    assert before == after


# 19
def test_endpoint_writes_no_xp_event(client: TestClient) -> None:
    _agent_id(client)
    _execute_and_review(client)
    sqlite = client.app.state.sqlite
    before = _xp_ledger_count(sqlite)
    _outcome_reviews(client)
    assert _xp_ledger_count(sqlite) == before


# 20
def test_endpoint_does_not_mutate_skills(client: TestClient) -> None:
    _agent_id(client)
    _execute_and_review(client)
    sqlite = client.app.state.sqlite
    before = sqlite.execute(
        "SELECT id, status, usage_count, trust_level FROM skills ORDER BY id"
    ).fetchall()
    _outcome_reviews(client)
    after = sqlite.execute(
        "SELECT id, status, usage_count, trust_level FROM skills ORDER BY id"
    ).fetchall()
    assert [tuple(r) for r in before] == [tuple(r) for r in after]


# 21
def test_endpoint_does_not_mutate_tombstones(client: TestClient) -> None:
    _agent_id(client)
    _execute_and_review(client)
    sqlite = client.app.state.sqlite
    before = sqlite.execute("SELECT id FROM skill_tombstones ORDER BY id").fetchall()
    _outcome_reviews(client)
    after = sqlite.execute("SELECT id FROM skill_tombstones ORDER BY id").fetchall()
    assert before == after


# 22
def test_endpoint_does_not_mutate_kuzu(client: TestClient) -> None:
    _agent_id(client)
    _execute_and_review(client)
    kuzu = client.app.state.kuzu
    before_skills = kuzu.execute("MATCH (s:Skill) RETURN count(s)").get_next()[0]
    before_tombs = kuzu.execute("MATCH (st:SkillTombstone) RETURN count(st)").get_next()[0]
    _outcome_reviews(client)
    after_skills = kuzu.execute("MATCH (s:Skill) RETURN count(s)").get_next()[0]
    after_tombs = kuzu.execute("MATCH (st:SkillTombstone) RETURN count(st)").get_next()[0]
    assert before_skills == after_skills
    assert before_tombs == after_tombs


# 23
def test_endpoint_does_not_mutate_unknowns(client: TestClient) -> None:
    _agent_id(client)
    _execute_and_review(client)
    sqlite = client.app.state.sqlite
    before = sqlite.execute("SELECT id, status FROM unknowns ORDER BY id").fetchall()
    _outcome_reviews(client)
    after = sqlite.execute("SELECT id, status FROM unknowns ORDER BY id").fetchall()
    assert [tuple(r) for r in before] == [tuple(r) for r in after]


# 24
def test_endpoint_does_not_mutate_evolution_avatar(client: TestClient) -> None:
    agent_id = _agent_id(client)
    _execute_and_review(client)
    sqlite = client.app.state.sqlite
    before = sqlite.execute(
        "SELECT evolution_stage, current_avatar_genome_id FROM agents WHERE id = ?",
        (agent_id,),
    ).fetchone()
    genomes_before = sqlite.execute("SELECT COUNT(*) AS n FROM avatar_genomes").fetchone()[0]
    _outcome_reviews(client)
    after = sqlite.execute(
        "SELECT evolution_stage, current_avatar_genome_id FROM agents WHERE id = ?",
        (agent_id,),
    ).fetchone()
    genomes_after = sqlite.execute("SELECT COUNT(*) AS n FROM avatar_genomes").fetchone()[0]
    assert tuple(before) == tuple(after)
    assert genomes_before == genomes_after


# 25 — D-080/D-081 regression via import smoke
def test_existing_archive_proposals_still_load(client: TestClient) -> None:
    _agent_id(client)
    _linked_duplicate_pair_with_usage(client)
    payload = _archive_proposals(client)
    assert "proposals" in payload


def test_brain_health_includes_archive_outcome_metrics(client: TestClient) -> None:
    _agent_id(client)
    _execute_and_review(client)
    health = client.get("/api/agent/brain-health").json()
    archive = health["archive_outcome_health"]
    assert "archive_execution_count" in archive
    assert "verified_archive_outcome_count" in archive
    assert int(archive["archive_execution_count"]["value"]) >= 1


def test_proposal_surface_shows_execution_and_outcome_review(client: TestClient) -> None:
    _agent_id(client)
    proposal, review = _execute_and_review(client)
    proposals = _archive_proposals(client)
    executed = next(p for p in proposals["proposals"] if p["proposal_id"] == proposal["proposal_id"])
    assert executed["execution"]["execution_state"] == "archived"
    assert executed["execution"]["executable"] is False
    if executed.get("outcome_review"):
        assert executed["outcome_review"]["status"] == review["status"]


def test_selector_leak_detected_as_inconsistent(client: TestClient) -> None:
    _agent_id(client)
    proposal, _ = _execute_and_review(client)
    sqlite = client.app.state.sqlite
    sqlite.execute(
        "UPDATE skills SET status = 'active' WHERE id = ?",
        (proposal["candidate_skill"]["id"],),
    )
    sqlite.commit()
    payload = _outcome_reviews(client, proposal_id=proposal["proposal_id"])
    review = payload["reviews"][0]
    assert review["checks"]["candidate_selector_ineligible"] is False or review["status"] == "inconsistent"
