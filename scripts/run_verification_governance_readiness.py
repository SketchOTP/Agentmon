#!/usr/bin/env python3
"""Run D-114 verification governance readiness audit (D-114O)."""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.db.sqlite import bootstrap_sqlite  # noqa: E402
from app.services.verification_governance_readiness_service import (  # noqa: E402
    VerificationGovernanceReadinessService,
)
from app.verification_governance_readiness.models import (  # noqa: E402
    ARCHITECTURE_VERSION,
    COHORT_ID,
    READINESS_RECORD_ID,
)
from app.verification_governance_readiness.policy import (  # noqa: E402
    NOTICE,
    POSITIVE_NEGATIVE_NOTICE,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="D-114 verification governance readiness")
    parser.add_argument("--request-id", required=True)
    parser.add_argument(
        "--cohort",
        default=COHORT_ID,
        help=f"Cohort suite id (expected {COHORT_ID})",
    )
    parser.add_argument("--version", type=int, default=1)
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
    print(f"record_id: {READINESS_RECORD_ID}")
    print(f"architecture_version: {ARCHITECTURE_VERSION}")
    print(f"notice: {NOTICE}")
    print(f"positive_negative_notice: {POSITIVE_NEGATIVE_NOTICE}")
    print(f"request_id: {args.request_id}")
    print(f"cohort: {args.cohort}")
    print(f"cohort_version: {args.version}")

    sqlite, _audit = bootstrap_sqlite(db_path)
    sqlite.row_factory = sqlite3.Row
    service = VerificationGovernanceReadinessService(sqlite)
    result = service.freeze_and_run_readiness(
        request_id=args.request_id,
        version=args.version,
    )

    metrics = dict(result.get("metrics") or {})
    by_profile = dict(metrics.get("by_profile") or {})
    profile_results = list(result.get("profile_results") or metrics.get("profile_results") or [])

    print(f"cohort_id: {result.get('cohort_id')}")
    print(f"cohort_fingerprint: {result.get('cohort_fingerprint')}")
    print(
        "profile distributions: "
        + json.dumps(result.get("profile_distribution") or {}, sort_keys=True)
    )
    sample_counts = {
        pid: {
            "eligible": (by_profile.get(pid) or {}).get("eligible_attempts"),
            "verified_pass": (by_profile.get(pid) or {}).get("verified_passes"),
            "verified_fail": (by_profile.get(pid) or {}).get("verified_failures"),
        }
        for pid in sorted(by_profile.keys())
    }
    print("per-profile sample counts: " + json.dumps(sample_counts, sort_keys=True))
    print(
        "positive readiness states: "
        + json.dumps(
            {
                str(r.get("profile_id")): r.get("positive_authority_state")
                for r in profile_results
            },
            sort_keys=True,
        )
    )
    print(
        "negative readiness states: "
        + json.dumps(
            {
                str(r.get("profile_id")): r.get("negative_authority_state")
                for r in profile_results
            },
            sort_keys=True,
        )
    )
    blocking = {
        str(r.get("profile_id")): r.get("blocking_reasons") for r in profile_results
    }
    print("blocking reasons: " + json.dumps(blocking, sort_keys=True))
    print(f"false verified-pass count: {metrics.get('false_verified_pass_count')}")
    print(f"false verified-fail count: {metrics.get('false_verified_fail_count')}")
    print(f"terminal decision: {result.get('terminal_decision')}")
    print(f"invariant_mismatches: {json.dumps(result.get('invariant_mismatches') or [])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
