#!/usr/bin/env python3
"""Run D-115 exact-response-contract isolated authority trial."""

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
from app.exact_response_authority_trial.models import (  # noqa: E402
    ARCHITECTURE_VERSION,
    COHORT_ID,
    NOTICE,
    PRODUCT_NOTICE,
    PROFILE_ID,
    raw_fingerprint,
)
from app.services.exact_response_authority_trial_service import (  # noqa: E402
    ExactResponseAuthorityTrialService,
)
from app.services.routerbot_runtime_service import RouterBotRuntimeService  # noqa: E402


def _build_main_agent_fn(routerbot: RouterBotRuntimeService, model: str):
    def main_agent_fn(prompt: str, attempt: dict[str, Any]) -> dict[str, Any]:
        # Canonical context: task-authoritative prompt only (no rewriting).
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
    parser = argparse.ArgumentParser(description="D-115 exact response authority trial")
    parser.add_argument("--request-id", required=True)
    parser.add_argument(
        "--suite",
        default=COHORT_ID,
        help=f"Cohort suite id (expected {COHORT_ID})",
    )
    parser.add_argument("--version", type=int, default=1)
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

    if args.suite not in {COHORT_ID, "exact-response-contract-authority-trial"}:
        print(f"ERROR: unexpected suite {args.suite}", file=sys.stderr)
        return 1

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
    print(f"request_id: {args.request_id}")
    print(f"suite: {args.suite}")
    print(f"cohort_version: {args.version}")

    sqlite, _audit = bootstrap_sqlite(db_path)
    sqlite.row_factory = sqlite3.Row
    service = ExactResponseAuthorityTrialService(sqlite)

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

    result = service.run_trial(
        request_id=args.request_id,
        version=args.version,
        main_agent_fn=main_agent_fn,
    )

    metrics = dict(result.get("metrics") or {})
    print(f"D-114 readiness ID: {result.get('readiness_id')}")
    print(f"profile and version: {result.get('profile')}@{result.get('profile_version')}")
    print(f"cohort fingerprint: {result.get('cohort_fingerprint')}")
    print(f"authorization ID: {result.get('authorization_id')}")
    print(f"authorization claim ID: {result.get('claim_id')}")
    print(f"authorization terminal status: {result.get('authorization_status')}")
    print(f"forward Main Agent call count: {metrics.get('main_agent_call_count')}")
    print(
        "control counts: "
        + json.dumps(
            {
                "positive": metrics.get("positive_control_count"),
                "negative": metrics.get("negative_control_count"),
                "positive_correct": metrics.get("positive_controls_correct"),
                "negative_correct": metrics.get("negative_controls_correct"),
            },
            sort_keys=True,
        )
    )
    print(
        "trial-authoritative outcomes: "
        + json.dumps(
            {
                "pass": metrics.get("trial_authoritative_pass_count"),
                "fail": metrics.get("trial_authoritative_fail_count"),
                "unverified": metrics.get("trial_unverified_count"),
                "invalid_evidence": metrics.get("trial_invalid_evidence_count"),
                "blocked": metrics.get("trial_blocked_count"),
            },
            sort_keys=True,
        )
    )
    print(
        "legacy comparison metrics: "
        + json.dumps(
            {
                "agree": metrics.get("authority_legacy_agreement_count"),
                "disagree": metrics.get("authority_legacy_disagreement_count"),
                "auth_fail_legacy_pass": metrics.get("authority_fail_legacy_pass_count"),
                "auth_pass_legacy_fail": metrics.get("authority_pass_legacy_fail_count"),
                "legacy_untrusted": metrics.get("legacy_untrusted_count"),
            },
            sort_keys=True,
        )
    )
    print(f"truth conflicts: {metrics.get('authority_pass_truth_blocked')}")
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
        + json.dumps(result.get("invariant_violations") or [], sort_keys=True)
    )
    print(f"terminal decision: {result.get('terminal_decision')}")
    print(f"trial status: {result.get('status')}")
    print(f"production authority: {result.get('production_authority')}")
    candidate = result.get("candidate") or {}
    print(
        "candidate: "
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
