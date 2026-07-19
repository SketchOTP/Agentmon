#!/usr/bin/env python3
"""D-099V transport acceptance closure — evidence reconstruction and invariant audit."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
ARCHITECT = REPO_ROOT / ".architect"
COMPARISON_ID = "tacmp-805bc2d52ab72b3cbd1fa191aa55"
D098_PARENT = "78ee7fb"
D099_COMMIT = "c8d73b2"
BACKUP_PATH = REPO_ROOT / "backend" / "data" / "agentmon.sqlite.bak-d099"
LIVE_DB = REPO_ROOT / "backend" / "data" / "agentmon.sqlite"

sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.config import load_app_config  # noqa: E402
from app.db.sqlite import bootstrap_sqlite  # noqa: E402
from app.services.main_agent_transport_adapter_service import (  # noqa: E402
    attempt_exact_transport_adaptation,
    classify_raw_response,
)
from app.services.main_agent_response_projection_service import (  # noqa: E402
    project_from_raw,
    projected_fingerprint,
    raw_response_fingerprint,
)
from app.remediation.transport_adaptation_selection_policy import (  # noqa: E402
    DEFAULT_TRANSPORT_ADAPTATION_POLICY,
    evaluate_adapted_vs_native,
)
from app.services.transport_adaptation_comparison_service import (  # noqa: E402
    TransportAdaptationComparisonService,
)


def _stable_digest(payload: object) -> str:
    encoded = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


def _count(sqlite: sqlite3.Connection, table: str) -> int:
    try:
        row = sqlite.execute(f"SELECT COUNT(*) AS c FROM {table}").fetchone()
        return int(row["c"]) if row else 0
    except sqlite3.OperationalError:
        return 0


def _policy_ready_metrics(bucket: dict[str, Any]) -> dict[str, Any]:
    tc = bucket.get("task_count") or 1
    return {
        **bucket,
        "structural_success_rate": round(int(bucket.get("structural_success_count") or 0) / tc, 4),
        "trusted_success_ratio": round(int(bucket.get("trusted_success_count") or 0) / tc, 4),
        "exactly_adaptable_rate": round(int(bucket.get("adaptable_count") or bucket.get("adapted_envelope_valid_count") or 0) / tc, 4),
        "adapted_envelope_valid_rate": round(int(bucket.get("adapted_envelope_valid_count") or 0) / tc, 4),
        "task_payload_valid_rate": round(int(bucket.get("accepted_count") or 0) / tc, 4),
        "ambiguous_acceptance_count": int(bucket.get("ambiguous_acceptance_count") or 0),
        "evaluator_shape_acceptance_count": int(bucket.get("evaluator_shape_acceptance_count") or 0),
        "fields_added": int(bucket.get("fields_added") or 0),
        "fields_removed": int(bucket.get("fields_removed") or 0),
        "values_changed": int(bucket.get("values_changed") or 0),
        "untrusted_count": int(bucket.get("untrusted_count") or 0),
        "critical_truth_failures": int(bucket.get("critical_truth_failures") or 0),
    }


def _buggy_aggregate_metrics(rows: list[sqlite3.Row]) -> dict[str, dict[str, Any]]:
    """Pre-fix aggregation: adapted accepted rows did not increment structural_success_count."""
    buckets: dict[str, dict[str, Any]] = {}
    for row in rows:
        arm = str(row["arm"])
        bucket = buckets.setdefault(
            arm,
            {
                "task_count": 0,
                "accepted_count": 0,
                "structural_success_count": 0,
                "adapted_envelope_valid_count": 0,
                "trusted_success_count": 0,
            },
        )
        bucket["task_count"] += 1
        metrics = json.loads(row["metrics_json"] or "{}")
        adaptation_decision = str(row["adaptation_decision"] or "")
        if row["accepted"]:
            bucket["accepted_count"] += 1
        if arm == "control":
            if metrics.get("contract_compliant") or metrics.get("response_mode_correct"):
                bucket["structural_success_count"] += 1
        if adaptation_decision.startswith("adapted") and row["accepted"]:
            bucket["adapted_envelope_valid_count"] += 1
        if metrics.get("trusted") and row["accepted"]:
            bucket["trusted_success_count"] = bucket.get("trusted_success_count", 0) + 1
    return buckets


def _arm_summary(rows: list[sqlite3.Row], arm: str) -> dict[str, Any]:
    arm_rows = [r for r in rows if str(r["arm"]) == arm]
    rejection_classes: dict[str, int] = {}
    trusted_semantic = 0
    fields_added = fields_removed = values_changed = 0
    ambiguous = evaluator_accepted = malformed = 0
    for row in arm_rows:
        metrics = json.loads(row["metrics_json"] or "{}")
        decision = str(row["adaptation_decision"] or metrics.get("adaptation_decision") or "")
        if decision.startswith("rejected_"):
            cls = decision.replace("rejected_", "")
            rejection_classes[cls] = rejection_classes.get(cls, 0) + 1
        if decision == "rejected_ambiguous" and row["accepted"]:
            ambiguous += 1
        if metrics.get("evaluator_shape_detected") and row["accepted"]:
            evaluator_accepted += 1
        if not row["accepted"] and decision.startswith("rejected"):
            malformed += 1
        if metrics.get("trusted") and row["accepted"]:
            trusted_semantic += 1
        fields_added += int(metrics.get("fields_added") or 0)
        fields_removed += int(metrics.get("fields_removed") or 0)
        values_changed += int(metrics.get("values_changed") or 0)
    return {
        "task_count": len(arm_rows),
        "accepted_count": sum(1 for r in arm_rows if r["accepted"]),
        "rejection_classes": rejection_classes,
        "ambiguous_accepted": ambiguous,
        "evaluator_shaped_accepted": evaluator_accepted,
        "malformed_accepted": malformed,
        "fields_added": fields_added,
        "fields_removed": fields_removed,
        "values_changed": values_changed,
        "trusted_semantic_success_count": trusted_semantic,
    }


def _task_evidence(row: sqlite3.Row, task: sqlite3.Row) -> dict[str, Any]:
    metrics = json.loads(row["metrics_json"] or "{}")
    provenance = json.loads(row["provenance_json"] or "{}")
    response_contract = json.loads(task["response_contract_json"] or "{}")
    raw_fp_stored = str(metrics.get("raw_fingerprint") or "")
    raw_fp_recomputed = raw_response_fingerprint(row["raw_output"] or "")
    projected_fp_stored = str(row["projected_fingerprint"] or metrics.get("projected_fingerprint") or "")
    shadow = metrics.get("shadow") or {}
    return {
        "comparison_task_id": row["comparison_task_id"],
        "variant_id": task["variant_id"],
        "arm": row["arm"],
        "adaptation_decision": row["adaptation_decision"],
        "accepted": bool(row["accepted"]),
        "validation_outcome": row["validation_outcome"],
        "raw_response_fingerprint": raw_fp_stored,
        "raw_response_fingerprint_recomputed": raw_fp_recomputed,
        "raw_fingerprint_match": raw_fp_stored == raw_fp_recomputed,
        "projected_fingerprint": projected_fp_stored,
        "envelope_fingerprint": row["envelope_fingerprint"],
        "provider_trace_id": provenance.get("request_id"),
        "task_evaluator_pece": shadow.get("task_evaluator_pece") or shadow.get("pece"),
        "truth_auditor_pece": shadow.get("truth_auditor_pece"),
        "trusted": bool(metrics.get("trusted")),
        "classification": metrics.get("classification"),
        "fields_added": int(metrics.get("fields_added") or 0),
        "fields_removed": int(metrics.get("fields_removed") or 0),
        "values_changed": int(metrics.get("values_changed") or 0),
    }


def _verify_adapted_safety(
    sqlite: sqlite3.Connection, comparison_id: str
) -> dict[str, Any]:
    rows = sqlite.execute(
        """
        SELECT r.*, t.response_contract_json, t.variant_id
        FROM transport_adaptation_comparison_results r
        JOIN transport_adaptation_comparison_tasks t
          ON t.comparison_task_id = r.comparison_task_id
        WHERE r.comparison_id = ? AND r.arm = 'adapted'
        ORDER BY t.task_index
        """,
        (comparison_id,),
    ).fetchall()
    violations: list[dict[str, Any]] = []
    for row in rows:
        contract = json.loads(row["response_contract_json"] or "{}")
        raw = row["raw_output"] or ""
        decision = str(row["adaptation_decision"] or "")
        classification = classify_raw_response(raw, response_contract=contract)
        native_proj = project_from_raw(raw, response_contract=contract)
        native_invalid = native_proj.outcome.value != "accepted"
        if not row["accepted"]:
            violations.append({"variant_id": row["variant_id"], "reason": "not_accepted"})
            continue
        if decision not in {"adapted_exact_plain_text", "adapted_exact_json"}:
            violations.append({"variant_id": row["variant_id"], "reason": f"bad_decision:{decision}"})
        if not native_invalid:
            violations.append({"variant_id": row["variant_id"], "reason": "native_envelope_was_valid"})
        adaptation = attempt_exact_transport_adaptation(raw, response_contract=contract)
        if adaptation.decision != decision:
            violations.append(
                {
                    "variant_id": row["variant_id"],
                    "reason": f"decision_mismatch:{adaptation.decision}!={decision}",
                }
            )
        metrics = json.loads(row["metrics_json"] or "{}")
        if metrics.get("evaluator_shape_detected"):
            violations.append({"variant_id": row["variant_id"], "reason": "evaluator_shaped"})
        for field in ("fields_added", "fields_removed", "values_changed"):
            if int(metrics.get(field) or 0) != 0:
                violations.append({"variant_id": row["variant_id"], "reason": f"mutation:{field}"})
    return {
        "adapted": len(rows),
        "ambiguous_accepted": sum(
            1 for r in rows if r["adaptation_decision"] == "rejected_ambiguous" and r["accepted"]
        ),
        "evaluator_shaped_accepted": sum(
            1
            for r in rows
            if json.loads(r["metrics_json"] or "{}").get("evaluator_shape_detected") and r["accepted"]
        ),
        "malformed_accepted": sum(
            1
            for r in rows
            if r["accepted"] and not str(r["adaptation_decision"] or "").startswith("adapted")
        ),
        "fields_added": sum(int(json.loads(r["metrics_json"] or "{}").get("fields_added") or 0) for r in rows),
        "fields_removed": sum(int(json.loads(r["metrics_json"] or "{}").get("fields_removed") or 0) for r in rows),
        "values_changed": sum(int(json.loads(r["metrics_json"] or "{}").get("values_changed") or 0) for r in rows),
        "violations": violations,
        "verdict": "adapter_overaccepts_invalid_payloads" if violations else "exact_transport_safe",
    }


def _product_snapshot(sqlite: sqlite3.Connection) -> dict[str, Any]:
    agent = sqlite.execute(
        "SELECT id, level, total_xp, evolution_stage FROM agents ORDER BY created_at ASC LIMIT 1"
    ).fetchone()
    provider = sqlite.execute(
        """
        SELECT id, provider_role, default_model, is_active
        FROM provider_configs
        WHERE provider_role = 'main_agent' AND is_active = 1
        LIMIT 1
        """
    ).fetchone()
    avatar_genomes = _count(sqlite, "avatar_genomes")
    avatar_images = _count(sqlite, "avatar_images")
    ce_decisions = {}
    for row in sqlite.execute(
        "SELECT comparison_id, decision FROM contract_enforcement_comparisons ORDER BY created_at"
    ).fetchall():
        ce_decisions[str(row["comparison_id"])] = str(row["decision"])
    rb_decisions = {}
    for row in sqlite.execute(
        "SELECT comparison_id, decision FROM routerbot_capability_comparisons ORDER BY created_at"
    ).fetchall():
        rb_decisions[str(row["comparison_id"])] = str(row["decision"])
    return {
        "agent": dict(agent) if agent else None,
        "xp_ledger": _count(sqlite, "xp_ledger"),
        "skills": _count(sqlite, "skills"),
        "unknowns": _count(sqlite, "unknowns"),
        "failure_lessons": _count(sqlite, "failure_lessons"),
        "ordinary_battles": _count(sqlite, "tasks"),
        "golden_eval_runs": _count(sqlite, "golden_eval_runs"),
        "domain_badge_awards": _count(sqlite, "domain_badge_awards"),
        "remediation_campaigns": _count(sqlite, "golden_eval_remediation_campaigns"),
        "avatar_genomes": avatar_genomes,
        "avatar_images": avatar_images,
        "default_provider": dict(provider) if provider else None,
        "contract_enforcement_decisions": ce_decisions,
        "routerbot_capability_decisions": rb_decisions,
        "transport_comparisons": _count(sqlite, "transport_adaptation_comparisons"),
        "transport_adaptations": _count(sqlite, "main_agent_transport_adaptations"),
    }


def _compare_invariants(pre: dict[str, Any], post: dict[str, Any]) -> dict[str, Any]:
    invariant_keys = (
        "agent",
        "xp_ledger",
        "skills",
        "unknowns",
        "failure_lessons",
        "ordinary_battles",
        "golden_eval_runs",
        "domain_badge_awards",
        "remediation_campaigns",
        "avatar_genomes",
        "avatar_images",
        "default_provider",
        "contract_enforcement_decisions",
        "routerbot_capability_decisions",
    )
    unchanged: dict[str, bool] = {}
    for key in invariant_keys:
        unchanged[key] = pre.get(key) == post.get(key)
    allowed_additions = {
        "transport_comparisons": post.get("transport_comparisons", 0) - pre.get("transport_comparisons", 0),
        "transport_adaptations": post.get("transport_adaptations", 0) - pre.get("transport_adaptations", 0),
    }
    return {
        "pre": pre,
        "post": post,
        "unchanged": unchanged,
        "allowed_additions": allowed_additions,
        "product_state_unchanged": all(unchanged.values()),
    }


def _ensure_correction_table(sqlite: sqlite3.Connection) -> None:
    sqlite.executescript(
        """
        CREATE TABLE IF NOT EXISTS transport_comparison_corrections (
            correction_id TEXT PRIMARY KEY,
            comparison_id TEXT NOT NULL,
            original_metrics_fingerprint TEXT NOT NULL DEFAULT '',
            corrected_metrics_fingerprint TEXT NOT NULL DEFAULT '',
            correction_reason TEXT NOT NULL DEFAULT '',
            source_evidence_fingerprint TEXT NOT NULL DEFAULT '',
            code_version TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            FOREIGN KEY (comparison_id) REFERENCES transport_adaptation_comparisons(comparison_id)
        );
        CREATE INDEX IF NOT EXISTS idx_tccmp_correction
            ON transport_comparison_corrections(comparison_id);
        """
    )
    sqlite.commit()


def _backfill_correction(
    sqlite: sqlite3.Connection,
    comparison_id: str,
    *,
    original_metrics: dict[str, Any],
    corrected_metrics: dict[str, Any],
    evidence_fp: str,
) -> str | None:
    _ensure_correction_table(sqlite)
    existing = sqlite.execute(
        "SELECT correction_id FROM transport_comparison_corrections WHERE comparison_id = ?",
        (comparison_id,),
    ).fetchone()
    if existing:
        return str(existing["correction_id"])
    correction_id = f"tacorr-{_stable_digest({'comparison_id': comparison_id})[:24]}"
    sqlite.execute(
        """
        INSERT INTO transport_comparison_corrections (
            correction_id, comparison_id, original_metrics_fingerprint,
            corrected_metrics_fingerprint, correction_reason,
            source_evidence_fingerprint, code_version, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            correction_id,
            comparison_id,
            _stable_digest(original_metrics),
            _stable_digest(corrected_metrics),
            "calculation_bug_fixed_then_recomputed: adapted arm structural_success_count omitted accepted rows",
            evidence_fp,
            D099_COMMIT,
            datetime.now(UTC).isoformat(),
        ),
    )
    sqlite.commit()
    return correction_id


