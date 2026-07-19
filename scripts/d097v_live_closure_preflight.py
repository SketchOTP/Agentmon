#!/usr/bin/env python3
"""D-097V preflight: RouterBot probe, backup, invariants, candidate manifest."""

from __future__ import annotations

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
from app.services.provider_service import ProviderService  # noqa: E402
from app.services.routerbot_capability_comparison_service import (  # noqa: E402
    RouterBotCapabilityComparisonService,
)
from app.services.routerbot_runtime_service import RouterBotRuntimeService  # noqa: E402

ARCHITECT = REPO_ROOT / ".architect"
SAVEPOINTS = REPO_ROOT / "savepoints"
TASK_COUNT = 16
CONFIRMATION_TASK_COUNT = 8


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _count(sqlite: sqlite3.Connection, table: str) -> int:
    try:
        row = sqlite.execute(f"SELECT COUNT(*) AS c FROM {table}").fetchone()
        if row is None:
            return 0
        return int(row["c"]) if isinstance(row, sqlite3.Row) else int(row[0])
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
    verify = sqlite3.connect(f"file:{dest}?mode=ro", uri=True)
    try:
        verify.execute("SELECT 1").fetchone()
    finally:
        verify.close()
    schema_version = None
    try:
        row = sqlite3.connect(str(dest)).execute("PRAGMA user_version").fetchone()
        schema_version = int(row[0]) if row else None
    except sqlite3.Error:
        schema_version = None
    return {
        "source_path": str(sqlite_path),
        "backup_path": str(dest),
        "schema_version": schema_version,
        "comparison_row_count": _count(sqlite3.connect(str(dest)), "routerbot_capability_comparisons"),
        "authorization_row_count": _count(sqlite3.connect(str(dest)), "routerbot_remediation_authorizations"),
        "xp_event_count": _count(sqlite3.connect(str(dest)), "xp_ledger"),
        "lesson_count": _count(sqlite3.connect(str(dest)), "failure_lessons"),
        "skill_count": _count(sqlite3.connect(str(dest)), "skills"),
        "unknown_count": _count(sqlite3.connect(str(dest)), "unknowns"),
        "badge_count": _count(sqlite3.connect(str(dest)), "badges"),
        "evolution_event_count": _count(sqlite3.connect(str(dest)), "evolution_events"),
        "sha256": _sha256(dest),
        "timestamp": datetime.now(UTC).isoformat(),
    }


def snapshot_invariants(service: RouterBotCapabilityComparisonService, sqlite: sqlite3.Connection) -> dict[str, object]:
    config = service.snapshot_global_config()
    agent = sqlite.execute(
        "SELECT id, level, total_xp, evolution_stage FROM agents ORDER BY created_at ASC LIMIT 1"
    ).fetchone()
    avatar_count = 0
    try:
        avatar = sqlite.execute("SELECT COUNT(*) AS c FROM avatars").fetchone()
        avatar_count = int(avatar["c"]) if avatar else 0
    except sqlite3.OperationalError:
        avatar_count = 0
    return {
        "schema_version": "d097v.pre_comparison_invariants.v1",
        "timestamp": datetime.now(UTC).isoformat(),
        "default_main_agent_provider": config.get("main_agent_provider"),
        "default_main_agent_model": config.get("main_agent_model"),
        "providers": config.get("providers"),
        "agent_level": int(agent["level"]) if agent else None,
        "agent_xp": int(agent["total_xp"]) if agent else None,
        "evolution_stage": str(agent["evolution_stage"]) if agent else None,
        "skill_count": _count(sqlite, "skills"),
        "unknown_count": _count(sqlite, "unknowns"),
        "failure_lesson_count": _count(sqlite, "failure_lessons"),
        "golden_eval_run_count": _count(sqlite, "golden_eval_runs"),
        "badge_count": _count(sqlite, "badges"),
        "evolution_event_count": _count(sqlite, "evolution_events"),
        "avatar_state_count": avatar_count,
        "remediation_campaign_count": _count(sqlite, "golden_eval_remediation_campaigns"),
        "config_fingerprint": config.get("fingerprint"),
    }


