#!/usr/bin/env python3
"""Run D-117 exact-response limited production authority."""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import load_app_config  # noqa: E402
from app.db.sqlite import bootstrap_sqlite  # noqa: E402
from app.exact_response_limited_production.models import (  # noqa: E402
    ARCHITECTURE_VERSION,
    PROBE_COHORT_ID,
    MAXIMUM_DURATION_DAYS,
    MAXIMUM_TASKS,
    NOTICE,
    PRODUCT_NOTICE,
    PROFILE_ID,
    RESPONSE_NOTICE,
    raw_fingerprint,
)
from app.services.exact_response_limited_production_service import (  # noqa: E402
    ExactResponseLimitedProductionService,
)
from app.services.routerbot_runtime_service import RouterBotRuntimeService  # noqa: E402


def _build_main_agent_fn(routerbot: RouterBotRuntimeService, model: str):
    def main_agent_fn(prompt: str, attempt: dict[str, Any]) -> dict[str, Any]:
        messages = [
            {
                "role": "system",
                "content": (
                    "You are the Main Agent. Follow the task response contract exactly. "
                    "Do not add evaluator metadata, explanations, or extra prose unless asked."
                ),
            },
            {"role": "user", "content": str(prompt)},
        ]
        chat = routerbot.chat_completion(
            model=model,
            messages=messages,
            max_tokens=256,
            temperature=0.0,
            top_p=1.0,
            allow_fallback=False,
        )
        content = str(chat.content or "")
        return {
            "content": content,
            "request_id": str(chat.request_id or ""),
            "raw_fingerprint": str(chat.raw_fingerprint or raw_fingerprint(content)[:32]),
            "resolved_model": chat.resolved_model,
            "resolved_provider": chat.resolved_provider,
        }

    return main_agent_fn


