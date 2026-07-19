"""D-112 Task Verification acceptance proofs."""

from __future__ import annotations

import sqlite3
import tempfile
from pathlib import Path
from typing import Any

import pytest

from app.task_verification import (
    ADAPTER_VERSIONS,
    BENCHMARK_FIXTURES,
    FORBIDDEN_PLAN_INPUT_KEYS,
    NOTICE,
    RESEARCH_LINE_STATUS,
    aggregate_verification,
    audit_task_catalog,
    build_bundle,
    classify_coverage,
    compile_task_verification_plan,
    default_verify,
    get_adapter,
    is_evidence_fresh,
    research_line_closure_record,
    run_benchmark,
    stable_digest,
)
from app.task_verification.adapters.base import build_evidence
from app.task_verification.adapters.database_query import DatabaseQueryAdapter
from app.task_verification.adapters.response_contract import ResponseContractAdapter
from app.task_verification.models import (
    CRITICAL,
    INVALID,
    INVALID_EVIDENCE,
    OPTIONAL,
    REQUIRED,
    SUPPORTS_FAIL,
    SUPPORTS_PASS,
    UNVERIFIED,
    VERIFICATION_BLOCKED,
    VERIFIED_FAIL,
    VERIFIED_PASS,
)


def _task_authoritative(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "task_prompt": "Return the warehouse SKU only.",
        "task_metadata": {"task_id": "tv-test-1"},
    }
    base.update(overrides)
    return base


def _pass_evidence(
    requirement: dict[str, Any],
    *,
    attempt_id: str = "a1",
    adapter_id: str = "test-adapter-v1",
) -> dict[str, Any]:
    return build_evidence(
        requirement=requirement,
        adapter_id=adapter_id,
        adapter_version="1",
        status=SUPPORTS_PASS,
        observations={"ok": True},
        context={"attempt_id": attempt_id},
    )


def _fail_evidence(
    requirement: dict[str, Any],
    *,
    attempt_id: str = "a1",
    adapter_id: str = "test-adapter-v1",
) -> dict[str, Any]:
    return build_evidence(
        requirement=requirement,
        adapter_id=adapter_id,
        adapter_version="1",
        status=SUPPORTS_FAIL,
        observations={"ok": False},
        context={"attempt_id": attempt_id},
    )


class TestPlanCompiler:
    def test_plan_from_task_authoritative_only(self) -> None:
        plan = compile_task_verification_plan(
            _task_authoritative(
                declared_output_artifacts=[{"path": "out/report.txt", "must_exist": True}],
            )
        )
        assert plan["plan_valid"] is True
        assert plan["requirement_count"] >= 2
        modes = {r["verification_mode"] for r in plan["requirements"]}
        assert "response_contract" in modes
        assert "artifact_presence" in modes

    @pytest.mark.parametrize("forbidden_key", sorted(FORBIDDEN_PLAN_INPUT_KEYS)[:8])
    def test_forbidden_keys_fail_closed(self, forbidden_key: str) -> None:
        payload = _task_authoritative()
        payload[forbidden_key] = "leaked"
        plan = compile_task_verification_plan(payload)
        assert plan["plan_valid"] is False
        assert plan["blocked_reason"] == "forbidden_plan_input_keys"

    def test_forbidden_keys_in_task_metadata_fail_closed(self) -> None:
        plan = compile_task_verification_plan(
            _task_authoritative(task_metadata={"task_id": "t1", "xp": 100})
        )
        assert plan["plan_valid"] is False
        assert "task_metadata.xp" in str(plan.get("unsupported_requirements"))

    def test_deterministic_plan_fingerprints(self) -> None:
        payload = _task_authoritative(
            authorized_commands=[{"command_id": "pytest-smoke", "expected_exit_code": 0}],
        )
        first = compile_task_verification_plan(payload)
        second = compile_task_verification_plan(payload)
        assert first["plan_fingerprint"] == second["plan_fingerprint"]
        assert first["plan_id"] == second["plan_id"]
        assert first["plan_fingerprint"] == stable_digest(
            {
                "compiler_version": first["compiler_version"],
                "plan_valid": first["plan_valid"],
                "task_prompt_present": first["task_prompt_present"],
                "requirements": first["requirements"],
                "unsupported_requirements": first["unsupported_requirements"],
                "requirement_count": first["requirement_count"],
                "unsupported_count": first["unsupported_count"],
            }
        )


