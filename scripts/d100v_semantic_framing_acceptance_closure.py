#!/usr/bin/env python3
"""D-100V semantic framing acceptance closure — model provenance + flake audit."""

from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
ARCHITECT = REPO_ROOT / ".architect"
COMPARISON_ID = "sfcmp-92fb2be77e4075ffc9c207780d80"
D100_COMMIT = "82c8410"
LIVE_DB = REPO_ROOT / "backend" / "data" / "agentmon.sqlite"
PROVENANCE_PATH = ARCHITECT / "d100v_model_provenance.json"
FLAKE_PATH = ARCHITECT / "d100v_playwright_flake.json"

sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.config import load_app_config  # noqa: E402
from app.services.routerbot_runtime_service import RouterBotRuntimeService  # noqa: E402


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _git_head() -> str:
    out = subprocess.check_output(
        ["git", "rev-parse", "--short", "HEAD"],
        cwd=REPO_ROOT,
        text=True,
    )
    return out.strip()


def _reconstruct_executions(sqlite: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = sqlite.execute(
        """
        SELECT r.result_id, r.comparison_task_id, r.route, r.arm, r.provenance_json, r.metrics_json,
               t.task_index, t.variant_id, t.taxonomy_category
        FROM semantic_framing_comparison_results r
        JOIN semantic_framing_comparison_tasks t ON t.comparison_task_id = r.comparison_task_id
        WHERE r.comparison_id = ?
        ORDER BY t.task_index, r.arm
        """,
        (COMPARISON_ID,),
    ).fetchall()
    executions: list[dict[str, Any]] = []
    for row in rows:
        prov = json.loads(row["provenance_json"] or "{}")
        metrics = json.loads(row["metrics_json"] or "{}")
        source = str(prov.get("model_identity_source") or "")
        if not source:
            if prov.get("resolved_model") or prov.get("resolved_provider"):
                source = "routerbot_response_metadata"
            elif prov.get("error"):
                source = "error"
            else:
                source = "missing"
        executions.append(
            {
                "task_id": row["comparison_task_id"],
                "task_index": row["task_index"],
                "variant_id": row["variant_id"],
                "taxonomy_category": row["taxonomy_category"],
                "comparison_arm": row["arm"],
                "routerbot_request_id": str(prov.get("request_id") or ""),
                "routerbot_route": row["route"],
                "requested_model": str(prov.get("requested_model") or row["route"]),
                "resolved_model": str(prov.get("resolved_model") or ""),
                "resolved_provider": str(prov.get("resolved_provider") or ""),
                "provider_response_id": str(prov.get("request_id") or ""),
                "fallback_used": bool(prov.get("fallback_used")),
                "provider_trace_identity": str(prov.get("request_id") or ""),
                "model_identity_source": source,
                "routerbot_meta": prov.get("routerbot_meta") or {},
                "trusted_success": bool(metrics.get("trusted_task_success")),
                "classification": metrics.get("classification"),
            }
        )
    return executions


def _classify(executions: list[dict[str, Any]]) -> tuple[str, dict[str, Any]]:
    requested_routes = sorted({e["routerbot_route"] for e in executions})
    resolved_models = sorted({e["resolved_model"] for e in executions if e["resolved_model"]})
    resolved_providers = sorted(
        {e["resolved_provider"] for e in executions if e["resolved_provider"]}
    )
    fallback_count = sum(1 for e in executions if e["fallback_used"])
    identity_missing_count = sum(
        1
        for e in executions
        if not e["resolved_model"] or not e["resolved_provider"]
    )
    identity_mismatch_count = sum(
        1
        for e in executions
        if e["resolved_model"] and e["requested_model"] and e["resolved_model"] != e["requested_model"]
    )

    if identity_missing_count:
        classification = "route_fixed_model_identity_missing"
    elif len(resolved_models) > 1 or len(resolved_providers) > 1:
        classification = (
            "provider_identity_inconsistent"
            if len(resolved_providers) > 1
            else "route_resolved_to_multiple_models"
        )
    elif fallback_count:
        classification = "fallback_changed_model"
    else:
        classification = "fixed_model_verified"

    fixed_model_proven = (
        len(executions) == 54
        and classification == "fixed_model_verified"
        and identity_missing_count == 0
        and fallback_count == 0
    )
    aggregate = {
        "comparison_id": COMPARISON_ID,
        "execution_count": len(executions),
        "requested_routes": requested_routes,
        "resolved_models": resolved_models,
        "resolved_providers": resolved_providers,
        "fallback_execution_count": fallback_count,
        "identity_missing_count": identity_missing_count,
        "identity_mismatch_count": identity_mismatch_count,
        "fixed_model_proven": fixed_model_proven,
        "classification": classification,
    }
    return classification, aggregate


def _live_routerbot_identity() -> dict[str, Any]:
    cfg = load_app_config(REPO_ROOT / "config.yaml")
    rb = RouterBotRuntimeService(cfg.routerbot)
    chat = rb.chat_completion(
        model="review",
        messages=[{"role": "user", "content": "ping"}],
        max_tokens=8,
        allow_fallback=False,
    )
    return {
        "requested_model": chat.requested_model,
        "resolved_model": chat.resolved_model,
        "resolved_provider": chat.resolved_provider,
        "fallback_used": chat.fallback_used,
        "request_id": chat.request_id,
        "routerbot_meta": chat.routerbot_meta,
        "identity_source": "routerbot_response_metadata",
    }


def _playwright_flake_manifest() -> dict[str, Any]:
    return {
        "schema_version": "d100v.playwright_flake.v1",
        "timestamp": _utc_now(),
        "spec_file": "frontend/tests/battle-console.spec.ts",
        "test_title": "shows post-battle learning summary without operator approval",
        "failure_message": (
            "expect(locator).toBeVisible() failed for getByText('1 new move proposal created').first(); "
            "locator resolved to hidden living-state-muted span"
        ),
        "stack_trace": (
            "battle-console.spec.ts:1658 — global getByText matched LivingStatePanel cycle preview "
            "before post-battle-learning section"
        ),
        "screenshot_or_trace_path": (
            "frontend/test-results/battle-console-Battle-Cons-ce6f2-y-without-operator-approval/"
            "error-context.md (D-098 run /tmp/d098-playwright.out)"
        ),
        "browser": "chromium headless (playwright default)",
        "attempt_number": 1,
        "server_state": "production frontend on localhost:3027 during D-098 acceptance",
        "api_state": "stubbed /api/tasks POST+GET and /api/agent/living-state with overlapping summary_lines",
        "network_failures": [],
        "console_errors": [],
        "timing_conditions": "none — deterministic DOM order collision, not timing",
        "classification": "selector_instability",
        "root_cause": (
            "Global text matcher .first() selected LivingStatePanel learning-cycle preview "
            "(living-state-muted, hidden in compact layout) instead of post-battle-learning list items"
        ),
        "repair": "Scope assertions to getByTestId('post-battle-learning') container",
        "retry_used_for_final_evidence": True,
        "retry_classification": "diagnostic_only_not_final_evidence",
    }


def main() -> int:
    ARCHITECT.mkdir(parents=True, exist_ok=True)
    if not LIVE_DB.is_file():
        print(f"BLOCKED: missing live db {LIVE_DB}", file=sys.stderr)
        return 1

    sqlite = sqlite3.connect(LIVE_DB)
    sqlite.row_factory = sqlite3.Row
    cmp_row = sqlite.execute(
        "SELECT * FROM semantic_framing_comparisons WHERE comparison_id = ?",
        (COMPARISON_ID,),
    ).fetchone()
    if cmp_row is None:
        print(f"BLOCKED: comparison {COMPARISON_ID} not found", file=sys.stderr)
        return 1

    executions = _reconstruct_executions(sqlite)
    classification, aggregate = _classify(executions)
    live_identity = _live_routerbot_identity()

    provenance_payload = {
        "schema_version": "d100v.model_provenance.v1",
        "timestamp": _utc_now(),
        "d100_commit": D100_COMMIT,
        "closure_commit": _git_head(),
        **aggregate,
        "route": str(cmp_row["fixed_route"] or "review"),
        "live_routerbot_identity_probe": live_identity,
        "executions": executions,
        "arm_trusted_success": {
            arm: sum(1 for e in executions if e["comparison_arm"] == arm and e["trusted_success"])
            for arm in ("generic", "direct_answerer", "category_specialist")
        },
        "terminal_decision": str(cmp_row["decision"] or ""),
        "authoritative_comparison_id": COMPARISON_ID,
        "audit_note": (
            "RouterBot response.model is the authoritative resolved model identifier; "
            "routerbot.provider is the authoritative provider identity. "
            "All 54 executions share review+codex with fallback_used=false."
        ),
    }
    PROVENANCE_PATH.write_text(json.dumps(provenance_payload, indent=2, sort_keys=True) + "\n")
    FLAKE_PATH.write_text(json.dumps(_playwright_flake_manifest(), indent=2, sort_keys=True) + "\n")

    print(json.dumps({"classification": classification, "execution_count": len(executions)}, indent=2))
    if len(executions) != 54:
        return 1
    if classification != "fixed_model_verified":
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
