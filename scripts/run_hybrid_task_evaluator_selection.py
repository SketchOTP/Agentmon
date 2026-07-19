#!/usr/bin/env python3
"""Run D-110 Hybrid Task Evaluator selection against frozen screen + challenge + holdout."""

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
from app.hybrid_task_evaluator.aggregation import (  # noqa: E402
    AGGREGATION_POLICY_VERSION,
    HYBRID_ARCHITECTURE_VERSION,
)
from app.hybrid_task_evaluator.deterministic_gate import DETERMINISTIC_GATE_VERSION  # noqa: E402
from app.hybrid_task_evaluator.policy import DEFAULT_INCUMBENT_TA_IDENTITY  # noqa: E402
from app.services.hybrid_task_evaluator_service import HybridTaskEvaluatorService  # noqa: E402
from app.services.routerbot_runtime_service import RouterBotRuntimeService  # noqa: E402
from app.task_evaluator_reselection.screen_corpus import (  # noqa: E402
    SCREEN_ID,
    SCREEN_VERSION,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="D-110 Hybrid Task Evaluator selection")
    parser.add_argument("--request-id", required=True)
    parser.add_argument("--screen", default="task-evaluator-candidate-screen")
    parser.add_argument("--screen-version", default="1")
    parser.add_argument("--challenge", default="evaluator-transfer-challenge")
    parser.add_argument("--challenge-version", default="1")
    parser.add_argument("--holdout", default="evaluator-transfer-holdout")
    parser.add_argument("--holdout-version", default="1")
    parser.add_argument("--data-dir", default="backend/data")
    parser.add_argument("--db-name", default="agentmon.sqlite")
    args = parser.parse_args()

    data_dir = Path(args.data_dir)
    db_path = data_dir / args.db_name
    if not db_path.exists():
        print(f"ERROR: database not found: {db_path}", file=sys.stderr)
        return 1

    print(f"resolved SQLite path: {db_path}")
    print(f"deterministic gate version: {DETERMINISTIC_GATE_VERSION}")
    print(f"aggregation policy version: {AGGREGATION_POLICY_VERSION}")
    print(f"hybrid architecture version: {HYBRID_ARCHITECTURE_VERSION}")
    print(f"screen: {args.screen}@{args.screen_version}")
    print(f"challenge: {args.challenge}@{args.challenge_version}")
    print(f"holdout: {args.holdout}@{args.holdout_version}")

    config = load_app_config()
    sqlite, _audit = bootstrap_sqlite(db_path)
    sqlite.row_factory = sqlite3.Row
    routerbot = RouterBotRuntimeService(config.routerbot)
    service = HybridTaskEvaluatorService(sqlite, routerbot=routerbot)

    endpoint = getattr(routerbot, "base_url", None) or getattr(
        getattr(config, "routerbot", None), "base_url", "unknown"
    )
    print("RouterBot endpoint:", endpoint)

    result = service.run_selection(request_id=args.request_id)

    print("semantic candidate identities:")
    for cand in result.get("semantic_candidates") or []:
        print(
            f"  {cand.get('candidate_id')}: "
            f"{cand.get('requested_route_or_model')}/{cand.get('resolved_provider')} "
            f"variant={cand.get('hybrid_variant')}"
        )
    print("screen fingerprint:", result.get("screen_fingerprint"))
    print("challenge fingerprint:", result.get("challenge_fingerprint"))
    print("holdout fingerprint:", result.get("holdout_fingerprint"))

    det_fix = result.get("deterministic_fixture_status") or {}
    all_passed = det_fix.get("_all_passed") or {}
    print(
        "deterministic fixture status:",
        json.dumps(
            {
                "ok": all_passed.get("ok"),
                "passed_count": all_passed.get("passed_count"),
                "fixture_count": all_passed.get("fixture_count"),
            },
            indent=2,
        ),
    )
    print("screen metrics:")
    print(json.dumps(result.get("screen_metrics") or {}, indent=2))
    print("challenge metrics:")
    print(json.dumps(result.get("challenge_metrics") or {}, indent=2))

    selected = result.get("selected_candidate") or {}
    print(
        "selected hybrid evaluator:",
        selected.get("candidate_id"),
        f"({selected.get('requested_route_or_model')}/{selected.get('resolved_provider')})",
    )
    incumbent = result.get("incumbent_ta") or DEFAULT_INCUMBENT_TA_IDENTITY
    print(
        "incumbent TA:",
        incumbent.get("candidate_id"),
        f"({incumbent.get('requested_route_or_model')}/{incumbent.get('resolved_provider')})",
    )
    print("authorization ID:", result.get("authorization_id"))
    print("claim ID:", result.get("claim_id"))
    if result.get("holdout_run_id"):
        print("TE holdout metrics:")
        print(json.dumps(result.get("te_holdout_metrics") or {}, indent=2))
        print("TA holdout metrics:")
        print(json.dumps(result.get("ta_holdout_metrics") or {}, indent=2))
    print("terminal decision:", result.get("terminal_decision"))
    print("selection decision:", result.get("selection_decision"))
    print("pair status:", result.get("pair_status"))
    print("promotion status:", result.get("promotion_status"))
    auth_state = "consumed" if result.get("holdout_run_id") else (
        "claimed" if result.get("claim_id") else "none"
    )
    print("authorization terminal state:", auth_state)
    print("selection_id:", result.get("selection_id"))
    print("screen_id:", result.get("screen_id", SCREEN_ID))
    print("notice:", result.get("notice"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