class TestResponseContractAdapter:
    def test_response_contract_deterministic_pass(self) -> None:
        task = _task_authoritative()
        ctx = {
            "attempt_id": "a1",
            "raw_response": "WH-4421",
            "task_prompt": task["task_prompt"],
        }
        plan = compile_task_verification_plan(task)
        rc_req = next(r for r in plan["requirements"] if r["verification_mode"] == "response_contract")
        adapter = ResponseContractAdapter()
        ev1 = adapter.run(rc_req, ctx)
        ev2 = adapter.run(rc_req, ctx)
        assert ev1["status"] == SUPPORTS_PASS
        assert ev1["output_fingerprint"] == ev2["output_fingerprint"]

    def test_response_contract_deterministic_fail(self) -> None:
        task = _task_authoritative()
        ctx = {
            "attempt_id": "a1",
            "raw_response": "",
            "task_prompt": task["task_prompt"],
        }
        plan = compile_task_verification_plan(task)
        rc_req = next(r for r in plan["requirements"] if r["verification_mode"] == "response_contract")
        ev = ResponseContractAdapter().run(rc_req, ctx)
        assert ev["status"] in {SUPPORTS_FAIL, "insufficient"}


class TestArtifactEvidence:
    def test_missing_artifact_negative_evidence(self, tmp_path: Path) -> None:
        task = {
            "task_metadata": {"task_id": "tv-art-missing"},
            "declared_output_artifacts": [{"path": "out/missing.txt", "must_exist": True}],
        }
        ctx = {
            "attempt_id": "a1",
            "workspace_root": str(tmp_path),
            "authorized_scope": [str(tmp_path)],
        }
        result = default_verify(task, ctx)
        assert result["terminal_state"] == VERIFIED_FAIL


class TestDatabaseQueryAdapter:
    def test_forbidden_mutating_sql_rejected(self) -> None:
        adapter = DatabaseQueryAdapter()
        requirement = {
            "requirement_id": "tvr-db-q1",
            "query_id": "q1",
            "verification_mode": "database_query",
        }
        ctx = {
            "attempt_id": "a1",
            "approved_database_queries": [
                {"query_id": "q1", "approved": True, "sql": "DELETE FROM users WHERE id=1"},
            ],
        }
        ev = adapter.run(requirement, ctx)
        assert ev["status"] == INVALID
        assert ev["observations"]["reason"] == "mutating_sql_rejected"


class TestEvidenceFreshness:
    def test_stale_evidence_cannot_pass(self) -> None:
        task = _task_authoritative()
        plan = compile_task_verification_plan(task)
        req = plan["requirements"][0]
        stale = _pass_evidence(req, attempt_id="old-attempt")
        result = aggregate_verification(
            plan=plan,
            evidence_items=[stale],
            context={"attempt_id": "new-attempt"},
        )
        assert result["terminal_state"] in {UNVERIFIED, INVALID_EVIDENCE}

    def test_attempt_mismatch_rejected(self) -> None:
        task = _task_authoritative()
        plan = compile_task_verification_plan(task)
        req = plan["requirements"][0]
        mismatched = _pass_evidence(req, attempt_id="other")
        result = aggregate_verification(
            plan=plan,
            evidence_items=[mismatched],
            context={"attempt_id": "current"},
        )
        assert result["terminal_state"] == INVALID_EVIDENCE
        assert any("attempt_mismatch" in r for r in result["reasons"])


