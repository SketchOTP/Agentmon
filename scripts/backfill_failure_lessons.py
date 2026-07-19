#!/usr/bin/env python3
"""One-time governed backfill of failure lessons from trusted campaign failures (D-095I)."""

from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import load_app_config
from app.db.sqlite import bootstrap_sqlite
from app.services.failure_lesson_service import create_failure_lessons_from_battle

REQUIRED_TABLES = (
    "golden_eval_remediation_campaigns",
    "golden_eval_remediation_campaign_tasks",
    "failure_lessons",
    "failure_lesson_evidence",
)


def _campaign_failures(
    sqlite: sqlite3.Connection, campaign_id: str
) -> list[tuple[str, str]]:
    rows = sqlite.execute(
        """
        SELECT grct.battle_task_id, c.agent_id
        FROM golden_eval_remediation_campaign_tasks grct
        JOIN golden_eval_remediation_campaigns c ON c.campaign_id = grct.campaign_id
        WHERE grct.campaign_id = ?
          AND grct.outcome_classification = 'trusted_failure'
          AND grct.battle_task_id IS NOT NULL
        ORDER BY grct.created_at ASC, grct.remediation_task_id ASC
        """,
        (campaign_id,),
    ).fetchall()
    return [(str(r["battle_task_id"]), str(r["agent_id"])) for r in rows]


def _resolve_sqlite_path(args: argparse.Namespace) -> Path:
    if args.sqlite_path is not None:
        path = args.sqlite_path.expanduser().resolve()
    else:
        data_dir = args.data_dir.expanduser().resolve()
        config = load_app_config(ROOT / "config.yaml")
        config.data_dir = data_dir
        path = config.sqlite_path.resolve()
    if not path.exists():
        raise SystemExit(f"sqlite path does not exist: {path}")
    if path.is_dir():
        raise SystemExit(f"sqlite path is a directory, not a file: {path}")
    return path


def _validate_sqlite_schema(conn: sqlite3.Connection, path: Path) -> None:
    tables = {
        str(r[0])
        for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    }
    missing = [t for t in REQUIRED_TABLES if t not in tables]
    if missing:
        raise SystemExit(
            f"database missing required tables at {path}: {', '.join(missing)}"
        )


def main() -> int:
    parser = argparse.ArgumentParser(description="Backfill canonical failure lessons")
    parser.add_argument("--campaign", required=True, help="Remediation campaign id")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=ROOT / "backend" / "data",
        help="AgentMon data directory containing agentmon.sqlite",
    )
    parser.add_argument(
        "--sqlite-path",
        type=Path,
        default=None,
        help="Explicit SQLite file path (overrides --data-dir; no silent fallback)",
    )
    args = parser.parse_args()

    sqlite_path = _resolve_sqlite_path(args)
    print(f"resolved_sqlite_path={sqlite_path}")

    conn, _audit = bootstrap_sqlite(sqlite_path)
    _validate_sqlite_schema(conn, sqlite_path)

    campaign_row = conn.execute(
        "SELECT campaign_id FROM golden_eval_remediation_campaigns WHERE campaign_id = ?",
        (args.campaign,),
    ).fetchone()
    if campaign_row is None:
        raise SystemExit(f"campaign not found: {args.campaign}")

    failures = _campaign_failures(conn, args.campaign)
    if not failures:
        print(f"No trusted failures for campaign {args.campaign}")
        return 1

    created = 0
    supported = 0
    for battle_id, agent_id in failures:
        if args.dry_run:
            print(f"would process battle={battle_id} agent={agent_id}")
            continue
        result = create_failure_lessons_from_battle(
            conn,
            agent_id=agent_id,
            battle_id=battle_id,
            source_mode="historical_trusted_backfill",
        )
        created += sum(1 for item in result.get("lessons") or [] if item.get("created"))
        supported += len(result.get("lessons") or [])
        print(
            f"battle={battle_id} reason={result.get('reason')} "
            f"lessons={len(result.get('lessons') or [])}"
        )

    if not args.dry_run:
        conn.commit()
    print(f"processed={len(failures)} created={created} supported={supported}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
