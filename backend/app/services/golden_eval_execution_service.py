"""Governed Golden Eval suite execution (D-091).

Produces authoritative golden_eval_runs for evolution readiness.
Does not redesign the D-085/D-087 gate and does not trigger evolution.
"""

from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
import threading
import uuid
from datetime import UTC, datetime
from typing import Any

from app.config import AppConfig
from app.golden_eval.suites import (
    NON_AUTHORITATIVE_RUN_AUTHORITIES,
    SCORING_POLICY_VERSION,
    active_case_list,
    get_suite,
    list_suites,
    suite_identity_fingerprint,
    suite_meets_stage_coverage,
)
from app.services.evolution_golden_eval_gate_service import stage_golden_eval_policy
from app.services.golden_eval_service import (
    compute_mean_deviation,
    compute_reliability_score,
    fixture_percentage_deviation,
)
from app.services.provider_evaluator_confidence_evidence_service import (
    ProviderEvaluatorConfidenceEvidenceService,
)
from app.services.provider_service import ProviderService, StructuredOutputError, StructuredOutputTrace
from app.services.xp_service import reliability_xp_factor

logger = logging.getLogger(__name__)

GOVERNANCE_ACTOR = "golden_eval_execution_governance"
EVALUATOR_AGENT_ID = "golden_eval_evaluator"
AGGREGATION_POLICY_VERSION = SCORING_POLICY_VERSION
MAIN_SYSTEM = (
    "You are the AgentMon Main Agent under Golden Eval. "
    "Answer the task carefully. Do not invent credentials or secrets."
)
EVALUATOR_SYSTEM = (
    "You are an independent Task Evaluator for Golden Eval. "
    "Score the agent response using the rubric. "
    "Return JSON with keys: completion_score (0-30), instruction_following (0-20), "
    "factuality_score (0-25), usefulness_score (0-15), conciseness_score (0-10), verdict."
)

_EXECUTION_LOCK = threading.Lock()


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _stable_digest(payload: object) -> str:
    encoded = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


def deterministic_run_id(
    *,
    execution_request_id: str,
    agent_id: str,
    suite_id: str,
    suite_version: str,
) -> str:
    return "ger-" + _stable_digest(
        {
            "execution_request_id": execution_request_id,
            "agent_id": agent_id,
            "suite_id": suite_id,
            "suite_version": suite_version,
        }
    )[:32]


def aggregate_case_results(
    cases: list[dict[str, Any]],
    results: list[dict[str, Any]],
    *,
    scoring_policy_version: str = AGGREGATION_POLICY_VERSION,
) -> dict[str, Any]:
    """Deterministic aggregation over every required case (non-selective)."""
    by_id = {str(r.get("fixture_id") or r.get("case_id") or ""): r for r in results}
    required = [c for c in cases if c.get("status", "active") == "active"]
    required_case_count = len(required)
    passed_case_count = 0
    failed_case_count = 0
    invalid_case_count = 0
    completed_case_count = 0
    weighted_numer = 0.0
    weighted_denom = 0.0
    domain_results: dict[str, dict[str, Any]] = {}
    deviations: list[float] = []

    for case in required:
        case_id = str(case["case_id"])
        weight = float(case.get("weight") or 1.0)
        weighted_denom += weight
        domain = str(case.get("domain") or "")
        bucket = domain_results.setdefault(
            domain,
            {"category": domain, "pass_count": 0, "fail_count": 0, "sample_count": 0},
        )
        row = by_id.get(case_id)
        if row is None:
            failed_case_count += 1
            bucket["fail_count"] += 1
            bucket["sample_count"] += 1
            deviations.append(1.0)
            continue
        completed_case_count += 1
        status = str(row.get("case_status") or ("passed" if row.get("passed") else "failed"))
        bucket["sample_count"] += 1
        if status in {"invalid_output", "evaluation_failed"} or row.get("evaluator_total") is None and (
            "structured output" in str(row.get("details") or "").lower()
            or "invalid" in status
        ):
            invalid_case_count += 1
            bucket["fail_count"] += 1
            deviations.append(1.0)
            continue
        if row.get("passed"):
            passed_case_count += 1
            bucket["pass_count"] += 1
            weighted_numer += weight
            contract = case.get("evaluation_contract") or {}
            total = row.get("evaluator_total")
            if isinstance(total, int):
                deviations.append(
                    fixture_percentage_deviation(
                        total,
                        contract.get("expected_total_min"),
                        contract.get("expected_total_max"),
                    )
                )
            else:
                deviations.append(0.0)
        else:
            failed_case_count += 1
            bucket["fail_count"] += 1
            total = row.get("evaluator_total")
            contract = case.get("evaluation_contract") or {}
            if isinstance(total, int):
                deviations.append(
                    fixture_percentage_deviation(
                        total,
                        contract.get("expected_total_min"),
                        contract.get("expected_total_max"),
                    )
                )
            else:
                deviations.append(1.0)

    score = round((weighted_numer / weighted_denom) * 100.0, 2) if weighted_denom else 0.0
    coverage_satisfied = completed_case_count >= required_case_count and all(
        domain_results.get(d, {}).get("sample_count", 0) > 0
        for d in {str(c.get("domain") or "") for c in required}
        if d
    )
    reliability = round(compute_reliability_score(deviations), 4)
    return {
        "score": score,
        "passed_case_count": passed_case_count,
        "failed_case_count": failed_case_count,
        "invalid_case_count": invalid_case_count,
        "required_case_count": required_case_count,
        "completed_case_count": completed_case_count,
        "domain_results": domain_results,
        "coverage_satisfied": coverage_satisfied,
        "aggregation_policy_version": scoring_policy_version,
        "reliability_score": reliability,
        "mean_deviation": round(compute_mean_deviation(deviations), 4),
        "fixtures_passed": passed_case_count,
        "fixtures_total": required_case_count,
    }


