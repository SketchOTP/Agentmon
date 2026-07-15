#!/usr/bin/env python3
"""CLI for RouterBot frontier capability comparison (D-097S)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.config import load_app_config  # noqa: E402
from app.db.sqlite import bootstrap_sqlite  # noqa: E402
from app.services.provider_service import ProviderService  # noqa: E402
from app.services.routerbot_capability_comparison_service import (  # noqa: E402
    RouterBotCapabilityComparisonService,
)
from app.services.routerbot_runtime_service import RouterBotRuntimeService  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--request-id", required=True)
    parser.add_argument("--suite", default="routerbot-remediation-comparison")
    parser.add_argument("--version", default="1")
    parser.add_argument("--data-dir", type=Path, default=REPO_ROOT / "backend" / "data")
    parser.add_argument("--config", type=Path, default=REPO_ROOT / "config.yaml")
    parser.add_argument("--no-confirmation", action="store_true")
    args = parser.parse_args()

    settings = load_app_config(args.config if args.config.is_file() else None)
    settings.data_dir = args.data_dir
    settings.ensure_data_dir()
    print(f"resolved AgentMon database: {settings.sqlite_path}")

    routerbot = RouterBotRuntimeService(settings.routerbot)
    runtime = routerbot.discover_runtime()
    print(f"RouterBot endpoint: {runtime.get('base_url')}")
    print(f"available routes: {', '.join(runtime.get('configured_route_names') or [])}")

    sqlite, _audit = bootstrap_sqlite(settings.sqlite_path)
    providers = ProviderService(sqlite)
    if hasattr(providers, "ensure_default_providers"):
        providers.ensure_default_providers()

    baseline_svc = RouterBotCapabilityComparisonService(sqlite, providers, settings)
    baseline = baseline_svc.resolve_d096v_baseline()
    print(f"baseline model: {baseline.get('routerbot_baseline_route')}")

    candidates = routerbot.enumerate_candidates()
    print(f"eligible candidates: {len(candidates)}")
    for cand in candidates:
        print(f"  - {cand['route']}")

    kuzu_conn = None
    try:
        from app.db.kuzudb import bootstrap_kuzu  # noqa: E402

        _db, kuzu_conn, _summary = bootstrap_kuzu(settings.kuzu_path)
    except Exception:
        kuzu_conn = None

    service = RouterBotCapabilityComparisonService(sqlite, providers, settings, kuzu_conn=kuzu_conn)
    try:
        result = service.execute_comparison(
            request_id=args.request_id,
            suite_id=args.suite,
            suite_version=args.version,
            run_confirmation=not args.no_confirmation,
        )
    except Exception as exc:
        print(f"comparison failed: {exc}", file=sys.stderr)
        return 1

    print(f"comparison ID: {result.get('comparison_id')}")
    print(f"terminal decision: {result.get('decision')}")
    selected = result.get("selected_candidate")
    if selected:
        print(f"selected candidate: {selected.get('route')}")
    print(f"estimated total cost: {result.get('estimated_total_cost')}")

    architect_path = REPO_ROOT / ".architect" / "d097_routerbot_runtime.json"
    architect_path.parent.mkdir(parents=True, exist_ok=True)
    architect_path.write_text(json.dumps(runtime, indent=2) + "\n", encoding="utf-8")

    return 0 if result.get("decision") else 1


if __name__ == "__main__":
    raise SystemExit(main())
