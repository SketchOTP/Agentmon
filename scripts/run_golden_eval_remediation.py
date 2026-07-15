#!/usr/bin/env python3
"""CLI for governed Golden Eval remediation campaigns (D-093).

Calls the same GoldenEvalRemediationCampaignService as
POST /api/agent/golden-eval-remediation-campaigns.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.config import load_app_config  # noqa: E402
from app.db.sqlite import bootstrap_sqlite  # noqa: E402
from app.remediation.policy import get_remediation_policy  # noqa: E402
from app.services.agent_loop_service import AgentLoopService  # noqa: E402
from app.services.golden_eval_execution_service import GoldenEvalExecutionService  # noqa: E402
from app.services.golden_eval_remediation_campaign_service import (  # noqa: E402
    GoldenEvalRemediationCampaignService,
    default_async_battle_executor,
)
from app.services.provider_service import ProviderService  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-run", required=True, help="authoritative golden_eval_runs.id")
    parser.add_argument("--request-id", required=True, help="campaign_request_id")
    parser.add_argument(
        "--auto-rerun",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="trigger governed GE rerun when campaign is eligible",
    )
    parser.add_argument(
        "--rerun-request-id",
        default="d093-remediation-rerun-1",
        help="execution_request_id for remediation GE rerun",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=REPO_ROOT / "config.yaml",
        help="path to config.yaml",
    )
    parser.add_argument(
        "--policy",
        default="ge-remediation-v1",
        help="remediation policy version (ge-remediation-v1 or adaptive-remediation-v1)",
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=REPO_ROOT / "backend" / "data",
        help="AgentMon data directory containing agentmon.sqlite",
    )
    args = parser.parse_args()

    settings = load_app_config(args.config if args.config.is_file() else None)
    settings.data_dir = args.data_dir
    settings.ensure_data_dir()
    print(f"resolved database: {settings.sqlite_path}")
    sqlite, _audit = bootstrap_sqlite(settings.sqlite_path)
    providers = ProviderService(sqlite)
    if hasattr(providers, "ensure_default_providers"):
        providers.ensure_default_providers()

    from app.db.kuzudb import bootstrap_kuzu  # noqa: E402

    _kuzu_db, kuzu_conn, _kuzu_summary = bootstrap_kuzu(settings.kuzu_path)

    ge_service = GoldenEvalExecutionService(sqlite, providers, config=settings)
    campaign_service = GoldenEvalRemediationCampaignService(
        sqlite,
        config=settings,
        golden_eval_execution=ge_service,
        policy=get_remediation_policy(args.policy),
    )

    agent_loop = AgentLoopService(sqlite, kuzu_conn, providers, config=settings)
    battle_executor = default_async_battle_executor(agent_loop, campaign_service)

    async def _run() -> dict:
        return await campaign_service.execute_campaign(
            source_run_id=args.source_run,
            campaign_request_id=args.request_id,
            battle_executor=battle_executor,
            auto_rerun=args.auto_rerun,
            rerun_request_id=args.rerun_request_id,
        )

    result = asyncio.run(_run())
    print(json.dumps(result, indent=2, default=str))
    if str(result.get("governance_decision", "")).startswith("blocked_"):
        return 2
    if result.get("status") in {"blocked", "failed"}:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
