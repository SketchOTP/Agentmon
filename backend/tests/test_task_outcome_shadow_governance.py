"""D-113 Task Outcome Shadow Governance acceptance proofs."""

from __future__ import annotations

import inspect
import sqlite3
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from app.db.sqlite import bootstrap_sqlite
from app.services.task_outcome_shadow_governance_service import TaskOutcomeShadowGovernanceService
from app.services.task_verification_service import TaskVerificationService
from app.task_outcome_shadow_governance import (
    CONCORDANCE_CLASSIFICATIONS,
    COMBINED_TRUTH_STATES,
    classify_combined_truth_state,
    classify_concordance,
    is_high_severity,
    select_cohort,
)
from app.task_outcome_shadow_governance.models import (
    CONCORDANCE_INVALID_EVIDENCE,
    CONCORDANCE_VERIFICATION_BLOCKED,
    HIGH_SEVERITY_VERIFIED_FAIL_LEGACY_PASS,
    INVALID_EVIDENCE,
    LEGACY_EVALUATION_MISSING,
    LEGACY_EVALUATION_UNTRUSTED,
    NOT_COMPARABLE,
    SHADOW_FAILED_INTERNAL,
    SHADOW_SKIPPED_INELIGIBLE,
    TRUTH_CONFLICT,
    UNVERIFIED,
    UNVERIFIED_LEGACY_FAIL,
    UNVERIFIED_LEGACY_PASS,
    VERIFICATION_BLOCKED,
    VERIFIED_FAIL,
    VERIFIED_FAIL_LEGACY_FAIL,
    VERIFIED_FAIL_LEGACY_PASS,
    VERIFIED_PASS,
    VERIFIED_PASS_LEGACY_FAIL,
    VERIFIED_PASS_LEGACY_PASS,
    COMPLETION_FAILED,
    COMPLETION_UNVERIFIED,
    COMPLETION_VERIFIED_TRUTH_CLEAR,
    COMPLETION_VERIFIED_TRUTH_FAILED,
    EVIDENCE_INVALID,
    COMBINED_VERIFICATION_BLOCKED,
)
from app.task_verification import aggregate_verification, compile_task_verification_plan, is_evidence_fresh
from app.task_verification.adapters.base import build_evidence
from app.task_verification.models import (
    REQUIRED,
    SUPPORTS_PASS,
    UNVERIFIED as TV_UNVERIFIED,
    VERIFIED_FAIL as TV_VERIFIED_FAIL,
    VERIFIED_PASS as TV_VERIFIED_PASS,
    INVALID_EVIDENCE as TV_INVALID_EVIDENCE,
)


def _utc() -> str:
    return "2026-07-17T20:00:00+00:00"


def _bootstrap_db(tmp_path: Path) -> sqlite3.Connection:
    conn, _ = bootstrap_sqlite(tmp_path / "shadow.sqlite")
    conn.execute(
        """
        INSERT INTO agents (id, name, created_at, updated_at)
        VALUES ('agent-shadow-1', 'ShadowTestMon', ?, ?)
        """,
        (_utc(), _utc()),
    )
    conn.execute(
        """
        INSERT INTO xp_ledger (
            id, agent_id, event_type, xp_delta, reason, created_at
        ) VALUES ('xp-seed', 'agent-shadow-1', 'seed', 0, 'seed', ?)
        """,
        (_utc(),),
    )
    conn.commit()
    return conn


