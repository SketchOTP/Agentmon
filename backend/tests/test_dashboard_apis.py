"""Dashboard API endpoint tests: audit ledger, knowledge dex, moves."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.api.moves import move_slot_capacity
from tests.conftest import complete_origin


def test_move_slot_capacity_curve() -> None:
    assert move_slot_capacity(1) == 4
    assert move_slot_capacity(5) == 6
    assert move_slot_capacity(10) == 8
    assert move_slot_capacity(20) == 12
    assert move_slot_capacity(40) == 16


def test_moves_requires_agent(client: TestClient) -> None:
    response = client.get("/api/moves")
    assert response.status_code == 409


def test_moves_returns_level_and_equipped_skills(client: TestClient) -> None:
    complete_origin(client)
    create = client.post(
        "/api/moves",
        json={
            "name": "Checklist Review",
            "purpose": "Run a structured pre-flight checklist.",
            "domain": "automation",
        },
    )
    assert create.status_code == 201, create.text
    created = create.json()
    assert created["status"] == "candidate"
    assert created["trust_level"] == "untrusted"

    promote = client.patch(f"/api/moves/{created['id']}", json={"status": "probation"})
    assert promote.status_code == 200, promote.text

    response = client.get("/api/moves")
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["agent_level"] == 1
    assert data["slot_capacity"] == 4
    assert len(data["skills"]) == 1
    assert data["skills"][0]["id"] == created["id"]
    assert data["skills"][0]["status"] == "probation"


def test_moves_patch_transition_rejects_invalid(client: TestClient) -> None:
    complete_origin(client)
    skill_id = client.post(
        "/api/moves",
        json={"name": "Move A", "purpose": "test", "domain": "general"},
    ).json()["id"]

    bad = client.patch(f"/api/moves/{skill_id}", json={"status": "active"})
    assert bad.status_code == 400
    assert "invalid status transition" in bad.json()["detail"]

    ok = client.patch(f"/api/moves/{skill_id}", json={"status": "probation"})
    assert ok.status_code == 200
    assert ok.json()["status"] == "probation"


def test_moves_archive_creates_tombstone(client: TestClient) -> None:
    complete_origin(client)
    skill_id = client.post(
        "/api/moves",
        json={"name": "Retire", "purpose": "test", "domain": "general"},
    ).json()["id"]

    response = client.post(
        f"/api/moves/{skill_id}/archive",
        json={"removal_reason": "obsolete", "embedding_hash": "abc123"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["skill_id"] == skill_id
    assert body["tombstone_id"]

    listed = client.get("/api/moves").json()
    assert all(s["id"] != skill_id for s in listed["skills"])


def test_audit_ledger_merges_and_sorts(client: TestClient) -> None:
    complete_origin(client)
    client.post(
        "/api/tasks",
        json={
            "prompt": "What is 2+2?",
            "task_type": "battle",
            "difficulty": "normal",
            "domain": "general",
        },
    )

    response = client.get("/api/audit-ledger?limit=50")
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["total"] >= 2
    kinds = {item["event_kind"] for item in data["items"]}
    assert "xp_ledger" in kinds
    assert "audit_log" in kinds

    timestamps = [item["timestamp"] for item in data["items"]]
    assert timestamps == sorted(timestamps, reverse=True)

    xp_item = next(i for i in data["items"] if i["event_kind"] == "xp_ledger")
    assert xp_item["xp_delta"] is not None
    assert xp_item["event_type"] == "task_reward"

    audit_item = next(i for i in data["items"] if i["event_kind"] == "audit_log")
    assert audit_item["actor"]
    assert audit_item["action"]


def test_knowledge_dex_empty(client: TestClient) -> None:
    response = client.get("/api/knowledge-dex")
    assert response.status_code == 200
    data = response.json()
    assert data["total"] == 0
    assert data["claims"] == []


def test_knowledge_dex_returns_claims(client: TestClient) -> None:
    kuzu = client.app.state.kuzu
    kuzu.execute(
        """
        CREATE (k:KnowledgeClaim {
            id: 'kc-test-1', claim_text: 'Python uses PEPs for releases.',
            confidence: 'high', domain: 'research', created_at: '2026-01-01T00:00:00Z'
        })
        """
    )
    kuzu.execute(
        """
        CREATE (s:Source {
            id: 'src-test-1', title: 'Python Dev Guide', url: 'https://devguide.python.org',
            source_type: 'documentation', retrieved_at: '2026-01-01T00:00:00Z',
            created_at: '2026-01-01T00:00:00Z'
        })
        """
    )
    kuzu.execute(
        """
        MATCH (k:KnowledgeClaim {id: 'kc-test-1'}), (s:Source {id: 'src-test-1'})
        CREATE (k)-[:KNOWLEDGE_SUPPORTED_BY_SOURCE {linked_at: '2026-01-01T00:00:00Z'}]->(s)
        """
    )

    response = client.get("/api/knowledge-dex")
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["total"] == 1
    claim = data["claims"][0]
    assert claim["claim_text"] == "Python uses PEPs for releases."
    assert len(claim["sources"]) == 1
    assert claim["sources"][0]["title"] == "Python Dev Guide"
