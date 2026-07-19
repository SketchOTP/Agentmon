#!/usr/bin/env python3
"""CLI for contract enforcement comparison (D-098S)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.config import load_app_config  # noqa: E402
from app.db.sqlite import bootstrap_sqlite  # noqa: E402
from app.remediation.contract_enforcement_comparison_suite import SUITE_ID, SUITE_VERSION  # noqa: E402
from app.services.contract_enforcement_comparison_service import (  # noqa: E402
    ContractEnforcementComparisonService,
    select_comparison_models,
)
from app.services.main_agent_contract_enforcement_service import select_enforcement_mode  # noqa: E402
from app.services.main_agent_response_contract_service import (  # noqa: E402
    compile_provider_native_envelope_schema,
)
from app.services.provider_contract_capability_service import (  # noqa: E402
    ProviderContractCapabilityService,
)
from app.services.provider_service import ProviderService  # noqa: E402
from app.services.routerbot_runtime_service import RouterBotRuntimeService  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--request-id", required=True)
    parser.add_argument("--suite", default=SUITE_ID)
    parser.add_argument("--version", default=SUITE_VERSION)
    parser.add_argument("--data-dir", type=Path, default=REPO_ROOT / "backend" / "data")
    parser.add_argument("--config", type=Path, default=REPO_ROOT / "config.yaml")
    args = parser.parse_args()

    settings = load_app_config(args.config if args.config.is_file() else None)
    settings.data_dir = args.data_dir
    settings.ensure_data_dir()
    print(f"resolved AgentMon database: {settings.sqlite_path}")

    routerbot = RouterBotRuntimeService(settings.routerbot)
    runtime = routerbot.discover_runtime()
    print(f"RouterBot endpoint: {runtime.get('base_url')}")

    sqlite, _audit = bootstrap_sqlite(settings.sqlite_path)
    providers = ProviderService(sqlite)
    if hasattr(providers, "ensure_default_providers"):
        providers.ensure_default_providers()

    failure_path = REPO_ROOT / ".architect" / "d098_d097_failure_distribution.json"
    failure_dist = json.loads(failure_path.read_text(encoding="utf-8")) if failure_path.is_file() else {}
    models = select_comparison_models(failure_dist)
    print(f"selected models: {', '.join(m['route'] for m in models)}")

    capability_svc = ProviderContractCapabilityService(sqlite, routerbot)
    # Prefer first selected model (baseline) for CLI capability summary; comparison probes all.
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
    print(f"capability probe count: {len(caps)}")
    print(f"models: {', '.join(m['route'] for m in models)}")
    print(f"capability modes ({summary_route}): treatment={enforcement.mode}")
    print(f"schema fingerprint: {schema.fingerprint}")
    print(f"comparison matrix: control=prompt_validate treatment=<per-model> tasks=12 arms=2")

    service = ContractEnforcementComparisonService(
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
    auth = result.get("authorization") or {}
    auth_id = result.get("authorization_id") or auth.get("authorization_id")
    if auth_id:
        print(f"authorization ID: {auth_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
