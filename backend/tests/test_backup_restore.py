"""Backup / restore release tests (D-118O)."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import AppConfig
from app.main import create_app
from app.services.backup_restore_service import BackupRestoreError, BackupRestoreService


@pytest.fixture()
def client(tmp_path: Path) -> TestClient:
    config = AppConfig(data_dir=tmp_path / "data")
    app = create_app(config)
    with TestClient(app) as c:
        # Ensure an agent identity exists for restore checks
        sqlite: sqlite3.Connection = c.app.state.sqlite
        sqlite.execute(
            """
            INSERT OR IGNORE INTO agents (id, name, created_at, updated_at)
            VALUES ('agent-test-1', 'TestMon', datetime('now'), datetime('now'))
            """
        )
        sqlite.commit()
        yield c


def test_backup_restore_roundtrip(client: TestClient, tmp_path: Path) -> None:
    created = client.post("/api/backup", json={"label": "drill"}).json()
    assert created["backup_id"].startswith("bak-")
    assert created["includes"]["secrets"] is False
    assert "api_key" not in json.dumps(created).lower() or "[REDACTED]" in json.dumps(created)

    verified = client.get(f"/api/backup/{created['backup_id']}/verify").json()
    assert verified["verified"] is True

    target = tmp_path / "restored_data"
    restored = client.post(
        "/api/backup/restore",
        json={"backup_id": created["backup_id"], "target_data_dir": str(target)},
    ).json()
    assert restored["restored"] is True
    assert restored["identity"]["agent_id"] == "agent-test-1"
    assert (target / "agentmon.sqlite").is_file()


def test_restore_to_nonempty_fails(client: TestClient, tmp_path: Path) -> None:
    created = client.post("/api/backup", json={"label": "x"}).json()
    target = tmp_path / "busy"
    target.mkdir()
    (target / "noise.txt").write_text("nope", encoding="utf-8")
    resp = client.post(
        "/api/backup/restore",
        json={"backup_id": created["backup_id"], "target_data_dir": str(target)},
    )
    assert resp.status_code == 400


def test_service_verify_fails_on_tamper(tmp_path: Path) -> None:
    data = tmp_path / "data"
    data.mkdir()
    db = data / "agentmon.sqlite"
    conn = sqlite3.connect(str(db))
    conn.execute(
        """
        CREATE TABLE agents (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            level INTEGER NOT NULL DEFAULT 1,
            total_xp INTEGER NOT NULL DEFAULT 0,
            evolution_stage TEXT NOT NULL DEFAULT 'Hatchling',
            personality_genome_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE TABLE backups (id TEXT PRIMARY KEY, backup_path TEXT, manifest_json TEXT, created_at TEXT, status TEXT)"
    )
    conn.execute(
        """
        CREATE TABLE provider_configs (
            name TEXT, provider_type TEXT, base_url TEXT, default_model TEXT, is_active INT
        )
        """
    )
    conn.execute(
        "INSERT INTO agents (id, name, created_at, updated_at) VALUES ('a1','n',datetime('now'),datetime('now'))"
    )
    conn.commit()
    svc = BackupRestoreService(data, conn)
    manifest = svc.create_backup(label="t")
    sqlite_path = Path(manifest["backup_id"] and data / "backups" / manifest["backup_id"] / "agentmon.sqlite")
    sqlite_path.write_bytes(sqlite_path.read_bytes() + b"x")
    with pytest.raises(BackupRestoreError):
        svc.verify_backup(manifest["backup_id"])
    conn.close()
