"""Diagnostic bundle API tests (D-118W2-S)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.config import AppConfig
from app.main import create_app


def test_diagnostic_bundle_excludes_secrets(tmp_path) -> None:
    config = AppConfig(data_dir=tmp_path / "data")
    app = create_app(config)
    with TestClient(app) as client:
        r = client.post("/api/diagnostics/bundle", json={})
        assert r.status_code == 200
        body = r.json()
        assert body["application_version"] == "v1.0.0-rc.1"
        assert "API keys" in body["exclusions"]
        assert "database contents" in body["exclusions"]
        blob = str(body).lower()
        assert "sk-live" not in blob
