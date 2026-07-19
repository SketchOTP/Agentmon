#!/usr/bin/env python3
"""CLI for authorized D-103 evaluation replay (D-106).

Re-evaluates immutable D-103 answers with the D-105-authorized evaluator pair.
Never calls the Main Agent. Never regenerates answers.
"""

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
from app.services.authorized_evaluation_replay_service import (  # noqa: E402
    AUTHORIZATION_SCOPE,
    AuthorizedEvaluationReplayService,
)
from app.services.provider_service import ProviderService  # noqa: E402
from app.services.routerbot_runtime_service import RouterBotRuntimeService  # noqa: E402

ARCHITECT = REPO_ROOT / ".architect"
SAVEPOINTS = REPO_ROOT / "savepoints"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _count(sqlite: sqlite3.Connection, table: str) -> int:
    try:
        row = sqlite.execute(f"SELECT COUNT(*) AS c FROM {table}").fetchone()
        return int(row["c"] if "c" in row.keys() else row[0]) if row else 0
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


def snapshot_invariants(sqlite: sqlite3.Connection, service: AuthorizedEvaluationReplayService) -> dict[str, object]:
    config = service._snapshot_global_config()  # noqa: SLF001
    agent = sqlite.execute(
        "SELECT id, level, total_xp, evolution_stage FROM agents ORDER BY created_at ASC LIMIT 1"
    ).fetchone()
    return {
        "schema_version": "d106.replay_invariants.v1",
        "timestamp": datetime.now(UTC).isoformat(),
        "default_main_agent_provider": config.get("main_agent_provider"),
        "default_main_agent_model": config.get("main_agent_model"),
        "default_task_evaluator": config.get("task_evaluator_provider"),
        "default_truth_auditor": config.get("truth_auditor_provider"),
        "global_config_fingerprint": config.get("fingerprint"),
        "agent_level": int(agent["level"]) if agent else None,
        "agent_total_xp": int(agent["total_xp"]) if agent else None,
        "evolution_stage": str(agent["evolution_stage"]) if agent else None,
        "skill_count": _count(sqlite, "skills"),
        "unknown_count": _count(sqlite, "unknowns"),
        "failure_lesson_count": _count(sqlite, "failure_lessons"),
        "golden_eval_run_count": _count(sqlite, "golden_eval_runs"),
        "agicmp_comparison_count": _count(sqlite, "answerability_generation_comparisons"),
        "evaluator_calibration_run_count": _count(sqlite, "evaluator_calibration_runs"),
        "evaluator_candidate_run_count": _count(sqlite, "evaluator_candidate_runs"),
        "xp_ledger_count": _count(sqlite, "xp_ledger"),
        "authorization_claim_count": _count(sqlite, "evaluator_pair_authorization_claims"),
        "evaluation_replay_count": _count(sqlite, "answerability_generation_evaluation_replays"),
    }


def resolve_sqlite(data_dir: Path) -> Path:
    candidate = data_dir / "agentmon.sqlite"
    if candidate.exists():
        return candidate
    raise FileNotFoundError(f"SQLite not found under {data_dir}")


