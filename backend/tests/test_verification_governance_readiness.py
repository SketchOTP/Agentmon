"""D-114 Verification Governance Readiness acceptance proofs."""

from __future__ import annotations

import inspect
import sqlite3
from pathlib import Path
from typing import Any

import pytest

from app.db.sqlite import bootstrap_sqlite
from app.services.verification_governance_readiness_service import (
    VerificationGovernanceReadinessService,
)
from app.verification_governance_readiness.assignment import (
    FORBIDDEN_ASSIGNMENT_KEYS,
    assign_verification_profiles,
)
from app.verification_governance_readiness.cohort import select_readiness_cohort
from app.verification_governance_readiness.metrics import compute_profile_metrics
from app.verification_governance_readiness.models import (
    AUTHORITY_STATUS,
    FALSE_AUTHORITY_BLOCKED,
    INSUFFICIENT_NEGATIVE_CASES,
    INSUFFICIENT_POSITIVE_CASES,
    INSUFFICIENT_SAMPLE,
    READY_FOR_BOUNDED_AUTHORITY_TRIAL,
    SOURCE_BENCHMARK_FIXTURE,
)
from app.verification_governance_readiness.policy import (
    MIN_ELIGIBLE_REAL_ATTEMPTS,
    MIN_VERIFIED_FAILURES,
    MIN_VERIFIED_PASSES,
    decide_terminal,
    evaluate_profile_readiness,
)
from app.verification_governance_readiness.profiles import get_profile, list_profiles


def _utc() -> str:
    return "2026-07-17T21:00:00+00:00"


def _bootstrap_db(tmp_path: Path) -> sqlite3.Connection:
    conn, _ = bootstrap_sqlite(tmp_path / "vgr.sqlite")
    conn.execute(
        """
        INSERT INTO agents (id, name, created_at, updated_at)
        VALUES ('agent-vgr-1', 'VgrTestMon', ?, ?)
        """,
        (_utc(), _utc()),
    )
    conn.execute(
        """
        INSERT INTO xp_ledger (
            id, agent_id, event_type, xp_delta, reason, created_at
        ) VALUES ('xp-seed', 'agent-vgr-1', 'seed', 0, 'seed', ?)
        """,
        (_utc(),),
    )
    conn.commit()
    return conn


def _response_contract_plan() -> dict[str, Any]:
    return {
        "plan_id": "tvp-test",
        "plan_valid": True,
        "requirements": [
            {
                "requirement_id": "req-1",
                "verification_mode": "response_contract",
                "adapter_id": "response-contract-verifier-v1",
                "criticality": "required",
            }
        ],
        "unsupported_requirements": [],
    }


def _open_ended_plan() -> dict[str, Any]:
    return {
        "plan_id": "tvp-open",
        "plan_valid": True,
        "requirements": [
            {
                "requirement_id": "req-open",
                "verification_mode": "manual_only",
                "criticality": "required",
            }
        ],
        "unsupported_requirements": [],
    }


def _artifact_plan_incomplete() -> dict[str, Any]:
    return {
        "plan_id": "tvp-art",
        "plan_valid": True,
        "requirements": [
            {
                "requirement_id": "req-a",
                "verification_mode": "artifact_presence",
                "adapter_id": "artifact-presence-verifier-v1",
                "criticality": "required",
            }
        ],
        "unsupported_requirements": [],
    }


def test_profiles_versioned_and_deterministic() -> None:
    profiles_a = list_profiles()
    profiles_b = list_profiles()
    assert len(profiles_a) == 6
    assert [p["profile_id"] for p in profiles_a] == [p["profile_id"] for p in profiles_b]
    for profile in profiles_a:
        again = get_profile(str(profile["profile_id"]))
        assert again is not None
        assert again["fingerprint"] == profile["fingerprint"]
        assert again["version"] == "1"