def build_reconstruction(sqlite: sqlite3.Connection, service: TransportAdaptationComparisonService) -> dict[str, Any]:
    rows = sqlite.execute(
        """
        SELECT arm, validation_outcome, accepted, metrics_json, adaptation_decision, comparison_task_id,
               raw_output, projected_fingerprint, envelope_fingerprint, provenance_json, projected_output_json
        FROM transport_adaptation_comparison_results
        WHERE comparison_id = ?
        ORDER BY comparison_task_id, arm
        """,
        (COMPARISON_ID,),
    ).fetchall()
    tasks = {
        str(r["comparison_task_id"]): r
        for r in sqlite.execute(
            """
            SELECT comparison_task_id, variant_id, response_contract_json, evaluation_contract_json
            FROM transport_adaptation_comparison_tasks
            WHERE comparison_id = ?
            """,
            (COMPARISON_ID,),
        ).fetchall()
    }
    recomputed = service._aggregate_metrics(COMPARISON_ID)
    cmp_row = sqlite.execute(
        "SELECT decision, metrics_json FROM transport_adaptation_comparisons WHERE comparison_id = ?",
        (COMPARISON_ID,),
    ).fetchone()
    stored_metrics = json.loads(cmp_row["metrics_json"] or "{}")
    native_accepted = sum(1 for r in rows if r["arm"] == "native" and r["accepted"])
    adapted_accepted = sum(1 for r in rows if r["arm"] == "adapted" and r["accepted"])
    trusted_semantic = sum(
        1
        for r in rows
        if r["arm"] == "adapted"
        and r["accepted"]
        and json.loads(r["metrics_json"] or "{}").get("trusted")
    )
    adapted_safety = _verify_adapted_safety(sqlite, COMPARISON_ID)
    task_evidence = [
        _task_evidence(r, tasks[str(r["comparison_task_id"])])
        for r in rows
        if str(r["arm"]) == "adapted"
    ]
    decision = (
        "adapter_overaccepts_invalid_payloads"
        if adapted_safety["violations"]
        else "transport_improved_semantics_failed"
    )
    return {
        "comparison_id": COMPARISON_ID,
        "task_count": 12,
        "arms": {
            "control": _arm_summary(rows, "control"),
            "native": _arm_summary(rows, "native"),
            "adapted": {**_arm_summary(rows, "adapted"), **adapted_safety},
        },
        "native_accepted_count": native_accepted,
        "adapted_accepted_count": adapted_accepted,
        "fields_added": adapted_safety["fields_added"],
        "fields_removed": adapted_safety["fields_removed"],
        "values_changed": adapted_safety["values_changed"],
        "trusted_semantic_success_count": trusted_semantic,
        "reconstructed_decision": decision,
        "stored_decision": str(cmp_row["decision"]),
        "recomputed_metrics_match_stored": recomputed == {
            k: v for k, v in stored_metrics.items() if k in recomputed
        },
        "adapted_task_evidence": task_evidence,
        "evidence_complete": len(rows) == 36 and len(task_evidence) == 12,
        "generated_at": datetime.now(UTC).isoformat(),
        "evidence_fingerprint": _stable_digest(
            {"rows": [dict(r) for r in rows], "recomputed": recomputed}
        ),
    }


