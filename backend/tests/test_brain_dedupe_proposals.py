"""Brain Dedupe Proposal read-only tests (D-076)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.services.brain_deduper_proposal_service import (
    MAX_PROPOSALS,
    _proposal_id,
    build_brain_dedupe_proposals,
)
from tests.conftest import complete_origin
from tests.test_skillsmith_proposal import _xp_ledger_count


def _agent_id(client: TestClient) -> str:
    origin = complete_origin(client)
    return origin["agent_id"]


def _dedupe_proposals(client: TestClient) -> dict:
    response = client.get("/api/agent/brain-dedupe-proposals")
    assert response.status_code == 200, response.text
    return response.json()


def _insert_skill(
    sqlite,
    *,
    skill_id: str,
    name: str,
    purpose: str = "test purpose",
    domain: str = "general",
    procedure: str = "",
    status: str = "active",
) -> None:
    sqlite.execute(
        """
        INSERT INTO skills (
            id, name, purpose, domain, status, trust_level, procedure,
            inputs_schema_json, outputs_schema_json, safety_notes,
            pinned, usage_count, success_count, failure_count, success_rate,
            avg_score_delta, created_at, updated_at
        ) VALUES (
            ?, ?, ?, ?, ?, 'untrusted', ?,
            '{}', '{}', '', 0, 0, 0, 0, 0, 0, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z'
        )
        """,
        (skill_id, name, purpose, domain, status, procedure),
    )


def test_exact_duplicate_skill_names_produce_high_severity_proposal(client: TestClient) -> None:
    _agent_id(client)
    sqlite = client.app.state.sqlite
    _insert_skill(sqlite, skill_id="dedupe-skill-a", name="Exact Duplicate Move")
    _insert_skill(sqlite, skill_id="dedupe-skill-b", name="Exact Duplicate Move")
    sqlite.commit()

    payload = _dedupe_proposals(client)
    matches = [
        p
        for p in payload["proposals"]
        if p["proposal_type"] == "duplicate_skills"
        and {p["candidate_a"]["id"], p["candidate_b"]["id"]} == {"dedupe-skill-a", "dedupe-skill-b"}
    ]
    assert len(matches) == 1
    proposal = matches[0]
    assert proposal["severity"] == "high"
    assert proposal["similarity"]["exact_name"] is True
    assert "Exact names match" in proposal["reasons"]
    assert proposal["execution_supported"] is False


def test_normalized_duplicate_skill_names_produce_high_proposal(client: TestClient) -> None:
    _agent_id(client)
    sqlite = client.app.state.sqlite
    _insert_skill(sqlite, skill_id="dedupe-norm-a", name="Debug-Checklist")
    _insert_skill(sqlite, skill_id="dedupe-norm-b", name="Debug Checklist")
    sqlite.commit()

    payload = _dedupe_proposals(client)
    matches = [
        p
        for p in payload["proposals"]
        if p["proposal_type"] == "duplicate_skills"
        and {p["candidate_a"]["id"], p["candidate_b"]["id"]} == {"dedupe-norm-a", "dedupe-norm-b"}
    ]
    assert len(matches) == 1
    assert matches[0]["severity"] in {"high", "medium"}
    assert matches[0]["similarity"]["normalized_name"] is True


def test_similar_procedures_produce_procedure_similarity_evidence(client: TestClient) -> None:
    _agent_id(client)
    sqlite = client.app.state.sqlite
    procedure = (
        "1. Identify failing test. 2. Read error message. 3. Trace source. "
        "4. Patch smallest cause. 5. Re-run focused test."
    )
    variant = (
        "1. Identify failing test or error. 2. Read assertion message. 3. Trace source path. "
        "4. Patch smallest cause. 5. Re-run focused test."
    )
    _insert_skill(
        sqlite,
        skill_id="dedupe-proc-a",
        name="Procedure Alpha",
        procedure=procedure,
    )
    _insert_skill(
        sqlite,
        skill_id="dedupe-proc-b",
        name="Procedure Beta",
        procedure=variant,
    )
    sqlite.commit()

    payload = _dedupe_proposals(client)
    matches = [
        p
        for p in payload["proposals"]
        if p["proposal_type"] == "duplicate_skills"
        and {p["candidate_a"]["id"], p["candidate_b"]["id"]} == {"dedupe-proc-a", "dedupe-proc-b"}
    ]
    assert len(matches) == 1
    assert matches[0]["similarity"]["procedure_similarity"] is not None
    assert matches[0]["similarity"]["procedure_similarity"] >= 0.5
    assert any("procedure" in reason.lower() for reason in matches[0]["reasons"])


def test_duplicate_unknown_descriptions_produce_proposal(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    sqlite.execute(
        """
        INSERT INTO tasks (
            id, user_prompt, task_type, difficulty, domain, status, high_risk_domain
        ) VALUES ('dedupe-task', 'task', 'battle', 'normal', 'general', 'completed', 0)
        """
    )
    sqlite.execute(
        """
        INSERT INTO unknowns (
            id, task_id, description, unknown_type, priority, researchable,
            skill_candidate, status, created_at, updated_at
        ) VALUES
            ('unk-dup-a', 'dedupe-task', 'What is the runtime memory limit?', 'fact', 'normal', 1, 0, 'queued', '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z'),
            ('unk-dup-b', 'dedupe-task', 'What is the runtime memory limit?', 'fact', 'normal', 1, 0, 'queued', '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')
        """
    )
    sqlite.commit()
    del agent_id

    payload = _dedupe_proposals(client)
    matches = [p for p in payload["proposals"] if p["proposal_type"] == "duplicate_unknowns"]
    assert matches
    assert matches[0]["similarity"]["exact_name"] is True


def test_tombstone_resurrection_risk_produces_proposal(client: TestClient) -> None:
    _agent_id(client)
    sqlite = client.app.state.sqlite
    _insert_skill(sqlite, skill_id="dedupe-live-skill", name="Archived Move Name")
    sqlite.execute(
        """
        INSERT INTO skill_tombstones (
            id, old_skill_name, old_skill_purpose, removal_reason, embedding_hash, archived_at
        ) VALUES (
            'dedupe-tomb-1', 'Archived Move Name', 'Do the archived thing', 'obsolete', 'hash-1', '2026-01-01T00:00:00Z'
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
    assert matches[0]["severity"] == "high"
    assert matches[0]["similarity"]["tombstone_similarity"] is not None


def test_missing_embedding_metadata_does_not_fake_embedding_similarity(client: TestClient) -> None:
    _agent_id(client)
    payload = _dedupe_proposals(client)
    assert "embedding_similarity" in payload["missing_signals"]
    embedding_metric = next(
        item for item in payload["unsupported_metrics"] if item["metric"] == "embedding_similarity"
    )
    assert embedding_metric["status"] == "missing_signal"
    for proposal in payload["proposals"]:
        assert proposal["similarity"]["embedding_similarity"] is None


def test_unsupported_knowledge_metric_reported_when_kuzu_limited(client: TestClient, monkeypatch) -> None:
    _agent_id(client)

    from app.services import brain_deduper_proposal_service

    monkeypatch.setattr(brain_deduper_proposal_service, "_kuzu_query_rows", lambda *_a, **_k: None)

    payload = _dedupe_proposals(client)
    metrics = {item["metric"]: item for item in payload["unsupported_metrics"]}
    assert metrics["embedding_similarity"]["status"] == "missing_signal"
    assert metrics["duplicate_knowledge_claims"]["status"] == "unsupported_metric"
    assert metrics["duplicate_kuzu_nodes"]["status"] == "unsupported_metric"
    assert "kuzu_duplicate_scan" in payload["missing_signals"]


def test_knowledge_claim_duplicate_scan_honest_without_nodes(client: TestClient) -> None:
    _agent_id(client)
    payload = _dedupe_proposals(client)
    knowledge = [p for p in payload["proposals"] if p["proposal_type"] == "duplicate_knowledge_claims"]
    assert knowledge == []


def test_proposal_ids_are_deterministic() -> None:
    first = _proposal_id("duplicate_skills", "skill-a", "skill-b", "normalized_name")
    second = _proposal_id("duplicate_skills", "skill-b", "skill-a", "normalized_name")
    assert first == second
    assert first.startswith("bdp_")


def test_proposal_list_is_bounded(client: TestClient) -> None:
    _agent_id(client)
    payload = _dedupe_proposals(client)
    assert len(payload["proposals"]) <= MAX_PROPOSALS
    assert payload["bounds"]["max_proposals"] == MAX_PROPOSALS


def test_endpoint_writes_no_xp_ledger_rows(client: TestClient) -> None:
    _agent_id(client)
    sqlite = client.app.state.sqlite
    before = _xp_ledger_count(sqlite)
    assert _dedupe_proposals(client)
    assert _xp_ledger_count(sqlite) == before


def test_endpoint_does_not_mutate_moves(client: TestClient) -> None:
    _agent_id(client)
    sqlite = client.app.state.sqlite
    before = sqlite.execute("SELECT id, status FROM skills ORDER BY id").fetchall()
    assert _dedupe_proposals(client)
    after = sqlite.execute("SELECT id, status FROM skills ORDER BY id").fetchall()
    assert [(row["id"], row["status"]) for row in before] == [
        (row["id"], row["status"]) for row in after
    ]


def test_endpoint_does_not_mutate_unknowns(client: TestClient) -> None:
    _agent_id(client)
    sqlite = client.app.state.sqlite
    before = sqlite.execute("SELECT id, status FROM unknowns ORDER BY id").fetchall()
    assert _dedupe_proposals(client)
    after = sqlite.execute("SELECT id, status FROM unknowns ORDER BY id").fetchall()
    assert [(row["id"], row["status"]) for row in before] == [
        (row["id"], row["status"]) for row in after
    ]


def test_endpoint_does_not_mutate_kuzu_graph(client: TestClient) -> None:
    _agent_id(client)
    kuzu = client.app.state.kuzu
    skills_before = kuzu.execute("MATCH (s:Skill) RETURN COUNT(s) AS n").get_next()[0]
    claims_before = kuzu.execute("MATCH (k:KnowledgeClaim) RETURN COUNT(k) AS n").get_next()[0]
    assert _dedupe_proposals(client)
    skills_after = kuzu.execute("MATCH (s:Skill) RETURN COUNT(s) AS n").get_next()[0]
    claims_after = kuzu.execute("MATCH (k:KnowledgeClaim) RETURN COUNT(k) AS n").get_next()[0]
    assert skills_after == skills_before
    assert claims_after == claims_before


def test_endpoint_does_not_mutate_evolution_or_avatar(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    before_stage = sqlite.execute(
        "SELECT evolution_stage, current_avatar_genome_id FROM agents WHERE id = ?",
        (agent_id,),
    ).fetchone()
    events_before = kuzu.execute("MATCH (e:EvolutionEvent) RETURN COUNT(e) AS n").get_next()[0]
    genomes_before = sqlite.execute("SELECT COUNT(*) AS n FROM avatar_genomes").fetchone()[0]
    images_before = sqlite.execute("SELECT COUNT(*) AS n FROM avatar_images").fetchone()[0]

    assert _dedupe_proposals(client)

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


def test_build_brain_dedupe_proposals_service_direct(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    payload = build_brain_dedupe_proposals(sqlite, kuzu, agent_id)
    assert "proposals" in payload
    assert payload["inspection_note"].startswith("Read-only")