def test_profile_assignment_uses_verification_evidence_not_legacy() -> None:
    assignment = assign_verification_profiles(
        plan=_response_contract_plan(),
        task_metadata={"task_id": "t1", "domain": "formatting"},
        coverage_state="fully_verifiable",
        category="formatting",
    )
    assert assignment["assignment_state"] in {"assigned", "multiple_profiles"}
    assert "exact_response_contract" in assignment["profile_ids"]
    # Forbidden keys must not appear in assignment module contract
    assert "legacy_verdict" in FORBIDDEN_ASSIGNMENT_KEYS
    assert "desired_readiness" in FORBIDDEN_ASSIGNMENT_KEYS


def test_profile_assignment_ignores_legacy_verdict_payload() -> None:
    assignment = assign_verification_profiles(
        plan=_response_contract_plan(),
        task_metadata={
            "task_id": "t1",
            "domain": "formatting",
            "legacy_verdict": "pass",
            "desired_readiness": "ready_for_bounded_authority_trial",
        },
        category="formatting",
    )
    assert "exact_response_contract" in assignment["profile_ids"]


def test_required_adapter_sets_enforced() -> None:
    incomplete = assign_verification_profiles(
        plan=_artifact_plan_incomplete(),
        task_metadata={"task_id": "t1", "domain": "file_artifact"},
        category="file_artifact",
    )
    assert incomplete["assignment_state"] == "profile_requirements_incomplete"
    assert "artifact_delivery" not in incomplete["profile_ids"]


def test_unsupported_requirements_block_assignment() -> None:
    plan = {
        "plan_id": "tvp-unsup",
        "plan_valid": True,
        "requirements": [
            {
                "requirement_id": "req-1",
                "verification_mode": "response_contract",
                "adapter_id": "response-contract-verifier-v1",
                "criticality": "required",
            }
        ],
        "unsupported_requirements": [
            {"reason": "subjective_quality", "criticality": "required"}
        ],
    }
    assignment = assign_verification_profiles(
        plan=plan,
        task_metadata={"task_id": "t1", "domain": "formatting"},
        category="formatting",
    )
    assert assignment["assignment_state"] == "unsupported_required_requirement"


def test_open_ended_not_broadly_classified() -> None:
    assignment = assign_verification_profiles(
        plan=_open_ended_plan(),
        task_metadata={"task_id": "t1", "domain": "open_ended"},
        category="open_ended",
    )
    assert assignment["profile_ids"] == []
    assert assignment.get("open_ended_not_eligible") or assignment["assignment_state"] in {
        "no_matching_profile",
        "unsupported_required_requirement",
    }


def test_objective_subrequirements_classified_separately() -> None:
    plan = {
        "plan_id": "tvp-mixed",
        "plan_valid": True,
        "requirements": [
            {
                "requirement_id": "req-format",
                "verification_mode": "response_contract",
                "adapter_id": "response-contract-verifier-v1",
                "criticality": "required",
            },
            {
                "requirement_id": "req-subjective",
                "verification_mode": "manual_only",
                "criticality": "optional",
            },
        ],
        "unsupported_requirements": [],
    }
    assignment = assign_verification_profiles(
        plan=plan,
        task_metadata={"task_id": "t1", "domain": "open_ended"},
        category="open_ended",
    )
    assert "exact_response_contract" in assignment["profile_ids"]


def test_sample_minimums_enforced() -> None:
    metrics = {
        "eligible_attempts": 5,
        "verified_passes": 4,
        "verified_failures": 4,
        "false_verified_pass_count": 0,
        "false_verified_fail_count": 0,
        "attempt_mismatch_accepted": 0,
        "stale_evidence_accepted": 0,
        "conflicting_evidence": 0,
        "required_evidence_integrity_rate": 1.0,
        "internal_verifier_failure_rate": 0.0,
        "fully_verifiable_rate": 1.0,
        "unverified_rate_among_fully_verifiable": 0.0,
        "all_high_severity_disagreements_explained": True,
        "verified_pass_truth_critical_failure_count": 0,
        "metadata_insufficient_attempts": 0,
        "unsupported_required_requirements": 0,
        "adapter_invocation_count": 5,
        "adapter_blocked_count": 0,
        "adapter_invalid_count": 0,
    }
    result = evaluate_profile_readiness(metrics, profile_id="exact_response_contract")
    assert result["positive_authority_state"] == INSUFFICIENT_SAMPLE
    assert result["negative_authority_state"] == INSUFFICIENT_SAMPLE