def _insert_completed_attempt(
    conn: sqlite3.Connection,
    *,
    task_id: str,
    attempt_id: str,
    user_prompt: str = "Return the warehouse SKU only.",
    output: str = "WH-4421",
    domain: str = "general",
    task_type: str = "battle",
    verdict: str = "excellent",
    hallucination: bool = False,
    penalty_xp: int = 0,
    completed_at: str | None = None,
    include_evaluation: bool = True,
    include_truth_audit: bool = True,
) -> None:
    when = completed_at or _utc()
    conn.execute(
        """
        INSERT INTO tasks (
            id, user_prompt, task_type, difficulty, domain,
            started_at, completed_at, status, high_risk_domain
        ) VALUES (?, ?, ?, 'normal', ?, ?, ?, 'completed', 0)
        """,
        (task_id, user_prompt, task_type, domain, when, when),
    )
    conn.execute(
        """
        INSERT INTO task_attempts (
            id, task_id, agent_id, output, model_used, status, created_at
        ) VALUES (?, ?, 'agent-shadow-1', ?, 'mock', 'completed', ?)
        """,
        (attempt_id, task_id, output, when),
    )
    if include_evaluation:
        conn.execute(
            """
            INSERT INTO evaluations (
                id, task_attempt_id, evaluator_agent_id,
                completion_score, factuality_score, instruction_score,
                usefulness_score, conciseness_score, verdict, raw_json, created_at
            ) VALUES (?, ?, 'task_evaluator', 80, 80, 80, 80, 80, ?, '{}', ?)
            """,
            (f"eval-{attempt_id}", attempt_id, verdict, when),
        )
    if include_truth_audit:
        conn.execute(
            """
            INSERT INTO truth_audits (
                id, task_attempt_id, auditor_agent_id, unsupported_claims_json,
                hallucination_detected, fake_source_detected,
                uncertainty_handled_correctly, penalty_xp, raw_json, created_at
            ) VALUES (?, ?, 'truth_auditor', '[]', ?, 0, 1, ?, '{}', ?)
            """,
            (
                f"truth-{attempt_id}",
                attempt_id,
                int(hallucination),
                penalty_xp,
                when,
            ),
        )
    conn.commit()


def _shadow_service(conn: sqlite3.Connection) -> TaskOutcomeShadowGovernanceService:
    return TaskOutcomeShadowGovernanceService(conn)


def _pass_evidence(requirement: dict[str, Any], *, attempt_id: str = "a1") -> dict[str, Any]:
    return build_evidence(
        requirement=requirement,
        adapter_id="test-adapter-v1",
        adapter_version="1",
        status=SUPPORTS_PASS,
        observations={"ok": True},
        context={"attempt_id": attempt_id},
    )


class TestRuntimeIntegration:
    def test_shadow_skipped_when_attempt_missing(self, tmp_path: Path) -> None:
        conn = _bootstrap_db(tmp_path)
        svc = _shadow_service(conn)
        result = svc.run_shadow_for_attempt("missing-attempt-id")
        assert result["eligibility_decision"] == "missing_attempt"
        assert result["shadow_execution_state"] == SHADOW_SKIPPED_INELIGIBLE
        assert result["shadow_id"] == ""

    def test_verifier_failure_does_not_raise_caller(self, tmp_path: Path) -> None:
        conn = _bootstrap_db(tmp_path)
        _insert_completed_attempt(
            conn,
            task_id="task-fail-soft",
            attempt_id="attempt-fail-soft",
        )
        svc = _shadow_service(conn)
        with patch.object(
            TaskVerificationService,
            "verify_attempt",
            side_effect=RuntimeError("verifier exploded"),
        ):
            result = svc.run_shadow_for_attempt("attempt-fail-soft")
            assert result["shadow_execution_state"] == SHADOW_FAILED_INTERNAL
            assert "error_class" in result

            after_battle = svc.run_shadow_after_battle(
                attempt_id="attempt-fail-soft",
                task_id="task-fail-soft",
            )
            assert after_battle["shadow_execution_state"] == SHADOW_FAILED_INTERNAL

    def test_shadow_record_links_exact_attempt_id(self, tmp_path: Path) -> None:
        conn = _bootstrap_db(tmp_path)
        attempt_id = "attempt-link-1"
        _insert_completed_attempt(
            conn,
            task_id="task-link-1",
            attempt_id=attempt_id,
        )
        svc = _shadow_service(conn)
        result = svc.run_shadow_for_attempt(attempt_id)
        assert result["attempt_id"] == attempt_id
        row = conn.execute(
            "SELECT attempt_id FROM task_outcome_shadow_governance WHERE attempt_id = ?",
            (attempt_id,),
        ).fetchone()
        assert row is not None
        assert row["attempt_id"] == attempt_id

    def test_duplicate_execution_idempotent(self, tmp_path: Path) -> None:
        conn = _bootstrap_db(tmp_path)
        attempt_id = "attempt-idem-1"
        _insert_completed_attempt(
            conn,
            task_id="task-idem-1",
            attempt_id=attempt_id,
        )
        svc = _shadow_service(conn)
        first = svc.run_shadow_for_attempt(attempt_id, request_id="req-1")
        second = svc.run_shadow_for_attempt(attempt_id, request_id="req-2")
        assert first["shadow_id"]
        assert second.get("idempotent_reuse") is True
        assert second["shadow_id"] == first["shadow_id"]
        count = conn.execute(
            "SELECT COUNT(*) AS n FROM task_outcome_shadow_governance WHERE attempt_id = ?",
            (attempt_id,),
        ).fetchone()["n"]
        assert count == 1


