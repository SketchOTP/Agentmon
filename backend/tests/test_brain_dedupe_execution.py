"""Brain Dedupe Execution tests (D-077)."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from app.db.kuzudb import _kuzu_rel_exists, _ordered_pair
from app.services.brain_deduper_proposal_service import (
    _proposal_id,
    _strongest_similarity_signal,
)
from app.services.brain_dedupe_execution_service import (
    EXECUTABLE_PROPOSAL_TYPES,
    MIN_EXECUTION_CONFIDENCE,
    evaluate_graph_deduper_governance,
    execute_brain_dedupe_proposal,
    find_proposal_by_id,
    is_proposal_executable,
)
from tests.conftest import complete_origin
from tests.test_brain_dedupe_proposals import _insert_skill
from tests.test_skillsmith_proposal import _xp_ledger_count


def _agent_id(client: TestClient) -> str:
    origin = complete_origin(client)
    return origin["agent_id"]


def _dedupe_proposals(client: TestClient) -> dict:
    response = client.get("/api/agent/brain-dedupe-proposals")
    assert response.status_code == 200, response.text
    return response.json()


def _execute(client: TestClient, proposal_id: str) -> dict:
    response = client.post(f"/api/agent/brain-dedupe-proposals/{proposal_id}/execute")
    assert response.status_code == 200, response.text
    return response.json()


def _duplicate_skill_proposal(client: TestClient) -> dict:
    sqlite = client.app.state.sqlite
    _insert_skill(sqlite, skill_id="exec-dedupe-skill-a", name="Exact Duplicate Move")
    _insert_skill(sqlite, skill_id="exec-dedupe-skill-b", name="Exact Duplicate Move")
    sqlite.commit()
    payload = _dedupe_proposals(client)
    matches = [
        p
        for p in payload["proposals"]
        if p["proposal_type"] == "duplicate_skills"
        and {p["candidate_a"]["id"], p["candidate_b"]["id"]}
        == {"exec-dedupe-skill-a", "exec-dedupe-skill-b"}
    ]
    assert len(matches) == 1
    return matches[0]


def _duplicate_unknown_proposal(client: TestClient) -> dict:
    sqlite = client.app.state.sqlite
    sqlite.execute(
        """
        INSERT INTO tasks (
            id, user_prompt, task_type, difficulty, domain, status, high_risk_domain
        ) VALUES ('exec-dedupe-task', 'task', 'battle', 'normal', 'general', 'completed', 0)
        """
    )
    sqlite.execute(
        """
        INSERT INTO unknowns (
            id, task_id, description, unknown_type, priority, researchable,
            skill_candidate, status, created_at, updated_at
        ) VALUES
            ('exec-unk-a', 'exec-dedupe-task', 'What is the runtime memory limit?', 'fact', 'normal', 1, 0, 'queued', '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z'),
            ('exec-unk-b', 'exec-dedupe-task', 'What is the runtime memory limit?', 'fact', 'normal', 1, 0, 'queued', '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')
        """
    )
    sqlite.commit()
    payload = _dedupe_proposals(client)
    matches = [p for p in payload["proposals"] if p["proposal_type"] == "duplicate_unknowns"]
    assert matches
    return matches[0]


def _tombstone_risk_proposal(client: TestClient) -> dict:
    sqlite = client.app.state.sqlite
    _insert_skill(sqlite, skill_id="exec-dedupe-live-skill", name="Archived Move Name")
    sqlite.execute(
        """
        INSERT INTO skill_tombstones (
            id, old_skill_name, old_skill_purpose, removal_reason, embedding_hash, archived_at
        ) VALUES (
            'exec-dedupe-tomb-1', 'Archived Move Name', 'Do the archived thing', 'obsolete', 'hash-1', '2026-01-01T00:00:00Z'
        )
        """
    )
    sqlite.commit()
    payload = _dedupe_proposals(client)
    matches = [
        p
        for p in payload["proposals"]
        if p["proposal_type"] == "duplicate_tombstone_resurrection_risk"
    ]
    assert matches
    return matches[0]


def test_duplicate_skill_proposal_creates_non_destructive_relationship(client: TestClient) -> None:
    _agent_id(client)
    proposal = _duplicate_skill_proposal(client)
    sqlite = client.app.state.sqlite
    before = sqlite.execute("SELECT * FROM skills ORDER BY id").fetchall()
    kuzu = client.app.state.kuzu

    result = _execute(client, proposal["proposal_id"])
    assert result["decision"] == "execute_link"
    assert len(result["linked_refs"]) == 2

    from_id, to_id = _ordered_pair("exec-dedupe-skill-a", "exec-dedupe-skill-b")
    assert _kuzu_rel_exists(
        kuzu,
        rel_type="SKILL_DUPLICATES_SKILL",
        from_label="Skill",
        from_id=from_id,
        to_label="Skill",
        to_id=to_id,
    )
    after = sqlite.execute("SELECT * FROM skills ORDER BY id").fetchall()
    assert [dict(row) for row in before] == [dict(row) for row in after]


def test_duplicate_unknown_proposal_creates_non_destructive_relationship(client: TestClient) -> None:
    _agent_id(client)
    proposal = _duplicate_unknown_proposal(client)
    sqlite = client.app.state.sqlite
    before = sqlite.execute("SELECT id, status, priority, research_result_id FROM unknowns ORDER BY id").fetchall()
    kuzu = client.app.state.kuzu

    result = _execute(client, proposal["proposal_id"])
    assert result["decision"] == "execute_link"

    from_id, to_id = _ordered_pair("exec-unk-a", "exec-unk-b")
    assert _kuzu_rel_exists(
        kuzu,
        rel_type="UNKNOWN_DUPLICATES_UNKNOWN",
        from_label="Unknown",
        from_id=from_id,
        to_label="Unknown",
        to_id=to_id,
    )
    after = sqlite.execute("SELECT id, status, priority, research_result_id FROM unknowns ORDER BY id").fetchall()
    assert [dict(row) for row in before] == [dict(row) for row in after]


def test_tombstone_resurrection_risk_creates_warning_link_only(client: TestClient) -> None:
    _agent_id(client)
    proposal = _tombstone_risk_proposal(client)
    sqlite = client.app.state.sqlite
    before_skills = sqlite.execute("SELECT id, status FROM skills ORDER BY id").fetchall()
    kuzu = client.app.state.kuzu

    result = _execute(client, proposal["proposal_id"])
    assert result["decision"] == "execute_link"
    assert result["warning"] is True
    assert _kuzu_rel_exists(
        kuzu,
        rel_type="SKILL_HAS_TOMBSTONE",
        from_label="Skill",
        from_id="exec-dedupe-live-skill",
        to_label="SkillTombstone",
        to_id="exec-dedupe-tomb-1",
    )
    after_skills = sqlite.execute("SELECT id, status FROM skills ORDER BY id").fetchall()
    assert [(row["id"], row["status"]) for row in before_skills] == [
        (row["id"], row["status"]) for row in after_skills
    ]


def test_unsupported_knowledge_claim_returns_unsupported(client: TestClient) -> None:
    _agent_id(client)
    import app.services.brain_dedupe_execution_service as svc

    stub = {
        "proposal_id": "bdp_unsupported_knowledge",
        "proposal_type": "duplicate_knowledge_claims",
        "candidate_a": {"type": "knowledge_claim", "id": "kc-a", "label": "claim"},
        "candidate_b": {"type": "knowledge_claim", "id": "kc-b", "label": "claim"},
        "similarity": {"exact_name": True},
    }
    original = svc.find_proposal_by_id
    svc.find_proposal_by_id = lambda *_a, **_k: stub  # type: ignore[method-assign]
    try:
        result = _execute(client, "bdp_unsupported_knowledge")
    finally:
        svc.find_proposal_by_id = original
    assert result["decision"] == "unsupported_for_execution"


def test_unsupported_kuzu_duplicate_returns_unsupported(client: TestClient) -> None:
    _agent_id(client)
    payload = _dedupe_proposals(client)
    kuzu_props = [p for p in payload["proposals"] if p["proposal_type"] == "duplicate_kuzu_nodes"]
    if not kuzu_props:
        import app.services.brain_dedupe_execution_service as svc

        stub = {
            "proposal_id": "bdp_unsupported_kuzu",
            "proposal_type": "duplicate_kuzu_nodes",
            "candidate_a": {"type": "kuzu_skill", "id": "ks-a", "label": "skill"},
            "candidate_b": {"type": "kuzu_skill", "id": "ks-b", "label": "skill"},
            "similarity": {"normalized_name": True},
        }
        original = svc.find_proposal_by_id
        svc.find_proposal_by_id = lambda *_a, **_k: stub  # type: ignore[method-assign]
        try:
            result = _execute(client, "bdp_unsupported_kuzu")
        finally:
            svc.find_proposal_by_id = original
        assert result["decision"] == "unsupported_for_execution"
        return

    result = _execute(client, kuzu_props[0]["proposal_id"])
    assert result["decision"] == "unsupported_for_execution"


def test_low_confidence_proposal_returns_blocked_low_confidence(client: TestClient) -> None:
    _agent_id(client)
    sqlite = client.app.state.sqlite
    _insert_skill(
        sqlite,
        skill_id="exec-lowconf-a",
        name="Low Confidence Alpha",
        purpose="purpose alpha one two three four five six",
        domain="ops",
        procedure="alpha beta gamma delta epsilon zeta eta theta",
    )
    _insert_skill(
        sqlite,
        skill_id="exec-lowconf-b",
        name="Low Confidence Beta",
        purpose="purpose beta seven eight nine ten eleven twelve",
        domain="research",
        procedure="alpha beta gamma delta epsilon zeta different words here",
    )
    sqlite.commit()
    payload = _dedupe_proposals(client)
    matches = [
        p
        for p in payload["proposals"]
        if p["proposal_type"] == "duplicate_skills"
        and {p["candidate_a"]["id"], p["candidate_b"]["id"]} == {"exec-lowconf-a", "exec-lowconf-b"}
    ]
    assert matches
    proposal = matches[0]
    assert proposal["similarity"]["procedure_similarity"] == 0.55
    assert _similarity_below_execution(proposal["similarity"])
    result = _execute(client, proposal["proposal_id"])
    assert result["decision"] == "blocked_low_confidence"


def _similarity_below_execution(similarity: dict) -> bool:
    if similarity.get("exact_name") or similarity.get("normalized_name"):
        return False
    scores = [
        float(value)
        for key, value in similarity.items()
        if key.endswith("_similarity") and value is not None
    ]
    peak = max(scores) if scores else 0.0
    return peak < MIN_EXECUTION_CONFIDENCE


def test_missing_candidate_returns_blocked_missing_candidate(client: TestClient) -> None:
    _agent_id(client)
    proposal = _duplicate_skill_proposal(client)
    sqlite = client.app.state.sqlite
    sqlite.execute("DELETE FROM skills WHERE id = 'exec-dedupe-skill-b'")
    sqlite.commit()
    result = _execute(client, proposal["proposal_id"])
    assert result["decision"] == "blocked_missing_candidate"


def test_rerun_execution_is_idempotent(client: TestClient) -> None:
    _agent_id(client)
    proposal = _duplicate_skill_proposal(client)
    first = _execute(client, proposal["proposal_id"])
    assert first["decision"] == "execute_link"
    second = _execute(client, proposal["proposal_id"])
    assert second["decision"] == "skip_existing_link"


def test_execution_writes_audit_log(client: TestClient) -> None:
    _agent_id(client)
    proposal = _duplicate_skill_proposal(client)
    sqlite = client.app.state.sqlite
    before = sqlite.execute(
        "SELECT COUNT(*) AS n FROM audit_log WHERE action = 'brain_dedupe_execute'"
    ).fetchone()["n"]
    result = _execute(client, proposal["proposal_id"])
    after = sqlite.execute(
        "SELECT COUNT(*) AS n FROM audit_log WHERE action = 'brain_dedupe_execute'"
    ).fetchone()["n"]
    assert after == before + 1
    row = sqlite.execute(
        """
        SELECT details_json, actor FROM audit_log
        WHERE action = 'brain_dedupe_execute'
        ORDER BY id DESC LIMIT 1
        """
    ).fetchone()
    details = json.loads(row["details_json"])
    assert row["actor"] == "graph_deduper_governance"
    assert details["proposal_id"] == proposal["proposal_id"]
    assert details["decision"] == result["decision"]


def test_execution_writes_no_xp_ledger_rows(client: TestClient) -> None:
    _agent_id(client)
    proposal = _duplicate_skill_proposal(client)
    sqlite = client.app.state.sqlite
    before = _xp_ledger_count(sqlite)
    _execute(client, proposal["proposal_id"])
    assert _xp_ledger_count(sqlite) == before


def test_execution_does_not_change_skill_lifecycle_status(client: TestClient) -> None:
    _agent_id(client)
    proposal = _duplicate_skill_proposal(client)
    sqlite = client.app.state.sqlite
    before = sqlite.execute(
        "SELECT id, status, trust_level, usage_count FROM skills ORDER BY id"
    ).fetchall()
    _execute(client, proposal["proposal_id"])
    after = sqlite.execute(
        "SELECT id, status, trust_level, usage_count FROM skills ORDER BY id"
    ).fetchall()
    assert [dict(row) for row in before] == [dict(row) for row in after]


def test_execution_does_not_change_unknown_fields(client: TestClient) -> None:
    _agent_id(client)
    proposal = _duplicate_unknown_proposal(client)
    sqlite = client.app.state.sqlite
    before = sqlite.execute(
        "SELECT id, status, priority, research_result_id, description FROM unknowns ORDER BY id"
    ).fetchall()
    _execute(client, proposal["proposal_id"])
    after = sqlite.execute(
        "SELECT id, status, priority, research_result_id, description FROM unknowns ORDER BY id"
    ).fetchall()
    assert [dict(row) for row in before] == [dict(row) for row in after]


def test_execution_does_not_mutate_evolution_or_avatar(client: TestClient) -> None:
    agent_id = _agent_id(client)
    proposal = _duplicate_skill_proposal(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    before_stage = sqlite.execute(
        "SELECT evolution_stage, current_avatar_genome_id FROM agents WHERE id = ?",
        (agent_id,),
    ).fetchone()
    events_before = kuzu.execute("MATCH (e:EvolutionEvent) RETURN COUNT(e) AS n").get_next()[0]
    genomes_before = sqlite.execute("SELECT COUNT(*) AS n FROM avatar_genomes").fetchone()[0]
    images_before = sqlite.execute("SELECT COUNT(*) AS n FROM avatar_images").fetchone()[0]

    _execute(client, proposal["proposal_id"])

    after_stage = sqlite.execute(
        "SELECT evolution_stage, current_avatar_genome_id FROM agents WHERE id = ?",
        (agent_id,),
    ).fetchone()
    events_after = kuzu.execute("MATCH (e:EvolutionEvent) RETURN COUNT(e) AS n").get_next()[0]
    genomes_after = sqlite.execute("SELECT COUNT(*) AS n FROM avatar_genomes").fetchone()[0]
    images_after = sqlite.execute("SELECT COUNT(*) AS n FROM avatar_images").fetchone()[0]

    assert after_stage["evolution_stage"] == before_stage["evolution_stage"]
    assert after_stage["current_avatar_genome_id"] == before_stage["current_avatar_genome_id"]
    assert events_after == events_before
    assert genomes_after == genomes_before
    assert images_after == images_before


def test_executable_types_and_governance(client: TestClient) -> None:
    _agent_id(client)
    assert is_proposal_executable("duplicate_skills")
    assert is_proposal_executable("duplicate_unknowns")
    assert is_proposal_executable("duplicate_tombstone_resurrection_risk")
    assert not is_proposal_executable("duplicate_knowledge_claims")
    assert not is_proposal_executable("duplicate_kuzu_nodes")
    assert EXECUTABLE_PROPOSAL_TYPES == {
        "duplicate_skills",
        "duplicate_unknowns",
        "duplicate_tombstone_resurrection_risk",
    }


def test_find_proposal_by_id_regenerates(client: TestClient) -> None:
    agent_id = _agent_id(client)
    proposal = _duplicate_skill_proposal(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    found = find_proposal_by_id(sqlite, kuzu, agent_id, proposal["proposal_id"])
    assert found is not None
    assert found["proposal_id"] == proposal["proposal_id"]


def test_governance_evaluate_blocks_low_confidence(client: TestClient) -> None:
    _agent_id(client)
    sqlite = client.app.state.sqlite
    _insert_skill(
        sqlite,
        skill_id="gov-low-a",
        name="Gov Low A",
        purpose="unique purpose alpha",
        domain="ops",
        procedure="shared token one two three four five six seven",
    )
    _insert_skill(
        sqlite,
        skill_id="gov-low-b",
        name="Gov Low B",
        purpose="unique purpose beta",
        domain="research",
        procedure="shared token one two three four five six different tail words",
    )
    sqlite.commit()
    payload = _dedupe_proposals(client)
    proposal = find_proposal_by_id(
        sqlite,
        client.app.state.kuzu,
        _agent_id(client),
        next(
            p["proposal_id"]
            for p in payload["proposals"]
            if p["proposal_type"] == "duplicate_skills"
            and {p["candidate_a"]["id"], p["candidate_b"]["id"]} == {"gov-low-a", "gov-low-b"}
        ),
    )
    assert proposal is not None
    proposal = {
        **proposal,
        "similarity": {
            **proposal["similarity"],
            "exact_name": False,
            "normalized_name": False,
            "procedure_similarity": 0.55,
            "schema_similarity": None,
            "usage_context_similarity": None,
            "tombstone_similarity": None,
        },
    }
    strongest = _strongest_similarity_signal(proposal["similarity"])
    proposal["proposal_id"] = _proposal_id(
        str(proposal["proposal_type"]),
        str(proposal["candidate_a"]["id"]),
        str(proposal["candidate_b"]["id"]),
        strongest,
    )
    decision, reason = evaluate_graph_deduper_governance(
        proposal, sqlite, client.app.state.kuzu
    )
    assert decision == "blocked_low_confidence"
    assert reason == "similarity_below_execution_threshold"


def test_dedupe_proposals_endpoint_enriches_execution_status(client: TestClient) -> None:
    _agent_id(client)
    _duplicate_skill_proposal(client)
    payload = _dedupe_proposals(client)
    skill_props = [p for p in payload["proposals"] if p["proposal_type"] == "duplicate_skills"]
    assert skill_props
    assert skill_props[0]["execution"]["executable"] is True
    knowledge_props = [p for p in payload["proposals"] if p["proposal_type"] == "duplicate_knowledge_claims"]
    for prop in knowledge_props:
        assert prop["execution"]["executable"] is False
