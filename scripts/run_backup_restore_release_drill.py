#!/usr/bin/env python3
"""D-118O backup/restore release drill (independent restore into empty directory)."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import AppConfig, load_app_config  # noqa: E402
from app.db.sqlite import bootstrap_sqlite  # noqa: E402
from app.services.backup_restore_service import BackupRestoreService  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=None)
    parser.add_argument("--label", default="release-drill")
    args = parser.parse_args()

    settings = load_app_config() if args.data_dir is None else AppConfig(data_dir=args.data_dir)
    settings.ensure_data_dir()
    sqlite, _audit = bootstrap_sqlite(settings.sqlite_path)
    svc = BackupRestoreService(settings.data_dir, sqlite)

    manifest = svc.create_backup(label=args.label)
    verified = svc.verify_backup(manifest["backup_id"])
    with tempfile.TemporaryDirectory(prefix="agentmon-restore-") as tmp:
        target = Path(tmp) / "data"
        restored = svc.restore_to(manifest["backup_id"], target)
        ok = restored.get("restored") is True and (target / "agentmon.sqlite").is_file()

    report = {
        "schema": "d118_backup_restore_release_drill.v1",
        "backup_id": manifest["backup_id"],
        "verified": verified.get("verified"),
        "restored": restored,
        "includes_secrets": bool((manifest.get("includes") or {}).get("secrets")),
        "pass": ok and verified.get("verified") is True and not (manifest.get("includes") or {}).get("secrets"),
    }
    out = ROOT / ".architect" / "d118_backup_restore_drill.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