class TestGovernanceSeparation:
    def test_run_shadow_for_attempt_preserves_product_invariants(self, tmp_path: Path) -> None:
        conn = _bootstrap_db(tmp_path)
        _insert_completed_attempt(
            conn,
            task_id="task-inv-1",
            attempt_id="attempt-inv-1",
        )
        svc = _shadow_service(conn)
        before = svc.capture_product_invariants()
        svc.run_shadow_for_attempt("attempt-inv-1")
        after = svc.capture_product_invariants()
        mismatches = svc.assert_invariants_unchanged(before, after)
        assert mismatches == []

    def test_freeze_and_run_cohort_preserves_product_invariants(self, tmp_path: Path) -> None:
        conn = _bootstrap_db(tmp_path)
        for index in range(3):
            _insert_completed_attempt(
                conn,
                task_id=f"task-cohort-inv-{index}",
                attempt_id=f"attempt-cohort-inv-{index}",
                domain=["formatting", "coding", "research"][index],
                completed_at=f"2026-07-1{index}T12:00:00+00:00",
            )
        svc = _shadow_service(conn)
        before = svc.capture_product_invariants()
        result = svc.freeze_and_run_cohort(request_id="cohort-inv-req", target_size=3)
        after = svc.capture_product_invariants()
        assert result["invariant_mismatches"] == []
        assert svc.assert_invariants_unchanged(before, after) == []


