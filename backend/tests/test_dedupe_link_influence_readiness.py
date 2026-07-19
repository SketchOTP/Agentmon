"""Dedupe Link Influence Readiness tests (D-078). Read-only; no mutation."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.services.dedupe_link_influence_readiness_service import (
    FORBIDDEN_CURRENT_INFLUENCES,
    MAX_READINESS_ITEMS,
)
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


def _readiness(client: TestClient) -> dict:
    response = client.get("/api/agent/dedupe-link-influence-readiness")
    assert response.status_code == 200, response.text
    return response.json()


def _items_of(payload: dict, link_type: str) -> list[dict]:
    return [item for item in payload["items"] if item["link_type"] == link_type]


def _linked_skill_pair(client: TestClient) -> tuple[str, str]:
    proposal = _duplicate_skill_proposal(client)
    result = _execute(client, proposal["proposal_id"])
    assert result["decision"] == "execute_link"
    return proposal["candidate_a"]["id"], proposal["candidate_b"]["id"]


# 1
def test_existing_skill_duplicate_link_produces_readiness_item(client: TestClient) -> None:
    _agent_id(client)
    _linked_skill_pair(client)
    payload = _readiness(client)
    items = _items_of(payload, "SKILL_DUPLICATES_SKILL")
    assert len(items) == 1
    item = items[0]
    assert item["readiness_label"] in {
        "ready_for_health_influence",
        "ready_for_proposal_influence",
        "watch",
    }
    assert "brain_health_scoring" in item["allowed_future_influences"]
    assert set(FORBIDDEN_CURRENT_INFLUENCES) <= set(item["forbidden_current_influences"])
    assert any("duplicate link exists" in reason.lower() for reason in item["reasons"])


# 2
def test_existing_unknown_duplicate_link_produces_readiness_item(client: TestClient) -> None:
    _agent_id(client)
    proposal = _duplicate_unknown_proposal(client)
    assert _execute(client, proposal["proposal_id"])["decision"] == "execute_link"
    payload = _readiness(client)
    items = _items_of(payload, "UNKNOWN_DUPLICATES_UNKNOWN")
    assert len(items) == 1
    assert items[0]["readiness_label"] == "ready_for_health_influence"
    assert "unknown_handling" in items[0]["allowed_future_influences"]


# 3
def test_tombstone_risk_link_produces_readiness_item(client: TestClient) -> None:
    _agent_id(client)
    proposal = _tombstone_risk_proposal(client)
    assert _execute(client, proposal["proposal_id"])["decision"] == "execute_link"
    payload = _readiness(client)
    items = _items_of(payload, "SKILL_HAS_TOMBSTONE")
    assert len(items) == 1
    item = items[0]
    assert item["readiness_label"] == "watch"
    assert item["blocking_reasons"]
    assert "archive_proposal_generation" not in item["allowed_future_influences"]


# 4
def test_low_confidence_link_returns_not_ready_or_watch(client: TestClient) -> None:
    _agent_id(client)
    id_a, id_b = _linked_skill_pair(client)
    sqlite = client.app.state.sqlite
    sqlite.execute(
        "UPDATE skills SET name = ?, purpose = ?, procedure = ?, domain = ? WHERE id = ?",
        ("Totally Different Widget", "unrelated purpose text", "unrelated steps", "research", id_b),
    )
    sqlite.commit()
    payload = _readiness(client)
    item = _items_of(payload, "SKILL_DUPLICATES_SKILL")[0]
    assert item["readiness_label"] in {"not_ready", "watch"}
    assert item["blocking_reasons"]


# 5
def test_pinned_or_mastered_skill_blocks_automatic_archive(client: TestClient) -> None:
    _agent_id(client)
    id_a, _id_b = _linked_skill_pair(client)
    sqlite = client.app.state.sqlite
    sqlite.execute("UPDATE skills SET pinned = 1 WHERE id = ?", (id_a,))
    sqlite.commit()
    payload = _readiness(client)
    item = _items_of(payload, "SKILL_DUPLICATES_SKILL")[0]
    assert item["readiness_label"] == "ready_for_health_influence"
    assert "archive_proposal_generation" not in item["allowed_future_influences"]
    assert "automatic_archive" in item["forbidden_current_influences"]
    assert any("pinned" in reason.lower() for reason in item["blocking_reasons"])


# 6
def test_conflicting_unknown_statuses_produce_watch_or_blocked(client: TestClient) -> None:
    _agent_id(client)
    proposal = _duplicate_unknown_proposal(client)
    assert _execute(client, proposal["proposal_id"])["decision"] == "execute_link"
    sqlite = client.app.state.sqlite
    sqlite.execute("UPDATE unknowns SET status = 'resolved' WHERE id = 'exec-unk-a'")
    sqlite.commit()
    payload = _readiness(client)
    item = _items_of(payload, "UNKNOWN_DUPLICATES_UNKNOWN")[0]
    assert item["readiness_label"] in {"watch", "blocked"}
    assert item["blocking_reasons"]


# 7
def test_readiness_ids_are_deterministic(client: TestClient) -> None:
    _agent_id(client)
    _linked_skill_pair(client)
    first = _readiness(client)
    second = _readiness(client)
    assert [i["readiness_id"] for i in first["items"]] == [
        i["readiness_id"] for i in second["items"]
    ]
    assert first["items"] == second["items"]


# 8
def test_readiness_list_is_bounded(client: TestClient) -> None:
    _agent_id(client)
    _linked_skill_pair(client)
    payload = _readiness(client)
    assert payload["bounds"]["max_items"] == MAX_READINESS_ITEMS
    assert len(payload["items"]) <= MAX_READINESS_ITEMS


# 9
def test_readiness_writes_no_xp_ledger_rows(client: TestClient) -> None:
    _agent_id(client)
    _linked_skill_pair(client)
    sqlite = client.app.state.sqlite
    before = _xp_ledger_count(sqlite)
    _readiness(client)
    assert _xp_ledger_count(sqlite) == before


# 10
def test_readiness_does_not_mutate_skills(client: TestClient) -> None:
    _agent_id(client)
    _linked_skill_pair(client)
    sqlite = client.app.state.sqlite
    before = sqlite.execute("SELECT * FROM skills ORDER BY id").fetchall()
    _readiness(client)
    after = sqlite.execute("SELECT * FROM skills ORDER BY id").fetchall()
    assert [dict(row) for row in before] == [dict(row) for row in after]


# 11
def test_readiness_does_not_mutate_unknowns(client: TestClient) -> None:
    _agent_id(client)
    proposal = _duplicate_unknown_proposal(client)
    _execute(client, proposal["proposal_id"])
    sqlite = client.app.state.sqlite
    before = sqlite.execute("SELECT * FROM unknowns ORDER BY id").fetchall()
    _readiness(client)
    after = sqlite.execute("SELECT * FROM unknowns ORDER BY id").fetchall()
    assert [dict(row) for row in before] == [dict(row) for row in after]


# 12
def test_readiness_does_not_mutate_kuzu_graph(client: TestClient) -> None:
    _agent_id(client)
    _linked_skill_pair(client)
    kuzu = client.app.state.kuzu

    def _counts() -> tuple[int, int]:
        skills = kuzu.execute("MATCH (s:Skill) RETURN COUNT(s)").get_next()[0]
        edges = kuzu.execute(
            "MATCH (:Skill)-[r:SKILL_DUPLICATES_SKILL]->(:Skill) RETURN COUNT(r)"
        ).get_next()[0]
        return skills, edges

    before = _counts()
    _readiness(client)
    assert _counts() == before


# 13
def test_readiness_does_not_change_brain_health(client: TestClient) -> None:
    _agent_id(client)
    _linked_skill_pair(client)
    before = client.get("/api/agent/brain-health").json()
    _readiness(client)
    after = client.get("/api/agent/brain-health").json()
    assert before == after


# 14
def test_readiness_does_not_change_autonomous_move_selection(client: TestClient) -> None:
    _agent_id(client)
    _linked_skill_pair(client)
    before_moves = client.get("/api/moves").json()
    sqlite = client.app.state.sqlite
    usage_before = sqlite.execute("SELECT COUNT(*) AS n FROM skill_usage").fetchone()["n"]
    _readiness(client)
    after_moves = client.get("/api/moves").json()
    usage_after = sqlite.execute("SELECT COUNT(*) AS n FROM skill_usage").fetchone()["n"]
    assert before_moves == after_moves
    assert usage_before == usage_after


# 15
def test_readiness_does_not_mutate_evolution_or_avatar(client: TestClient) -> None:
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

    _readiness(client)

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


def test_empty_graph_returns_healthy_no_items(client: TestClient) -> None:
    _agent_id(client)
    payload = _readiness(client)
    assert payload["items"] == []
    assert payload["overall_status"] == "healthy"
    assert "embedding_similarity" in payload["missing_signals"]


def test_missing_agent_returns_404(client: TestClient) -> None:
    response = client.get("/api/agent/dedupe-link-influence-readiness")
    assert response.status_code == 404