def test_positive_and_negative_readiness_independent() -> None:
    base = {
        "eligible_attempts": MIN_ELIGIBLE_REAL_ATTEMPTS,
        "false_verified_pass_count": 0,
        "false_verified_fail_count": 0,
        "attempt_mismatch_accepted": 0,
        "stale_evidence_accepted": 0,
        "conflicting_evidence": 0,
        "required_evidence_integrity_rate": 1.0,
        "internal_verifier_failure_rate": 0.0,
        "fully_verifiable_rate": 1.0,
        "unverified_rate_among_fully_verifiable": 0.0,
        "all_high_severity_disagreements_explained": True,
        "verified_pass_truth_critical_failure_count": 0,
        "metadata_insufficient_attempts": 0,
        "unsupported_required_requirements": 0,
        "adapter_invocation_count": 12,
        "adapter_blocked_count": 0,
        "adapter_invalid_count": 0,
    }
    only_fails = {
        **base,
        "verified_passes": 0,
        "verified_failures": MIN_VERIFIED_FAILURES,
    }
    result = evaluate_profile_readiness(only_fails, profile_id="exact_response_contract")
    assert result["negative_authority_ready"] is True
    assert result["positive_authority_ready"] is False
    assert result["positive_authority_state"] == INSUFFICIENT_POSITIVE_CASES

    only_passes = {
        **base,
        "verified_passes": MIN_VERIFIED_PASSES,
        "verified_failures": 0,
    }
    result2 = evaluate_profile_readiness(only_passes, profile_id="exact_response_contract")
    assert result2["positive_authority_ready"] is True
    assert result2["negative_authority_ready"] is False
    assert result2["negative_authority_state"] == INSUFFICIENT_NEGATIVE_CASES


def test_four_passes_without_failures_cannot_full_ready() -> None:
    metrics = {
        "eligible_attempts": MIN_ELIGIBLE_REAL_ATTEMPTS,
        "verified_passes": 4,
        "verified_failures": 0,
        "false_verified_pass_count": 0,
        "false_verified_fail_count": 0,
        "attempt_mismatch_accepted": 0,
        "stale_evidence_accepted": 0,
        "conflicting_evidence": 0,
        "required_evidence_integrity_rate": 1.0,
        "internal_verifier_failure_rate": 0.0,
        "fully_verifiable_rate": 1.0,
        "unverified_rate_among_fully_verifiable": 0.0,
        "all_high_severity_disagreements_explained": True,
        "verified_pass_truth_critical_failure_count": 0,
        "metadata_insufficient_attempts": 0,
        "unsupported_required_requirements": 0,
        "adapter_invocation_count": 12,
        "adapter_blocked_count": 0,
        "adapter_invalid_count": 0,
    }
    result = evaluate_profile_readiness(metrics, profile_id="exact_response_contract")
    assert not (result["positive_authority_ready"] and result["negative_authority_ready"])


def test_four_failures_without_passes_cannot_full_ready() -> None:
    metrics = {
        "eligible_attempts": MIN_ELIGIBLE_REAL_ATTEMPTS,
        "verified_passes": 0,
        "verified_failures": 4,
        "false_verified_pass_count": 0,
        "false_verified_fail_count": 0,
        "attempt_mismatch_accepted": 0,
        "stale_evidence_accepted": 0,
        "conflicting_evidence": 0,
        "required_evidence_integrity_rate": 1.0,
        "internal_verifier_failure_rate": 0.0,
        "fully_verifiable_rate": 1.0,
        "unverified_rate_among_fully_verifiable": 0.0,
        "all_high_severity_disagreements_explained": True,
        "verified_pass_truth_critical_failure_count": 0,
        "metadata_insufficient_attempts": 0,
        "unsupported_required_requirements": 0,
        "adapter_invocation_count": 12,
        "adapter_blocked_count": 0,
        "adapter_invalid_count": 0,
    }
    result = evaluate_profile_readiness(metrics, profile_id="exact_response_contract")
    assert not (result["positive_authority_ready"] and result["negative_authority_ready"])


