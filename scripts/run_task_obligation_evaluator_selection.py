#!/usr/bin/env python3
"""Run D-111 Task Obligation Evaluator selection against frozen screen + challenge + holdout."""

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
from app.hybrid_task_evaluator.deterministic_gate import DETERMINISTIC_GATE_VERSION  # noqa: E402
from app.services.routerbot_runtime_service import RouterBotRuntimeService  # noqa: E402
from app.services.task_obligation_adjudication_service import (  # noqa: E402
    TaskObligationAdjudicationService,
)
from app.task_obligation_adjudication.aggregation import (  # noqa: E402
    AGGREGATION_POLICY_VERSION,
    ARCHITECTURE_VERSION,
)
from app.task_obligation_adjudication.atomic_judgment import (  # noqa: E402
    ATOMIC_PARSER_VERSION,
    ATOMIC_PROMPT_VERSION,
)
from app.task_obligation_adjudication.obligation_compiler import COMPILER_VERSION  # noqa: E402
from app.task_obligation_adjudication.policy import DEFAULT_INCUMBENT_TA_IDENTITY  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="D-111 Task Obligation Evaluator selection")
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
    print(f"obligation compiler version: {COMPILER_VERSION}")
    print(f"atomic protocol version: {ATOMIC_PROMPT_VERSION}+{ATOMIC_PARSER_VERSION}")
    print(f"deterministic gate version: {DETERMINISTIC_GATE_VERSION}")
    print(f"aggregation policy version: {AGGREGATION_POLICY_VERSION}")
    print(f"architecture version: {ARCHITECTURE_VERSION}")
    print(f"screen: {args.screen}@{args.screen_version}")
    print(f"challenge: {args.challenge}@{args.challenge_version}")
    print(f"holdout: {args.holdout}@{args.holdout_version}")

    config = load_app_config()
    sqlite, _audit = bootstrap_sqlite(db_path)
    sqlite.row_factory = sqlite3.Row
    routerbot = RouterBotRuntimeService(config.routerbot)
    service = TaskObligationAdjudicationService(sqlite, routerbot=routerbot)

    endpoint = getattr(routerbot, "base_url", None) or getattr(
        getattr(config, "routerbot", None), "base_url", "unknown"
    )
    print("RouterBot endpoint:", endpoint)

    result = service.run_selection(request_id=args.request_id)

    print("D-110 semantic failure diagnosis:")
    print(json.dumps(result.get("d110_diagnosis") or {}, indent=2, default=str)[:2000])
    print("atomic fixture result:", (result.get("atomic_fixture_status") or {}).get("passed"))
    print("compiler fixture result:", (result.get("compiler_fixture_status") or {}).get("passed"))
    print("candidate identities:")
    for cand in result.get("semantic_candidates") or result.get("obligation_candidates") or []:
        print(
            f"  {cand.get('candidate_id')}: "
            f"{cand.get('requested_route_or_model')}/{cand.get('resolved_provider')} "
            f"variant={cand.get('obligation_variant')}"
        )
    print("screen fingerprint:", result.get("screen_fingerprint"))
    print("challenge fingerprint:", result.get("challenge_fingerprint"))
    print("holdout fingerprint:", result.get("holdout_fingerprint"))
    print("screen metrics:", json.dumps(result.get("screen_metrics") or {}, default=str)[:1500])
    print("challenge metrics:", json.dumps(result.get("challenge_metrics") or {}, default=str)[:1500])
    print("selected evaluator:", json.dumps(result.get("selected_candidate") or {}, default=str))
    print("incumbent Truth Auditor:", json.dumps(result.get("incumbent_ta") or DEFAULT_INCUMBENT_TA_IDENTITY, default=str))
    print("authorization ID:", result.get("authorization_id"))
    print("claim ID:", result.get("claim_id"))
    print("pair holdout TE metrics:", json.dumps(result.get("te_holdout_metrics") or {}, default=str)[:800])
    print("pair holdout TA metrics:", json.dumps(result.get("ta_holdout_metrics") or {}, default=str)[:800])
    print("terminal decision:", result.get("terminal_decision"))
    print("authorization terminal state:", (result.get("evidence") or {}).get("authorization_state") or (
        "consumed" if result.get("holdout_run_id") else ("claimed" if result.get("claim_id") else ("created" if result.get("authorization_id") else "none"))
    ))
    print("promotion status:", result.get("promotion_status"))
    print("main_agent_calls:", result.get("main_agent_calls"))
    print("evaluator_calls:", result.get("evaluator_calls"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