def write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True, default=str) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--request-id", required=True)
    parser.add_argument("--comparison-id", required=True)
    parser.add_argument("--authorization-id", required=True)
    parser.add_argument("--data-dir", type=Path, default=REPO_ROOT / "backend" / "data")
    parser.add_argument("--skip-backup", action="store_true")
    args = parser.parse_args()

    sqlite_path = resolve_sqlite(args.data_dir)
    print(f"resolved SQLite path: {sqlite_path}")
    print(f"source comparison: {args.comparison_id}")
    print(f"authorization ID: {args.authorization_id}")

    config = load_app_config()
    sqlite, _audit = bootstrap_sqlite(sqlite_path)
    sqlite.row_factory = sqlite3.Row
    providers = ProviderService(sqlite)
    routerbot = RouterBotRuntimeService(config.routerbot)
    service = AuthorizedEvaluationReplayService(
        sqlite, config, providers=providers, routerbot=routerbot
    )

    ARCHITECT.mkdir(parents=True, exist_ok=True)
    manifest = service.build_frozen_manifest(args.comparison_id)
    write_json(ARCHITECT / "d106_frozen_replay_manifest.json", manifest)

    validation = service.validate_authorization(
        authorization_id=args.authorization_id,
        comparison_id=args.comparison_id,
        eligible_count=int(manifest["eligible_answer_count"]),
    )
    preflight = {
        "schema_version": "d106.preflight.v1",
        "timestamp": datetime.now(UTC).isoformat(),
        "authorization_id": args.authorization_id,
        "comparison_id": args.comparison_id,
        "authorization_valid": bool(validation.get("ok")),
        "authorization_reason": validation.get("reason"),
        "scope": AUTHORIZATION_SCOPE,
        "eligible_answer_count": manifest["eligible_answer_count"],
        "excluded_answer_count": manifest["excluded_answer_count"],
        "manifest_fingerprint": manifest["manifest_fingerprint"],
        "evaluator_calls_estimated": int(manifest["eligible_answer_count"]) * 2,
        "scored_fallback_disabled": True,
        "task_evaluator": (validation.get("te_identity") or {}),
        "truth_auditor": (validation.get("ta_identity") or {}),
    }
    write_json(ARCHITECT / "d106_preflight.json", preflight)

    if not validation.get("ok"):
        print(f"authorization final status: blocked ({validation.get('reason')})")
        print(f"audited terminal decision: {validation.get('terminal')}")
        return 2

    if not args.skip_backup:
        backup = backup_database(
            sqlite_path, SAVEPOINTS / "d106-before-d103-evaluation-replay.sqlite"
        )
        write_json(ARCHITECT / "d106_pre_replay_backup.json", backup)

    pre_inv = snapshot_invariants(sqlite, service)
    write_json(ARCHITECT / "d106_pre_replay_invariants.json", pre_inv)

    te = validation["te_identity"]
    ta = validation["ta_identity"]
    print(
        "Task Evaluator identity: "
        f"{te.get('requested_route_or_model')} / {te.get('resolved_provider')}"
    )
    print(
        "Truth Auditor identity: "
        f"{ta.get('requested_route_or_model')} / {ta.get('resolved_provider')}"
    )
    print(f"eligible answer count: {manifest['eligible_answer_count']}")
    print(f"excluded answer count: {manifest['excluded_answer_count']}")

    result = service.execute_replay(
        request_id=args.request_id,
        comparison_id=args.comparison_id,
        authorization_id=args.authorization_id,
    )

    post_inv = snapshot_invariants(sqlite, service)
    write_json(ARCHITECT / "d106_post_replay_invariants.json", post_inv)
    write_json(ARCHITECT / "d106_replay_result.json", result)

    print(f"authorization claim ID: {result.get('authorization_claim_id')}")
    print(f"replay ID: {result.get('replay_id')}")
    print(
        "evaluator call counts: "
        f"TE={result.get('te_call_count')} TA={result.get('ta_call_count')}"
    )
    model = result.get("model_conditioned") or {}
    oracle = result.get("oracle_conditioned") or {}
    print(
        "trusted successes by arm: "
        f"model={model.get('trusted_semantic_success')} "
        f"oracle={oracle.get('trusted_semantic_success')}"
    )
    te_c = result.get("task_evaluator_concordance") or {}
    ta_c = result.get("truth_auditor_concordance") or {}
    print(f"oracle concordance TE: {te_c.get('agree')}/{te_c.get('eligible')}")
    print(f"oracle concordance TA: {ta_c.get('agree')}/{ta_c.get('eligible')}")
    print(f"audited terminal decision: {result.get('audited_replay_terminal')}")
    print(f"authorization final status: {result.get('authorization_status')}")
    print(f"Main Agent calls: {result.get('main_agent_calls')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
