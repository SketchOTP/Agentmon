#!/usr/bin/env python3
"""CLI for transport adaptation comparison (D-099T)."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.config import load_app_config  # noqa: E402
from app.db.sqlite import bootstrap_sqlite  # noqa: E402
from app.remediation.transport_adaptation_comparison_suite import SUITE_ID, SUITE_VERSION  # noqa: E402
from app.services.main_agent_contract_enforcement_service import select_enforcement_mode  # noqa: E402
from app.services.main_agent_response_contract_service import (  # noqa: E402
    compile_provider_native_envelope_schema,
)
from app.services.main_agent_transport_adapter_service import ADAPTER_VERSION  # noqa: E402
from app.services.provider_contract_capability_service import (  # noqa: E402
    ProviderContractCapabilityService,
)
from app.services.provider_service import ProviderService  # noqa: E402
from app.services.routerbot_runtime_service import RouterBotRuntimeService  # noqa: E402
from app.services.transport_adaptation_comparison_service import (  # noqa: E402
    TransportAdaptationComparisonService,
    select_transport_comparison_models,
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--request-id", required=True)
    parser.add_argument("--suite", default=SUITE_ID)
    parser.add_argument("--version", default=SUITE_VERSION)
    parser.add_argument("--data-dir", type=Path, default=REPO_ROOT / "backend" / "data")
    parser.add_argument("--config", type=Path, default=REPO_ROOT / "config.yaml")
    parser.add_argument("--skip-backup", action="store_true")
    args = parser.parse_args()

    settings = load_app_config(args.config if args.config.is_file() else None)
    settings.data_dir = args.data_dir
    settings.ensure_data_dir()
    db_path = settings.sqlite_path
    print(f"resolved SQLite path: {db_path}")

    if db_path.is_file() and not args.skip_backup:
        backup = db_path.with_suffix(".sqlite.bak-d099")
        shutil.copy2(db_path, backup)
        print(f"online backup: {backup}")

    routerbot = RouterBotRuntimeService(settings.routerbot)
    runtime = routerbot.discover_runtime()
    print(f"RouterBot endpoint: {runtime.get('base_url')}")

    sqlite, _audit = bootstrap_sqlite(db_path)
    providers = ProviderService(sqlite)
    if hasattr(providers, "ensure_default_providers"):
        providers.ensure_default_providers()

    failure_path = REPO_ROOT / ".architect" / "d098_d097_failure_distribution.json"
    failure_dist = json.loads(failure_path.read_text(encoding="utf-8")) if failure_path.is_file() else {}
    models = select_transport_comparison_models(sqlite, failure_dist=failure_dist)
    print(f"models: {', '.join(f'{m['route']}({m['role']})' for m in models)}")

    capability_svc = ProviderContractCapabilityService(sqlite, routerbot)
    summary_route = models[0]["route"] if models else settings.routerbot.baseline_route
    caps = capability_svc.list_capabilities(route=summary_route) or capability_svc.probe_route(
        route=summary_route
    )
    sample_contract = {
        "expected_output_mode": "json",
        "required_fields": ["answer"],
        "optional_fields": [],
        "forbidden_fields": ["score"],
    }
    schema = compile_provider_native_envelope_schema(sample_contract)
    enforcement = select_enforcement_mode(
        capabilities=caps,
        schema_fingerprint=schema.fingerprint,
    )
    print(f"adapter version: {ADAPTER_VERSION}")
    print(f"three comparison arms: control, native, adapted")
    print(f"native enforcement mode ({summary_route}): {enforcement.mode}")
    print(f"task count: 12")
    print(f"estimated cost: pending execution")

    service = TransportAdaptationComparisonService(
        sqlite,
        settings,
        provider_service=providers,
    )
    try:
        result = service.execute_comparison(
            request_id=args.request_id,
            suite_id=args.suite,
            suite_version=args.version,
        )
    except Exception as exc:
        print(f"comparison failed: {exc}", file=sys.stderr)
        return 1

    print(f"comparison ID: {result.get('comparison_id')}")
    print(f"terminal decision: {result.get('decision')}")
    print(f"estimated total cost: {result.get('estimated_total_cost')}")
    auth_id = result.get("authorization_id") or (result.get("authorization") or {}).get(
        "authorization_id"
    )
    if auth_id:
        print(f"authorization ID: {auth_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