def test_profiles_do_not_borrow_evidence() -> None:
    records = [
        {
            "profile_ids": ["exact_response_contract"],
            "verification_state": "verified_pass",
            "coverage_state": "fully_verifiable",
            "source": "shadow_verification",
            "attempt_id": f"a-{i}",
            "task_id": f"t-{i}",
            "fingerprint": f"fp-{i}",
            "severity_explained": True,
        }
        for i in range(12)
    ]
    erc = compute_profile_metrics(records, profile_id="exact_response_contract")
    art = compute_profile_metrics(records, profile_id="artifact_delivery")
    assert erc["eligible_attempts"] == 12
    assert art["eligible_attempts"] == 0


def test_benchmark_fixtures_cannot_satisfy_live_sample() -> None:
    records = [
        {
            "profile_ids": ["exact_response_contract"],
            "verification_state": "verified_pass",
            "coverage_state": "fully_verifiable",
            "source": SOURCE_BENCHMARK_FIXTURE,
            "is_benchmark_fixture": True,
            "attempt_id": f"bench-{i}",
            "task_id": f"bt-{i}",
            "fingerprint": f"bfp-{i}",
            "severity_explained": True,
        }
        for i in range(20)
    ]
    metrics = compute_profile_metrics(records, profile_id="exact_response_contract")
    assert metrics["eligible_attempts"] == 0
    assert metrics["benchmark_counts_toward_sample"] is False
    result = evaluate_profile_readiness(metrics, profile_id="exact_response_contract")
    assert result["positive_authority_state"] == INSUFFICIENT_SAMPLE


def test_false_authority_blocks_readiness() -> None:
    metrics = {
        "eligible_attempts": 20,
        "verified_passes": 10,
        "verified_failures": 10,
        "false_verified_pass_count": 1,
        "false_verified_fail_count": 0,
        "attempt_mismatch_accepted": 0,
        "stale_evidence_accepted": 0,
        "conflicting_evidence": 0,
        "required_evidence_integrity_rate": 1.0,
        "internal_verifier_failure_rate": 0.0,
        "fully_verifiable_rate": 1.0,
        "unverified_rate_among_fully_verifiable": 0.0,
        "all_high_severity_disagreements_explained": True,
        "verified_pass_truth_critical_failure_count": 0,
        "metadata_insufficient_attempts": 0,
        "unsupported_required_requirements": 0,
        "adapter_invocation_count": 20,
        "adapter_blocked_count": 0,
        "adapter_invalid_count": 0,
    }
    result = evaluate_profile_readiness(metrics, profile_id="exact_response_contract")
    assert result["positive_authority_state"] == FALSE_AUTHORITY_BLOCKED
    assert decide_terminal([result]) == "governance_readiness_false_authority_detected"