def main() -> int:
    parser = argparse.ArgumentParser(description="D-117 exact response authority canary")
    parser.add_argument("--request-id", required=True)
    parser.add_argument(
        "--cohort",
        default=PROBE_COHORT_ID,
        help=f"Cohort id (expected {PROBE_COHORT_ID})",
    )
    parser.add_argument("--version", type=int, default=1)
    parser.add_argument("--maximum-tasks", type=int, default=MAXIMUM_TASKS)
    parser.add_argument("--maximum-duration-days", type=int, default=MAXIMUM_DURATION_DAYS)
    parser.add_argument("--minimum-completion-sample", type=int, default=60)
    parser.add_argument("--data-dir", default="backend/data")
    parser.add_argument("--db-name", default="agentmon.sqlite")
    parser.add_argument("--config", type=Path, default=ROOT / "config.yaml")
    parser.add_argument(
        "--stub-main-agent",
        action="store_true",
        help="Use deterministic stub Main Agent (tests only; not for live acceptance)",
    )
    parser.add_argument("--model", default="", help="RouterBot route/model override")
    args = parser.parse_args()

    if args.cohort not in {PROBE_COHORT_ID, "exact-response-limited-production-activation-probe"}:
        print(f"ERROR: unexpected cohort {args.cohort}", file=sys.stderr)
        return 1
    if args.maximum_tasks != MAXIMUM_TASKS:
        print(
            f"WARNING: maximum_tasks={args.maximum_tasks} differs from bound {MAXIMUM_TASKS}",
            file=sys.stderr,
        )

    data_dir = Path(args.data_dir)
    db_path = data_dir / args.db_name
    if not db_path.exists():
        print(f"ERROR: database not found: {db_path}", file=sys.stderr)
        return 1

    print(f"resolved SQLite path: {db_path}")
    print(f"architecture_version: {ARCHITECTURE_VERSION}")
    print(f"profile: {PROFILE_ID}")
    print(f"notice: {NOTICE}")
    print(f"product_notice: {PRODUCT_NOTICE}")
    print(f"response_notice: {RESPONSE_NOTICE}")
    print(f"request_id: {args.request_id}")
    print(f"cohort: {args.cohort}")
    print(f"cohort_version: {args.version}")
    print(f"maximum_tasks: {args.maximum_tasks}")
    print(f"maximum_duration_days: {args.maximum_duration_days}")

    sqlite, _audit = bootstrap_sqlite(db_path)
    sqlite.row_factory = sqlite3.Row
    service = ExactResponseLimitedProductionService(sqlite)

    main_agent_fn = None
    if not args.stub_main_agent:
        settings = load_app_config(args.config if args.config.is_file() else None)
        routerbot = RouterBotRuntimeService(settings.routerbot)
        runtime = routerbot.discover_runtime()
        print(f"RouterBot endpoint: {runtime.get('base_url')}")
        print(f"RouterBot health: {runtime.get('health_status')}")
        if runtime.get("health_status") != "healthy":
            print("ERROR: RouterBot unhealthy; aborting live Main Agent path", file=sys.stderr)
            return 1
        model = args.model or str(settings.routerbot.baseline_route or "review")
        print(f"Main Agent route: {model}")
        main_agent_fn = _build_main_agent_fn(routerbot, model)
    else:
        print("Main Agent path: deterministic stub (--stub-main-agent)")

    created = service.create_and_activate_deployment(
        request_id=args.request_id,
        version=args.version,
    )
    print(f"D-114 readiness ID: {created.get('preflight', {}).get('readiness_id') or created.get('readiness_id')}")
    print(f"D-115 trial ID: {created.get('preflight', {}).get('trial_id') or created.get('trial_id')}")
    print(
        f"D-115 production candidate ID: "
        f"{created.get('preflight', {}).get('production_candidate_id') or created.get('production_candidate_id')}"
    )
    print(f"deployment ID: {created.get('deployment_id')}")
    print(f"deployment status: {created.get('status')}")
    print(f"kill switch: {created.get('kill_switch_status')}")
    print(f"authorization ID: {created.get('authorization_id')}")
    print(f"claim ID: {created.get('claim_id')}")

    if created.get("status") != "active":
        print(f"preflight decision: {created.get('preflight', {}).get('decision')}")
        print(f"terminal decision: {created.get('terminal_decision')}")
        return 1

    result = service.run_activation_proof(
        deployment_id=str(created.get("deployment_id") or ""),
        version=args.version,
        main_agent_fn=main_agent_fn,
    )

    metrics = dict(result.get("metrics") or {})
    print(f"tasks completed: {metrics.get('total_attempts')}")
    print(f"verified pass/fail: {metrics.get('verified_pass_count')}/{metrics.get('verified_fail_count')}")
    print(f"main agent calls: {metrics.get('main_agent_call_count')}")
    print(f"legacy TE calls: {metrics.get('legacy_te_call_count')}")
    print(f"truth auditor calls: {metrics.get('truth_auditor_call_count')}")
    print(
        "legacy comparison metrics: "
        + json.dumps(
            {
                "agree": metrics.get("authority_legacy_agreement_count"),
                "disagree": metrics.get("authority_legacy_disagreement_count"),
                "unresolved": metrics.get("unresolved_disagreement_count"),
            },
            sort_keys=True,
        )
    )
    print(f"provenance integrity rate: {metrics.get('provenance_integrity_rate')}")
    print(f"truth blocked: {metrics.get('truth_blocked_count')}")
    print(
        "false pass/fail counts: "
        + json.dumps(
            {
                "false_pass": metrics.get("false_authoritative_pass_count"),
                "false_fail": metrics.get("false_authoritative_fail_count"),
            },
            sort_keys=True,
        )
    )
    print(
        "product invariant changes: "
        + json.dumps(result.get("invariant_mismatches") or [], sort_keys=True)
    )
    print(f"kill switch status: {result.get('kill_switch_status')}")
    print(f"terminal decision: {result.get('terminal_decision')}")
    print(f"deployment status: {result.get('status')}")
    candidate = result.get("candidate") or {}
    print(
        "deployment candidate: "
        + json.dumps(
            {
                "candidate_id": candidate.get("candidate_id"),
                "candidate_status": candidate.get("candidate_status"),
                "authority_status": candidate.get("authority_status"),
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