def build_candidate_manifest(
    *,
    baseline: dict[str, object],
    raw_candidates: list[dict[str, object]],
    eligible: list[dict[str, object]],
    excluded: list[dict[str, object]],
) -> dict[str, object]:
    candidate_count = len(eligible)
    main_calls = TASK_COUNT * candidate_count
    eval_calls = main_calls
    truth_calls = main_calls // 2
    warmup = candidate_count
    return {
        "schema_version": "d097v.candidate_manifest.v1",
        "timestamp": datetime.now(UTC).isoformat(),
        "baseline": baseline,
        "eligible_candidates": eligible,
        "excluded_candidates": excluded,
        "candidate_count": candidate_count,
        "planned_scored_calls": main_calls,
        "planned_evaluator_calls": eval_calls,
        "planned_truth_auditor_calls": truth_calls,
        "warmup_calls": warmup,
        "maximum_possible_requests": main_calls + eval_calls + truth_calls + warmup,
        "estimated_input_tokens": main_calls * 2500,
        "estimated_output_tokens": main_calls * 512,
        "maximum_estimated_cost": round((main_calls * 2500 + main_calls * 512) * 0.000001, 4),
    }


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=REPO_ROOT / "backend" / "data")
    args = parser.parse_args()

    settings = load_app_config()
    settings.data_dir = args.data_dir
    settings.ensure_data_dir()
    ARCHITECT.mkdir(parents=True, exist_ok=True)
    SAVEPOINTS.mkdir(parents=True, exist_ok=True)

    routerbot = RouterBotRuntimeService(settings.routerbot)
    runtime = routerbot.discover_runtime()
    runtime["structured_output_support"] = "json_object_request"
    runtime["authentication_status"] = "configured" if runtime.get("api_key_configured") else "missing"
    runtime["health_classification"] = runtime.get("health_status")
    (ARCHITECT / "d097v_routerbot_preflight.json").write_text(
        json.dumps(runtime, indent=2) + "\n", encoding="utf-8"
    )

    sqlite, _ = bootstrap_sqlite(settings.sqlite_path)
    providers = ProviderService(sqlite)
    if hasattr(providers, "ensure_default_providers"):
        providers.ensure_default_providers()
    service = RouterBotCapabilityComparisonService(sqlite, providers, settings)

    baseline = service.resolve_d096v_baseline()
    try:
        evaluator = service._get_evaluator_provider()
    except RuntimeError:
        evaluator = None
    raw_candidates = routerbot.enumerate_candidates()
    eligible: list[dict[str, object]] = []
    excluded: list[dict[str, object]] = []
    seen_resolved: set[str] = set()

    for cand in raw_candidates:
        cand["is_baseline"] = cand["route"] == settings.routerbot.baseline_route
        eligibility, reason = service.check_candidate_eligibility(cand, evaluator_provider=evaluator)
        if eligibility == "same_as_baseline":
            eligibility = "eligible"
            reason = "baseline_review_route"
        resolved = str(cand.get("resolved_model_id") or cand.get("route") or "")
        entry = {
            "candidate_id": cand.get("candidate_id"),
            "requested_model_or_route": cand.get("route"),
            "expected_provider": cand.get("provider", "routerbot"),
            "availability": "available",
            "context_capacity": None,
            "output_capacity": settings.routerbot.timeout_seconds,
            "structured_output_compatibility": True,
            "evaluator_independence": eligibility != "evaluator_independence_conflict",
            "cost_attribution_availability": True,
            "eligibility_decision": eligibility,
            "eligibility_reason": reason,
            "is_baseline": bool(cand.get("is_baseline")),
        }
        if resolved in seen_resolved and not cand.get("is_baseline"):
            entry["eligibility_decision"] = "excluded_duplicate_resolved_model"
            excluded.append(entry)
            continue
        seen_resolved.add(resolved)
        if eligibility == "eligible":
            eligible.append(entry)
        else:
            excluded.append(entry)

    manifest = build_candidate_manifest(
        baseline=baseline,
        raw_candidates=raw_candidates,
        eligible=eligible,
        excluded=excluded,
    )
    (ARCHITECT / "d097v_candidate_manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )

    invariants = snapshot_invariants(service, sqlite)
    (ARCHITECT / "d097v_pre_comparison_invariants.json").write_text(
        json.dumps(invariants, indent=2) + "\n", encoding="utf-8"
    )

    backup_meta = backup_database(
        settings.sqlite_path,
        SAVEPOINTS / "d097v-before-routerbot-comparison.sqlite",
    )
    (ARCHITECT / "d097v_backup_meta.json").write_text(
        json.dumps(backup_meta, indent=2) + "\n", encoding="utf-8"
    )

    print(json.dumps({"preflight": runtime.get("health_status"), "manifest": manifest, "backup": backup_meta}, indent=2))
    return 0 if runtime.get("health_status") == "healthy" else 1


if __name__ == "__main__":
    raise SystemExit(main())
