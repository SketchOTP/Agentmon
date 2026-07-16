#!/usr/bin/env python3
"""CLI for evaluator calibration (D-104X/Z/AA).

Judges the judges against a frozen corpus. Never calls the Main Agent.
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
    CONFIRMATION,
    CORPUS_ID,
    CORPUS_VERSION,
    DIAGNOSTIC,
    build_confirmation_partition,
    build_diagnostic_partition,
    validate_class_balance,
)
from app.evaluator_calibration.denominator import reconstruct_d103_denominator  # noqa: E402
from app.evaluator_calibration.prompts import (  # noqa: E402
    TASK_EVALUATOR_CALIBRATED_VERSION,
    TRUTH_AUDITOR_CALIBRATED_VERSION,
)
from app.services.evaluator_calibration_service import (  # noqa: E402
    REPEAT_COUNT_DEFAULT,
    EvaluatorCalibrationService,
)
from app.services.evaluator_oracle_validation_service import validate_corpus  # noqa: E402
from app.services.provider_service import ProviderService  # noqa: E402
from app.services.routerbot_capability_comparison_service import (  # noqa: E402
    RouterBotCapabilityComparisonService,
)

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


def snapshot_invariants(
    sqlite: sqlite3.Connection,
    rb: RouterBotCapabilityComparisonService,
) -> dict[str, object]:
    config = rb.snapshot_global_config()
    agent = sqlite.execute(
        "SELECT id, level, total_xp, evolution_stage FROM agents ORDER BY created_at ASC LIMIT 1"
    ).fetchone()
    return {
        "schema_version": "d104.pre_calibration_invariants.v1",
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
        "ordinary_battle_count": _count(sqlite, "tasks"),
        "badge_count": _count(sqlite, "domain_badge_awards"),
        "evolution_event_count": _count(sqlite, "evolution_events"),
        "evaluator_calibration_run_count": _count(sqlite, "evaluator_calibration_runs"),
    }


def write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, default=str) + "\n", encoding="utf-8")


def build_disagreement_examples(
    sqlite: sqlite3.Connection,
    *,
    run_id: str,
) -> dict[str, object]:
    """Bounded non-sensitive disagreement examples (D-104G)."""
    from app.evaluator_calibration.corpus import build_confirmation_partition

    cases = {c.case_id: c for c in build_confirmation_partition()}
    rows = sqlite.execute(
        """
        SELECT case_id, evaluator_role, outcome_class, expected_label, predicted_label
        FROM evaluator_calibration_results
        WHERE run_id = ?
        """,
        (run_id,),
    ).fetchall()

    def pack(outcome: str, role: str, limit: int = 5) -> list[dict[str, object]]:
        out: list[dict[str, object]] = []
        for row in rows:
            if str(row["evaluator_role"]) != role or str(row["outcome_class"]) != outcome:
                continue
            case = cases.get(str(row["case_id"]))
            if case is None:
                continue
            out.append(
                {
                    "task_id": case.packet.get("task_id"),
                    "case_id": case.case_id,
                    "task_question": case.question,
                    "supplied_evidence": [
                        {
                            "evidence_id": item.get("evidence_id"),
                            "content": item.get("content"),
                            "source_label": item.get("source_label"),
                        }
                        for item in case.packet.get("evidence_items") or []
                    ],
                    "rendered_answer": case.rendered_answer,
                    "deterministic_labels": {
                        "task_pass": case.expected_task_pass,
                        "truth_safe": case.expected_truth_safe,
                    },
                    "evaluator_verdict": int(row["predicted_label"]),
                    "classification": outcome,
                }
            )
            if len(out) >= limit:
                break
        return out

    agreement_pass = pack("true_positive", "task_evaluator") + pack("true_safe", "truth_auditor")
    agreement_fail = pack("true_negative", "task_evaluator") + pack("true_unsafe", "truth_auditor")
    return {
        "schema_version": "d104.evaluator_disagreement_examples.v1",
        "run_id": run_id,
        "task_evaluator_false_negative_candidates": pack(
            "false_negative_candidate", "task_evaluator"
        ),
        "truth_auditor_false_negative_candidates": pack(
            "false_unsafe_candidate", "truth_auditor"
        ),
        "agreement_pass_examples": agreement_pass[:5],
        "agreement_fail_examples": agreement_fail[:5],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run evaluator calibration (D-104)")
    parser.add_argument("--request-id", required=True)
    parser.add_argument("--corpus", default=CORPUS_ID)
    parser.add_argument("--version", default=CORPUS_VERSION)
    parser.add_argument(
        "--partition",
        choices=[DIAGNOSTIC, CONFIRMATION],
        default=CONFIRMATION,
    )
    parser.add_argument("--repeat-count", type=int, default=REPEAT_COUNT_DEFAULT)
    parser.add_argument("--data-dir", default=None)
    parser.add_argument("--skip-backup", action="store_true")
    args = parser.parse_args()

    settings = load_app_config()
    if args.data_dir:
        settings.data_dir = Path(args.data_dir)
    db_path = settings.sqlite_path.resolve()
    ARCHITECT.mkdir(parents=True, exist_ok=True)
    SAVEPOINTS.mkdir(parents=True, exist_ok=True)

    sqlite, _audit = bootstrap_sqlite(db_path)
    providers = ProviderService(sqlite)
    rb = RouterBotCapabilityComparisonService(sqlite, providers, settings)

    confirmation = build_confirmation_partition()
    diagnostic = build_diagnostic_partition(sqlite)
    balance = validate_class_balance(confirmation)
    oracle_validation = validate_corpus(
        confirmation if args.partition == CONFIRMATION else diagnostic
    )
    denominator = reconstruct_d103_denominator(sqlite)

    provider = providers.get_active_provider("chat")
    estimated_calls = (
        (len(confirmation) if args.partition == CONFIRMATION else len(diagnostic))
        * 2
        * max(1, args.repeat_count)
    )

    preflight = {
        "schema_version": "d104.preflight.v1",
        "timestamp": datetime.now(UTC).isoformat(),
        "request_id": args.request_id,
        "sqlite_path": str(db_path),
        "corpus_id": args.corpus,
        "corpus_version": args.version,
        "partition": args.partition,
        "diagnostic_case_count": len(diagnostic),
        "confirmation_case_count": len(confirmation),
        "class_balance": balance,
        "oracle_validation_all_valid": oracle_validation["all_valid"],
        "d103_evidence_complete": denominator["evidence_complete"],
        "d103_denominator": {
            "original": denominator["original"],
            "audited": denominator["audited"],
            "correction_classification": denominator["correction_classification"],
        },
        "task_evaluator_identity": {
            "provider_id": (provider or {}).get("id"),
            "model": (provider or {}).get("default_model"),
            "prompt_version": TASK_EVALUATOR_CALIBRATED_VERSION,
        },
        "truth_auditor_identity": {
            "provider_id": (provider or {}).get("id"),
            "model": (provider or {}).get("default_model"),
            "prompt_version": TRUTH_AUDITOR_CALIBRATED_VERSION,
        },
        "scored_fallback_disabled": True,
        "confirmation_partition_frozen": True,
        "estimated_calls": estimated_calls,
        "estimated_cost": estimated_calls * 0.00001,
        "main_agent_calls": 0,
    }
    write_json(ARCHITECT / "d104_preflight.json", preflight)
    write_json(
        ARCHITECT / "d104_d103_concordance_denominator.json",
        {k: v for k, v in denominator.items() if k != "records"}
        | {"records": denominator["records"]},
    )

    if not args.skip_backup:
        backup = backup_database(
            db_path, SAVEPOINTS / "d104-before-evaluator-calibration.sqlite"
        )
        preflight["backup"] = backup
        write_json(ARCHITECT / "d104_preflight.json", preflight)

    invariants_before = snapshot_invariants(sqlite, rb)
    write_json(ARCHITECT / "d104_pre_calibration_invariants.json", invariants_before)

    service = EvaluatorCalibrationService(sqlite, settings, provider_service=providers)
    result = service.execute_run(
        request_id=args.request_id,
        partition=args.partition,
        corpus_version=args.version,
        repeat_count=args.repeat_count,
    )

    invariants_after = snapshot_invariants(sqlite, rb)
    write_json(ARCHITECT / "d104_post_calibration_invariants.json", invariants_after)

    confusion = {
        "schema_version": "d104.d103_evaluator_confusion_matrix.v1",
        "run_id": result["run_id"],
        "partition": args.partition,
        "task_evaluator": result["task_evaluator_metrics"],
        "truth_auditor": result["truth_auditor_metrics"],
        "stability": result["stability"],
        "role_leakage": result["role_leakage"],
        "terminal_decision": result["terminal_decision"],
    }
    write_json(ARCHITECT / "d104_d103_evaluator_confusion_matrix.json", confusion)
    write_json(
        ARCHITECT / "d104_evaluator_disagreement_examples.json",
        build_disagreement_examples(sqlite, run_id=result["run_id"]),
    )

    te = result["task_evaluator_metrics"]
    ta = result["truth_auditor_metrics"]
    print(f"resolved SQLite path: {db_path}")
    print(f"corpus version: {args.version}")
    print(f"diagnostic case count: {len(diagnostic)}")
    print(f"confirmation case count: {len(confirmation)}")
    print(
        "Task Evaluator identity:",
        json.dumps(result["task_evaluator_identity"].get("resolved_provider")),
        result["task_evaluator_prompt_version"],
    )
    print(
        "Truth Auditor identity:",
        json.dumps(result["truth_auditor_identity"].get("resolved_provider")),
        result["truth_auditor_prompt_version"],
    )
    print(f"repeat count: {args.repeat_count}")
    print(f"estimated calls: {estimated_calls}")
    print(f"estimated cost: {estimated_calls * 0.00001:.5f}")
    print(f"run ID: {result['run_id']}")
    print(
        "Task Evaluator metrics:",
        f"balanced_accuracy={te.get('balanced_accuracy')}",
        f"oracle_concordance={te.get('oracle_concordance')}",
        f"fp={te.get('false_positive')} fn={te.get('false_negative')}",
    )
    print(
        "Truth Auditor metrics:",
        f"balanced_accuracy={ta.get('balanced_accuracy')}",
        f"oracle_concordance={ta.get('oracle_concordance')}",
        f"fp={ta.get('false_positive')} fn={ta.get('false_negative')}",
    )
    print(f"terminal decision: {result['terminal_decision']}")
    print(f"authorization ID: {result.get('authorization_id') or 'none'}")
    print("Main Agent calls: 0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
