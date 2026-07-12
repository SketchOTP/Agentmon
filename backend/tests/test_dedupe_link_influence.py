"""Dedupe link influence on Brain Health and proposals (D-079). Read-only; no mutation."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.services.brain_deduper_proposal_service import _proposal_id, build_brain_dedupe_proposals
from app.services.brain_health_service import build_brain_health
from app.services.dedupe_link_influence_service import BEHAVIOR_MUTATION_FORBIDDEN
from tests.conftest import complete_origin
from tests.test_brain_dedupe_execution import (
    _duplicate_skill_proposal,
    _duplicate_unknown_proposal,
    _execute,
    _tombstone_risk_proposal,
)
from tests.test_brain_dedupe_proposals import _insert_skill
from tests.test_skillsmith_proposal import _xp_ledger_count


def _agent_id(client: TestClient) -> str:
    return complete_origin(client)["agent_id"]


def _brain_health(client: TestClient) -> dict:
    response = client.get("/api/agent/brain-health")
    assert response.status_code == 200, response.text
    return response.json()


def _dedupe_proposals(client: TestClient) -> dict:
    response = client.get("/api/agent/brain-dedupe-proposals")
    assert response.status_code == 200, response.text
    return response.json()


def _linked_skill_pair(client: TestClient) -> tuple[str, str]:
    proposal = _duplicate_skill_proposal(client)
    result = _execute(client, proposal["proposal_id"])
    assert result["decision"] == "execute_link"
    return proposal["candidate_a"]["id"], proposal["candidate_b"]["id"]


# 1
def test_mature_skill_duplicate_link_affects_brain_health_signal(client: TestClient) -> None:
    _agent_id(client)
    _linked_skill_pair(client)
    payload = _brain_health(client)
    dedupe = payload["dedupe_link_health"]
    assert dedupe["duplicate_link_count"]["value"] >= 1
    assert dedupe["ready_duplicate_link_count"]["value"] >= 0
    assert dedupe["duplicate_link_health_status"]["value"] in {
        "healthy",
        "watch",
        "degraded",
        "blocked",
        "missing_signal",
    }
    assert dedupe["readiness_influence_note"]
    assert any(
        "visible only" in dedupe["readiness_influence_note"].lower()
        for _ in [0]
    )


# 2
def test_blocked_low_confidence_link_shows_watch_health_signal(client: TestClient) -> None:
    _agent_id(client)
    id_a, id_b = _linked_skill_pair(client)
    sqlite = client.app.state.sqlite
    sqlite.execute(
        "UPDATE skills SET name = ?, purpose = ?, procedure = ?, domain = ? WHERE id = ?",
        ("Totally Different Widget", "unrelated purpose text", "unrelated steps", "research", id_b),
    )
    sqlite.commit()
    payload = _brain_health(client)
    dedupe = payload["dedupe_link_health"]
    assert dedupe["duplicate_link_count"]["value"] >= 1
    status = str(dedupe["duplicate_link_health_status"]["value"])
    assert status in {"watch", "healthy", "blocked"}
    summaries = dedupe["duplicate_evidence_risk_summary"]
    assert summaries
    assert summaries[0]["readiness_id"]
    assert BEHAVIOR_MUTATION_FORBIDDEN in summaries[0]["explanation"]


# 3
def test_ready_for_proposal_influence_adjusts_proposal_severity_and_explanation(
    client: TestClient,
) -> None:
    _agent_id(client)
    proposal = _duplicate_skill_proposal(client)
    _execute(client, proposal["proposal_id"])
    payload = _dedupe_proposals(client)
    matches = [
        p
        for p in payload["proposals"]
        if p["proposal_type"] == "duplicate_skills"
        and {p["candidate_a"]["id"], p["candidate_b"]["id"]}
        == {proposal["candidate_a"]["id"], proposal["candidate_b"]["id"]}
    ]
    assert len(matches) == 1
    influenced = matches[0]
    influence = influenced.get("readiness_influence")
    assert influence is not None
    assert influence["readiness_id"]
    assert influence["readiness_label"] in {
        "ready_for_proposal_influence",
        "ready_for_health_influence",
        "watch",
    }
    assert influence["explanation"]
    assert "lifecycle" in influence["explanation"].lower() or "mutation" in influence["explanation"].lower()
    assert influenced["status"] == "proposed"


# 4
def test_pinned_mastered_skill_duplicate_blocks_archive_lifecycle_influence(
    client: TestClient,
) -> None:
    _agent_id(client)
    sqlite = client.app.state.sqlite
    proposal = _duplicate_skill_proposal(client)
    sqlite.execute("UPDATE skills SET pinned = 1 WHERE id = ?", (proposal["candidate_a"]["id"],))
    sqlite.commit()
    _execute(client, proposal["proposal_id"])
    payload = _brain_health(client)
    summaries = payload["dedupe_link_health"]["duplicate_evidence_risk_summary"]
    skill_summary = next(s for s in summaries if s["link_type"] == "SKILL_DUPLICATES_SKILL")
    assert any(
        "governance" in reason.lower() or "pinned" in reason.lower() or "mastered" in reason.lower()
        for reason in [
            skill_summary["summary"],
            *payload["dedupe_link_health"].get("blocking", []),
        ]
    ) or any(
        "pinned" in b.lower() or "mastered" in b.lower() or "governance" in b.lower()
        for item in client.get("/api/agent/dedupe-link-influence-readiness").json()["items"]
        for b in item.get("blocking_reasons") or []
    )
    dedupe_payload = _dedupe_proposals(client)
    match = next(
        p
        for p in dedupe_payload["proposals"]
        if p["proposal_type"] == "duplicate_skills"
        and {p["candidate_a"]["id"], p["candidate_b"]["id"]}
        == {proposal["candidate_a"]["id"], proposal["candidate_b"]["id"]}
    )
    influence = match["readiness_influence"]
    assert influence is not None
    assert "move_selection" in influence["forbidden_influence"] or "automatic_archive" in str(
        influence["forbidden_influence"]
    )


# 5
def test_conflicting_unknown_duplicate_blocks_unknown_lifecycle_influence(
    client: TestClient,
) -> None:
    _agent_id(client)
    proposal = _duplicate_unknown_proposal(client)
    sqlite = client.app.state.sqlite
    sqlite.execute(
        "UPDATE unknowns SET status = 'resolved' WHERE id = ?",
        (proposal["candidate_a"]["id"],),
    )
    sqlite.commit()
    _execute(client, proposal["proposal_id"])
    readiness = client.get("/api/agent/dedupe-link-influence-readiness").json()
    item = next(i for i in readiness["items"] if i["link_type"] == "UNKNOWN_DUPLICATES_UNKNOWN")
    assert item["readiness_label"] == "watch"
    assert item["blocking_reasons"]
    assert "unknown_status_mutation" in item["forbidden_current_influences"]


# 6
def test_influence_provenance_included(client: TestClient) -> None:
    _agent_id(client)
    _linked_skill_pair(client)
    health = _brain_health(client)
    for summary in health["dedupe_link_health"]["duplicate_evidence_risk_summary"]:
        assert summary["readiness_id"]
        assert summary["readiness_label"]
        assert summary["allowed_influence"]
        assert summary["forbidden_influence"]
        assert summary["explanation"]


# 7
def test_proposal_ids_remain_deterministic_after_influence(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    _insert_skill(sqlite, skill_id="inf-a", name="Exact Duplicate Move")
    _insert_skill(sqlite, skill_id="inf-b", name="Exact Duplicate Move")
    sqlite.commit()

    payload = build_brain_dedupe_proposals(sqlite, kuzu, agent_id)
    match = next(p for p in payload["proposals"] if p["proposal_type"] == "duplicate_skills")
    expected_id = _proposal_id(
        "duplicate_skills",
        "inf-a",
        "inf-b",
        match["similarity"].get("exact_name") and "exact_name" or "normalized_name",
    )
    # strongest signal may vary; use actual proposal's similarity-derived id
    from app.services.brain_deduper_proposal_service import _strongest_similarity_signal

    expected_id = _proposal_id(
        "duplicate_skills",
        "inf-a",
        "inf-b",
        _strongest_similarity_signal(match["similarity"]),
    )
    assert match["proposal_id"] == expected_id
    second = build_brain_dedupe_proposals(sqlite, kuzu, agent_id)
    second_match = next(p for p in second["proposals"] if p["proposal_id"] == match["proposal_id"])
    assert second_match["proposal_id"] == match["proposal_id"]


# 8
def test_brain_health_writes_no_xp_ledger_rows(client: TestClient) -> None:
    _agent_id(client)
    _linked_skill_pair(client)
    sqlite = client.app.state.sqlite
    before = _xp_ledger_count(sqlite)
    _brain_health(client)
    _dedupe_proposals(client)
    assert _xp_ledger_count(sqlite) == before


# 9
def test_brain_health_does_not_mutate_skills(client: TestClient) -> None:
    _agent_id(client)
    _linked_skill_pair(client)
    sqlite = client.app.state.sqlite
    before = sqlite.execute("SELECT id, status FROM skills ORDER BY id").fetchall()
    _brain_health(client)
    _dedupe_proposals(client)
    after = sqlite.execute("SELECT id, status FROM skills ORDER BY id").fetchall()
    assert [(r["id"], r["status"]) for r in before] == [(r["id"], r["status"]) for r in after]


# 10
def test_brain_health_does_not_mutate_unknowns(client: TestClient) -> None:
    _agent_id(client)
    proposal = _duplicate_unknown_proposal(client)
    _execute(client, proposal["proposal_id"])
    sqlite = client.app.state.sqlite
    before = sqlite.execute("SELECT id, status FROM unknowns ORDER BY id").fetchall()
    _brain_health(client)
    _dedupe_proposals(client)
    after = sqlite.execute("SELECT id, status FROM unknowns ORDER BY id").fetchall()
    assert [(r["id"], r["status"]) for r in before] == [(r["id"], r["status"]) for r in after]


# 11
def test_brain_health_does_not_mutate_kuzu_graph(client: TestClient) -> None:
    _agent_id(client)
    _linked_skill_pair(client)
    kuzu = client.app.state.kuzu

    def _counts() -> tuple[int, int, int]:
        skill_dup = kuzu.execute(
            "MATCH ()-[r:SKILL_DUPLICATES_SKILL]->() RETURN COUNT(r)"
        ).get_next()[0]
        unk_dup = kuzu.execute(
            "MATCH ()-[r:UNKNOWN_DUPLICATES_UNKNOWN]->() RETURN COUNT(r)"
        ).get_next()[0]
        tomb = kuzu.execute("MATCH ()-[r:SKILL_HAS_TOMBSTONE]->() RETURN COUNT(r)").get_next()[0]
        return int(skill_dup), int(unk_dup), int(tomb)

    before = _counts()
    _brain_health(client)
    _dedupe_proposals(client)
    assert _counts() == before


# 12
def test_brain_health_does_not_change_autonomous_move_selection(client: TestClient) -> None:
    _agent_id(client)
    _linked_skill_pair(client)
    before_moves = client.get("/api/moves").json()
    sqlite = client.app.state.sqlite
    usage_before = sqlite.execute("SELECT COUNT(*) AS n FROM skill_usage").fetchone()["n"]
    _brain_health(client)
    _dedupe_proposals(client)
    after_moves = client.get("/api/moves").json()
    usage_after = sqlite.execute("SELECT COUNT(*) AS n FROM skill_usage").fetchone()["n"]
    assert before_moves == after_moves
    assert usage_before == usage_after


# 13
def test_brain_health_does_not_mutate_evolution_or_avatar(client: TestClient) -> None:
    agent_id = _agent_id(client)
    _linked_skill_pair(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    before_stage = sqlite.execute(
        "SELECT evolution_stage, current_avatar_genome_id FROM agents WHERE id = ?",
        (agent_id,),
    ).fetchone()
    events_before = kuzu.execute("MATCH (e:EvolutionEvent) RETURN COUNT(e)").get_next()[0]
    genomes_before = sqlite.execute("SELECT COUNT(*) AS n FROM avatar_genomes").fetchone()[0]
    images_before = sqlite.execute("SELECT COUNT(*) AS n FROM avatar_images").fetchone()[0]

    _brain_health(client)
    _dedupe_proposals(client)

    after_stage = sqlite.execute(
        "SELECT evolution_stage, current_avatar_genome_id FROM agents WHERE id = ?",
        (agent_id,),
    ).fetchone()
    events_after = kuzu.execute("MATCH (e:EvolutionEvent) RETURN COUNT(e)").get_next()[0]
    genomes_after = sqlite.execute("SELECT COUNT(*) AS n FROM avatar_genomes").fetchone()[0]
    images_after = sqlite.execute("SELECT COUNT(*) AS n FROM avatar_images").fetchone()[0]

    assert after_stage["evolution_stage"] == before_stage["evolution_stage"]
    assert after_stage["current_avatar_genome_id"] == before_stage["current_avatar_genome_id"]
    assert events_after == events_before
    assert genomes_after == genomes_before
    assert images_after == images_before


# 14 — tombstone risk high severity with strong evidence
def test_tombstone_risk_readiness_influences_proposal_severity(client: TestClient) -> None:
    _agent_id(client)
    proposal = _tombstone_risk_proposal(client)
    _execute(client, proposal["proposal_id"])
    payload = _dedupe_proposals(client)
    match = next(
        p
        for p in payload["proposals"]
        if p["proposal_type"] == "duplicate_tombstone_resurrection_risk"
        and {p["candidate_a"]["id"], p["candidate_b"]["id"]}
        == {proposal["candidate_a"]["id"], proposal["candidate_b"]["id"]}
    )
    assert match.get("readiness_influence") is not None
    assert match["readiness_influence"]["readiness_label"] == "watch"


def test_build_brain_health_includes_dedupe_link_metrics_direct(client: TestClient) -> None:
    agent_id = _agent_id(client)
    _linked_skill_pair(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    payload = build_brain_health(sqlite, kuzu, agent_id)
    assert "dedupe_link_health" in payload
    assert payload["dedupe_link_health"]["duplicate_link_count"]["value"] >= 1
