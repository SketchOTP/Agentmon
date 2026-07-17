#!/usr/bin/env python3
"""Run D-113 shadow task-outcome governance cohort freeze (D-113R)."""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.db.sqlite import bootstrap_sqlite  # noqa: E402
from app.services.task_outcome_shadow_governance_service import (  # noqa: E402
    TaskOutcomeShadowGovernanceService,
)
from app.task_outcome_shadow_governance.models import (  # noqa: E402
    ARCHITECTURE_VERSION,
    COHORT_ID,
    RECORD_ID,
)
from app.task_outcome_shadow_governance.policy import NOTICE, UNVERIFIED_NOTICE  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="D-113 shadow task-outcome governance cohort")
    parser.add_argument("--request-id", required=True)
    parser.add_argument(
        "--cohort",
        default=COHORT_ID,
        help=f"Cohort suite id (expected {COHORT_ID})",
    )
    parser.add_argument("--version", type=int, default=1)
    parser.add_argument("--target-size", type=int, default=24)
    parser.add_argument("--data-dir", default="backend/data")
    parser.add_argument("--db-name", default="agentmon.sqlite")
    args = parser.parse_args()

    if args.cohort != COHORT_ID:
        print(
            f"ERROR: expected cohort {COHORT_ID}, got {args.cohort}",
            file=sys.stderr,
        )
        return 1

    data_dir = Path(args.data_dir)
    db_path = data_dir / args.db_name
    if not db_path.exists():
        print(f"ERROR: database not found: {db_path}", file=sys.stderr)
        return 1

    print(f"resolved SQLite path: {db_path}")
    print(f"record_id: {RECORD_ID}")
    print(f"architecture_version: {ARCHITECTURE_VERSION}")
    print(f"notice: {NOTICE}")
    print(f"unverified_notice: {UNVERIFIED_NOTICE}")
    print(f"request_id: {args.request_id}")
    print(f"cohort: {args.cohort}")
    print(f"cohort_version: {args.version}")
    print(f"target_size: {args.target_size}")

    sqlite, _audit = bootstrap_sqlite(db_path)
    sqlite.row_factory = sqlite3.Row
    service = TaskOutcomeShadowGovernanceService(sqlite)
    result = service.freeze_and_run_cohort(
        request_id=args.request_id,
        version=args.version,
        target_size=args.target_size,
    )

    metrics = dict(result.get("metrics") or {})
    print(f"cohort_id: {result.get('cohort_id')}")
    print(f"cohort_fingerprint: {result.get('cohort_fingerprint')}")
    print(f"attempt count: {len(result.get('selected_attempt_ids') or [])}")
    print(
        "category distribution: "
        + json.dumps(result.get("category_distribution") or {}, sort_keys=True)
    )
    print(
        "verification coverage: "
        + json.dumps(
            {
                "eligible_count": metrics.get("eligible_count"),
                "fully_verifiable_count": metrics.get("fully_verifiable_count"),
                "partially_verifiable_count": metrics.get("partially_verifiable_count"),
                "verifiable_coverage_rate": metrics.get("verifiable_coverage_rate"),
            },
            sort_keys=True,
        )
    )
    print(
        "verification outcomes: "
        + json.dumps(
            {
                "verified_pass": metrics.get("verified_pass_count"),
                "verified_fail": metrics.get("verified_fail_count"),
                "unverified": metrics.get("unverified_count"),
                "invalid_evidence": metrics.get("invalid_evidence_count"),
                "verification_blocked": metrics.get("verification_blocked_count"),
            },
            sort_keys=True,
        )
    )
    print(
        "concordance metrics: "
        + json.dumps(metrics.get("concordance_counts") or {}, sort_keys=True)
    )
    print(
        "truth-interaction metrics: "
        + json.dumps(metrics.get("combined_truth_counts") or {}, sort_keys=True)
    )
    print(f"high-severity disagreement count: {metrics.get('high_severity_tag_count')}")
    print(f"false verified-pass count: {metrics.get('false_verified_pass_count')}")
    print(f"false verified-fail count: {metrics.get('false_verified_fail_count')}")
    print(f"terminal decision: {result.get('terminal_decision')}")
    print(f"invariant_mismatches: {json.dumps(result.get('invariant_mismatches') or [])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
