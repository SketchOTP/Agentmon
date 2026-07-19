"""Permissions state API tests (D-118W2)."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_get_permissions_state(client: TestClient) -> None:
    response = client.get("/api/permissions/state")
    assert response.status_code == 200
    body = response.json()
    assert "operator" in body["actors"]
    assert "main_agent" in body["actors"]
    assert "read_project_files" in body["scopes"]
    assert len(body["effective"]) == len(body["actors"]) * len(body["scopes"])


def test_post_permissions_state_grant_and_audit(client: TestClient) -> None:
    response = client.post(
        "/api/permissions/state",
        json={
            "actor": "main_agent",
            "scope": "read_project_files",
            "granted": True,
            "reason": "test grant",
            "changed_by": "operator",
        },
    )
    assert response.status_code == 200
    body = response.json()
    match = next(
        e
        for e in body["effective"]
        if e["actor"] == "main_agent" and e["scope"] == "read_project_files"
    )
    assert match["granted"] is True
    assert match["source"] == "override"
    assert len(body["audit"]) >= 1
    assert body["audit"][0]["action"] in {"grant", "revoke"}


def test_post_permissions_main_agent_cannot_modify(client: TestClient) -> None:
    response = client.post(
        "/api/permissions/state",
        json={
            "actor": "operator",
            "scope": "read_project_files",
            "granted": True,
            "changed_by": "main_agent",
        },
    )
    assert response.status_code == 403


def test_post_permissions_refuses_high_privilege_for_main_agent(client: TestClient) -> None:
    response = client.post(
        "/api/permissions/state",
        json={
            "actor": "main_agent",
            "scope": "run_shell_command",
            "granted": True,
            "changed_by": "operator",
        },
    )
    assert response.status_code == 403
