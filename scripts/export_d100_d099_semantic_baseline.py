#!/usr/bin/env python3
"""Reconstruct D-099 adapted-arm semantic baseline for D-100 (read-only)."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.config import load_app_config  # noqa: E402
from app.db.sqlite import bootstrap_sqlite  # noqa: E402
from app.services.semantic_framing_comparison_service import D099_TRANSPORT_COMPARISON_ID  # noqa: E402

ARCHITECT = REPO_ROOT / ".architect"
OUTPUT_PATH = ARCHITECT / "d100_d099_semantic_baseline.json"


def reconstruct_baseline(sqlite, comparison_id: str) -> dict[str, object]:
    comparison = sqlite.execute(
        "SELECT * FROM transport_adaptation_comparisons WHERE comparison_id = ?",
        (comparison_id,),
    ).fetchone()
    if comparison is None:
        raise RuntimeError(f"comparison not found: {comparison_id}")

    rows = sqlite.execute(
        """
        SELECT r.*, t.taxonomy_category, t.variant_id, t.task_index
        FROM transport_adaptation_comparison_results r
        JOIN transport_adaptation_comparison_tasks t
          ON t.comparison_task_id = r.comparison_task_id
        WHERE r.comparison_id = ? AND r.arm = 'adapted'
        ORDER BY t.task_index
        """,
        (comparison_id,),
    ).fetchall()

    tasks: list[dict[str, object]] = []
    for row in rows:
        metrics = json.loads(row["metrics_json"] or "{}")
        shadow = metrics.get("shadow") or {}
        tasks.append(
            {
                "task_index": int(row["task_index"]),
                "comparison_task_id": str(row["comparison_task_id"]),
                "taxonomy_category": str(row["taxonomy_category"]),
                "variant_id": str(row["variant_id"]),
                "route": str(row["route"]),
                "accepted": bool(row["accepted"]),
                "validation_outcome": str(row["validation_outcome"]),
                "adaptation_decision": str(row["adaptation_decision"] or ""),
                "trusted": bool(metrics.get("trusted")),
                "classification": shadow.get("classification") or metrics.get("classification"),
                "evaluator_shape_detected": bool(metrics.get("evaluator_shape_detected")),
                "critical_truth_failure": bool(metrics.get("critical_truth_failure")),
                "projected_fingerprint": str(row["projected_fingerprint"] or ""),
                "envelope_fingerprint": str(row["envelope_fingerprint"] or ""),
            }
        )

    accepted = sum(1 for task in tasks if task["accepted"])
    trusted_success = sum(
        1
        for task in tasks
        if task.get("classification") == "trusted_success" or (
            task.get("trusted") and task.get("accepted")
        )
    )
    return {
        "schema_version": "d100.d099_semantic_baseline.v1",
        "timestamp": datetime.now(UTC).isoformat(),
        "source_comparison_id": comparison_id,
        "source_arm": "adapted",
        "comparison_status": str(comparison["status"]),
        "comparison_decision": str(comparison["decision"] or ""),
        "task_count": len(tasks),
        "accepted_count": accepted,
        "trusted_success_count": trusted_success,
        "tasks": tasks,
        "note": "Read-only reconstruction; does not alter D-099 evidence tables.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--comparison-id",
        default=D099_TRANSPORT_COMPARISON_ID,
        help="D-099 transport comparison ID",
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=REPO_ROOT / "backend" / "data",
    )
    parser.add_argument("--config", type=Path, default=REPO_ROOT / "config.yaml")
    parser.add_argument("--output", type=Path, default=OUTPUT_PATH)
    args = parser.parse_args()

    settings = load_app_config(args.config if args.config.is_file() else None)
    settings.data_dir = args.data_dir
    settings.ensure_data_dir()
    sqlite, _audit = bootstrap_sqlite(settings.sqlite_path)

    payload = reconstruct_baseline(sqlite, args.comparison_id)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote baseline: {args.output}")
    print(f"tasks: {payload['task_count']} accepted: {payload['accepted_count']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