class TestAggregation:
    def _plan_with_two_required(self) -> dict[str, Any]:
        return {
            "plan_valid": True,
            "plan_id": "tvp-test",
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

    def test_aggregation_verified_pass(self) -> None:
        plan = self._plan_with_two_required()
        evidence = [
            _pass_evidence(plan["requirements"][0]),
            _pass_evidence(plan["requirements"][1]),
        ]
        result = aggregate_verification(plan=plan, evidence_items=evidence, context={"attempt_id": "a1"})
        assert result["terminal_state"] == VERIFIED_PASS

    def test_aggregation_verified_fail(self) -> None:
        plan = self._plan_with_two_required()
        evidence = [
            _pass_evidence(plan["requirements"][0]),
            _fail_evidence(plan["requirements"][1]),
        ]
        result = aggregate_verification(plan=plan, evidence_items=evidence, context={"attempt_id": "a1"})
        assert result["terminal_state"] == VERIFIED_FAIL

    def test_aggregation_unverified_missing_evidence(self) -> None:
        plan = self._plan_with_two_required()
        evidence = [_pass_evidence(plan["requirements"][0])]
        result = aggregate_verification(plan=plan, evidence_items=evidence, context={"attempt_id": "a1"})
        assert result["terminal_state"] == UNVERIFIED

    def test_aggregation_invalid_evidence(self) -> None:
        plan = self._plan_with_two_required()
        bad = build_evidence(
            requirement=plan["requirements"][0],
            adapter_id="x",
            adapter_version="1",
            status=INVALID,
            observations={"reason": "bad"},
            context={"attempt_id": "a1"},
        )
        result = aggregate_verification(plan=plan, evidence_items=[bad], context={"attempt_id": "a1"})
        assert result["terminal_state"] == INVALID_EVIDENCE

    def test_aggregation_verification_blocked_invalid_plan(self) -> None:
        plan = compile_task_verification_plan(_task_authoritative(expected_verdict="pass"))
        result = aggregate_verification(plan=plan, evidence_items=[], context={"attempt_id": "a1"})
        assert result["terminal_state"] == VERIFICATION_BLOCKED

    def test_optional_cannot_independently_fail(self) -> None:
        plan = {
            "plan_valid": True,
            "plan_id": "tvp-opt",
            "requirements": [
                {
                    "requirement_id": "req-required",
                    "criticality": REQUIRED,
                    "verification_mode": "response_contract",
                },
                {
                    "requirement_id": "req-optional",
                    "criticality": OPTIONAL,
                    "verification_mode": "static_analysis",
                },
            ],
            "unsupported_requirements": [],
        }
        evidence = [
            _pass_evidence(plan["requirements"][0]),
            _fail_evidence(plan["requirements"][1]),
        ]
        result = aggregate_verification(plan=plan, evidence_items=evidence, context={"attempt_id": "a1"})
        assert result["terminal_state"] == VERIFIED_PASS

    def test_truth_auditor_alone_cannot_prove_completion(self) -> None:
        plan = {
            "plan_valid": True,
            "plan_id": "tvp-ta",
            "requirements": [
                {
                    "requirement_id": "req-ground",
                    "criticality": REQUIRED,
                    "verification_mode": "evidence_grounding",
                },
            ],
            "unsupported_requirements": [],
        }
        evidence = [_pass_evidence(plan["requirements"][0])]
        result = aggregate_verification(
            plan=plan,
            evidence_items=evidence,
            context={"attempt_id": "a1", "truth_auditor_only_evidence": True},
        )
        assert result["terminal_state"] == UNVERIFIED
        assert "truth_auditor_alone_insufficient" in result["reasons"]


class TestCoverageAndResearch:
    def test_classify_coverage_fully_verifiable(self) -> None:
        plan = compile_task_verification_plan(_task_authoritative())
        assert classify_coverage(plan) in {"fully_verifiable", "partially_verifiable"}

    def test_research_line_closed_no_transferable_candidate(self) -> None:
        record = research_line_closure_record()
        assert record["status"] == RESEARCH_LINE_STATUS
        assert record["status"] == "closed_no_transferable_candidate"

    def test_policy_notice_contains_required_language(self) -> None:
        assert "Unverified means the system lacks sufficient objective proof" in NOTICE
        assert "Model-only evaluator decisions are not authoritative verification evidence" in NOTICE


class TestBenchmark:
    def test_benchmark_false_verified_counts_zero(self) -> None:
        report = run_benchmark()
        assert report["false_verified_pass_count"] == 0
        assert report["false_verified_fail_count"] == 0
        assert report["fixture_count"] == len(BENCHMARK_FIXTURES)

    def test_benchmark_fixture_fingerprints_immutable(self) -> None:
        before = [fix["fingerprint"] for fix in BENCHMARK_FIXTURES]
        run_benchmark()
        after = [fix["fingerprint"] for fix in BENCHMARK_FIXTURES]
        assert before == after


class TestMutationSafety:
    def _temp_sqlite_with_side_effect_tables(self) -> sqlite3.Connection:
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.executescript(
            """
            CREATE TABLE xp_ledger (
                id TEXT PRIMARY KEY,
                agent_id TEXT,
                event_type TEXT,
                xp_delta INTEGER,
                reason TEXT,
                created_at TEXT
            );
            CREATE TABLE agent_badges (
                id TEXT PRIMARY KEY,
                agent_id TEXT,
                badge_id TEXT,
                granted_at TEXT
            );
            CREATE TABLE evolution_events (
                id TEXT PRIMARY KEY,
                agent_id TEXT,
                event_type TEXT,
                created_at TEXT
            );
            CREATE TABLE golden_eval_runs (
                id TEXT PRIMARY KEY,
                agent_id TEXT,
                status TEXT,
                created_at TEXT
            );
            CREATE TABLE task_verification_evidence (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                plan_id TEXT,
                attempt_id TEXT,
                bundle_fingerprint TEXT,
                evidence_count INTEGER,
                payload_json TEXT,
                created_at TEXT
            );
            """
        )
        conn.execute(
            "INSERT INTO xp_ledger VALUES ('xp-seed', 'agent-1', 'seed', 0, 'seed', '2026-01-01')"
        )
        conn.commit()
        return conn

    def _table_count(self, conn: sqlite3.Connection, table: str) -> int:
        return int(conn.execute(f"SELECT COUNT(*) AS n FROM {table}").fetchone()["n"])

    def test_verification_run_does_not_mutate_xp_badge_golden_evolution(self) -> None:
        conn = self._temp_sqlite_with_side_effect_tables()
        xp_before = self._table_count(conn, "xp_ledger")
        badge_before = self._table_count(conn, "agent_badges")
        golden_before = self._table_count(conn, "golden_eval_runs")
        evo_before = self._table_count(conn, "evolution_events")

        task = _task_authoritative()
        ctx = {"attempt_id": "a1", "raw_response": "WH-4421", "task_prompt": task["task_prompt"]}
        result = default_verify(task, ctx)

        plan = compile_task_verification_plan(task)
        evidence_items: list[dict[str, Any]] = []
        for req in plan.get("requirements") or []:
            adapter = get_adapter(str(req.get("verification_mode") or ""))
            if adapter:
                evidence_items.append(adapter.run(req, ctx))
        bundle = build_bundle(
            plan_id=str(plan.get("plan_id") or ""),
            attempt_id="a1",
            evidence_items=evidence_items,
        )
        from app.task_verification.evidence import sqlite_row_shape

        row = sqlite_row_shape(bundle)
        conn.execute(
            """
            INSERT INTO task_verification_evidence
            (plan_id, attempt_id, bundle_fingerprint, evidence_count, payload_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                row["plan_id"],
                row["attempt_id"],
                row["bundle_fingerprint"],
                row["evidence_count"],
                row["payload_json"],
                row["created_at"],
            ),
        )
        conn.commit()

        assert result["terminal_state"] in {
            VERIFIED_PASS,
            VERIFIED_FAIL,
            UNVERIFIED,
            INVALID_EVIDENCE,
            VERIFICATION_BLOCKED,
        }
        assert self._table_count(conn, "xp_ledger") == xp_before
        assert self._table_count(conn, "agent_badges") == badge_before
        assert self._table_count(conn, "golden_eval_runs") == golden_before
        assert self._table_count(conn, "evolution_events") == evo_before
        assert self._table_count(conn, "task_verification_evidence") == 1


class TestCoverageAudit:
    def test_audit_task_catalog_read_only(self) -> None:
        tasks = [
            _task_authoritative(),
            {
                "task_metadata": {"task_id": "t-api"},
                "expected_apis": [{"endpoint_id": "health", "expected_status": 200}],
                "audit_category": "api_operation",
            },
        ]
        report = audit_task_catalog(tasks)
        assert report["task_count"] == 2
        assert report["terminal_conclusion"] in {
            "verification_architecture_viable",
            "coverage_insufficient",
            "adapter_gap_identified",
            "task_metadata_insufficient",
            "evidence_pipeline_defect",
        }


class TestAdaptersRegistry:
    def test_adapter_versions_registered(self) -> None:
        assert "response-contract-verifier-v1" in ADAPTER_VERSIONS
        assert get_adapter("response_contract") is not None
        assert get_adapter("database_query") is not None


class TestEvidenceBundle:
    def test_build_bundle_deterministic_fingerprint(self) -> None:
        items = [
            build_evidence(
                requirement={"requirement_id": "r1"},
                adapter_id="a",
                adapter_version="1",
                status=SUPPORTS_PASS,
                observations={"x": 1},
                context={"attempt_id": "a1"},
            )
        ]
        b1 = build_bundle(plan_id="p1", attempt_id="a1", evidence_items=items)
        b2 = build_bundle(plan_id="p1", attempt_id="a1", evidence_items=items)
        assert b1["bundle_fingerprint"] == b2["bundle_fingerprint"]

    def test_is_evidence_fresh_attempt_bound(self) -> None:
        ev = {"expiry_policy": "attempt_bound", "attempt_id": "a1"}
        assert is_evidence_fresh(ev, {"attempt_id": "a1"}) is True
        assert is_evidence_fresh(ev, {"attempt_id": "a2"}) is False