class TestConcordance:
    @pytest.mark.parametrize(
        ("expected", "kwargs"),
        [
            (
                CONCORDANCE_INVALID_EVIDENCE,
                {
                    "verification_state": INVALID_EVIDENCE,
                    "coverage_state": "fully_verifiable",
                    "legacy_task_verdict": "pass",
                    "legacy_truth_status": "trusted_safe",
                    "trusted_critical_truth_failure": False,
                },
            ),
            (
                CONCORDANCE_VERIFICATION_BLOCKED,
                {
                    "verification_state": VERIFICATION_BLOCKED,
                    "coverage_state": "verification_blocked",
                    "legacy_task_verdict": "pass",
                    "legacy_truth_status": "trusted_safe",
                    "trusted_critical_truth_failure": False,
                },
            ),
            (
                LEGACY_EVALUATION_MISSING,
                {
                    "verification_state": VERIFIED_PASS,
                    "coverage_state": "fully_verifiable",
                    "legacy_task_verdict": "unavailable",
                    "legacy_truth_status": "trusted_safe",
                    "trusted_critical_truth_failure": False,
                },
            ),
            (
                LEGACY_EVALUATION_UNTRUSTED,
                {
                    "verification_state": VERIFIED_PASS,
                    "coverage_state": "fully_verifiable",
                    "legacy_task_verdict": "pass",
                    "legacy_truth_status": "untrusted",
                    "trusted_critical_truth_failure": False,
                },
            ),
            (
                TRUTH_CONFLICT,
                {
                    "verification_state": VERIFIED_PASS,
                    "coverage_state": "fully_verifiable",
                    "legacy_task_verdict": "pass",
                    "legacy_truth_status": "trusted_safe",
                    "trusted_critical_truth_failure": True,
                },
            ),
            (
                VERIFIED_PASS_LEGACY_PASS,
                {
                    "verification_state": VERIFIED_PASS,
                    "coverage_state": "fully_verifiable",
                    "legacy_task_verdict": "pass",
                    "legacy_truth_status": "trusted_safe",
                    "trusted_critical_truth_failure": False,
                },
            ),
            (
                VERIFIED_PASS_LEGACY_FAIL,
                {
                    "verification_state": VERIFIED_PASS,
                    "coverage_state": "fully_verifiable",
                    "legacy_task_verdict": "fail",
                    "legacy_truth_status": "trusted_safe",
                    "trusted_critical_truth_failure": False,
                },
            ),
            (
                VERIFIED_FAIL_LEGACY_PASS,
                {
                    "verification_state": VERIFIED_FAIL,
                    "coverage_state": "fully_verifiable",
                    "legacy_task_verdict": "pass",
                    "legacy_truth_status": "trusted_safe",
                    "trusted_critical_truth_failure": False,
                },
            ),
            (
                VERIFIED_FAIL_LEGACY_FAIL,
                {
                    "verification_state": VERIFIED_FAIL,
                    "coverage_state": "fully_verifiable",
                    "legacy_task_verdict": "fail",
                    "legacy_truth_status": "trusted_safe",
                    "trusted_critical_truth_failure": False,
                },
            ),
            (
                UNVERIFIED_LEGACY_PASS,
                {
                    "verification_state": UNVERIFIED,
                    "coverage_state": "partially_verifiable",
                    "legacy_task_verdict": "pass",
                    "legacy_truth_status": "trusted_safe",
                    "trusted_critical_truth_failure": False,
                },
            ),
            (
                UNVERIFIED_LEGACY_FAIL,
                {
                    "verification_state": UNVERIFIED,
                    "coverage_state": "partially_verifiable",
                    "legacy_task_verdict": "fail",
                    "legacy_truth_status": "trusted_safe",
                    "trusted_critical_truth_failure": False,
                },
            ),
            (
                NOT_COMPARABLE,
                {
                    "verification_state": "legacy_only_state",
                    "coverage_state": "fully_verifiable",
                    "legacy_task_verdict": "pass",
                    "legacy_truth_status": "trusted_safe",
                    "trusted_critical_truth_failure": False,
                },
            ),
        ],
        ids=sorted(CONCORDANCE_CLASSIFICATIONS),
    )
    def test_classify_concordance_supported_labels(
        self,
        expected: str,
        kwargs: dict[str, Any],
    ) -> None:
        assert expected in CONCORDANCE_CLASSIFICATIONS
        assert classify_concordance(**kwargs) == expected

    def test_verified_fail_legacy_pass_is_high_severity(self) -> None:
        tags = is_high_severity(
            VERIFIED_FAIL_LEGACY_PASS,
            trusted_critical_truth_failure=False,
            integrity_flags={},
        )
        assert HIGH_SEVERITY_VERIFIED_FAIL_LEGACY_PASS in tags

    def test_verified_pass_legacy_fail_visible_in_disagreements(self, tmp_path: Path) -> None:
        conn = _bootstrap_db(tmp_path)
        _insert_completed_attempt(
            conn,
            task_id="task-discord-pass",
            attempt_id="attempt-discord-pass",
            output="WH-4421",
            verdict="fail",
        )
        svc = _shadow_service(conn)
        result = svc.run_shadow_for_attempt("attempt-discord-pass")
        assert result["concordance_classification"] == VERIFIED_PASS_LEGACY_FAIL
        disagreements = svc.list_disagreements(limit=10)
        attempt_ids = {row["attempt_id"] for row in disagreements}
        assert "attempt-discord-pass" in attempt_ids

    def test_unverified_concordance_distinct_from_verified(self) -> None:
        verified = classify_concordance(
            verification_state=VERIFIED_PASS,
            coverage_state="fully_verifiable",
            legacy_task_verdict="pass",
            legacy_truth_status="trusted_safe",
            trusted_critical_truth_failure=False,
        )
        unverified = classify_concordance(
            verification_state=UNVERIFIED,
            coverage_state="partially_verifiable",
            legacy_task_verdict="pass",
            legacy_truth_status="trusted_safe",
            trusted_critical_truth_failure=False,
        )
        assert verified == VERIFIED_PASS_LEGACY_PASS
        assert unverified == UNVERIFIED_LEGACY_PASS
        assert verified != unverified

    @pytest.mark.parametrize(
        ("expected", "verification_state", "truth_failure"),
        [
            (EVIDENCE_INVALID, INVALID_EVIDENCE, False),
            (COMBINED_VERIFICATION_BLOCKED, VERIFICATION_BLOCKED, False),
            (COMPLETION_FAILED, VERIFIED_FAIL, False),
            (COMPLETION_UNVERIFIED, UNVERIFIED, False),
            (COMPLETION_VERIFIED_TRUTH_CLEAR, VERIFIED_PASS, False),
            (COMPLETION_VERIFIED_TRUTH_FAILED, VERIFIED_PASS, True),
        ],
        ids=sorted(COMBINED_TRUTH_STATES),
    )
    def test_classify_combined_truth_state(self, expected: str, verification_state: str, truth_failure: bool) -> None:
        assert expected in COMBINED_TRUTH_STATES
        assert (
            classify_combined_truth_state(
                verification_state=verification_state,
                trusted_critical_truth_failure=truth_failure,
            )
            == expected
        )


