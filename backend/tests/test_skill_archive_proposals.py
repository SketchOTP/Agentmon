"""Skill Archive Proposal tests (D-080). Proposal-only; no mutation."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.services.skill_archive_proposal_service import (
    MAX_PROPOSALS,
    _proposal_id,
    build_skill_archive_proposals,
)
from tests.conftest import complete_origin
from tests.test_brain_dedupe_execution import (
    _duplicate_skill_proposal,
    _execute,
    _tombstone_risk_proposal,
)
from tests.test_brain_dedupe_proposals import _insert_skill
from tests.test_skillsmith_proposal import _xp_ledger_count


def _agent_id(client: TestClient) -> str:
    return complete_origin(client)["agent_id"]


def _archive_proposals(client: TestClient) -> dict:
    response = client.get("/api/agent/skill-archive-proposals")
    assert response.status_code == 200, response.text
    return response.json()


def _linked_duplicate_pair_with_usage(client: TestClient) -> tuple[str, str]:
    sqlite = client.app.state.sqlite
    retain_id = "arch-strong-skill"
    candidate_id = "arch-weak-skill"
    _insert_skill(
        sqlite,
        skill_id=retain_id,
        name="Focused Pytest Triage",
        procedure="step one\nstep two\nstep three",
        status="active",
    )
    _insert_skill(
        sqlite,
        skill_id=candidate_id,
        name="Focused Pytest Triage",
        procedure="step one\nstep two\nstep three",
        status="active",
    )
    sqlite.execute(
        "UPDATE skills SET usage_count = 12, success_count = 10, failure_count = 1, success_rate = 0.83 WHERE id = ?",
        (retain_id,),
    )
    sqlite.execute(
        "UPDATE skills SET usage_count = 4, success_count = 1, failure_count = 3, success_rate = 0.25 WHERE id = ?",
        (candidate_id,),
    )
    sqlite.commit()

    payload = client.get("/api/agent/brain-dedupe-proposals").json()
    proposal = next(
        p
        for p in payload["proposals"]
        if p["proposal_type"] == "duplicate_skills"
        and {p["candidate_a"]["id"], p["candidate_b"]["id"]} == {retain_id, candidate_id}
    )
    assert _execute(client, proposal["proposal_id"])["decision"] == "execute_link"
    return retain_id, candidate_id


# 1
def test_mature_duplicate_produces_archive_candidate_proposal(client: TestClient) -> None:
    _agent_id(client)
    retain_id, candidate_id = _linked_duplicate_pair_with_usage(client)
    payload = _archive_proposals(client)
    matches = [
        p
        for p in payload["proposals"]
        if p["proposal_type"] == "archive_duplicate_skill_candidate"
        and p["candidate_skill"]["id"] == candidate_id
        and p["retain_skill"]["id"] == retain_id
    ]
    assert len(matches) == 1
    proposal = matches[0]
    assert proposal["execution_supported"] is False
    assert proposal["evidence"]["dedupe_readiness_id"]
    assert proposal["evidence"]["dedupe_link_type"] == "SKILL_DUPLICATES_SKILL"


# 2
def test_equal_usage_returns_review_pair_not_archive(client: TestClient) -> None:
    _agent_id(client)
    sqlite = client.app.state.sqlite
    _insert_skill(sqlite, skill_id="arch-eq-a", name="Equal Dup Move", status="active")
    _insert_skill(sqlite, skill_id="arch-eq-b", name="Equal Dup Move", status="active")
    sqlite.execute("UPDATE skills SET usage_count = 5, success_count = 4, failure_count = 1 WHERE id IN ('arch-eq-a', 'arch-eq-b')")
    sqlite.commit()
    proposal = next(
        p
        for p in client.get("/api/agent/brain-dedupe-proposals").json()["proposals"]
        if {p["candidate_a"]["id"], p["candidate_b"]["id"]} == {"arch-eq-a", "arch-eq-b"}
    )
    _execute(client, proposal["proposal_id"])
    payload = _archive_proposals(client)
    types = {p["proposal_type"] for p in payload["proposals"] if {p["candidate_skill"]["id"], p["retain_skill"]["id"]} == {"arch-eq-a", "arch-eq-b"}}
    assert "archive_duplicate_skill_candidate" not in types
    assert "review_duplicate_skill_pair" in types or "keep_both_due_to_distinct_usage" in types


# 3
def test_pinned_skill_never_proposed_for_archive(client: TestClient) -> None:
    _agent_id(client)
    sqlite = client.app.state.sqlite
    _insert_skill(sqlite, skill_id="arch-pin-a", name="Pinned Dup", status="active")
    _insert_skill(sqlite, skill_id="arch-pin-b", name="Pinned Dup", status="active")
    sqlite.execute("UPDATE skills SET pinned = 1 WHERE id = ?", ("arch-pin-a",))
    sqlite.commit()
    proposal = next(
        p
        for p in client.get("/api/agent/brain-dedupe-proposals").json()["proposals"]
        if {p["candidate_a"]["id"], p["candidate_b"]["id"]} == {"arch-pin-a", "arch-pin-b"}
    )
    _execute(client, proposal["proposal_id"])
    payload = _archive_proposals(client)
    for proposal in payload["proposals"]:
        if proposal["candidate_skill"]["id"] == "arch-pin-a":
            assert proposal["proposal_type"] != "archive_duplicate_skill_candidate"
        if proposal["retain_skill"]["id"] == "arch-pin-a":
            assert proposal["proposal_type"] != "archive_duplicate_skill_candidate"
    blocked = [
        p
        for p in payload["proposals"]
        if p["proposal_type"] == "blocked_due_to_pinned_or_mastered_skill"
        and {"arch-pin-a", "arch-pin-b"} & {p["candidate_skill"]["id"], p["retain_skill"]["id"]}
    ]
    assert blocked


# 4
def test_mastered_skill_never_proposed_for_archive(client: TestClient) -> None:
    _agent_id(client)
    sqlite = client.app.state.sqlite
    _insert_skill(sqlite, skill_id="arch-mast-a", name="Mastered Dup", status="mastered")
    _insert_skill(sqlite, skill_id="arch-mast-b", name="Mastered Dup", status="active")
    sqlite.commit()
    proposal = next(
        p
        for p in client.get("/api/agent/brain-dedupe-proposals").json()["proposals"]
        if {p["candidate_a"]["id"], p["candidate_b"]["id"]} == {"arch-mast-a", "arch-mast-b"}
    )
    _execute(client, proposal["proposal_id"])
    payload = _archive_proposals(client)
    assert not any(
        p["proposal_type"] == "archive_duplicate_skill_candidate"
        and p["candidate_skill"]["id"] == "arch-mast-a"
        for p in payload["proposals"]
    )
    assert any(p["proposal_type"] == "blocked_due_to_pinned_or_mastered_skill" for p in payload["proposals"])


# 5
def test_low_confidence_readiness_blocks_archive_proposal(client: TestClient) -> None:
    _agent_id(client)
    proposal = _duplicate_skill_proposal(client)
    id_a, id_b = proposal["candidate_a"]["id"], proposal["candidate_b"]["id"]
    assert _execute(client, proposal["proposal_id"])["decision"] == "execute_link"
    sqlite = client.app.state.sqlite
    sqlite.execute(
        "UPDATE skills SET name = ?, purpose = ?, procedure = ?, domain = ? WHERE id = ?",
        ("Totally Different Widget", "unrelated purpose text", "unrelated steps", "research", id_b),
    )
    sqlite.commit()
    payload = _archive_proposals(client)
    pair_proposals = [
        p
        for p in payload["proposals"]
        if {p["candidate_skill"]["id"], p["retain_skill"]["id"]} == {id_a, id_b}
    ]
    assert pair_proposals
    assert not any(
        p["proposal_type"] == "archive_duplicate_skill_candidate" for p in pair_proposals
    )
    assert any(
        p["proposal_type"]
        in {"blocked_due_to_low_confidence_evidence", "review_duplicate_skill_pair"}
        for p in pair_proposals
    )


# 6
def test_tombstone_risk_produces_review_not_archive(client: TestClient) -> None:
    _agent_id(client)
    proposal = _tombstone_risk_proposal(client)
    _execute(client, proposal["proposal_id"])
    payload = _archive_proposals(client)
    matches = [p for p in payload["proposals"] if p["proposal_type"] == "review_tombstone_resurrection_candidate"]
    assert matches
    assert all(p["execution_supported"] is False for p in matches)


# 7
def test_proposal_includes_candidate_and_retain_skills(client: TestClient) -> None:
    _agent_id(client)
    _linked_duplicate_pair_with_usage(client)
    payload = _archive_proposals(client)
    proposal = next(p for p in payload["proposals"] if p["proposal_type"] == "archive_duplicate_skill_candidate")
    assert proposal["candidate_skill"]["id"]
    assert proposal["candidate_skill"]["name"]
    assert proposal["retain_skill"]["id"]
    assert proposal["retain_skill"]["name"]


# 8
def test_proposal_includes_dedupe_readiness_provenance(client: TestClient) -> None:
    _agent_id(client)
    _linked_duplicate_pair_with_usage(client)
    payload = _archive_proposals(client)
    proposal = next(p for p in payload["proposals"] if p["proposal_type"] == "archive_duplicate_skill_candidate")
    assert proposal["evidence"]["dedupe_readiness_id"]
    assert proposal["evidence"]["dedupe_link_type"] == "SKILL_DUPLICATES_SKILL"
    assert proposal["reasons"]


# 9
def test_proposal_ids_are_deterministic(client: TestClient) -> None:
    agent_id = _agent_id(client)
    _linked_duplicate_pair_with_usage(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    first = build_skill_archive_proposals(sqlite, kuzu, agent_id)
    second = build_skill_archive_proposals(sqlite, kuzu, agent_id)
    assert [p["proposal_id"] for p in first["proposals"]] == [p["proposal_id"] for p in second["proposals"]]
    match = next(p for p in first["proposals"] if p["proposal_type"] == "archive_duplicate_skill_candidate")
    expected = _proposal_id(
        match["proposal_type"],
        match["candidate_skill"]["id"],
        match["retain_skill"]["id"],
        match["evidence"]["dedupe_readiness_id"],
    )
    assert match["proposal_id"] == expected


# 10
def test_proposal_list_is_bounded(client: TestClient) -> None:
    _agent_id(client)
    payload = _archive_proposals(client)
    assert len(payload["proposals"]) <= MAX_PROPOSALS
    assert payload["bounds"]["max_proposals"] == MAX_PROPOSALS


# 11
def test_endpoint_writes_no_xp_ledger_rows(client: TestClient) -> None:
    _agent_id(client)
    _linked_duplicate_pair_with_usage(client)
    sqlite = client.app.state.sqlite
    before = _xp_ledger_count(sqlite)
    _archive_proposals(client)
    assert _xp_ledger_count(sqlite) == before


# 12
def test_endpoint_does_not_mutate_skill_rows(client: TestClient) -> None:
    _agent_id(client)
    _linked_duplicate_pair_with_usage(client)
    sqlite = client.app.state.sqlite
    before = sqlite.execute(
        "SELECT id, status, trust_level, procedure, usage_count, success_count, failure_count FROM skills ORDER BY id"
    ).fetchall()
    _archive_proposals(client)
    after = sqlite.execute(
        "SELECT id, status, trust_level, procedure, usage_count, success_count, failure_count FROM skills ORDER BY id"
    ).fetchall()
    assert [tuple(r) for r in before] == [tuple(r) for r in after]


# 13
def test_endpoint_does_not_mutate_kuzu_graph(client: TestClient) -> None:
    _agent_id(client)
    _linked_duplicate_pair_with_usage(client)
    kuzu = client.app.state.kuzu

    def _edge_count() -> int:
        return int(
            kuzu.execute("MATCH ()-[r:SKILL_DUPLICATES_SKILL]->() RETURN COUNT(r)").get_next()[0]
        )

    before = _edge_count()
    _archive_proposals(client)
    assert _edge_count() == before


# 14
def test_endpoint_does_not_change_autonomous_move_selection(client: TestClient) -> None:
    _agent_id(client)
    _linked_duplicate_pair_with_usage(client)
    before = client.get("/api/moves").json()
    sqlite = client.app.state.sqlite
    usage_before = sqlite.execute("SELECT COUNT(*) AS n FROM skill_usage").fetchone()["n"]
    _archive_proposals(client)
    after = client.get("/api/moves").json()
    usage_after = sqlite.execute("SELECT COUNT(*) AS n FROM skill_usage").fetchone()["n"]
    assert before == after
    assert usage_before == usage_after


# 15
def test_endpoint_does_not_mutate_evolution_avatar_or_unknowns(client: TestClient) -> None:
    agent_id = _agent_id(client)
    _linked_duplicate_pair_with_usage(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    before_stage = sqlite.execute(
        "SELECT evolution_stage, current_avatar_genome_id FROM agents WHERE id = ?",
        (agent_id,),
    ).fetchone()
    unknowns_before = sqlite.execute("SELECT id, status FROM unknowns ORDER BY id").fetchall()
    events_before = kuzu.execute("MATCH (e:EvolutionEvent) RETURN COUNT(e)").get_next()[0]
    genomes_before = sqlite.execute("SELECT COUNT(*) AS n FROM avatar_genomes").fetchone()[0]
    images_before = sqlite.execute("SELECT COUNT(*) AS n FROM avatar_images").fetchone()[0]

    _archive_proposals(client)

    after_stage = sqlite.execute(
        "SELECT evolution_stage, current_avatar_genome_id FROM agents WHERE id = ?",
        (agent_id,),
    ).fetchone()
    unknowns_after = sqlite.execute("SELECT id, status FROM unknowns ORDER BY id").fetchall()
    events_after = kuzu.execute("MATCH (e:EvolutionEvent) RETURN COUNT(e)").get_next()[0]
    genomes_after = sqlite.execute("SELECT COUNT(*) AS n FROM avatar_genomes").fetchone()[0]
    images_after = sqlite.execute("SELECT COUNT(*) AS n FROM avatar_images").fetchone()[0]

    assert after_stage == before_stage
    assert unknowns_after == unknowns_before
    assert events_after == events_before
    assert genomes_after == genomes_before
    assert images_after == images_before