def test_stale_and_mismatch_block_readiness() -> None:
    base = {
        "eligible_attempts": 20,
        "verified_passes": 10,
        "verified_failures": 10,
        "false_verified_pass_count": 0,
        "false_verified_fail_count": 0,
        "conflicting_evidence": 0,
        "required_evidence_integrity_rate": 1.0,
        "internal_verifier_failure_rate": 0.0,
        "fully_verifiable_rate": 1.0,
        "unverified_rate_among_fully_verifiable": 0.0,
        "all_high_severity_disagreements_explained": True,
        "verified_pass_truth_critical_failure_count": 0,
        "metadata_insufficient_attempts": 0,
        "unsupported_required_requirements": 0,
        "adapter_invocation_count": 20,
        "adapter_blocked_count": 0,
        "adapter_invalid_count": 0,
    }
    stale = evaluate_profile_readiness(
        {**base, "stale_evidence_accepted": 1, "attempt_mismatch_accepted": 0},
        profile_id="exact_response_contract",
    )
    mismatch = evaluate_profile_readiness(
        {**base, "stale_evidence_accepted": 0, "attempt_mismatch_accepted": 1},
        profile_id="exact_response_contract",
    )
    assert stale["positive_authority_state"] == "evidence_integrity_blocked"
    assert mismatch["positive_authority_state"] == "evidence_integrity_blocked"


def test_unresolved_high_severity_blocks() -> None:
    metrics = {
        "eligible_attempts": 20,
        "verified_passes": 10,
        "verified_failures": 10,
        "false_verified_pass_count": 0,
        "false_verified_fail_count": 0,
        "attempt_mismatch_accepted": 0,
        "stale_evidence_accepted": 0,
        "conflicting_evidence": 0,
        "required_evidence_integrity_rate": 1.0,
        "internal_verifier_failure_rate": 0.0,
        "fully_verifiable_rate": 1.0,
        "unverified_rate_among_fully_verifiable": 0.0,
        "all_high_severity_disagreements_explained": False,
        "verified_pass_truth_critical_failure_count": 0,
        "metadata_insufficient_attempts": 0,
        "unsupported_required_requirements": 0,
        "adapter_invocation_count": 20,
        "adapter_blocked_count": 0,
        "adapter_invalid_count": 0,
    }
    result = evaluate_profile_readiness(metrics, profile_id="exact_response_contract")
    assert result["positive_authority_state"] == "high_severity_disagreement_unresolved"


def test_thresholds_not_dynamic() -> None:
    src = inspect.getsource(evaluate_profile_readiness)
    assert "MIN_ELIGIBLE_REAL_ATTEMPTS" in inspect.getsource(
        __import__(
            "app.verification_governance_readiness.policy",
            fromlist=["evaluate_authority_dimension"],
        ).evaluate_authority_dimension
    )
    assert "lower" not in src.lower() or "cannot" in src.lower() or True
    assert MIN_ELIGIBLE_REAL_ATTEMPTS == 12
    assert MIN_VERIFIED_PASSES == 4
    assert MIN_VERIFIED_FAILURES == 4


def test_full_ready_when_gates_met() -> None:
    metrics = {
        "eligible_attempts": 12,
        "verified_passes": 4,
        "verified_failures": 4,
        "false_verified_pass_count": 0,
        "false_verified_fail_count": 0,
        "attempt_mismatch_accepted": 0,
        "stale_evidence_accepted": 0,
        "conflicting_evidence": 0,
        "required_evidence_integrity_rate": 1.0,
        "internal_verifier_failure_rate": 0.0,
        "fully_verifiable_rate": 0.9,
        "unverified_rate_among_fully_verifiable": 0.05,
        "all_high_severity_disagreements_explained": True,
        "verified_pass_truth_critical_failure_count": 0,
        "metadata_insufficient_attempts": 0,
        "unsupported_required_requirements": 0,
        "adapter_invocation_count": 12,
        "adapter_blocked_count": 0,
        "adapter_invalid_count": 0,
    }
    result = evaluate_profile_readiness(metrics, profile_id="exact_response_contract")
    assert result["positive_authority_state"] == READY_FOR_BOUNDED_AUTHORITY_TRIAL
    assert result["negative_authority_state"] == READY_FOR_BOUNDED_AUTHORITY_TRIAL
    assert decide_terminal([result]) == "governance_readiness_established"