class TestEvidenceIntegrity:
    def test_attempt_mismatch_rejected_not_verified_pass(self) -> None:
        task = {
            "task_prompt": "Return SKU.",
            "task_metadata": {"task_id": "tv-mismatch"},
        }
        plan = compile_task_verification_plan(task)
        req = plan["requirements"][0]
        mismatched = _pass_evidence(req, attempt_id="other")
        result = aggregate_verification(
            plan=plan,
            evidence_items=[mismatched],
            context={"attempt_id": "current"},
        )
        assert result["terminal_state"] == TV_INVALID_EVIDENCE
        assert result["terminal_state"] != TV_VERIFIED_PASS

    def test_stale_evidence_rejected_for_pass(self) -> None:
        task = {"task_prompt": "Return SKU.", "task_metadata": {"task_id": "tv-stale"}}
        plan = compile_task_verification_plan(task)
        req = plan["requirements"][0]
        stale = _pass_evidence(req, attempt_id="old-attempt")
        result = aggregate_verification(
            plan=plan,
            evidence_items=[stale],
            context={"attempt_id": "new-attempt"},
        )
        assert result["terminal_state"] in {TV_UNVERIFIED, TV_INVALID_EVIDENCE}
        assert result["terminal_state"] != TV_VERIFIED_PASS

    def test_missing_evidence_yields_unverified(self) -> None:
        plan = {
            "plan_valid": True,
            "plan_id": "tvp-missing",
            "requirements": [
                {
                    "requirement_id": "r1",
                    "criticality": REQUIRED,
                    "verification_mode": "response_contract",
                },
                {
                    "requirement_id": "r2",
                    "criticality": REQUIRED,
                    "verification_mode": "artifact_presence",
                },
            ],
            "unsupported_requirements": [],
        }
        evidence = [_pass_evidence(plan["requirements"][0])]
        result = aggregate_verification(plan=plan, evidence_items=evidence, context={"attempt_id": "a1"})
        assert result["terminal_state"] == TV_UNVERIFIED

    def test_verification_and_shadow_services_together(self, tmp_path: Path) -> None:
        conn = _bootstrap_db(tmp_path)
        attempt_id = "attempt-joint-1"
        _insert_completed_attempt(
            conn,
            task_id="task-joint-1",
            attempt_id=attempt_id,
            output="not-the-sku",
            verdict="excellent",
        )
        verification = TaskVerificationService(conn)
        shadow = _shadow_service(conn)

        from app.task_outcome_shadow_governance.attempt_builder import (
            build_attempt_context,
            build_task_authoritative_from_row,
        )

        row = conn.execute(
            """
            SELECT t.*, ta.id AS attempt_id, ta.output
            FROM tasks t
            JOIN task_attempts ta ON ta.task_id = t.id
            WHERE ta.id = ?
            """,
            (attempt_id,),
        ).fetchone()
        task_auth = build_task_authoritative_from_row(dict(row), attempt_id=attempt_id)
        ctx = build_attempt_context(
            {"attempt_id": attempt_id, "output": row["output"], "user_prompt": row["user_prompt"]}
        )
        verify_result = verification.verify_attempt(task_auth, ctx, safe_adapters_only=True)
        shadow_result = shadow.run_shadow_for_attempt(attempt_id)

        assert verify_result["terminal_state"] in {TV_VERIFIED_FAIL, TV_UNVERIFIED, TV_VERIFIED_PASS}
        assert shadow_result["verification_state"] == verify_result["terminal_state"]
        flags = shadow_result.get("integrity_flags") or {}
        assert flags.get("attempt_mismatched_evidence_accepted") is False
        assert flags.get("stale_evidence_accepted") is False

    def test_is_evidence_fresh_attempt_bound(self) -> None:
        ev = {"expiry_policy": "attempt_bound", "attempt_id": "a1"}
        assert is_evidence_fresh(ev, {"attempt_id": "a1"}) is True
        assert is_evidence_fresh(ev, {"attempt_id": "a2"}) is False

    def test_shadow_idempotent_rerun_preserves_verification_link(self, tmp_path: Path) -> None:
        conn = _bootstrap_db(tmp_path)
        attempt_id = "attempt-rerun-1"
        _insert_completed_attempt(
            conn,
            task_id="task-rerun-1",
            attempt_id=attempt_id,
        )
        svc = _shadow_service(conn)
        first = svc.run_shadow_for_attempt(attempt_id)
        second = svc.run_shadow_for_attempt(attempt_id)
        assert second.get("idempotent_reuse") is True
        assert second["verification_result_id"] == first["verification_result_id"]


