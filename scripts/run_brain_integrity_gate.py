#!/usr/bin/env python3
"""SQLite/Kuzu brain integrity gate for release qualification (D-118W2)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import AppConfig, load_app_config  # noqa: E402
from app.db.sqlite import bootstrap_sqlite  # noqa: E402

OUT_PATH = ROOT / ".architect" / "d118_brain_integrity_gate.json"

CORE_TABLES = (
    "agents",
    "tasks",
    "xp_ledger",
    "audit_log",
    "provider_configs",
    "system_state",
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=OUT_PATH)
    args = parser.parse_args()

    settings = load_app_config() if args.data_dir is None else AppConfig(data_dir=args.data_dir)
    settings.ensure_data_dir()

    sqlite_path = settings.sqlite_path
    if sqlite_path.is_file():
        conn, _ = bootstrap_sqlite(sqlite_path)
    else:
        conn, _ = bootstrap_sqlite(sqlite_path)

    integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
    tables = {
        row[0]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    }
    missing = [t for t in CORE_TABLES if t not in tables]
    conn.close()

    kuzu_path = settings.kuzu_path
    kuzu_exists = kuzu_path.exists()
    kuzu_offline_ok = integrity == "ok"  # sqlite must pass even if kuzu absent

    degraded = []
    if not kuzu_exists:
        degraded.append(
            {
                "condition": "kuzu_offline",
                "expected": "sqlite_operational",
                "actual": "kuzu_path_missing_sqlite_ok" if kuzu_offline_ok else "sqlite_degraded",
            }
        )

    report = {
        "schema": "d118_brain_integrity_gate.v1",
        "sqlite_path": str(sqlite_path),
        "integrity_check": integrity,
        "core_tables_present": len(missing) == 0,
        "missing_core_tables": missing,
        "kuzu_path": str(kuzu_path),
        "kuzu_exists": kuzu_exists,
        "degraded_behaviors": degraded,
        "pass": integrity == "ok" and len(missing) == 0,
    }

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"pass": report["pass"], "integrity": integrity, "out": str(args.out)}))
    return 0 if report["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
