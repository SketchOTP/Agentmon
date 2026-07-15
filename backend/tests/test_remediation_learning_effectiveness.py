"""Deterministic reconstruction + diagnosis tests for D-094 learning trace.

These are self-contained unit tests over an in-memory SQLite database so they do
not depend on the Kuzu graph runtime. They prove the read-only trace service
reconstructs an existing campaign in deterministic order and classifies the
absent-learning root cause without ever mutating persisted state.
"""

from __future__ import annotations

import json
import sqlite3

import pytest

from app.services.remediation_learning_trace_service import (
    CLASSIFICATION_ARTIFACT_AVAILABLE_NOT_CONSUMED,
    CLASSIFICATION_BEHAVIOR_IMPROVING,
    CLASSIFICATION_LEARNING_CYCLE_FAILED,
    CLASSIFICATION_LEARNING_CYCLE_SKIPPED,
    CLASSIFICATION_NO_LEARNING_ARTIFACT,
    CLASSIFICATION_NO_LEARNING_CYCLE,
    RemediationLearningTraceService,
)

CAMPAIGN_ID = "grc-test-campaign"
SOURCE_RUN = "ger-test-run"
_TS = "2026-07-14T13:45:{:02d}.000000+00:00"


def _conn() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE golden_eval_remediation_campaigns (
            campaign_id TEXT PRIMARY KEY, agent_id TEXT, source_run_id TEXT,
            suite_id TEXT, suite_version TEXT, campaign_request_id TEXT,
            status TEXT, policy_version TEXT
        );
        CREATE TABLE golden_eval_remediation_campaign_tasks (
            remediation_task_id TEXT PRIMARY KEY, campaign_id TEXT, gap_id TEXT,
            taxonomy_category TEXT, variant_id TEXT, battle_task_id TEXT,
            outcome_classification TEXT, outcome_json TEXT, created_at TEXT
        );
        CREATE TABLE tasks (id TEXT PRIMARY KEY, status TEXT);
        CREATE TABLE task_attempts (
            id TEXT PRIMARY KEY, task_id TEXT, output TEXT, created_at TEXT
        );
        CREATE TABLE evaluations (
            id TEXT PRIMARY KEY, task_attempt_id TEXT, verdict TEXT,
            hallucination_detected INTEGER, fake_source_detected INTEGER,
            created_at TEXT
        );
        CREATE TABLE truth_audits (
            id TEXT PRIMARY KEY, task_attempt_id TEXT,
            hallucination_detected INTEGER, fake_source_detected INTEGER,
            created_at TEXT
        );
        CREATE TABLE provider_evaluator_confidence_evidence (
            evidence_id TEXT PRIMARY KEY, evaluation_type TEXT, evaluation_id TEXT,
            schema_validation_status TEXT, reliability_status TEXT,
            structured_output_valid INTEGER, created_at TEXT
        );
        CREATE TABLE skill_usage (
            id TEXT PRIMARY KEY, skill_id TEXT, task_id TEXT, selected INTEGER,
            applied INTEGER, helped INTEGER, hurt INTEGER, created_at TEXT
        );
        CREATE TABLE unknowns (id TEXT PRIMARY KEY, task_id TEXT, created_at TEXT);
        CREATE TABLE skills (id TEXT PRIMARY KEY, status TEXT, created_at TEXT);
        CREATE TABLE audit_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT, actor TEXT, action TEXT,
            resource TEXT, details_json TEXT, outcome TEXT, created_at TEXT
        );
        CREATE TABLE failure_lessons (
            lesson_id TEXT PRIMARY KEY, agent_id TEXT, lesson_type TEXT,
            capability_category TEXT, domain TEXT, generalized_instruction TEXT,
            applicability_tags_json TEXT, output_contract_tags_json TEXT,
            source_battle_count INTEGER, trusted_evidence_count INTEGER,
            source_mode TEXT, status TEXT, trust_status TEXT, rejection_reason TEXT,
            created_at TEXT, last_supported_at TEXT, schema_version TEXT,
            content_fingerprint TEXT
        );
        CREATE TABLE failure_lesson_evidence (
            evidence_link_id TEXT PRIMARY KEY, lesson_id TEXT, battle_id TEXT,
            task_id TEXT, task_evaluation_id TEXT, truth_audit_id TEXT,
            task_pece_id TEXT, truth_pece_id TEXT, failure_code TEXT,
            failure_category TEXT, evidence_fingerprint TEXT, created_at TEXT
        );
        CREATE TABLE failure_lesson_retrieval_events (
            retrieval_event_id TEXT PRIMARY KEY, agent_id TEXT, battle_id TEXT,
            task_id TEXT, lesson_id TEXT, retrieval_rank INTEGER,
            relevance_score REAL, retrieval_reason TEXT, context_fingerprint TEXT,
            created_at TEXT, schema_version TEXT
        );
        """
    )
    conn.execute(
        "INSERT INTO golden_eval_remediation_campaigns VALUES (?,?,?,?,?,?,?,?)",
        (CAMPAIGN_ID, "agent-1", SOURCE_RUN, "core-specialist", "1", "req-1", "completed", "ge-remediation-v1"),
    )
    return conn


def _battle(
    conn: sqlite3.Connection,
    *,
    idx: int,
    category: str = "formatting",
    verdict: str = "fail",
    eval_decision: str = "trusted",
    cycle: str = "completed_empty",
    lifecycle_changes: int = 0,
    proposals: int = 0,
) -> str:
    """Insert one reconstructable battle and return its battle_task_id."""
    battle_id = f"battle-{idx}"
    attempt_id = f"att-{idx}"
    eval_id = f"eval-{idx}"
    conn.execute("INSERT INTO tasks VALUES (?,?)", (battle_id, "completed"))
    conn.execute(
        "INSERT INTO task_attempts VALUES (?,?,?,?)",
        (attempt_id, battle_id, '{"status":"ok"}', _TS.format(idx * 2)),
    )
    conn.execute(
        "INSERT INTO evaluations VALUES (?,?,?,?,?,?)",
        (eval_id, attempt_id, verdict, 0, 0, _TS.format(idx * 2)),
    )
    conn.execute(
        "INSERT INTO provider_evaluator_confidence_evidence VALUES (?,?,?,?,?,?,?)",
        (f"pece-{idx}", "task_evaluator", eval_id, "valid", "reliable", 1, _TS.format(idx * 2)),
    )
    outcome = {
        "pece_evaluator_decision": eval_decision,
        "pece_truth_decision": "trusted",
    }
    classification = "trusted_success" if verdict == "pass" else "trusted_failure"
    conn.execute(
        "INSERT INTO golden_eval_remediation_campaign_tasks VALUES (?,?,?,?,?,?,?,?,?)",
        (
            f"grt-{idx}", CAMPAIGN_ID, f"gap-{category}", category, f"var-{idx}",
            battle_id, classification, json.dumps(outcome), _TS.format(idx * 2),
        ),
    )
    if cycle != "none":
        if cycle == "skipped":
            details = {"cycle_ran": False, "skipped_reason": "xp_sync_not_succeeded", "errors": []}
            outcome_col = "success"
        elif cycle == "failed":
            details = {"cycle_ran": True, "cycle_reason": "scored_battle_completed",
                       "errors": ["skillsmith_scan: boom"], "proposals_created": 0}
            outcome_col = "failure"
        elif cycle == "completed_with_artifact":
            details = {
                "cycle_ran": True, "cycle_reason": "scored_battle_completed", "errors": [],
                "proposals_created": proposals,
                "probation_decisions": {"promoted_to_active": lifecycle_changes},
            }
            outcome_col = "success"
        else:  # completed_empty
            details = {"cycle_ran": True, "cycle_reason": "scored_battle_completed",
                       "errors": [], "proposals_created": 0}
            outcome_col = "success"
        conn.execute(
            "INSERT INTO audit_log (actor, action, resource, details_json, outcome, created_at) "
            "VALUES (?,?,?,?,?,?)",
            ("post_battle_learning", "post_battle_learning_cycle", f"task:{battle_id}",
             json.dumps(details), outcome_col, _TS.format(idx * 2 + 1)),
        )
    conn.commit()
    return battle_id


def _all_row_counts(conn: sqlite3.Connection) -> dict[str, int]:
    tables = [
        "golden_eval_remediation_campaigns", "golden_eval_remediation_campaign_tasks",
        "tasks", "task_attempts", "evaluations", "truth_audits",
        "provider_evaluator_confidence_evidence", "skill_usage", "unknowns",
        "skills", "audit_log",
    ]
    return {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in tables}


# ------------------------------------------------------------------ proofs


def test_reconstructs_all_battles_in_deterministic_order():
    conn = _conn()
    for i in range(1, 12):
        _battle(conn, idx=i, category="formatting" if i <= 5 else "simple_factual")
    trace = RemediationLearningTraceService(conn).build_trace(CAMPAIGN_ID)
    assert trace is not None
    assert trace["battle_count"] == 11
    order = [b["order_index"] for b in trace["ordered_battles"]]
    assert order == sorted(order)
    # deterministic: two builds produce identical fingerprint
    trace2 = RemediationLearningTraceService(conn).build_trace(CAMPAIGN_ID)
    assert trace["trace_fingerprint"] == trace2["trace_fingerprint"]


def test_eval_truth_pece_linkage_reconstructed():
    conn = _conn()
    _battle(conn, idx=1)
    battle = RemediationLearningTraceService(conn).build_trace(CAMPAIGN_ID)["ordered_battles"][0]
    assert battle["task_evaluation"]["evaluation_id"] == "eval-1"
    assert battle["task_evaluation"]["confidence_evidence_id"] == "pece-1"
    assert battle["task_evaluation"]["confidence_decision"] == "trusted"
    assert battle["task_evaluation"]["result"] == "failure"


def test_learning_cycle_states_distinguished():
    conn = _conn()
    _battle(conn, idx=1, cycle="none")
    _battle(conn, idx=2, cycle="skipped")
    _battle(conn, idx=3, cycle="failed")
    _battle(conn, idx=4, cycle="completed_empty")
    battles = RemediationLearningTraceService(conn).build_trace(CAMPAIGN_ID)["ordered_battles"]
    by_id = {b["battle_id"]: b for b in battles}
    assert by_id["battle-1"]["learning_cycle"]["status"] == "no_learning_cycle"
    assert by_id["battle-2"]["learning_cycle"]["status"] == "skipped"
    assert by_id["battle-3"]["learning_cycle"]["status"] == "failed"
    assert by_id["battle-4"]["learning_cycle"]["status"] == "completed"


def test_no_learning_artifact_when_cycle_ran_but_empty():
    conn = _conn()
    for i in range(1, 12):
        _battle(conn, idx=i)
    trace = RemediationLearningTraceService(conn).build_trace(CAMPAIGN_ID)
    assert all(b["diagnoses"] == [CLASSIFICATION_NO_LEARNING_ARTIFACT] for b in trace["ordered_battles"])
    assert trace["campaign_classification"]["classification"] == CLASSIFICATION_NO_LEARNING_ARTIFACT


def test_missing_persisted_artifact_is_inconsistent_with_provider_limit():
    conn = _conn()
    for i in range(1, 4):
        _battle(conn, idx=i)
    trace = RemediationLearningTraceService(conn).build_trace(CAMPAIGN_ID)
    cc = trace["campaign_classification"]
    assert cc["provider_capability_limit_permitted"] is False
    assert "no_relevant_artifact_persisted" in cc["provider_capability_limit_blocked_reasons"]
    assert "no_artifact_available" in cc["provider_capability_limit_blocked_reasons"]


def test_eligible_and_consumed_artifacts_are_distinct():
    conn = _conn()
    # pre-existing active skill (eligible) but never selected/applied for the battle
    conn.execute("INSERT INTO skills VALUES (?,?,?)", ("skill-A", "active", _TS.format(0)))
    conn.commit()
    _battle(conn, idx=1)
    battle = RemediationLearningTraceService(conn).build_trace(CAMPAIGN_ID)["ordered_battles"][0]
    assert "skill-A" in battle["eligible_artifact_ids"]
    assert battle["consumed_artifact_ids"] == []


def test_skill_consumption_proven_through_usage_provenance():
    conn = _conn()
    battle_id = _battle(conn, idx=1)
    conn.execute("INSERT INTO skills VALUES (?,?,?)", ("skill-A", "active", _TS.format(0)))
    conn.execute(
        "INSERT INTO skill_usage VALUES (?,?,?,?,?,?,?,?)",
        ("su-1", "skill-A", battle_id, 1, 1, 1, 0, _TS.format(2)),
    )
    conn.commit()
    battle = RemediationLearningTraceService(conn).build_trace(CAMPAIGN_ID)["ordered_battles"][0]
    assert "skill-A" in battle["consumed_artifact_ids"]
    assert battle["selected_moves"][0]["applied"] is True


def test_stale_state_detected_when_learning_follows_next_attempt():
    conn = _conn()
    # battle-1 learning cycle timestamped AFTER battle-2 attempt -> out of order
    b1 = _battle(conn, idx=1, cycle="none")
    conn.execute(
        "INSERT INTO audit_log (actor, action, resource, details_json, outcome, created_at) "
        "VALUES (?,?,?,?,?,?)",
        ("post_battle_learning", "post_battle_learning_cycle", f"task:{b1}",
         json.dumps({"cycle_ran": True, "errors": []}), "success", _TS.format(30)),
    )
    _battle(conn, idx=2)
    conn.commit()
    sp = RemediationLearningTraceService(conn).build_trace(CAMPAIGN_ID)["state_propagation"]
    assert sp["post_battle_learning_completed_before_next_task"] is False
    assert sp["launched_later_task_before_learning_completed"] is True


def test_fresh_state_loaded_when_learning_precedes_next_task():
    conn = _conn()
    for i in range(1, 4):
        _battle(conn, idx=i)
    sp = RemediationLearningTraceService(conn).build_trace(CAMPAIGN_ID)["state_propagation"]
    assert sp["post_battle_learning_completed_before_next_task"] is True
    assert sp["fresh_state_loaded_between_tasks"] is True
    # structural broken connection: main-agent context never consumes memories
    assert sp["context_consumes_memory_artifacts"] is False


def test_available_not_consumed_when_lifecycle_change_but_no_later_use():
    conn = _conn()
    _battle(conn, idx=1, cycle="completed_with_artifact", lifecycle_changes=1, proposals=1)
    battle = RemediationLearningTraceService(conn).build_trace(CAMPAIGN_ID)["ordered_battles"][0]
    assert battle["diagnoses"] == [CLASSIFICATION_ARTIFACT_AVAILABLE_NOT_CONSUMED]


def test_behavior_improving_when_trusted_success_present():
    conn = _conn()
    _battle(conn, idx=1, verdict="fail")
    _battle(conn, idx=2, verdict="pass", eval_decision="trusted")
    trace = RemediationLearningTraceService(conn).build_trace(CAMPAIGN_ID)
    assert trace["campaign_classification"]["classification"] == CLASSIFICATION_BEHAVIOR_IMPROVING
    assert trace["campaign_classification"]["trusted_success_count"] == 1


def test_untrusted_result_not_counted_as_improvement():
    conn = _conn()
    _battle(conn, idx=1, verdict="pass", eval_decision="untrusted")
    trace = RemediationLearningTraceService(conn).build_trace(CAMPAIGN_ID)
    assert trace["campaign_classification"]["trusted_success_count"] == 0


def test_service_is_read_only():
    conn = _conn()
    for i in range(1, 6):
        _battle(conn, idx=i)
    before = _all_row_counts(conn)
    RemediationLearningTraceService(conn).build_trace(CAMPAIGN_ID)
    after = _all_row_counts(conn)
    assert before == after


def test_unknown_campaign_returns_none():
    conn = _conn()
    assert RemediationLearningTraceService(conn).build_trace("grc-does-not-exist") is None


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