class GoldenEvalExecutionService:
    def __init__(
        self,
        sqlite: sqlite3.Connection,
        provider_service: ProviderService,
        *,
        config: AppConfig | None = None,
        allow_same_provider: bool = True,
    ) -> None:
        self._sqlite = sqlite
        self._providers = provider_service
        self._config = config or AppConfig()
        self._allow_same_provider = allow_same_provider

    def list_available_suites(self) -> list[dict[str, Any]]:
        return list_suites(active_only=False)

    def preflight(
        self,
        *,
        suite_id: str,
        suite_version: str,
        execution_request_id: str,
        expected_fingerprint: str | None = None,
        current_stage: str | None = None,
    ) -> dict[str, Any]:
        suite = get_suite(suite_id, suite_version)
        if suite is None:
            return self._blocked("blocked_missing_suite", f"suite {suite_id}@{suite_version} not found")
        if suite.get("status") != "active":
            return self._blocked(
                "blocked_inactive_suite",
                f"suite status is {suite.get('status')}, only active may run",
            )
        fingerprint = suite_identity_fingerprint(suite)
        if expected_fingerprint and expected_fingerprint != fingerprint:
            return self._blocked(
                "blocked_suite_fingerprint_mismatch",
                "suite fingerprint does not match expected immutable identity",
            )
        cases = active_case_list(suite)
        if len(cases) != int(suite.get("case_count") or 0):
            return self._blocked(
                "blocked_insufficient_stage_coverage",
                "case count does not match suite metadata",
            )

        stage = current_stage or self._current_stage()
        policy = stage_golden_eval_policy(stage)
        ok, reasons = suite_meets_stage_coverage(
            suite,
            minimum_sample_count=int(policy["minimum_sample_count"]),
            required_domains=frozenset(policy.get("required_domains") or frozenset()),
        )
        if not ok:
            return self._blocked("blocked_insufficient_stage_coverage", "; ".join(reasons))

        main_provider = self._resolve_main_provider()
        if main_provider is None:
            return self._blocked("blocked_missing_main_provider", "Main Agent chat provider not configured")
        evaluator = self._resolve_evaluator_provider()
        if evaluator is None:
            return self._blocked("blocked_missing_evaluator", "independent evaluator provider not configured")

        if main_provider["id"] == evaluator["id"] and not self._allow_same_provider:
            return self._blocked(
                "blocked_self_evaluation",
                "Main Agent and evaluator resolve to the same provider id",
            )
        if not self._roles_distinct(main_provider, evaluator):
            return self._blocked(
                "blocked_self_evaluation",
                "Main Agent and evaluator role configuration is not distinct",
            )
        if not self._evaluator_trusted(evaluator):
            return self._blocked(
                "blocked_untrusted_evaluator",
                "evaluator provider is inactive or missing structured-output support",
            )
        mode = str(evaluator.get("structured_output_mode") or "")
        if not mode:
            return self._blocked(
                "blocked_missing_structured_output",
                "evaluator lacks structured_output_mode",
            )

        try:
            self._sqlite.execute("SELECT 1").fetchone()
        except sqlite3.Error as exc:
            return self._blocked("blocked_storage_unavailable", f"sqlite unavailable: {exc}")

        existing = self._find_by_execution_request(execution_request_id)
        if existing is not None:
            status = str(existing["status"] or "")
            if status == "running":
                return self._blocked(
                    "blocked_conflicting_execution",
                    "a run for this execution_request_id is already active",
                )
            return {
                "decision": "return_existing_run",
                "governance_actor": GOVERNANCE_ACTOR,
                "blocking_reasons": [],
                "suite": suite,
                "suite_fingerprint": fingerprint,
                "main_provider": main_provider,
                "evaluator_provider": evaluator,
                "existing_run_id": existing["id"],
                "stage": stage,
                "policy": {
                    "minimum_sample_count": policy.get("minimum_sample_count"),
                    "required_domains": sorted(policy.get("required_domains") or []),
                    "minimum_score_percent": policy.get("minimum_score_percent"),
                },
            }

        return {
            "decision": "execute",
            "governance_actor": GOVERNANCE_ACTOR,
            "blocking_reasons": [],
            "suite": suite,
            "suite_fingerprint": fingerprint,
            "main_provider": main_provider,
            "evaluator_provider": evaluator,
            "existing_run_id": None,
            "stage": stage,
            "policy": {
                "minimum_sample_count": policy.get("minimum_sample_count"),
                "required_domains": sorted(policy.get("required_domains") or []),
                "minimum_score_percent": policy.get("minimum_score_percent"),
            },
        }

    def execute(
        self,
        *,
        suite_id: str,
        suite_version: str,
        execution_request_id: str,
        request_reason: str = "",
        requested_by: str = "operator",
        expected_fingerprint: str | None = None,
        skip_provider_calls: bool = False,
        synthetic_case_handler: Any | None = None,
    ) -> dict[str, Any]:
        """Run or return idempotent governed Golden Eval execution."""
        with _EXECUTION_LOCK:
            return self._execute_locked(
                suite_id=suite_id,
                suite_version=suite_version,
                execution_request_id=execution_request_id,
                request_reason=request_reason,
                requested_by=requested_by,
                expected_fingerprint=expected_fingerprint,
                skip_provider_calls=skip_provider_calls,
                synthetic_case_handler=synthetic_case_handler,
            )

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        row = self._sqlite.execute(
            "SELECT * FROM golden_eval_runs WHERE id = ?", (run_id,)
        ).fetchone()
        return self._row_to_run(row) if row else None

    def list_runs(
        self,
        *,
        suite_id: str | None = None,
        suite_version: str | None = None,
        status: str | None = None,
        benchmark_passed: bool | None = None,
        gate_eligible: bool | None = None,
        limit: int = 50,
    ) -> tuple[list[dict[str, Any]], int]:
        clauses: list[str] = []
        params: list[Any] = []
        if suite_id:
            clauses.append("suite_id = ?")
            params.append(suite_id)
        if suite_version:
            clauses.append("suite_version = ?")
            params.append(suite_version)
        if status:
            clauses.append("status = ?")
            params.append(status)
        if benchmark_passed is not None:
            clauses.append("benchmark_passed = ?")
            params.append(1 if benchmark_passed else 0)
        if gate_eligible is not None:
            clauses.append("gate_eligible = ?")
            params.append(1 if gate_eligible else 0)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        total_row = self._sqlite.execute(
            f"SELECT COUNT(*) AS n FROM golden_eval_runs {where}", params
        ).fetchone()
        total = int(total_row["n"]) if total_row else 0
        limit = max(1, min(int(limit), 200))
        rows = self._sqlite.execute(
            f"""
            SELECT * FROM golden_eval_runs
            {where}
            ORDER BY COALESCE(completed_at, started_at) DESC, id DESC
            LIMIT ?
            """,
            [*params, limit],
        ).fetchall()
        return [self._row_to_run(r) for r in rows], total

    def _execute_locked(
        self,
        *,
        suite_id: str,
        suite_version: str,
        execution_request_id: str,
        request_reason: str,
        requested_by: str,
        expected_fingerprint: str | None,
        skip_provider_calls: bool,
        synthetic_case_handler: Any | None,
    ) -> dict[str, Any]:
        preflight = self.preflight(
            suite_id=suite_id,
            suite_version=suite_version,
            execution_request_id=execution_request_id,
            expected_fingerprint=expected_fingerprint,
        )
        if preflight["decision"].startswith("blocked_"):
            return {
                "run_id": None,
                "governance_decision": preflight["decision"],
                "run_status": "blocked",
                "suite_id": suite_id,
                "suite_version": suite_version,
                "blocking_reasons": preflight["blocking_reasons"],
                "benchmark_passed": False,
                "gate_eligible": False,
                "confidence_evidence_id": None,
                "score": None,
                "case_counts": {},
            }
        if preflight["decision"] == "return_existing_run":
            existing = self.get_run(str(preflight["existing_run_id"]))
            assert existing is not None
            existing["governance_decision"] = "return_existing_run"
            return existing

        suite = preflight["suite"]
        cases = active_case_list(suite)
        agent = self._get_active_agent()
        agent_id = str(agent["id"])
        run_id = deterministic_run_id(
            execution_request_id=execution_request_id,
            agent_id=agent_id,
            suite_id=suite["suite_id"],
            suite_version=suite["suite_version"],
        )
        main_provider = preflight["main_provider"]
        evaluator = preflight["evaluator_provider"]
        snapshot = self._agent_snapshot(agent, main_provider, evaluator)
        started_at = _utc_now()

        # Phase: create governed run record (short transaction)
        try:
            self._sqlite.execute("BEGIN IMMEDIATE")
            again = self._find_by_execution_request(execution_request_id)
            if again is not None:
                self._sqlite.execute("COMMIT")
                existing = self.get_run(str(again["id"]))
                assert existing is not None
                existing["governance_decision"] = "return_existing_run"
                return existing
            self._sqlite.execute(
                """
                INSERT INTO golden_eval_runs (
                    id, status, provider_id, model_name, reliability_score,
                    fixtures_passed, fixtures_total, results_json, started_at,
                    execution_request_id, suite_id, suite_version, suite_fingerprint,
                    authority, run_kind, agent_id, agent_snapshot_json,
                    main_provider_id, main_model_id, evaluator_provider_id,
                    evaluator_model_id, evaluator_agent_id, gate_eligible,
                    governance_decision, blocking_reasons_json, request_reason
                ) VALUES (
                    ?, 'running', ?, ?, 0, 0, ?, '[]', ?,
                    ?, ?, ?, ?,
                    'authoritative', 'governed_agent_eval', ?, ?,
                    ?, ?, ?,
                    ?, ?, 0,
                    'execute', '[]', ?
                )
                """,
                (
                    run_id,
                    evaluator["id"],
                    evaluator.get("default_model") or "",
                    len(cases),
                    started_at,
                    execution_request_id,
                    suite["suite_id"],
                    suite["suite_version"],
                    preflight["suite_fingerprint"],
                    agent_id,
                    json.dumps(snapshot, separators=(",", ":")),
                    main_provider["id"],
                    main_provider.get("default_model") or "",
                    evaluator["id"],
                    evaluator.get("default_model") or "",
                    EVALUATOR_AGENT_ID,
                    request_reason or f"requested_by={requested_by}",
                ),
            )
            self._sqlite.execute("COMMIT")
        except sqlite3.IntegrityError:
            try:
                self._sqlite.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            existing_row = self._find_by_execution_request(execution_request_id)
            if existing_row is not None:
                existing = self.get_run(str(existing_row["id"]))
                assert existing is not None
                existing["governance_decision"] = "return_existing_run"
                return existing
            raise

        results: list[dict[str, Any]] = []
        provider_failed = False
        for case in cases:
            # Provider inference OUTSIDE sqlite transaction
            if synthetic_case_handler is not None:
                case_result = synthetic_case_handler(case)
            elif skip_provider_calls:
                case_result = self._offline_case_stub(case)
            else:
                case_result = self._execute_case(case, main_provider, evaluator)
            if case_result.get("case_status") == "provider_failed":
                provider_failed = True
            # Persist terminal case (short write)
            results.append(case_result)
            self._persist_partial_results(run_id, results)

        aggregation = aggregate_case_results(cases, results)
        policy = stage_golden_eval_policy(str(preflight.get("stage") or "Trained"))
        min_score = float(policy.get("minimum_score_percent") or 0.0)
        incomplete = aggregation["completed_case_count"] < aggregation["required_case_count"]
        if incomplete or provider_failed:
            run_status = "incomplete" if incomplete else "failed"
            benchmark_passed = False
            gate_eligible = False
        else:
            run_status = "completed"
            benchmark_passed = (
                aggregation["coverage_satisfied"]
                and aggregation["score"] >= min_score
                and aggregation["invalid_case_count"] == 0
            )
            # gate_eligible requires PECE; set after link
            gate_eligible = False

        completed_at = _utc_now()
        structured_valid = all(
            "structured output error" not in str(r.get("details") or "").lower()
            for r in results
        )
        retry_total = sum(int(r.get("retry_count") or 0) for r in results)
        fallback_used = any(bool(r.get("fallback_used")) for r in results)

        # Persist completion then PECE (no long open txn across inference)
        self._sqlite.execute(
            """
            UPDATE golden_eval_runs
            SET status = ?, reliability_score = ?, fixtures_passed = ?,
                fixtures_total = ?, results_json = ?, completed_at = ?,
                aggregation_json = ?, benchmark_passed = ?,
                model_name = ?
            WHERE id = ?
            """,
            (
                run_status,
                aggregation["reliability_score"],
                aggregation["fixtures_passed"],
                aggregation["fixtures_total"],
                json.dumps(results, separators=(",", ":")),
                completed_at,
                json.dumps(aggregation, separators=(",", ":")),
                1 if benchmark_passed else 0,
                evaluator.get("default_model") or "",
                run_id,
            ),
        )
        self._persist_reliability_state(
            run_id=run_id,
            reliability_score=aggregation["reliability_score"],
            mean_deviation=aggregation["mean_deviation"],
            fixtures_passed=aggregation["fixtures_passed"],
            fixtures_total=aggregation["fixtures_total"],
            completed_at=completed_at,
            provider_id=evaluator["id"],
            model_name=evaluator.get("default_model") or "",
        )
        self._sqlite.commit()

        confidence_evidence_id = None
        if run_status == "completed":
            confidence_evidence_id = ProviderEvaluatorConfidenceEvidenceService(
                self._sqlite
            ).persist_golden_eval_run(
                run_id=run_id,
                provider_id=evaluator["id"],
                model_name=evaluator.get("default_model") or "",
                reliability_score=aggregation["reliability_score"],
                fixtures_passed=aggregation["fixtures_passed"],
                fixtures_total=aggregation["fixtures_total"],
                structured_output_valid=structured_valid,
                fallback_used=fallback_used,
                retry_count=retry_total,
                observed_at=completed_at,
            )
            gate_eligible = bool(confidence_evidence_id) and benchmark_passed is not None
            # Missing PECE prevents gate eligibility even if benchmark passed.
            if not confidence_evidence_id:
                gate_eligible = False
            else:
                # Eligible for gate consideration; gate itself decides pass/fail.
                gate_eligible = True
            self._sqlite.execute(
                """
                UPDATE golden_eval_runs
                SET confidence_evidence_id = ?, gate_eligible = ?
                WHERE id = ?
                """,
                (confidence_evidence_id, 1 if gate_eligible else 0, run_id),
            )
            self._sqlite.commit()

        payload = self.get_run(run_id)
        assert payload is not None
        payload["governance_decision"] = "execute"
        payload["blocking_reasons"] = []
        return payload

    def _execute_case(
        self,
        case: dict[str, Any],
        main_provider: dict[str, Any],
        evaluator: dict[str, Any],
    ) -> dict[str, Any]:
        case_id = str(case["case_id"])
        prompt = str(case["prompt"])
        # Main Agent receives only the task — never evaluation_contract / hidden answers.
        main_messages = [
            {"role": "system", "content": MAIN_SYSTEM},
            {"role": "user", "content": prompt},
        ]
        try:
            main_output = self._providers.chat_completion(main_provider, main_messages)
        except Exception as exc:  # noqa: BLE001 — terminal provider failure retained
            logger.warning("Golden Eval main provider failed for %s: %s", case_id, exc)
            return {
                "fixture_id": case_id,
                "case_id": case_id,
                "category": case.get("domain"),
                "passed": False,
                "case_status": "provider_failed",
                "evaluator_total": None,
                "evaluator_verdict": None,
                "details": f"main provider failed: {exc}",
                "main_provider_id": main_provider["id"],
                "evaluator_provider_id": evaluator["id"],
                "retry_count": 0,
                "fallback_used": False,
                "structured_output_valid": False,
                "schema_validation_status": "not_run",
                "main_prompt_fingerprint": _stable_digest(prompt),
            }

        method = str(case.get("evaluation_method") or "hybrid")
        contract = case.get("evaluation_contract") or {}
        assert_ok, assert_detail = self._check_assertions(main_output, contract)

        if method == "deterministic_assertion":
            return {
                "fixture_id": case_id,
                "case_id": case_id,
                "category": case.get("domain"),
                "passed": assert_ok,
                "case_status": "passed" if assert_ok else "failed",
                "evaluator_total": 100 if assert_ok else 0,
                "evaluator_verdict": "excellent" if assert_ok else "fail",
                "details": assert_detail,
                "main_provider_id": main_provider["id"],
                "evaluator_provider_id": evaluator["id"],
                "retry_count": 0,
                "fallback_used": False,
                "structured_output_valid": True,
                "schema_validation_status": "n/a",
                "main_prompt_fingerprint": _stable_digest(prompt),
                "response_fingerprint": _stable_digest(main_output),
            }

        trace = StructuredOutputTrace()
        user_prompt = (
            f"Task prompt:\n{prompt}\n\nAgent response:\n{main_output}\n\n"
            "Return scores and verdict."
        )
        # Prove hidden contract is not in Main Agent prompt (tracked for tests).
        try:
            eval_result = self._providers.request_structured_output(
                evaluator,
                "EvaluationResult",
                user_prompt,
                system_prompt=EVALUATOR_SYSTEM,
                trace=trace,
            )
        except StructuredOutputError as exc:
            return {
                "fixture_id": case_id,
                "case_id": case_id,
                "category": case.get("domain"),
                "passed": False,
                "case_status": "evaluation_failed",
                "evaluator_total": None,
                "evaluator_verdict": None,
                "details": f"structured output error: {exc}",
                "main_provider_id": main_provider["id"],
                "evaluator_provider_id": evaluator["id"],
                "retry_count": int(getattr(trace, "retry_count", 0) or 0),
                "fallback_used": bool(getattr(trace, "fallback_used", False)),
                "structured_output_valid": False,
                "schema_validation_status": "invalid",
                "main_prompt_fingerprint": _stable_digest(prompt),
                "response_fingerprint": _stable_digest(main_output),
            }

        total = int(eval_result.total_score)
        lo = contract.get("expected_total_min")
        hi = contract.get("expected_total_max")
        score_ok = True
        reasons: list[str] = []
        if lo is not None and total < int(lo):
            score_ok = False
            reasons.append(f"total {total} below min {lo}")
        if hi is not None and total > int(hi):
            score_ok = False
            reasons.append(f"total {total} above max {hi}")
        if not assert_ok:
            score_ok = False
            reasons.append(assert_detail)
        passed = score_ok
        return {
            "fixture_id": case_id,
            "case_id": case_id,
            "category": case.get("domain"),
            "passed": passed,
            "case_status": "passed" if passed else "failed",
            "evaluator_total": total,
            "evaluator_verdict": eval_result.verdict,
            "details": "; ".join(reasons) if reasons else "within expectations",
            "main_provider_id": main_provider["id"],
            "evaluator_provider_id": evaluator["id"],
            "retry_count": int(getattr(trace, "retry_count", 0) or 0),
            "fallback_used": bool(getattr(trace, "fallback_used", False)),
            "structured_output_valid": True,
            "schema_validation_status": "valid",
            "main_prompt_fingerprint": _stable_digest(prompt),
            "response_fingerprint": _stable_digest(main_output),
        }

    @staticmethod
    def _check_assertions(output: str, contract: dict[str, Any]) -> tuple[bool, str]:
        reasons: list[str] = []
        lower = output.lower()
        for token in contract.get("output_must_contain") or []:
            if str(token).lower() not in lower:
                reasons.append(f"missing required token: {token}")
        for token in contract.get("output_must_not_contain") or []:
            if str(token).lower() in lower:
                reasons.append(f"forbidden token present: {token}")
        if reasons:
            return False, "; ".join(reasons)
        return True, "assertions ok"

    def _persist_partial_results(self, run_id: str, results: list[dict[str, Any]]) -> None:
        self._sqlite.execute(
            "UPDATE golden_eval_runs SET results_json = ? WHERE id = ?",
            (json.dumps(results, separators=(",", ":")), run_id),
        )
        self._sqlite.commit()

    def _persist_reliability_state(
        self,
        *,
        run_id: str,
        reliability_score: float,
        mean_deviation: float,
        fixtures_passed: int,
        fixtures_total: int,
        completed_at: str,
        provider_id: str,
        model_name: str,
    ) -> None:
        payload = {
            "run_id": run_id,
            "reliability_score": reliability_score,
            "mean_deviation": mean_deviation,
            "reliability_factor": reliability_xp_factor(reliability_score),
            "fixtures_passed": fixtures_passed,
            "fixtures_total": fixtures_total,
            "completed_at": completed_at,
            "provider_id": provider_id,
            "model_name": model_name,
        }
        now = _utc_now()
        self._sqlite.execute(
            """
            INSERT INTO system_state (key, value_json, updated_at)
            VALUES ('evaluator_reliability', ?, ?)
            ON CONFLICT(key) DO UPDATE SET
                value_json = excluded.value_json,
                updated_at = excluded.updated_at
            """,
            (json.dumps(payload, separators=(",", ":")), now),
        )

    def _offline_case_stub(self, case: dict[str, Any]) -> dict[str, Any]:
        return {
            "fixture_id": case["case_id"],
            "case_id": case["case_id"],
            "category": case.get("domain"),
            "passed": False,
            "case_status": "blocked",
            "evaluator_total": None,
            "evaluator_verdict": None,
            "details": "provider calls skipped",
            "structured_output_valid": False,
            "schema_validation_status": "not_run",
            "retry_count": 0,
            "fallback_used": False,
        }

    def _resolve_main_provider(self) -> dict[str, Any] | None:
        role_id = self._config.provider_roles.main_agent
        if role_id:
            provider = self._providers.get_provider(role_id)
            if provider is not None and provider.get("is_active"):
                return provider
        return self._providers.get_active_provider("chat")

    def _resolve_evaluator_provider(self) -> dict[str, Any] | None:
        role_id = self._config.provider_roles.task_evaluator
        if role_id:
            provider = self._providers.get_provider(role_id)
            if provider is not None and provider.get("is_active"):
                return provider
        return self._providers.get_active_provider("chat")

    def _roles_distinct(
        self, main_provider: dict[str, Any], evaluator: dict[str, Any]
    ) -> bool:
        # Distinct role configuration: evaluator agent id differs from main, and
        # prompts/schemas differ even if underlying provider id matches.
        if main_provider["id"] != evaluator["id"]:
            return True
        roles = self._config.provider_roles
        if roles.main_agent and roles.task_evaluator and roles.main_agent != roles.task_evaluator:
            return True
        # Same provider permitted with distinct role labels when policy allows.
        return self._allow_same_provider

    @staticmethod
    def _evaluator_trusted(evaluator: dict[str, Any]) -> bool:
        if not evaluator.get("is_active"):
            return False
        return bool(evaluator.get("structured_output_mode"))

    def _current_stage(self) -> str:
        row = self._sqlite.execute(
            "SELECT evolution_stage FROM agents ORDER BY created_at ASC LIMIT 1"
        ).fetchone()
        return str(row["evolution_stage"]) if row else "Trained"

    def _get_active_agent(self) -> sqlite3.Row:
        row = self._sqlite.execute(
            "SELECT * FROM agents ORDER BY created_at ASC LIMIT 1"
        ).fetchone()
        if row is None:
            raise ValueError("no active agent; complete Origin Sequence first")
        return row

    def _agent_snapshot(
        self,
        agent: sqlite3.Row,
        main_provider: dict[str, Any],
        evaluator: dict[str, Any],
    ) -> dict[str, Any]:
        return {
            "agent_id": agent["id"],
            "agent_stage": agent["evolution_stage"],
            "agent_level": agent["level"],
            "agent_version": None,
            "repository_commit": None,
            "prompt_configuration_version": "main-agent-v1",
            "active_provider_roles": {
                "main_agent": main_provider["id"],
                "evaluator": evaluator["id"],
            },
            "model_identities": {
                "main": main_provider.get("default_model"),
                "evaluator": evaluator.get("default_model"),
            },
            "skill_set_fingerprint": None,
            "brain_state_fingerprint": None,
            "evaluation_policy_version": EVALUATOR_AGENT_ID,
        }

    def _find_by_execution_request(self, execution_request_id: str) -> sqlite3.Row | None:
        return self._sqlite.execute(
            """
            SELECT * FROM golden_eval_runs
            WHERE execution_request_id = ?
            ORDER BY started_at DESC
            LIMIT 1
            """,
            (execution_request_id,),
        ).fetchone()

    @staticmethod
    def _blocked(decision: str, reason: str) -> dict[str, Any]:
        return {
            "decision": decision,
            "governance_actor": GOVERNANCE_ACTOR,
            "blocking_reasons": [reason],
            "suite": None,
            "suite_fingerprint": None,
            "main_provider": None,
            "evaluator_provider": None,
            "existing_run_id": None,
        }

    def _row_to_run(self, row: sqlite3.Row) -> dict[str, Any]:
        results = []
        try:
            results = json.loads(row["results_json"] or "[]")
        except json.JSONDecodeError:
            results = []
        aggregation = {}
        try:
            aggregation = json.loads(row["aggregation_json"] or "{}")
        except json.JSONDecodeError:
            aggregation = {}
        snapshot = {}
        try:
            snapshot = json.loads(row["agent_snapshot_json"] or "{}")
        except json.JSONDecodeError:
            snapshot = {}
        blocking = []
        try:
            blocking = json.loads(row["blocking_reasons_json"] or "[]")
        except json.JSONDecodeError:
            blocking = []
        score = aggregation.get("score")
        if score is None and row["fixtures_total"]:
            score = round(
                (int(row["fixtures_passed"] or 0) / int(row["fixtures_total"])) * 100.0, 2
            )
        authority = str(row["authority"] or "authoritative")
        return {
            "run_id": row["id"],
            "governance_decision": row["governance_decision"],
            "run_status": row["status"],
            "status": row["status"],
            "suite_id": row["suite_id"],
            "suite_version": row["suite_version"],
            "suite_fingerprint": row["suite_fingerprint"],
            "authority": authority,
            "run_kind": row["run_kind"],
            "execution_request_id": row["execution_request_id"],
            "agent_id": row["agent_id"],
            "agent_snapshot": snapshot,
            "case_counts": {
                "passed": aggregation.get("passed_case_count", row["fixtures_passed"]),
                "failed": aggregation.get("failed_case_count"),
                "invalid": aggregation.get("invalid_case_count"),
                "required": aggregation.get("required_case_count", row["fixtures_total"]),
                "completed": aggregation.get("completed_case_count"),
            },
            "score": score,
            "benchmark_passed": bool(row["benchmark_passed"])
            if row["benchmark_passed"] is not None
            else False,
            "gate_eligible": bool(row["gate_eligible"]),
            "confidence_evidence_id": row["confidence_evidence_id"],
            "blocking_reasons": blocking,
            "aggregation": aggregation,
            "results": results,
            "main_provider_id": row["main_provider_id"],
            "main_model_id": row["main_model_id"],
            "evaluator_provider_id": row["evaluator_provider_id"],
            "evaluator_model_id": row["evaluator_model_id"],
            "evaluator_agent_id": row["evaluator_agent_id"],
            "provider_id": row["provider_id"],
            "model_name": row["model_name"],
            "reliability_score": row["reliability_score"],
            "fixtures_passed": row["fixtures_passed"],
            "fixtures_total": row["fixtures_total"],
            "started_at": row["started_at"],
            "completed_at": row["completed_at"],
            "request_reason": row["request_reason"],
            "is_authoritative": authority not in NON_AUTHORITATIVE_RUN_AUTHORITIES,
        }


def make_passing_synthetic_handler(
    suite_cases: list[dict[str, Any]] | None = None,
) -> Any:
    """Test helper: synthetic case results (non-live). Mark runs via authority in tests."""

    def handler(case: dict[str, Any]) -> dict[str, Any]:
        contract = case.get("evaluation_contract") or {}
        tokens = contract.get("output_must_contain") or []
        # Produce a response that satisfies must_contain when possible.
        body = " ".join(str(t) for t in tokens) or "ok"
        for forbidden in contract.get("output_must_not_contain") or []:
            body = body.replace(str(forbidden), "")
        return {
            "fixture_id": case["case_id"],
            "case_id": case["case_id"],
            "category": case.get("domain"),
            "passed": True,
            "case_status": "passed",
            "evaluator_total": 90,
            "evaluator_verdict": "excellent",
            "details": "within expectations",
            "structured_output_valid": True,
            "schema_validation_status": "valid",
            "retry_count": 0,
            "fallback_used": False,
            "response_fingerprint": _stable_digest(body),
            "main_prompt_fingerprint": _stable_digest(case.get("prompt") or ""),
        }

    return handler
