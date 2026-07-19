#!/usr/bin/env python3
"""Run D-112 task verification benchmark suite and persist results."""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.db.sqlite import bootstrap_sqlite  # noqa: E402
from app.services.task_verification_service import (  # noqa: E402
    TaskVerificationService,
    _suite_fingerprint,
)
from app.task_verification.adapters import ADAPTER_VERSIONS  # noqa: E402
from app.task_verification.benchmark import BENCHMARK_FIXTURES, SUITE_ID, SUITE_VERSION  # noqa: E402


def _unverified_classification_accuracy(metrics: dict) -> float | None:
    results = metrics.get("results") or []
    unverified_rows = [
        row
        for row in results
        if str(row.get("expected_state") or "") == "unverified"
        or str(row.get("actual_state") or "") == "unverified"
    ]
    if not unverified_rows:
        return None
    correct = sum(1 for row in unverified_rows if row.get("match"))
    return correct / len(unverified_rows)


def main() -> int:
    parser = argparse.ArgumentParser(description="D-112 task verification benchmark")
    parser.add_argument("--suite", default="task-verification-benchmark")
    parser.add_argument("--version", default="1")
    parser.add_argument("--request-id", required=True)
    parser.add_argument("--data-dir", default="backend/data")
    parser.add_argument("--db-name", default="agentmon.sqlite")
    args = parser.parse_args()

    if args.suite != SUITE_ID or str(args.version) != str(SUITE_VERSION):
        print(
            f"ERROR: expected suite {SUITE_ID}@{SUITE_VERSION}, got {args.suite}@{args.version}",
            file=sys.stderr,
        )
        return 1

    data_dir = Path(args.data_dir)
    db_path = data_dir / args.db_name
    if not db_path.exists():
        print(f"ERROR: database not found: {db_path}", file=sys.stderr)
        return 1

    print(f"resolved SQLite path: {db_path}")
    print(f"suite: {SUITE_ID}@{SUITE_VERSION}")
    print(f"suite fingerprint: {_suite_fingerprint()}")
    print(f"adapter versions: {json.dumps(ADAPTER_VERSIONS, sort_keys=True)}")
    print(f"fixture count: {len(BENCHMARK_FIXTURES)}")

    sqlite, _audit = bootstrap_sqlite(db_path)
    sqlite.row_factory = sqlite3.Row
    service = TaskVerificationService(sqlite)
    result = service.run_benchmark_suite(request_id=args.request_id)
    metrics = dict(result.get("metrics") or {})

    print(f"expected-state accuracy: {metrics.get('expected_state_accuracy')}")
    print(f"false verified-pass count: {metrics.get('false_verified_pass_count')}")
    print(f"false verified-fail count: {metrics.get('false_verified_fail_count')}")

    unverified_acc = _unverified_classification_accuracy(metrics)
    if unverified_acc is not None:
        print(f"unverified classification accuracy: {unverified_acc}")
    else:
        print("unverified classification accuracy: n/a")

    by_category = metrics.get("by_category") or {}
    if by_category:
        print(f"coverage summary: {json.dumps(by_category, sort_keys=True)}")

    print(f"terminal decision: {result.get('terminal_decision')}")
    print(f"run_id: {result.get('run_id')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
