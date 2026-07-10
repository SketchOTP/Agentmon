"""Brain Map API tests."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import complete_origin


def test_brain_map_stub_view_returns_empty(client: TestClient) -> None:
    for view in (
        "unknown-graph",
        "knowledge-cluster",
        "evolution-trail",
        "provider-graph",
        "stale-node",
        "duplicate-cluster",
        "conflict",
        "avatar-lineage",
    ):
        response = client.get(f"/api/brain-map?view={view}")
        assert response.status_code == 200, response.text
        data = response.json()
        assert data["nodes"] == []
        assert data["edges"] == []


def test_brain_map_empty_database(client: TestClient) -> None:
    response = client.get("/api/brain-map")
    assert response.status_code == 200
    data = response.json()
    assert data["nodes"] == []
    assert data["edges"] == []


def test_brain_map_skill_graph_empty_without_skill_table(client: TestClient) -> None:
    complete_origin(client)
    response = client.get("/api/brain-map?view=skill-graph")
    assert response.status_code == 200
    data = response.json()
    assert data["nodes"] == []
    assert data["edges"] == []


def test_brain_map_task_neighborhood_after_origin(client: TestClient) -> None:
    origin = complete_origin(client)
    response = client.get("/api/brain-map?view=task-neighborhood&max_nodes=20")
    assert response.status_code == 200, response.text
    data = response.json()
    assert len(data["nodes"]) >= 1
    labels = {n["label"] for n in data["nodes"]}
    assert "Agent" in labels
    agent_nodes = [n for n in data["nodes"] if n["id"] == origin["agent_id"]]
    assert len(agent_nodes) == 1
    assert agent_nodes[0]["properties"]["name"]


def test_brain_map_task_neighborhood_with_tasks(client: TestClient) -> None:
    origin = complete_origin(client)
    agent_id = origin["agent_id"]
    kuzu = client.app.state.kuzu

    kuzu.execute(
        """
        CREATE (t:Task {
            id: 'bm-task-1', status: 'done', domain: 'research', created_at: '2026-01-01T00:00:00Z'
        })
        """
    )
    kuzu.execute(
        """
        MATCH (a:Agent {id: $agent_id}), (t:Task {id: 'bm-task-1'})
        CREATE (a)-[:AGENT_COMPLETED_TASK {completed_at: '2026-01-01T00:00:00Z'}]->(t)
        """,
        {"agent_id": agent_id},
    )

    response = client.get("/api/brain-map?view=task-neighborhood&domain=research")
    assert response.status_code == 200
    data = response.json()
    task_nodes = [n for n in data["nodes"] if n["label"] == "Task"]
    assert any(n["id"] == "bm-task-1" for n in task_nodes)
    assert any(e["rel_type"] == "AGENT_COMPLETED_TASK" for e in data["edges"])

    filtered = client.get("/api/brain-map?view=task-neighborhood&domain=missing-domain")
    assert filtered.status_code == 200
    assert all(n["label"] != "Task" or n["properties"].get("domain") == "missing-domain" for n in filtered.json()["nodes"])


def test_brain_map_search_query_filters_nodes(client: TestClient) -> None:
    origin = complete_origin(client)
    agent_id = origin["agent_id"]
    kuzu = client.app.state.kuzu
    kuzu.execute(
        """
        CREATE (t:Task {
            id: 'bm-search-task', status: 'done', domain: 'general',
            created_at: '2026-01-01T00:00:00Z'
        })
        """
    )
    kuzu.execute(
        """
        MATCH (a:Agent {id: $agent_id}), (t:Task {id: 'bm-search-task'})
        CREATE (a)-[:AGENT_COMPLETED_TASK {completed_at: '2026-01-01T00:00:00Z'}]->(t)
        """,
        {"agent_id": agent_id},
    )

    response = client.get("/api/brain-map?view=task-neighborhood&search_query=bm-search-task")
    assert response.status_code == 200
    ids = {n["id"] for n in response.json()["nodes"]}
    assert "bm-search-task" in ids

    no_match = client.get("/api/brain-map?view=task-neighborhood&search_query=zzznomatch")
    assert no_match.status_code == 200
    assert no_match.json()["nodes"] == []


def test_brain_map_max_nodes_cap(client: TestClient) -> None:
    origin = complete_origin(client)
    agent_id = origin["agent_id"]
    kuzu = client.app.state.kuzu
    for i in range(8):
        kuzu.execute(
            f"""
            CREATE (t:Task {{
                id: 'bm-cap-{i}', status: 'done', domain: 'cap', created_at: '2026-01-01T00:00:00Z'
            }})
            """
        )
        kuzu.execute(
            f"""
            MATCH (a:Agent {{id: $agent_id}}), (t:Task {{id: 'bm-cap-{i}'}})
            CREATE (a)-[:AGENT_COMPLETED_TASK {{completed_at: '2026-01-01T00:00:00Z'}}]->(t)
            """,
            {"agent_id": agent_id},
        )

    response = client.get("/api/brain-map?view=task-neighborhood&max_nodes=3")
    assert response.status_code == 200
    assert len(response.json()["nodes"]) <= 3
