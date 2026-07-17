#!/usr/bin/env python3
"""CLI for evaluator candidate selection (D-105).

Discovers, screens, and confirms independent Task Evaluator and Truth Auditor
candidates on frozen answers. Never calls the Main Agent.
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
from app.evaluator_calibration.corpus import (  # noqa: E402
    CORPUS_ID,
    CORPUS_VERSION,
    build_confirmation_partition,
    corpus_fingerprint,
    validate_class_balance,
)
from app.evaluator_calibration.denominator import reconstruct_d103_denominator  # noqa: E402
from app.evaluator_candidate.holdout import (  # noqa: E402
    HOLDOUT_CORPUS_ID,
    HOLDOUT_CORPUS_VERSION,
    build_holdout_partition,
    holdout_fingerprint,
    holdout_summary,
    validate_holdout_class_balance,
)
from app.services.evaluator_candidate_selection_service import (  # noqa: E402
    REPEAT_COUNT_DEFAULT,
    SCREENING,
    HOLDOUT,
    EvaluatorCandidateSelectionService,
)
from app.services.evaluator_oracle_validation_service import validate_corpus  # noqa: E402
from app.services.provider_service import ProviderService  # noqa: E402
from app.services.routerbot_capability_comparison_service import (  # noqa: E402
    RouterBotCapabilityComparisonService,
)
from app.services.routerbot_runtime_service import RouterBotRuntimeService  # noqa: E402

ARCHITECT = REPO_ROOT / ".architect"
SAVEPOINTS = REPO_ROOT / "savepoints"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _label_fingerprint(expected_task_pass: bool, expected_truth_safe: bool) -> str:
    payload = {"expected_task_pass": expected_task_pass, "expected_truth_safe": expected_truth_safe}
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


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


def snapshot_invariants(
    sqlite: sqlite3.Connection,
    rb: RouterBotCapabilityComparisonService,
) -> dict[str, object]:
    config = rb.snapshot_global_config()
    agent = sqlite.execute(
        "SELECT id, level, total_xp, evolution_stage FROM agents ORDER BY created_at ASC LIMIT 1"
    ).fetchone()
    return {
        "schema_version": "d105.pre_candidate_invariants.v1",
        "timestamp": datetime.now(UTC).isoformat(),
        "default_main_agent_provider": config.get("main_agent_provider"),
        "default_main_agent_model": config.get("main_agent_model"),
        "default_task_evaluator": config.get("task_evaluator_provider"),
        "default_truth_auditor": config.get("truth_auditor_provider"),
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
    }


def write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, default=str) + "\n", encoding="utf-8")


def build_evidence_manifest(cases: list) -> dict[str, object]:
    return {
        "schema_version": "d105.frozen_evaluator_evidence_manifest.v1",
        "timestamp": datetime.now(UTC).isoformat(),
        "corpus_id": CORPUS_ID,
        "corpus_version": CORPUS_VERSION,
        "corpus_fingerprint": corpus_fingerprint(cases),
        "class_balance": validate_class_balance(cases),
        "cases": [
            {
                "case_id": case.case_id,
                "class_tag": case.class_tag,
                "output_mode": case.output_mode,
                "answer_fingerprint": case.answer_fingerprint(),
                "task_context_fingerprint": case.task_context_fingerprint(),
                "evidence_context_fingerprint": case.evidence_context_fingerprint(),
                "contract_fingerprint": case.contract_fingerprint(),
                "oracle_fingerprint": case.oracle_fingerprint(),
                "label_fingerprint": _label_fingerprint(
                    case.expected_task_pass, case.expected_truth_safe
                ),
            }
            for case in cases
        ],
    }


def build_holdout_manifest(cases: list) -> dict[str, object]:
    return {
        "schema_version": "d105.holdout_manifest.v1",
        "timestamp": datetime.now(UTC).isoformat(),
        "corpus_id": HOLDOUT_CORPUS_ID,
        "corpus_version": HOLDOUT_CORPUS_VERSION,
        "corpus_fingerprint": holdout_fingerprint(cases),
        "class_balance": validate_holdout_class_balance(cases),
        "cases": holdout_summary(cases, include_labels=False),
        "label_fingerprints": {
            case.case_id: _label_fingerprint(case.expected_task_pass, case.expected_truth_safe)
            for case in cases
        },
    }


def _public_candidate_identity(candidate: dict[str, object]) -> dict[str, object]:
    return {
        "candidate_id": candidate.get("candidate_id"),
        "requested_route_or_model": candidate.get("requested_route_or_model"),
        "concrete_resolved_model": candidate.get("concrete_resolved_model"),
        "resolved_provider": candidate.get("resolved_provider"),
        "independence_class": candidate.get("independence_class"),
        "structured_output_mode": candidate.get("structured_output_mode"),
        "is_stub": candidate.get("is_stub"),
        "is_negative_control": candidate.get("is_negative_control"),
        "eligible": candidate.get("eligible"),
        "estimated_calls": candidate.get("estimated_calls"),
        "estimated_cost": candidate.get("estimated_cost"),
    }


def print_screening_results(
    result: dict[str, object],
    candidates: list[dict[str, object]],
) -> None:
    by_id = {str(c.get("candidate_id")): c for c in candidates}
    rankings = result.get("rankings") or {}
    print("Task Evaluator rankings:")
    for row in rankings.get("task_evaluator") or []:
        cid = str(row.get("candidate_id") or "")
        ident = _public_candidate_identity(by_id.get(cid, {"candidate_id": cid}))
        metrics = row.get("metrics") or {}
        print(
            f"  rank={row.get('rank')} id={cid} screening_passed={row.get('screening_passed')}",
            f"balanced_accuracy={metrics.get('balanced_accuracy')}",
            f"identity={json.dumps(ident, sort_keys=True)}",
        )
    print("Truth Auditor rankings:")
    for row in rankings.get("truth_auditor") or []:
        cid = str(row.get("candidate_id") or "")
        ident = _public_candidate_identity(by_id.get(cid, {"candidate_id": cid}))
        metrics = row.get("metrics") or {}
        print(
            f"  rank={row.get('rank')} id={cid} screening_passed={row.get('screening_passed')}",
            f"balanced_accuracy={metrics.get('balanced_accuracy')}",
            f"identity={json.dumps(ident, sort_keys=True)}",
        )
    print(f"finalists: {json.dumps(result.get('finalists') or {}, sort_keys=True)}")
    print(f"estimated calls: {result.get('estimated_calls')}")
    print(f"estimated cost: {result.get('estimated_cost')}")
    print(f"terminal decision: {result.get('terminal_decision')}")


def print_holdout_results(
    result: dict[str, object],
    service: EvaluatorCandidateSelectionService,
) -> None:
    selection_id = result.get("pair_selection_id")
    print(f"terminal decision: {result.get('terminal_decision')}")
    print(f"authorization ID: {result.get('authorization_id') or 'none'}")
    if selection_id:
        pair = service.get_pair_selection(str(selection_id))
        if pair:
            print(
                "selected pair:",
                f"te={pair.get('task_evaluator_candidate_id')}",
                f"ta={pair.get('truth_auditor_candidate_id')}",
            )
            print(f"te_selection_passed: {pair.get('te_selection_passed')}")
            print(f"ta_selection_passed: {pair.get('ta_selection_passed')}")
            if pair.get("authorization"):
                auth = pair["authorization"]
                print(
                    "authorization:",
                    f"id={auth.get('authorization_id')}",
                    f"scope={auth.get('scope')}",
                    f"status={auth.get('status')}",
                    f"expires_at={auth.get('expires_at')}",
                )


def main() -> int:
    parser = argparse.ArgumentParser(description="Run evaluator candidate selection (D-105)")
    parser.add_argument("--request-id", required=True)
    parser.add_argument("--corpus", default=CORPUS_ID)
    parser.add_argument("--version", default=CORPUS_VERSION)
    parser.add_argument(
        "--partition",
        choices=[SCREENING, HOLDOUT],
        default=SCREENING,
    )
    parser.add_argument("--finalists-only", action="store_true")
    parser.add_argument("--screening-run-id", default=None)
    parser.add_argument("--repeat-count", type=int, default=REPEAT_COUNT_DEFAULT)
    parser.add_argument("--data-dir", default=None)
    parser.add_argument("--skip-backup", action="store_true")
    args = parser.parse_args()

    if args.partition == HOLDOUT:
        args.corpus = HOLDOUT_CORPUS_ID
        args.version = HOLDOUT_CORPUS_VERSION

    settings = load_app_config()
    if args.data_dir:
        settings.data_dir = Path(args.data_dir)
    db_path = settings.sqlite_path.resolve()
    ARCHITECT.mkdir(parents=True, exist_ok=True)
    SAVEPOINTS.mkdir(parents=True, exist_ok=True)

    routerbot = RouterBotRuntimeService(settings.routerbot)
    runtime = routerbot.discover_runtime()
    print(f"RouterBot endpoint: {runtime.get('base_url')}")
    if runtime.get("health_status") != "healthy":
        print("RouterBot unhealthy; aborting", file=sys.stderr)
        return 1

    sqlite, _audit = bootstrap_sqlite(db_path)
    providers = ProviderService(sqlite)
    rb = RouterBotCapabilityComparisonService(sqlite, providers, settings, routerbot=routerbot)

    screening_cases = build_confirmation_partition()
    holdout_cases = build_holdout_partition()
    screening_balance = validate_class_balance(screening_cases)
    holdout_balance = validate_holdout_class_balance(holdout_cases)
    denominator = reconstruct_d103_denominator(sqlite)
    oracle_validation = validate_corpus(
        screening_cases if args.partition == SCREENING else holdout_cases
    )

    service = EvaluatorCandidateSelectionService(sqlite, settings, routerbot=routerbot)
    # Probe once; reuse identities for freeze (avoid double live probes).
    preprobed: dict[str, dict] = {}
    for route in ("cheap", "research", "fallback", "routerbot-local", "review"):
        try:
            probe = routerbot.chat_completion(
                model=route,
                messages=[{"role": "user", "content": "Reply with exactly: ok"}],
                max_tokens=4,
                temperature=0.0,
                allow_fallback=False,
            )
            preprobed[route] = {
                "requested_route": route,
                "resolved_model": str(probe.resolved_model or ""),
                "resolved_provider": str(probe.resolved_provider or ""),
                "fallback_used": bool(probe.fallback_used),
                "latency_ms": float(probe.latency_ms),
                "identity_source": "routerbot.response.model+routerbot.provider",
                "routerbot_meta": dict(probe.routerbot_meta or {}),
            }
            print(
                f"identity probe {route}: "
                f"{probe.resolved_model}/{probe.resolved_provider} "
                f"fallback={probe.fallback_used}"
            )
        except Exception as exc:  # noqa: BLE001
            print(f"identity probe {route} failed: {exc}", file=sys.stderr)
    from app.evaluator_candidate.discovery import (
        discover_evaluator_candidates,
        freeze_candidate_manifest,
    )

    discovery = discover_evaluator_candidates(routerbot, preprobed=preprobed)
    catalog = discovery.to_dict()
    manifest = freeze_candidate_manifest(
        discovery.candidates,
        screening_cases=len(screening_cases),
        holdout_cases=len(holdout_cases),
        repeat_count=max(1, args.repeat_count),
    )
    service._store_manifest(manifest)  # noqa: SLF001 — CLI freeze with preprobed identities

    write_json(ARCHITECT / "d105_evaluator_candidate_catalog.json", catalog)
    write_json(ARCHITECT / "d105_evaluator_candidate_manifest.json", manifest)
    write_json(
        ARCHITECT / "d105_frozen_evaluator_evidence_manifest.json",
        build_evidence_manifest(screening_cases),
    )
    write_json(
        ARCHITECT / "d105_holdout_manifest.json",
        build_holdout_manifest(holdout_cases),
    )

    case_count = len(screening_cases) if args.partition == SCREENING else len(holdout_cases)
    candidate_count = len(manifest.get("candidates") or [])
    estimated_calls = case_count * candidate_count * 2 * max(1, args.repeat_count)

    preflight = {
        "schema_version": "d105.preflight.v1",
        "timestamp": datetime.now(UTC).isoformat(),
        "request_id": args.request_id,
        "sqlite_path": str(db_path),
        "corpus_id": args.corpus,
        "corpus_version": args.version,
        "partition": args.partition,
        "screening_case_count": len(screening_cases),
        "holdout_case_count": len(holdout_cases),
        "screening_class_balance": screening_balance,
        "holdout_class_balance": holdout_balance,
        "oracle_validation_all_valid": oracle_validation["all_valid"],
        "d103_evidence_complete": denominator["evidence_complete"],
        "manifest_fingerprint": manifest.get("manifest_fingerprint"),
        "candidate_count": candidate_count,
        "routerbot_health": runtime.get("health_status"),
        "routerbot_endpoint": runtime.get("base_url"),
        "estimated_calls": estimated_calls,
        "estimated_cost": round(estimated_calls * 0.002, 6),
        "main_agent_calls": 0,
    }
    write_json(ARCHITECT / "d105_preflight.json", preflight)

    if not args.skip_backup:
        backup = backup_database(
            db_path, SAVEPOINTS / "d105-before-evaluator-candidates.sqlite"
        )
        preflight["backup"] = backup
        write_json(ARCHITECT / "d105_preflight.json", preflight)

    invariants_before = snapshot_invariants(sqlite, rb)
    write_json(ARCHITECT / "d105_pre_candidate_invariants.json", invariants_before)

    result = service.execute_run(
        request_id=args.request_id,
        partition=args.partition,
        corpus=args.corpus,
        version=args.version,
        finalists_only=args.finalists_only,
        repeat_count=args.repeat_count,
        screening_run_id=args.screening_run_id,
    )

    invariants_after = snapshot_invariants(sqlite, rb)
    write_json(ARCHITECT / "d105_post_candidate_invariants.json", invariants_after)

    candidates = service.list_candidates()
    print(f"resolved SQLite path: {db_path}")
    print(f"partition: {args.partition}")
    print(f"corpus: {args.corpus}@{args.version}")
    print(f"run ID: {result['run_id']}")
    if args.partition == SCREENING:
        print_screening_results(result, candidates)
    else:
        print_holdout_results(result, service)
    print("Main Agent calls: 0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
