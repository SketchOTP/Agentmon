#!/usr/bin/env python3
"""Export D-095 probe baseline evidence for D-096 (read-only)."""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
PROBE_PREFIXES = ("98f864c1", "2542d8b1", "24c9881c", "44756675")


def _stable_digest(payload: object) -> str:
    encoded = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


def _resolve_probe_ids(conn: sqlite3.Connection) -> dict[str, str]:
    resolved: dict[str, str] = {}
    for prefix in PROBE_PREFIXES:
        row = conn.execute(
            "SELECT id FROM tasks WHERE id LIKE ? LIMIT 2",
            (f"{prefix}%",),
        ).fetchall()
        if len(row) != 1:
            raise SystemExit(f"expected exactly one task for prefix {prefix}, got {len(row)}")
        resolved[prefix] = str(row[0]["id"])
    return resolved


def _probe_record(conn: sqlite3.Connection, battle_id: str) -> dict[str, Any]:
    task = conn.execute("SELECT * FROM tasks WHERE id = ?", (battle_id,)).fetchone()
    attempt = conn.execute(
        """
        SELECT output, model_used, provider_id
        FROM task_attempts WHERE task_id = ?
        ORDER BY created_at DESC LIMIT 1
        """,
        (battle_id,),
    ).fetchone()
    if task is None or attempt is None:
        raise SystemExit(f"missing task or attempt for {battle_id}")

    output = str(attempt["output"] or "")
    return {
        "battle_id": battle_id,
        "domain": str(task["domain"] or ""),
        "task_type": str(task["task_type"] or ""),
        "prompt_fingerprint": _stable_digest(str(task["user_prompt"] or ""))[:32],
        "output_fingerprint": _stable_digest(output)[:32],
        "output_length": len(output),
        "model_used": str(attempt["model_used"] or ""),
        "provider_id": str(attempt["provider_id"] or ""),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--sqlite-path",
        type=Path,
        default=REPO_ROOT / "backend" / "data" / "agentmon.sqlite",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=REPO_ROOT / ".architect" / "d096_d095_probe_baseline.json",
    )
    args = parser.parse_args()

    uri = f"file:{args.sqlite_path}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row

    probe_ids = _resolve_probe_ids(conn)
    probes = [_probe_record(conn, battle_id) for battle_id in probe_ids.values()]
    by_domain: dict[str, int] = {}
    for probe in probes:
        by_domain[probe["domain"]] = by_domain.get(probe["domain"], 0) + 1

    payload = {
        "schema_version": "d096.probe_baseline.v1",
        "probe_prefixes": list(PROBE_PREFIXES),
        "resolved_battle_ids": probe_ids,
        "probes": probes,
        "domain_counts": by_domain,
        "unique_output_fingerprints": sorted({p["output_fingerprint"] for p in probes}),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {args.output}")


if __name__ == "__main__":
    main()