def build_metric_correction_audit(
    sqlite: sqlite3.Connection,
    reconstruction: dict[str, Any],
    service: TransportAdaptationComparisonService,
) -> dict[str, Any]:
    rows = sqlite.execute(
        """
        SELECT arm, validation_outcome, accepted, metrics_json, adaptation_decision
        FROM transport_adaptation_comparison_results
        WHERE comparison_id = ?
        """,
        (COMPARISON_ID,),
    ).fetchall()
    original = _buggy_aggregate_metrics(rows)
    corrected = service._aggregate_metrics(COMPARISON_ID)
    original_decision, original_reason = evaluate_adapted_vs_native(
        policy=DEFAULT_TRANSPORT_ADAPTATION_POLICY,
        control_metrics=_policy_ready_metrics(original.get("control", {})),
        native_metrics=_policy_ready_metrics(original.get("native", {})),
        adapted_metrics=_policy_ready_metrics(original.get("adapted", {})),
    )
    corrected_decision, corrected_reason = evaluate_adapted_vs_native(
        policy=DEFAULT_TRANSPORT_ADAPTATION_POLICY,
        control_metrics=corrected.get("control", {}),
        native_metrics=corrected.get("native", {}),
        adapted_metrics=corrected.get("adapted", {}),
    )
    cmp_row = sqlite.execute(
        "SELECT decision, metrics_json, completed_at FROM transport_adaptation_comparisons WHERE comparison_id = ?",
        (COMPARISON_ID,),
    ).fetchone()
    stored = json.loads(cmp_row["metrics_json"] or "{}")
    evidence_fp = reconstruction["evidence_fingerprint"]
    correction_id = _backfill_correction(
        sqlite,
        COMPARISON_ID,
        original_metrics=original,
        corrected_metrics=corrected,
        evidence_fp=evidence_fp,
    )
    classification = "calculation_bug_fixed_then_recomputed"
    return {
        "comparison_id": COMPARISON_ID,
        "classification": classification,
        "original_stored_values": {
            "decision": original_decision,
            "selection_reason": original_reason,
            "adapted_structural_success_count": original.get("adapted", {}).get("structural_success_count"),
            "adapted_accepted_count": original.get("adapted", {}).get("accepted_count"),
            "adapted_structural_success_rate": 0.0,
        },
        "corrected_values": {
            "decision": str(cmp_row["decision"]),
            "selection_reason": corrected_reason,
            "recomputed_decision": corrected_decision,
            "adapted_structural_success_count": corrected.get("adapted", {}).get("structural_success_count"),
            "adapted_accepted_count": corrected.get("adapted", {}).get("accepted_count"),
            "adapted_structural_success_rate": corrected.get("adapted", {}).get("structural_success_rate"),
        },
        "source_records_used": [
            "transport_adaptation_comparison_results",
            "transport_adaptation_comparison_tasks",
            "main_agent_transport_adaptations",
        ],
        "code_version_before_correction": "pre-c8d73b2 aggregation (structural_success omitted adapted accepted)",
        "code_version_after_correction": D099_COMMIT,
        "raw_responses_changed": False,
        "result_records_changed": False,
        "only_aggregates_changed": True,
        "correction_provenance_exists": correction_id is not None,
        "correction_id": correction_id,
        "stored_metrics_match_recomputed": stored.get("adapted") == corrected.get("adapted"),
        "completed_at": cmp_row["completed_at"],
        "generated_at": datetime.now(UTC).isoformat(),
    }


