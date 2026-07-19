#!/usr/bin/env python3
"""Release soak loop — periodic health and integrity checks (D-118W2)."""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import AppConfig, load_app_config  # noqa: E402

OUT_PATH = ROOT / ".architect" / "d118_soak_status.json"


def snapshot(settings: AppConfig) -> dict:
    health = {"backend_import": False, "sqlite_integrity": "unknown"}
    try:
        from app.main import create_app  # noqa: WPS433

        app = create_app(settings)
        health["backend_import"] = app is not None
    except Exception as exc:  # ponytail: soak records crash criteria
        health["import_error"] = str(exc)

    if settings.sqlite_path.is_file():
        conn = sqlite3.connect(settings.sqlite_path)
        health["sqlite_integrity"] = conn.execute("PRAGMA integrity_check").fetchone()[0]
        conn.close()
    else:
        health["sqlite_integrity"] = "no_database"

    try:
        import resource

        usage = resource.getrusage(resource.RUSAGE_SELF)
        health["memory_rss_kb"] = usage.ru_maxrss
    except Exception:
        health["memory_rss_kb"] = None

    return health


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hours", type=float, default=8.0)
    parser.add_argument("--minutes", type=float, default=None, help="Override duration for CI proof")
    parser.add_argument("--interval-seconds", type=int, default=30)
    parser.add_argument("--data-dir", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=OUT_PATH)
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Alias for --out; if a directory, writes soak_status.json inside it",
    )
    args = parser.parse_args()

    out_path = args.output if args.output is not None else args.out
    if out_path.suffix.lower() != ".json":
        out_path.mkdir(parents=True, exist_ok=True)
        out_path = out_path / "soak_status.json"
    args.out = out_path

    duration_seconds = (
        int(args.minutes * 60)
        if args.minutes is not None
        else int(args.hours * 3600)
    )
    settings = load_app_config() if args.data_dir is None else AppConfig(data_dir=args.data_dir)
    settings.ensure_data_dir()

    started = time.monotonic()
    deadline = started + duration_seconds
    ticks: list[dict] = []
    crash_criteria: list[str] = []

    while time.monotonic() < deadline:
        tick_at = datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")
        snap = snapshot(settings)
        tick = {"at": tick_at, "snapshot": snap}
        if snap.get("sqlite_integrity") not in {"ok", "no_database"}:
            crash_criteria.append(f"sqlite_integrity:{snap.get('sqlite_integrity')}@{tick_at}")
        if snap.get("import_error"):
            crash_criteria.append(f"import_error@{tick_at}")
        ticks.append(tick)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        report = {
            "schema": "d118_soak_status.v1",
            "started_at": ticks[0]["at"] if ticks else tick_at,
            "duration_seconds": duration_seconds,
            "tick_count": len(ticks),
            "crash_criteria": crash_criteria,
            "pass": len(crash_criteria) == 0,
            "ticks": ticks[-20:],  # keep last 20 in file
        }
        args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        time.sleep(min(args.interval_seconds, remaining))

    final_pass = len(crash_criteria) == 0
    print(json.dumps({"pass": final_pass, "ticks": len(ticks), "out": str(args.out)}))
    return 0 if final_pass else 1


if __name__ == "__main__":
    raise SystemExit(main())
