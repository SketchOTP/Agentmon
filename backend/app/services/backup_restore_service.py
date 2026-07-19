"""User-facing backup / restore service (D-118O).

Secrets are excluded from exports. SQLite is copied via sqlite3.backup.
Kuzu directory is copied when present. Failed restore raises — never silent.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

SECRET_KEY_FRAGMENTS = (
    "api_key",
    "apikey",
    "secret",
    "password",
    "token",
    "credential",
)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _sha256_tree(root: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    if not root.exists():
        return out
    if root.is_file():
        out[root.name] = _sha256_file(root)
        return out
    for path in sorted(root.rglob("*")):
        if path.is_file():
            rel = str(path.relative_to(root)).replace("\\", "/")
            out[rel] = _sha256_file(path)
    return out


def _redact_mapping(value: Any) -> Any:
    if isinstance(value, dict):
        redacted: dict[str, Any] = {}
        for key, item in value.items():
            key_l = str(key).lower()
            if any(frag in key_l for frag in SECRET_KEY_FRAGMENTS):
                redacted[key] = "[REDACTED]"
            else:
                redacted[key] = _redact_mapping(item)
        return redacted
    if isinstance(value, list):
        return [_redact_mapping(v) for v in value]
    return value


class BackupRestoreError(RuntimeError):
    """Raised when backup or restore fails closed."""


class BackupRestoreService:
    def __init__(self, data_dir: Path, sqlite: sqlite3.Connection) -> None:
        self.data_dir = Path(data_dir)
        self.sqlite = sqlite
        self.backups_root = self.data_dir / "backups"
        self.backups_root.mkdir(parents=True, exist_ok=True)

    def create_backup(self, *, label: str = "manual") -> dict[str, Any]:
        backup_id = f"bak-{uuid.uuid4().hex[:24]}"
        created_at = datetime.now(UTC).isoformat()
        dest = self.backups_root / backup_id
        dest.mkdir(parents=True, exist_ok=False)

        sqlite_src = self.data_dir / "agentmon.sqlite"
        sqlite_dest = dest / "agentmon.sqlite"
        if not sqlite_src.is_file():
            # Use live connection backup even if path naming differs
            dst_conn = sqlite3.connect(str(sqlite_dest))
            try:
                self.sqlite.backup(dst_conn)
            finally:
                dst_conn.close()
        else:
            src = sqlite3.connect(str(sqlite_src))
            dst = sqlite3.connect(str(sqlite_dest))
            try:
                src.backup(dst)
            finally:
                dst.close()
                src.close()

        kuzu_src = self.data_dir / "kuzu_brain"
        kuzu_included = False
        if kuzu_src.is_dir():
            shutil.copytree(kuzu_src, dest / "kuzu_brain")
            kuzu_included = True
        elif kuzu_src.is_file():
            # Some environments materialize kuzu as a single file store.
            shutil.copy2(kuzu_src, dest / "kuzu_brain")
            kuzu_included = True

        avatars_src = self.data_dir / "avatars"
        avatars_included = False
        if avatars_src.is_dir():
            shutil.copytree(avatars_src, dest / "avatars")
            avatars_included = True

        provider_meta = self._provider_metadata_excluding_secrets()
        (dest / "provider_metadata.json").write_text(
            json.dumps(provider_meta, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )

        checksums = {
            "agentmon.sqlite": _sha256_file(sqlite_dest),
            "provider_metadata.json": _sha256_file(dest / "provider_metadata.json"),
        }
        if kuzu_included:
            kuzu_dest = dest / "kuzu_brain"
            checksums["kuzu_brain"] = (
                _sha256_tree(kuzu_dest) if kuzu_dest.is_dir() else _sha256_file(kuzu_dest)
            )
        if avatars_included:
            checksums["avatars"] = _sha256_tree(dest / "avatars")

        identity = self._identity_snapshot()
        manifest = {
            "backup_id": backup_id,
            "label": label,
            "created_at": created_at,
            "schema": "agentmon-backup-manifest.v1",
            "includes": {
                "sqlite": True,
                "kuzu": kuzu_included,
                "avatars": avatars_included,
                "provider_metadata_redacted": True,
                "secrets": False,
            },
            "identity": identity,
            "checksums": checksums,
        }
        manifest_path = dest / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        manifest["manifest_sha256"] = _sha256_file(manifest_path)

        self.sqlite.execute(
            """
            INSERT INTO backups (id, backup_path, manifest_json, created_at, status)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                backup_id,
                str(dest),
                json.dumps(manifest, sort_keys=True),
                created_at,
                "completed",
            ),
        )
        self.sqlite.commit()
        return manifest

    def verify_backup(self, backup_id: str) -> dict[str, Any]:
        dest = self.backups_root / backup_id
        manifest_path = dest / "manifest.json"
        if not manifest_path.is_file():
            raise BackupRestoreError(f"manifest missing for {backup_id}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        checksums = manifest.get("checksums") or {}
        errors: list[str] = []
        sqlite_path = dest / "agentmon.sqlite"
        if not sqlite_path.is_file():
            errors.append("sqlite missing")
        else:
            expected = checksums.get("agentmon.sqlite")
            actual = _sha256_file(sqlite_path)
            if expected and expected != actual:
                errors.append("sqlite checksum mismatch")
        if errors:
            raise BackupRestoreError("; ".join(errors))
        return {"backup_id": backup_id, "verified": True, "manifest": manifest}

    def restore_to(self, backup_id: str, target_data_dir: Path) -> dict[str, Any]:
        """Restore into a new/empty data directory. Never writes secrets from backup."""
        self.verify_backup(backup_id)
        src = self.backups_root / backup_id
        target = Path(target_data_dir)
        if target.exists() and any(target.iterdir()):
            raise BackupRestoreError("target data directory must be empty")
        target.mkdir(parents=True, exist_ok=True)

        shutil.copy2(src / "agentmon.sqlite", target / "agentmon.sqlite")
        kuzu_src = src / "kuzu_brain"
        if kuzu_src.is_dir():
            shutil.copytree(kuzu_src, target / "kuzu_brain")
        elif kuzu_src.is_file():
            shutil.copy2(kuzu_src, target / "kuzu_brain")
        if (src / "avatars").is_dir():
            shutil.copytree(src / "avatars", target / "avatars")
        if (src / "provider_metadata.json").exists():
            shutil.copy2(src / "provider_metadata.json", target / "provider_metadata.json")

        # Verify restored sqlite opens and identity matches manifest
        manifest = json.loads((src / "manifest.json").read_text(encoding="utf-8"))
        conn = sqlite3.connect(str(target / "agentmon.sqlite"))
        conn.row_factory = sqlite3.Row
        try:
            agent = conn.execute(
                "SELECT id, level, total_xp, evolution_stage FROM agents ORDER BY created_at ASC LIMIT 1"
            ).fetchone()
        finally:
            conn.close()

        expected_id = (manifest.get("identity") or {}).get("agent_id")
        actual_id = agent["id"] if agent else None
        if expected_id and actual_id and expected_id != actual_id:
            raise BackupRestoreError("restored identity does not match manifest")

        return {
            "backup_id": backup_id,
            "target_data_dir": str(target),
            "restored": True,
            "identity": {
                "agent_id": actual_id,
                "level": agent["level"] if agent else None,
                "total_xp": agent["total_xp"] if agent else None,
            },
            "kuzu_restored": (target / "kuzu_brain").exists(),
        }

    def list_backups(self) -> list[dict[str, Any]]:
        rows = self.sqlite.execute(
            "SELECT id, backup_path, manifest_json, created_at, status FROM backups ORDER BY created_at DESC"
        ).fetchall()
        out: list[dict[str, Any]] = []
        for row in rows:
            if isinstance(row, sqlite3.Row):
                item = dict(row)
            else:
                item = {
                    "id": row[0],
                    "backup_path": row[1],
                    "manifest_json": row[2],
                    "created_at": row[3],
                    "status": row[4],
                }
            try:
                item["manifest"] = json.loads(item.get("manifest_json") or "{}")
            except json.JSONDecodeError:
                item["manifest"] = {}
            out.append(item)
        return out

    def _identity_snapshot(self) -> dict[str, Any]:
        try:
            row = self.sqlite.execute(
                "SELECT id, level, total_xp, evolution_stage FROM agents ORDER BY created_at ASC LIMIT 1"
            ).fetchone()
        except sqlite3.Error:
            return {}
        if row is None:
            return {}
        if isinstance(row, sqlite3.Row):
            return {
                "agent_id": row["id"],
                "level": row["level"],
                "total_xp": row["total_xp"],
                "evolution_stage": row["evolution_stage"],
            }
        return {
            "agent_id": row[0],
            "level": row[1],
            "total_xp": row[2],
            "evolution_stage": row[3],
        }

    def _provider_metadata_excluding_secrets(self) -> dict[str, Any]:
        try:
            rows = self.sqlite.execute(
                "SELECT name, provider_type, base_url, default_model, is_active FROM provider_configs"
            ).fetchall()
        except sqlite3.Error:
            return {"providers": []}
        providers = []
        for row in rows:
            if isinstance(row, sqlite3.Row):
                providers.append(_redact_mapping(dict(row)))
            else:
                providers.append(
                    {
                        "name": row[0],
                        "provider_type": row[1],
                        "base_url": row[2],
                        "default_model": row[3],
                        "is_active": row[4],
                    }
                )
        return {"providers": providers}
