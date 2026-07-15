#!/usr/bin/env python3
"""Reconstruct D-098 treatment response transport classifications (D-099B)."""

from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.services.main_agent_transport_adapter_service import (  # noqa: E402
    ADAPTER_VERSION,
    attempt_exact_transport_adaptation,
    classify_raw_response,
)

D098_COMPARISON_ID = "cecmp-1e8c5e5d17322304a183a8f44d38"
OUTPUT_PATH = REPO_ROOT / ".architect" / "d099_d098_transport_classification.json"


def main() -> int:
    db_path = REPO_ROOT / "backend" / "data" / "agentmon.sqlite"
    if not db_path.is_file():
        print(f"database not found: {db_path}", file=sys.stderr)
        return 1

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row

    tasks = {
        str(r["comparison_task_id"]): dict(r)
        for r in conn.execute(
            """
            SELECT comparison_task_id, task_index, taxonomy_category, variant_id,
                   response_contract_json, evaluation_contract_json
            FROM contract_enforcement_comparison_tasks
            WHERE comparison_id = ?
            """,
            (D098_COMPARISON_ID,),
        ).fetchall()
    }

    rows = conn.execute(
        """
        SELECT r.*, t.taxonomy_category, t.variant_id, t.response_contract_json
        FROM contract_enforcement_comparison_results r
        JOIN contract_enforcement_comparison_tasks t
          ON r.comparison_task_id = t.comparison_task_id
        WHERE r.comparison_id = ?
        ORDER BY r.route, r.arm, t.task_index
        """,
        (D098_COMPARISON_ID,),
    ).fetchall()

    entries: list[dict] = []
    aggregate: dict[str, int] = {}

    for row in rows:
        contract = json.loads(row["response_contract_json"] or "{}")
        raw = str(row["raw_output"] or "")
        metrics = json.loads(row["metrics_json"] or "{}")
        raw_class = classify_raw_response(raw, response_contract=contract)
        adaptation = attempt_exact_transport_adaptation(
            raw,
            response_contract=contract,
            scope="shadow_contract_enforcement_comparison",
        )
        transport_adaptable = adaptation.decision.startswith("adapted") or adaptation.decision == "not_needed"
        semantic = metrics.get("shadow") or {}
        entry = {
            "candidate": row["route"],
            "route": row["route"],
            "resolved_model": metrics.get("resolved_model") or row["route"],
            "task_category": row["taxonomy_category"],
            "variant_id": row["variant_id"],
            "expected_response_mode": contract.get("expected_output_mode"),
            "arm": row["arm"],
            "raw_classification": raw_class,
            "transport_adaptable": transport_adaptable,
            "adaptation_decision": adaptation.decision,
            "task_schema_valid": adaptation.task_payload_valid,
            "semantic_evaluation_result": semantic.get("classification"),
            "trusted": metrics.get("trusted"),
            "validation_outcome": row["validation_outcome"],
            "accepted": bool(row["accepted"]),
        }
        entries.append(entry)
        key = raw_class
        aggregate[key] = aggregate.get(key, 0) + 1

    payload = {
        "directive": "D-099B",
        "source_comparison_id": D098_COMPARISON_ID,
        "adapter_version": ADAPTER_VERSION,
        "note": "Read-only reconstruction; D-098 records unchanged",
        "entry_count": len(entries),
        "aggregate_raw_classification_counts": aggregate,
        "transport_adaptable_count": sum(1 for e in entries if e["transport_adaptable"]),
        "entries": entries,
    }
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"wrote {OUTPUT_PATH}")
    print(f"entries: {len(entries)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
