#!/usr/bin/env python3
"""Run D-112 task verification coverage audit and persist results."""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.db.sqlite import bootstrap_sqlite  # noqa: E402
from app.services.task_verification_service import TaskVerificationService  # noqa: E402
from app.task_verification.coverage_audit import AUDIT_VERSION  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="D-112 task verification coverage audit")
    parser.add_argument("--audit", default="task-verification-coverage-audit")
    parser.add_argument("--version", default="1")
    parser.add_argument("--request-id", required=True)
    parser.add_argument("--data-dir", default="backend/data")
    parser.add_argument("--db-name", default="agentmon.sqlite")
    args = parser.parse_args()

    if args.audit != "task-verification-coverage-audit" or str(args.version) != "1":
        print(
            f"ERROR: expected audit task-verification-coverage-audit@1, got {args.audit}@{args.version}",
            file=sys.stderr,
        )
        return 1

    data_dir = Path(args.data_dir)
    db_path = data_dir / args.db_name
    if not db_path.exists():
        print(f"ERROR: database not found: {db_path}", file=sys.stderr)
        return 1

    print(f"resolved SQLite path: {db_path}")
    print(f"audit version: {AUDIT_VERSION}")

    sqlite, _audit = bootstrap_sqlite(db_path)
    sqlite.row_factory = sqlite3.Row
    service = TaskVerificationService(sqlite)
    result = service.run_coverage_audit(request_id=args.request_id)
    audit = dict(result.get("audit") or {})

    print(f"task count: {audit.get('task_count')}")
    print(f"category counts: {json.dumps(audit.get('category_counts') or {}, sort_keys=True)}")
    print(f"adapter usage: {json.dumps(audit.get('adapter_usage') or {}, sort_keys=True)}")
    print(f"unsupported types: {json.dumps(audit.get('unsupported_types') or {}, sort_keys=True)}")
    print(f"invalid plan count: {audit.get('invalid_plan_count')}")
    print(f"terminal conclusion: {audit.get('terminal_conclusion')}")
    print(f"terminal decision: {result.get('terminal_decision')}")
    print(f"audit_id: {result.get('audit_id')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
