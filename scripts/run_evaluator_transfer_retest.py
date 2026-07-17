#!/usr/bin/env python3
"""Run D-108 evaluator transfer retest against frozen challenge + holdout."""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import load_app_config  # noqa: E402
from app.db.sqlite import bootstrap_sqlite  # noqa: E402
from app.services.evaluator_transfer_retest_service import (  # noqa: E402
    DEFAULT_CANDIDATE_RUN,
    EvaluatorTransferRetestService,
)
from app.services.provider_service import ProviderService  # noqa: E402
from app.services.routerbot_runtime_service import RouterBotRuntimeService  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="D-108 evaluator transfer retest")
    parser.add_argument("--request-id", required=True)
    parser.add_argument("--candidate-run", default=DEFAULT_CANDIDATE_RUN)
    parser.add_argument("--challenge", default="evaluator-transfer-challenge@1")
    parser.add_argument("--challenge-version", default="1")
    parser.add_argument("--holdout", default="evaluator-transfer-holdout@1")
    parser.add_argument("--holdout-version", default="1")
    parser.add_argument("--data-dir", default="backend/data")
    parser.add_argument("--db-name", default="agentmon.sqlite")
    parser.add_argument("--architect-dir", default=str(ROOT / ".architect"))
    args = parser.parse_args()

    data_dir = Path(args.data_dir)
    db_path = data_dir / args.db_name
    if not db_path.exists():
        print(f"ERROR: database not found: {db_path}", file=sys.stderr)
        return 1

    print(f"resolved SQLite path: {db_path}")
    print(f"challenge: {args.challenge}@{args.challenge_version}")
    print(f"holdout: {args.holdout}@{args.holdout_version}")

    config = load_app_config()
    sqlite, _audit = bootstrap_sqlite(db_path)
    sqlite.row_factory = sqlite3.Row
    providers = ProviderService(sqlite)
    _ = providers  # ponytail: CLI wires ProviderService for parity with other replay CLIs
    routerbot = RouterBotRuntimeService(config.routerbot)
    service = EvaluatorTransferRetestService(sqlite, routerbot=routerbot)

    result = service.run_retest(
        request_id=args.request_id,
        candidate_run_id=args.candidate_run,
        architect_dir=args.architect_dir,
    )

    pair = result.get("candidate_pair") or {}
    print("candidate pair:")
    print(
        f"  TE={pair.get('task_evaluator')} ({pair.get('te_resolved')}) "
        f"TA={pair.get('truth_auditor')} ({pair.get('ta_resolved')})"
    )
    print("challenge fingerprint:", result.get("challenge_fingerprint"))
    print("holdout fingerprint:", result.get("holdout_fingerprint"))
    print("authorization ID:", result.get("authorization_id"))
    print("claim ID:", result.get("claim_id"))
    print("trusted trace count:", result.get("trusted_trace_count"))
    print("task evaluator challenge metrics:")
    print(json.dumps(result.get("te_challenge_metrics") or {}, indent=2))
    print("truth auditor challenge metrics:")
    print(json.dumps(result.get("ta_challenge_metrics") or {}, indent=2))
    if result.get("holdout_executed"):
        print("task evaluator holdout metrics:")
        print(json.dumps(result.get("te_holdout_metrics") or {}, indent=2))
        print("truth auditor holdout metrics:")
        print(json.dumps(result.get("ta_holdout_metrics") or {}, indent=2))
    print("challenge decision:")
    print(f"  TE={result.get('te_challenge_decision')} TA={result.get('ta_challenge_decision')}")
    print("holdout decision:", result.get("terminal_decision") if result.get("holdout_executed") else "not_run")
    print("terminal decision:", result.get("terminal_decision"))
    print("authorization terminal state:", result.get("authorization_terminal_state"))
    print("retest_id:", result.get("retest_id"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