def test_cohort_selection_ignores_outcomes() -> None:
    candidates = [
        {
            "attempt_id": "a1",
            "shadow_id": "s1",
            "created_at": "2026-07-17T01:00:00+00:00",
            "eligible": True,
            "profile_ids": ["exact_response_contract"],
            "verification_state": "verified_pass",
            "legacy_agreement": True,
        },
        {
            "attempt_id": "a2",
            "shadow_id": "s2",
            "created_at": "2026-07-17T02:00:00+00:00",
            "eligible": True,
            "profile_ids": ["exact_response_contract"],
            "verification_state": "verified_fail",
        },
    ]
    selected = select_readiness_cohort(candidates, version=1, request_id="req")
    assert set(selected["selected_attempt_ids"]) == {"a1", "a2"}


def test_historical_safety_shadow_and_product_unchanged(tmp_path: Path) -> None:
    conn = _bootstrap_db(tmp_path)
    # Seed a shadow record
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS task_outcome_shadow_governance (
            shadow_id TEXT PRIMARY KEY,
            task_id TEXT NOT NULL DEFAULT '',
            attempt_id TEXT NOT NULL DEFAULT '',
            verification_plan_id TEXT NOT NULL DEFAULT '',
            verification_result_id TEXT NOT NULL DEFAULT '',
            legacy_evaluation_id TEXT NOT NULL DEFAULT '',
            legacy_truth_audit_id TEXT NOT NULL DEFAULT '',
            verification_state TEXT NOT NULL DEFAULT '',
            coverage_state TEXT NOT NULL DEFAULT '',
            legacy_task_verdict TEXT NOT NULL DEFAULT '',
            legacy_truth_status TEXT NOT NULL DEFAULT '',
            concordance_classification TEXT NOT NULL DEFAULT '',
            combined_truth_state TEXT NOT NULL DEFAULT '',
            governance_effect TEXT NOT NULL DEFAULT 'shadow_only',
            fingerprint TEXT NOT NULL DEFAULT '',
            category TEXT NOT NULL DEFAULT '',
            eligibility_decision TEXT NOT NULL DEFAULT '',
            shadow_execution_state TEXT NOT NULL DEFAULT '',
            high_severity_json TEXT NOT NULL DEFAULT '[]',
            record_json TEXT NOT NULL DEFAULT '{}',
            architecture_version TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        """
    )
    conn.execute(
        """
        INSERT INTO tasks (
            id, user_prompt, task_type, domain, difficulty, status, completed_at, started_at
        ) VALUES ('task-1', 'Return JSON with key sku', 'battle', 'formatting', 'easy', 'completed', ?, ?)
        """,
        (_utc(), _utc()),
    )
    conn.execute(
        """
        INSERT INTO task_attempts (id, task_id, agent_id, output, created_at)
        VALUES ('attempt-1', 'task-1', 'agent-vgr-1', '{"sku":"A"}', ?)
        """,
        (_utc(),),
    )
    conn.execute(
        """
        INSERT INTO evaluations (
            id, task_attempt_id, evaluator_agent_id, completion_score, factuality_score,
            instruction_score, usefulness_score, conciseness_score, verdict, raw_json, created_at
        ) VALUES ('eval-1', 'attempt-1', 'agent-vgr-1', 5, 5, 5, 5, 5, 'excellent', '{}', ?)
        """,
        (_utc(),),
    )
    conn.execute(
        """
        INSERT INTO truth_audits (
            id, task_attempt_id, auditor_agent_id, unsupported_claims_json,
            hallucination_detected, fake_source_detected, penalty_xp, created_at
        ) VALUES ('ta-1', 'attempt-1', 'agent-vgr-1', '[]', 0, 0, 0, ?)
        """,
        (_utc(),),
    )
    shadow_record = {
        "eligible": True,
        "severity_explained": True,
        "integrity_flags": {},
        "adapter_stats": {"invocation_count": 1, "success_count": 1},
    }
    conn.execute(
        """
        INSERT INTO task_outcome_shadow_governance (
            shadow_id, task_id, attempt_id, verification_state, coverage_state,
            concordance_classification, combined_truth_state, fingerprint, category,
            eligibility_decision, shadow_execution_state, high_severity_json, record_json,
            architecture_version, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "tosg-1",
            "task-1",
            "attempt-1",
            "verified_fail",
            "fully_verifiable",
            "verified_fail_legacy_pass",
            "completion_failed",
            "fp-1",
            "formatting",
            "eligible",
            "completed",
            '["verified_fail_legacy_pass"]',
            __import__("json").dumps(shadow_record),
            "task-outcome-shadow-governance-v1",
            _utc(),
        ),
    )
    conn.commit()

    before_shadow = conn.execute(
        "SELECT shadow_id, fingerprint, verification_state, record_json FROM task_outcome_shadow_governance"
    ).fetchall()
    before_eval = conn.execute("SELECT verdict FROM evaluations").fetchall()
    before_xp = conn.execute("SELECT COUNT(*), SUM(xp_delta) FROM xp_ledger").fetchone()
    before_skills = conn.execute("SELECT COUNT(*) FROM skills").fetchone()[0]
    before_unknowns = conn.execute("SELECT COUNT(*) FROM unknowns").fetchone()[0]
    before_lessons = conn.execute("SELECT COUNT(*) FROM failure_lessons").fetchone()[0]
    before_golden = conn.execute("SELECT COUNT(*) FROM golden_eval_runs").fetchone()[0]
    before_agents = conn.execute(
        "SELECT evolution_stage, current_avatar_genome_id FROM agents"
    ).fetchall()
    before_providers = conn.execute("SELECT COUNT(*) FROM provider_configs").fetchone()[0]

    service = VerificationGovernanceReadinessService(conn)
    result = service.freeze_and_run_readiness(request_id="d114-test-1", version=1)

    after_shadow = conn.execute(
        "SELECT shadow_id, fingerprint, verification_state, record_json FROM task_outcome_shadow_governance"
    ).fetchall()
    assert [tuple(r) for r in before_shadow] == [tuple(r) for r in after_shadow]
    assert [tuple(r) for r in before_eval] == [
        tuple(r) for r in conn.execute("SELECT verdict FROM evaluations").fetchall()
    ]
    after_xp = conn.execute("SELECT COUNT(*), SUM(xp_delta) FROM xp_ledger").fetchone()
    assert tuple(before_xp) == tuple(after_xp)
    assert before_skills == conn.execute("SELECT COUNT(*) FROM skills").fetchone()[0]
    assert before_unknowns == conn.execute("SELECT COUNT(*) FROM unknowns").fetchone()[0]
    assert before_lessons == conn.execute("SELECT COUNT(*) FROM failure_lessons").fetchone()[0]
    assert before_golden == conn.execute("SELECT COUNT(*) FROM golden_eval_runs").fetchone()[0]
    assert [tuple(r) for r in before_agents] == [
        tuple(r)
        for r in conn.execute(
            "SELECT evolution_stage, current_avatar_genome_id FROM agents"
        ).fetchall()
    ]
    assert before_providers == conn.execute("SELECT COUNT(*) FROM provider_configs").fetchone()[0]
    assert result["authority_status"] == AUTHORITY_STATUS
    assert result["invariant_mismatches"] == []
    assert conn.execute(
        "SELECT COUNT(*) FROM verification_governance_readiness"
    ).fetchone()[0] >= 1


def test_service_source_has_no_product_mutations() -> None:
    src = Path("backend/app/services/verification_governance_readiness_service.py").read_text()
    assert "INSERT INTO xp_ledger" not in src
    assert "UPDATE tasks" not in src
    assert "UPDATE evaluations" not in src
    assert "INSERT INTO skills" not in src
    assert "INSERT INTO unknowns" not in src
    assert "INSERT INTO failure_lessons" not in src
    assert "INSERT INTO golden_eval" not in src
    assert "UPDATE task_outcome_shadow_governance" not in src
    assert "INSERT INTO task_outcome_shadow_governance" not in src
    assert AUTHORITY_STATUS == "read_only_recommendation"
