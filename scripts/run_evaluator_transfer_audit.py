#!/usr/bin/env python3
"""Run D-107 evaluator transfer validity audit (no provider calls)."""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.services.evaluator_transfer_audit_service import (  # noqa: E402
    EvaluatorTransferAuditService,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="D-107 evaluator transfer audit")
    parser.add_argument("--request-id", required=True)
    parser.add_argument(
        "--selection-run",
        default="evalcand-2e8221434d3e7c75143f3a66",
    )
    parser.add_argument(
        "--replay-id",
        default="agireplay-2c860aeeff19f0334d8ed06e",
    )
    parser.add_argument("--data-dir", default="backend/data")
    parser.add_argument(
        "--architect-dir",
        default=str(ROOT / ".architect"),
    )
    parser.add_argument("--db-name", default="agentmon.sqlite")
    args = parser.parse_args()

    data_dir = Path(args.data_dir)
    db_path = data_dir / args.db_name
    if not db_path.exists():
        print(f"ERROR: database not found: {db_path}", file=sys.stderr)
        return 1

    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    service = EvaluatorTransferAuditService(conn)
    result = service.run_audit(
        request_id=args.request_id,
        selection_run=args.selection_run,
        replay_id=args.replay_id,
        architect_dir=args.architect_dir,
    )

    print("D-105 selected pair")
    print(
        f"  TE={result.get('task_evaluator_transfer_classification')} "
        f"TA={result.get('truth_auditor_transfer_classification')}"
    )
    print("D-105 holdout class distribution")
    holdout = result.get("d105_holdout") or {}
    print(
        json.dumps(
            (holdout.get("aggregates") or {}).get("task_evaluator", {}).get(
                "case_counts_by_error_taxonomy"
            ),
            indent=2,
        )
    )
    print("D-106 replay class distribution")
    print(
        json.dumps(
            (result.get("distribution") or {}).get("transfer_taxonomy_counts"),
            indent=2,
        )
    )
    print(
        "PECE trace completeness:",
        (result.get("d106_integrity") or {}).get("pece_trace_complete"),
    )
    print(
        "input-builder parity result:",
        (result.get("input_builder_parity") or {}).get("classification"),
    )
    print(
        "transport parity result:",
        (result.get("transport_parity") or {}).get("classification"),
    )
    print(
        "Task Evaluator transfer classification:",
        result.get("task_evaluator_transfer_classification"),
    )
    print(
        "Truth Auditor transfer classification:",
        result.get("truth_auditor_transfer_classification"),
    )
    print(
        "pair transfer status:",
        (result.get("pair_transfer_status") or {}).get("transfer_status"),
    )
    print("terminal decision:", result.get("terminal_decision"))
    print("replacement authorization:")
    print("none")
    print("audit_id:", result.get("audit_id"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
