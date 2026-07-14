#!/usr/bin/env python3
"""CLI for governed Golden Eval execution (D-091).

Calls the same GoldenEvalExecutionService as POST /api/agent/golden-eval-runs.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.config import load_app_config  # noqa: E402
from app.db.sqlite import bootstrap_sqlite  # noqa: E402
from app.services.golden_eval_execution_service import GoldenEvalExecutionService  # noqa: E402
from app.services.provider_service import ProviderService  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", required=True, help="suite_id (e.g. core-specialist)")
    parser.add_argument("--version", required=True, help="suite_version (e.g. 1)")
    parser.add_argument("--request-id", required=True, help="execution_request_id")
    parser.add_argument(
        "--reason",
        default="evolution evidence bootstrap",
        help="request_reason audit string",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=REPO_ROOT / "config.yaml",
        help="path to config.yaml",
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
    sqlite, _audit = bootstrap_sqlite(settings.sqlite_path)
    providers = ProviderService(sqlite)
    if hasattr(providers, "ensure_default_providers"):
        providers.ensure_default_providers()
    service = GoldenEvalExecutionService(sqlite, providers, config=settings)
    result = service.execute(
        suite_id=args.suite,
        suite_version=args.version,
        execution_request_id=args.request_id,
        request_reason=args.reason,
        requested_by="cli",
    )
    print(json.dumps(result, indent=2, default=str))
    if result.get("governance_decision", "").startswith("blocked_"):
        return 2
    if result.get("run_status") in {"failed", "incomplete", "blocked", "invalid"}:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