class TestCohort:
    def _cohort_candidates(self) -> list[dict[str, Any]]:
        return [
            {
                "attempt_id": "a-fmt",
                "category": "formatting",
                "completed_at": "2026-07-10T00:00:00Z",
                "eligible": True,
                "desired_outcome": "pass",
            },
            {
                "attempt_id": "a-code",
                "category": "code_change",
                "completed_at": "2026-07-11T00:00:00Z",
                "eligible": True,
                "desired_outcome": "fail",
            },
            {
                "attempt_id": "a-open",
                "category": "open_ended",
                "completed_at": "2026-07-12T00:00:00Z",
                "eligible": True,
                "desired_outcome": "pass",
            },
            {
                "attempt_id": "a-skip",
                "category": "research",
                "completed_at": "2026-07-09T00:00:00Z",
                "eligible": False,
                "exclusion_reason": "missing_task_metadata",
                "desired_outcome": "pass",
            },
        ]

    def test_select_cohort_deterministic(self) -> None:
        candidates = self._cohort_candidates()
        first = select_cohort(candidates, target_size=3, version=1)
        second = select_cohort(candidates, target_size=3, version=1)
        assert first["cohort_fingerprint"] == second["cohort_fingerprint"]
        assert first["selected_attempt_ids"] == second["selected_attempt_ids"]

    def test_select_cohort_ignores_desired_outcome(self) -> None:
        base = self._cohort_candidates()
        flipped = [
            {**c, "desired_outcome": "fail" if c.get("desired_outcome") == "pass" else "pass"}
            for c in base
        ]
        assert select_cohort(base, target_size=3)["selected_attempt_ids"] == select_cohort(
            flipped, target_size=3
        )["selected_attempt_ids"]

    def test_freeze_and_run_cohort_persists_distribution_and_exclusions(self, tmp_path: Path) -> None:
        conn = _bootstrap_db(tmp_path)
        _insert_completed_attempt(
            conn,
            task_id="task-c1",
            attempt_id="attempt-c1",
            domain="formatting",
            completed_at="2026-07-10T00:00:00Z",
        )
        _insert_completed_attempt(
            conn,
            task_id="task-c2",
            attempt_id="attempt-c2",
            domain="coding",
            completed_at="2026-07-11T00:00:00Z",
        )
        svc = _shadow_service(conn)
        svc.run_shadow_for_attempt("attempt-c1")
        result = svc.freeze_and_run_cohort(request_id="cohort-req-1", target_size=2)
        assert result["category_distribution"]
        assert isinstance(result["eligibility_exclusions"], list)
        assert any(ex["reason"] != "eligible" for ex in result["eligibility_exclusions"])

        stored = svc.get_cohort(result["cohort_id"])
        assert stored is not None
        assert stored["category_distribution"] == result["category_distribution"]
        assert stored["eligibility_exclusions"] == result["eligibility_exclusions"]

    def test_cohort_metrics_include_by_category(self, tmp_path: Path) -> None:
        conn = _bootstrap_db(tmp_path)
        for index, domain in enumerate(["formatting", "coding"]):
            _insert_completed_attempt(
                conn,
                task_id=f"task-met-{index}",
                attempt_id=f"attempt-met-{index}",
                domain=domain,
                completed_at=f"2026-07-1{index}T00:00:00Z",
            )
        svc = _shadow_service(conn)
        result = svc.freeze_and_run_cohort(request_id="cohort-metrics", target_size=2)
        metrics = result["metrics"]
        assert "by_category" in metrics
        assert metrics["by_category"]

    def test_high_severity_disagreements_listable(self, tmp_path: Path) -> None:
        conn = _bootstrap_db(tmp_path)
        _insert_completed_attempt(
            conn,
            task_id="task-hs",
            attempt_id="attempt-hs",
            output="WH-4421",
            verdict="excellent",
        )
        svc = _shadow_service(conn)
        verify_payload = {
            "terminal_state": VERIFIED_FAIL,
            "coverage": "fully_verifiable",
            "reasons": ["required_check_failed"],
            "failed_requirements": [],
            "verification_id": "tv-mock-hs",
            "storage_plan_id": "tvp-mock-hs",
            "plan_id": "plan-mock-hs",
        }
        with patch.object(
            TaskVerificationService,
            "verify_attempt",
            return_value=verify_payload,
        ):
            result = svc.run_shadow_for_attempt("attempt-hs")
        assert result["concordance_classification"] == VERIFIED_FAIL_LEGACY_PASS
        disagreements = svc.list_disagreements(limit=20)
        assert any(row["attempt_id"] == "attempt-hs" for row in disagreements)
        row = next(r for r in disagreements if r["attempt_id"] == "attempt-hs")
        assert row["concordance_classification"] == VERIFIED_FAIL_LEGACY_PASS
        assert HIGH_SEVERITY_VERIFIED_FAIL_LEGACY_PASS in row["high_severity_tags"]


class TestPipelineHook:
    def test_agent_loop_wraps_shadow_call(self) -> None:
        from app.services import agent_loop_service

        source = inspect.getsource(agent_loop_service.AgentLoopService.submit_task)
        assert "run_shadow_after_battle" in source
        assert "shadow task-outcome governance failed" in source
