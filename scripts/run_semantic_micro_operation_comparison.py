#!/usr/bin/env python3
"""CLI for semantic micro-operation comparison (D-102)."""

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
from app.remediation.semantic_micro_operation_comparison_suite import (  # noqa: E402
    SUITE_ID,
    SUITE_VERSION,
    build_comparison_suite,
)
from app.services.main_agent_transport_adapter_service import ADAPTER_VERSION  # noqa: E402
from app.services.provider_service import ProviderService  # noqa: E402
from app.services.routerbot_capability_comparison_service import (  # noqa: E402
    RouterBotCapabilityComparisonService,
)
from app.services.routerbot_runtime_service import RouterBotRuntimeService  # noqa: E402
from app.services.semantic_answer_representation import PACKET_VERSION  # noqa: E402
from app.services.semantic_framing_comparison_service import (  # noqa: E402
    select_semantic_framing_fixed_model,
)
from app.services.semantic_micro_operation_service import (  # noqa: E402
    ARMS,
    FIXED_FRAMING_PROFILE,
    REQUIRED_FIXED_PROVIDER,
    REQUIRED_FIXED_ROUTE,
    STAGES,
    SemanticMicroOperationComparisonService,
    WORKFLOW_VERSION,
    deterministic_comparison_id,
)
from app.services.semantic_micro_operations import MICRO_RENDERER_VERSION  # noqa: E402

ARCHITECT = REPO_ROOT / ".architect"
SAVEPOINTS = REPO_ROOT / "savepoints"
TASK_COUNT = 24
ARM_COUNT = 2
MAX_STAGE_CALLS = TASK_COUNT * (1 + len(STAGES))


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
        "schema_version": "d102.pre_comparison_invariants.v1",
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
        "smo_comparison_count": _count(sqlite, "semantic_micro_operation_comparisons"),
        "config_fingerprint": config.get("fingerprint"),
    }


def _stage_summary(comparison: dict[str, object]) -> dict[str, object]:
    metrics = comparison.get("metrics") or {}
    micro = metrics.get("micro_operation") or {}
    stage_metrics = micro.get("stage_metrics") or {}
    return {
        "evidence_selection": stage_metrics.get("evidence_selection"),
        "answerability_decision": stage_metrics.get("answerability_decision"),
        "semantic_answer_payload": stage_metrics.get("semantic_answer_payload"),
        "end_to_end_completion_rate": micro.get("end_to_end_completion_rate"),
        "end_to_end_trusted_success_rate": micro.get("end_to_end_trusted_success_rate"),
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

    if runtime.get("health_status") != "healthy":
        print("RouterBot unhealthy; aborting", file=sys.stderr)
        return 1

    if db_path.is_file() and not args.skip_backup:
        backup_meta = backup_database(
            db_path,
            SAVEPOINTS / "d102-before-semantic-micro-operations.sqlite",
        )
        print(f"online backup: {backup_meta['backup_path']}")

    sqlite, _audit = bootstrap_sqlite(db_path)
    providers = ProviderService(sqlite)
    if hasattr(providers, "ensure_default_providers"):
        providers.ensure_default_providers()

    rb_compare = RouterBotCapabilityComparisonService(
        sqlite, providers, settings, routerbot=routerbot
    )
    fixed_model = select_semantic_framing_fixed_model(sqlite)
    route = str(fixed_model.get("route") or "")
    print(f"fixed route: {REQUIRED_FIXED_ROUTE} (selected: {route})")
    print(f"fixed model: {fixed_model.get('resolved_model') or route}")
    print(f"fixed provider: {REQUIRED_FIXED_PROVIDER}")
    print(f"framing profile (both arms): {FIXED_FRAMING_PROFILE}")
    print(f"task packet version: {PACKET_VERSION}")
    print(f"workflow version: {WORKFLOW_VERSION}")
    print(f"renderer version: {MICRO_RENDERER_VERSION}")
    print(f"adapter version: {ADAPTER_VERSION}")
    print("arms:")
    for arm in ARMS:
        print(f"  - {arm}")
    print("micro stages:")
    for stage in STAGES:
        print(f"  - {stage}")
    suite_tasks = build_comparison_suite()
    print(f"task count: {len(suite_tasks)}")
    print(f"max stage calls: {len(suite_tasks) * (1 + len(STAGES))}")
    estimated_calls = TASK_COUNT * (1 + len(STAGES))
    print(f"estimated calls: {estimated_calls}")
    print(f"estimated cost: {estimated_calls * 0.00001:.5f}")

    comparison_id = deterministic_comparison_id(args.request_id, args.suite, args.version)
    preflight = {
        "schema_version": "d102.preflight.v1",
        "timestamp": datetime.now(UTC).isoformat(),
        "request_id": args.request_id,
        "suite_id": args.suite,
        "suite_version": args.version,
        "comparison_id": comparison_id,
        "routerbot_health": runtime.get("health_status"),
        "routerbot_endpoint": runtime.get("base_url"),
        "fixed_model": fixed_model,
        "required_fixed_route": REQUIRED_FIXED_ROUTE,
        "required_fixed_provider": REQUIRED_FIXED_PROVIDER,
        "framing_profile_id": FIXED_FRAMING_PROFILE,
        "task_count": TASK_COUNT,
        "arm_count": ARM_COUNT,
        "stage_count": len(STAGES),
        "estimated_calls": estimated_calls,
        "allow_fallback": False,
        "workflow_version": WORKFLOW_VERSION,
        "packet_version": PACKET_VERSION,
        "renderer_version": MICRO_RENDERER_VERSION,
    }
    ARCHITECT.mkdir(parents=True, exist_ok=True)
    (ARCHITECT / "d102_preflight.json").write_text(
        json.dumps(preflight, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    invariants_before = snapshot_invariants(rb_compare, sqlite)
    (ARCHITECT / "d102_pre_comparison_invariants.json").write_text(
        json.dumps(invariants_before, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    service = SemanticMicroOperationComparisonService(
        sqlite,
        settings,
        provider_service=providers,
        routerbot=routerbot,
    )
    try:
        result = service.run_comparison(
            args.request_id,
            suite=args.suite,
            version=args.version,
        )
    except Exception as exc:
        print(f"comparison failed: {exc}", file=sys.stderr)
        return 1

    invariants_after = snapshot_invariants(rb_compare, sqlite)
    post_payload = {
        "schema_version": "d102.post_comparison_invariants.v1",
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
    (ARCHITECT / "d102_post_comparison_invariants.json").write_text(
        json.dumps(post_payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    print(f"comparison ID: {result.get('comparison_id')}")
    print(f"terminal decision: {result.get('decision')}")
    print(f"estimated total cost: {result.get('estimated_total_cost')}")
    print(f"stage summaries: {json.dumps(_stage_summary(result), sort_keys=True)}")
    auth_id = result.get("authorization_id") or (result.get("authorization") or {}).get(
        "authorization_id"
    )
    if auth_id:
        print(f"authorization ID: {auth_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
