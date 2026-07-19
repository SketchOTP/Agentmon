#!/usr/bin/env python3
"""CLI for semantic framing comparison (D-100W/Z)."""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
from datetime import UTC, datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.config import load_app_config  # noqa: E402
from app.db.sqlite import bootstrap_sqlite  # noqa: E402
from app.remediation.semantic_framing_comparison_suite import SUITE_ID, SUITE_VERSION  # noqa: E402
from app.services.main_agent_semantic_framing_service import (  # noqa: E402
    category_profile_for_arm,
    list_registered_profiles,
)
from app.services.main_agent_transport_adapter_service import ADAPTER_VERSION  # noqa: E402
from app.services.provider_service import ProviderService  # noqa: E402
from app.services.routerbot_capability_comparison_service import (  # noqa: E402
    RouterBotCapabilityComparisonService,
)
from app.services.routerbot_runtime_service import RouterBotRuntimeService  # noqa: E402
from app.services.semantic_framing_comparison_service import (  # noqa: E402
    SemanticFramingComparisonService,
    deterministic_comparison_id,
    select_semantic_framing_fixed_model,
    write_fixed_model_selection,
)

ARCHITECT = REPO_ROOT / ".architect"
SAVEPOINTS = REPO_ROOT / "savepoints"
TASK_COUNT = 18
ARM_COUNT = 3


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _count(sqlite: sqlite3.Connection, table: str) -> int:
    try:
        row = sqlite.execute(f"SELECT COUNT(*) AS c FROM {table}").fetchone()
        return int(row["c"]) if row else 0
    except sqlite3.OperationalError:
        return 0


def backup_database(sqlite_path: Path, dest: Path) -> dict[str, object]:
    dest.parent.mkdir(parents=True, exist_ok=True)
    src = sqlite3.connect(str(sqlite_path))
    dst = sqlite3.connect(str(dest))
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    return {
        "source_path": str(sqlite_path),
        "backup_path": str(dest),
        "sha256": _sha256(dest),
        "timestamp": datetime.now(UTC).isoformat(),
    }


def snapshot_invariants(
    service: RouterBotCapabilityComparisonService,
    sqlite: sqlite3.Connection,
) -> dict[str, object]:
    config = service.snapshot_global_config()
    agent = sqlite.execute(
        "SELECT id, level, total_xp, evolution_stage FROM agents ORDER BY created_at ASC LIMIT 1"
    ).fetchone()
    return {
        "schema_version": "d100.pre_comparison_invariants.v1",
        "timestamp": datetime.now(UTC).isoformat(),
        "default_main_agent_provider": config.get("main_agent_provider"),
        "default_main_agent_model": config.get("main_agent_model"),
        "agent_level": int(agent["level"]) if agent else None,
        "agent_xp": int(agent["total_xp"]) if agent else None,
        "evolution_stage": str(agent["evolution_stage"]) if agent else None,
        "skill_count": _count(sqlite, "skills"),
        "unknown_count": _count(sqlite, "unknowns"),
        "failure_lesson_count": _count(sqlite, "failure_lessons"),
        "golden_eval_run_count": _count(sqlite, "golden_eval_runs"),
        "transport_comparison_count": _count(sqlite, "transport_adaptation_comparisons"),
        "config_fingerprint": config.get("fingerprint"),
    }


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

    routerbot = RouterBotRuntimeService(settings.routerbot)
    runtime = routerbot.discover_runtime()
    print(f"RouterBot endpoint: {runtime.get('base_url')}")

    if db_path.is_file() and not args.skip_backup:
        backup_meta = backup_database(
            db_path,
            SAVEPOINTS / "d100-before-semantic-framing.sqlite",
        )
        print(f"online backup: {backup_meta['backup_path']}")

    sqlite, _audit = bootstrap_sqlite(db_path)
    providers = ProviderService(sqlite)
    if hasattr(providers, "ensure_default_providers"):
        providers.ensure_default_providers()

    rb_compare = RouterBotCapabilityComparisonService(sqlite, providers, settings, routerbot=routerbot)
    fixed_model = select_semantic_framing_fixed_model(sqlite)
    selection_path = write_fixed_model_selection(fixed_model)
    print(f"fixed model: {fixed_model['route']} ({fixed_model.get('resolved_model')})")
    print(f"selection artifact: {selection_path}")

    arms = [
        ("generic", "generic-agentmon@1"),
        ("direct_answerer", "direct-answerer@1"),
        ("category_specialist", "taxonomy-dependent"),
    ]
    print("three framing arms:")
    for arm, profile in arms:
        print(f"  - {arm}: {profile}")
    sample_profiles = {
        "formatting": category_profile_for_arm("category_specialist", "formatting"),
        "simple_factual": category_profile_for_arm("category_specialist", "simple_factual"),
    }
    print(f"category specialist examples: {sample_profiles}")
    print(f"adapter version: {ADAPTER_VERSION}")
    print(f"task count: {TASK_COUNT}")
    print(f"estimated calls: {TASK_COUNT * ARM_COUNT}")

    comparison_id = deterministic_comparison_id(args.request_id, args.suite, args.version)
    preflight = {
        "schema_version": "d100.preflight.v1",
        "timestamp": datetime.now(UTC).isoformat(),
        "request_id": args.request_id,
        "suite_id": args.suite,
        "suite_version": args.version,
        "comparison_id": comparison_id,
        "routerbot_health": runtime.get("health_status"),
        "routerbot_endpoint": runtime.get("base_url"),
        "fixed_model": fixed_model,
        "task_count": TASK_COUNT,
        "arm_count": ARM_COUNT,
        "estimated_calls": TASK_COUNT * ARM_COUNT,
        "allow_fallback": False,
        "registered_profiles": list_registered_profiles(),
    }
    ARCHITECT.mkdir(parents=True, exist_ok=True)
    (ARCHITECT / "d100_preflight.json").write_text(
        json.dumps(preflight, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    invariants_before = snapshot_invariants(rb_compare, sqlite)
    (ARCHITECT / "d100_pre_comparison_invariants.json").write_text(
        json.dumps(invariants_before, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    service = SemanticFramingComparisonService(
        sqlite,
        settings,
        provider_service=providers,
        routerbot=routerbot,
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

    invariants_after = snapshot_invariants(rb_compare, sqlite)
    post_payload = {
        "schema_version": "d100.post_comparison_invariants.v1",
        "timestamp": datetime.now(UTC).isoformat(),
        "comparison_id": result.get("comparison_id"),
        "decision": result.get("decision"),
        "before": invariants_before,
        "after": invariants_after,
        "unchanged": {
            key: invariants_before.get(key) == invariants_after.get(key)
            for key in invariants_before
            if key not in {"timestamp", "schema_version"}
        },
    }
    (ARCHITECT / "d100_post_comparison_invariants.json").write_text(
        json.dumps(post_payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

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