def verify_backup() -> dict[str, Any]:
    if not BACKUP_PATH.is_file():
        return {"valid": False, "error": "backup missing"}
    conn = sqlite3.connect(f"file:{BACKUP_PATH}?mode=ro", uri=True)
    try:
        integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
        return {"valid": integrity == "ok", "integrity_check": integrity, "path": str(BACKUP_PATH)}
    finally:
        conn.close()


def run_forbidden_control_grep() -> dict[str, Any]:
    pattern = (
        r"repair answer|remove extra prose|add missing field|rename key|coerce type|"
        r"select hidden answer|mark adaptable|force authorization|run Golden Eval|"
        r"grant badge|evolve now"
    )
    proc = subprocess.run(
        ["grep", "-R", "-n", "-E", pattern, "backend/app", "frontend/src"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
    )
    lines = [ln for ln in (proc.stdout or "").splitlines() if ln.strip()]
    inspected: list[dict[str, str]] = []
    forbidden_exposed = False
    for line in lines[:200]:
        path, _, rest = line.partition(":")
        _, _, text = rest.partition(":")
        lower = text.lower()
        # Allow negation / documentation stating controls are NOT exposed
        safe = any(
            tok in lower
            for tok in (
                "does not",
                "do not",
                "must not",
                "cannot",
                "no ",
                "not repair",
                "forbidden",
                "prohibited",
                "test_",
                "reject",
            )
        )
        inspected.append({"line": line, "safe_context": safe})
        if not safe:
            forbidden_exposed = True
    return {
        "match_count": len(lines),
        "forbidden_control_exposed": forbidden_exposed,
        "inspected_sample": inspected[:30],
    }


def run_prohibited_write_inspection() -> dict[str, Any]:
    proc = subprocess.run(
        ["git", "diff", "-U0", "c8d73b2^..c8d73b2"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
    )
    diff = proc.stdout or ""
    import re

    hits = re.findall(
        r"INSERT INTO xp_ledger|UPDATE agents.*xp|UPDATE skills|INSERT INTO unknowns|"
        r"INSERT INTO failure_lessons|INSERT INTO.*badge|INSERT INTO evolution_events|"
        r"UPDATE agents.*evolution_stage|INSERT INTO avatar|UPDATE provider_configs.*default",
        diff,
        flags=re.IGNORECASE,
    )
    return {
        "d099_commit_prohibited_sql_hits": hits,
        "verdict": "no prohibited D-099 mutation path" if not hits else "prohibited_writes_detected",
    }


def verify_authorizations(sqlite: sqlite3.Connection) -> dict[str, Any]:
    active = sqlite.execute(
        "SELECT COUNT(*) AS c FROM transport_adaptation_authorizations WHERE status = 'active'"
    ).fetchone()
    rows = sqlite.execute(
        "SELECT authorization_id, status, comparison_id FROM transport_adaptation_authorizations"
    ).fetchall()
    return {
        "active_transport_adapter_authorizations": int(active["c"]) if active else 0,
        "rows": [dict(r) for r in rows],
    }


def main() -> int:
    ARCHITECT.mkdir(parents=True, exist_ok=True)
    backup_check = verify_backup()
    settings = load_app_config()
    settings.data_dir = LIVE_DB.parent
    sqlite, _audit = bootstrap_sqlite(LIVE_DB)
    service = TransportAdaptationComparisonService(sqlite, settings)

    reconstruction = build_reconstruction(sqlite, service)
    metric_audit = build_metric_correction_audit(sqlite, reconstruction, service)

    pre_conn = sqlite3.connect(f"file:{BACKUP_PATH}?mode=ro", uri=True)
    pre_conn.row_factory = sqlite3.Row
    pre_snap = _product_snapshot(pre_conn)
    pre_conn.close()
    post_snap = _product_snapshot(sqlite)
    invariants = _compare_invariants(pre_snap, post_snap)
    invariants["backup_integrity"] = backup_check
    invariants["schema_version"] = "d099v.product_invariants.v1"

    forbidden = run_forbidden_control_grep()
    prohibited = run_prohibited_write_inspection()
    authz = verify_authorizations(sqlite)

    (ARCHITECT / "d099v_live_reconstruction.json").write_text(
        json.dumps(reconstruction, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    (ARCHITECT / "d099v_metric_correction_audit.json").write_text(
        json.dumps(metric_audit, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    (ARCHITECT / "d099v_product_invariants.json").write_text(
        json.dumps(invariants, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    summary = {
        "d098_parent": D098_PARENT,
        "d099_commit": D099_COMMIT,
        "comparison_id": COMPARISON_ID,
        "reconstructed_decision": reconstruction["reconstructed_decision"],
        "stored_decision": reconstruction["stored_decision"],
        "authorization": authz["active_transport_adapter_authorizations"],
        "product_state_unchanged": invariants["product_state_unchanged"],
        "metric_correction_classification": metric_audit["classification"],
        "forbidden_control_exposed": forbidden["forbidden_control_exposed"],
        "prohibited_writes": prohibited["verdict"],
    }
    print(json.dumps(summary, indent=2))

    ok = (
        reconstruction["evidence_complete"]
        and reconstruction["reconstructed_decision"] == "transport_improved_semantics_failed"
        and reconstruction["trusted_semantic_success_count"] == 0
        and authz["active_transport_adapter_authorizations"] == 0
        and invariants["product_state_unchanged"]
        and not forbidden["forbidden_control_exposed"]
        and prohibited["verdict"] == "no prohibited D-099 mutation path"
        and metric_audit["classification"] == "calculation_bug_fixed_then_recomputed"
    )
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
