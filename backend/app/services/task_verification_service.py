"""Task verification orchestrator (D-112). Evidence-only; never awards XP."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import UTC, datetime
from typing import Any

from app.schemas.sqlite_ddl import TASK_VERIFICATION_DDL
from app.task_verification.adapters import ADAPTER_VERSIONS, get_adapter
from app.task_verification.aggregation import aggregate_verification, classify_coverage
from app.task_verification.benchmark import (
    BENCHMARK_FIXTURES,
    SUITE_ID,
    SUITE_VERSION,
    _prepare_context,
    run_benchmark,
)
from app.task_verification.coverage_audit import audit_task_catalog
from app.task_verification.evidence import build_bundle
from app.task_verification.plan_compiler import COMPILER_VERSION, compile_task_verification_plan
from app.task_verification.policy import (
    NOTICE,
    TERMINAL_ARCHITECTURE_FAILED,
    TERMINAL_ARCHITECTURE_VALIDATED,
)
from app.task_verification.research_line import research_line_closure_record

_FORBIDDEN_MUTATION_TABLES = frozenset(
    {
        "xp_ledger",
        "skills",
        "badges",
        "golden_eval",
        "evolution",
        "avatar",
        "provider_config",
        "evaluator",
    }
)


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _stable_digest(payload: object) -> str:
    encoded = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


def _parse_json(raw: Any) -> Any:
    if raw is None:
        return None
    if isinstance(raw, (dict, list)):
        return raw
    try:
        return json.loads(str(raw))
    except (json.JSONDecodeError, TypeError):
        return None


def _task_id_from_authoritative(task_authoritative: dict[str, Any]) -> str:
    meta = task_authoritative.get("task_metadata") or {}
    if isinstance(meta, dict):
        return str(meta.get("task_id") or "")
    return ""


def _suite_fingerprint() -> str:
    return _stable_digest(
        {
            "suite_id": SUITE_ID,
            "suite_version": SUITE_VERSION,
            "fixture_fingerprints": [fix.get("fingerprint") for fix in BENCHMARK_FIXTURES],
        }
    )


# Benchmark fixture categories → D-112P retrospective audit categories.
_BENCHMARK_TO_AUDIT_CATEGORY: dict[str, str] = {
    "response_contract": "formatting",
    "artifact_code": "code_change",
    "api_database": "api_operation",
    "evidence_grounded": "research_response",
    "unverifiable": "open_ended",
}


def _default_audit_catalog() -> list[dict[str, Any]]:
    tasks: list[dict[str, Any]] = []
    for fix in BENCHMARK_FIXTURES:
        task = dict(fix.get("task_authoritative") or {})
        raw_cat = str(fix.get("category") or "")
        mapped = _BENCHMARK_TO_AUDIT_CATEGORY.get(raw_cat)
        if mapped:
            task["audit_category"] = mapped
        # Prefer more specific category when structured signals are present.
        if task.get("expected_apis"):
            task["audit_category"] = "api_operation"
        elif (task.get("project_configuration") or {}).get("approved_database_queries"):
            task["audit_category"] = "database_operation"
        elif task.get("declared_output_artifacts") and not task.get("expected_files") and not task.get(
            "authorized_commands"
        ):
            task["audit_category"] = "file_artifact"
        elif task.get("expected_files") or task.get("authorized_commands"):
            task["audit_category"] = "code_change"
        elif task.get("explicit_evidence"):
            task["audit_category"] = "research_response"
        elif mapped == "formatting":
            prompt = str(task.get("task_prompt") or "").lower()
            if "json" not in prompt:
                task["audit_category"] = "simple_factual"
        elif not task.get("audit_category") and raw_cat:
            task["audit_category"] = raw_cat
        tasks.append(task)
    return tasks


class TaskVerificationService:
    """Plan compile, attempt verification, benchmark, and coverage audit persistence."""

    def __init__(self, sqlite: sqlite3.Connection) -> None:
        self._sqlite = sqlite
        self.ensure_tables()

    def ensure_tables(self) -> None:
        self._sqlite.executescript(TASK_VERIFICATION_DDL)
        self._sqlite.commit()

    def compile_and_store_plan(
        self,
        task_authoritative: dict[str, Any],
        *,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        plan = compile_task_verification_plan(task_authoritative)
        coverage = classify_coverage(plan)
        task_id = _task_id_from_authoritative(task_authoritative)
        now = _utc_now()
        storage_plan_id = "tvp-" + _stable_digest(
            {
                "compiler_plan_id": plan.get("plan_id"),
                "request_id": request_id,
                "created_at": now,
            }
        )[:24]
        self._sqlite.execute(
            """
            INSERT INTO task_verification_plans (
                plan_id, task_id, request_id, compiler_version, plan_json,
                fingerprint, plan_valid, coverage, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                storage_plan_id,
                task_id,
                str(request_id or ""),
                COMPILER_VERSION,
                json.dumps(plan),
                str(plan.get("plan_fingerprint") or ""),
                1 if plan.get("plan_valid", True) else 0,
                coverage,
                now,
            ),
        )
        self._sqlite.commit()
        return {
            **plan,
            "storage_plan_id": storage_plan_id,
            "task_id": task_id,
            "request_id": str(request_id or ""),
            "coverage": coverage,
            "created_at": now,
            "notice": NOTICE,
        }

    def verify_attempt(
        self,
        task_authoritative: dict[str, Any],
        attempt_context: dict[str, Any],
        *,
        request_id: str | None = None,
        safe_adapters_only: bool = False,
    ) -> dict[str, Any]:
        ctx = _prepare_context(dict(attempt_context))
        plan = compile_task_verification_plan(task_authoritative)
        if safe_adapters_only:
            from app.task_outcome_shadow_governance.models import is_safe_adapter_mode

            plan = {
                **plan,
                "requirements": [
                    req
                    for req in list(plan.get("requirements") or [])
                    if is_safe_adapter_mode(str(req.get("verification_mode") or ""))
                ],
            }
        coverage = classify_coverage(plan)
        attempt_id = str(ctx.get("attempt_id") or "")
        task_id = _task_id_from_authoritative(task_authoritative)
        compiler_plan_id = str(plan.get("plan_id") or "")

        evidence_items: list[dict[str, Any]] = []
        for req in plan.get("requirements") or []:
            mode = str(req.get("verification_mode") or "")
            adapter = get_adapter(mode)
            if adapter is None:
                continue
            evidence_items.append(adapter.run(req, ctx))

        bundle = build_bundle(
            plan_id=compiler_plan_id,
            attempt_id=attempt_id,
            evidence_items=evidence_items,
        )
        result = aggregate_verification(plan=plan, evidence_items=evidence_items, context=ctx)

        now = _utc_now()
        verification_id = "tv-" + _stable_digest(
            {
                "plan_id": compiler_plan_id,
                "attempt_id": attempt_id,
                "terminal_state": result.get("terminal_state"),
                "request_id": request_id,
                "created_at": now,
            }
        )[:24]
        bundle_id = "tveb-" + _stable_digest(
            {
                "verification_id": verification_id,
                "bundle": bundle,
            }
        )[:24]
        storage_plan_id = "tvp-" + _stable_digest(
            {
                "plan_id": compiler_plan_id,
                "verification_id": verification_id,
                "created_at": now,
            }
        )[:24]

        self._sqlite.execute(
            """
            INSERT INTO task_verification_plans (
                plan_id, task_id, request_id, compiler_version, plan_json,
                fingerprint, plan_valid, coverage, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                storage_plan_id,
                task_id,
                str(request_id or ""),
                COMPILER_VERSION,
                json.dumps(plan),
                str(plan.get("plan_fingerprint") or ""),
                1 if plan.get("plan_valid", True) else 0,
                coverage,
                now,
            ),
        )
        self._sqlite.execute(
            """
            INSERT INTO task_verification_evidence_bundles (
                bundle_id, verification_id, plan_id, attempt_id, bundle_json,
                fingerprint, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                bundle_id,
                verification_id,
                compiler_plan_id,
                attempt_id,
                json.dumps(bundle),
                str(bundle.get("bundle_fingerprint") or ""),
                now,
            ),
        )
        self._sqlite.execute(
            """
            INSERT INTO task_verifications (
                verification_id, plan_id, attempt_id, task_id, request_id,
                terminal_state, coverage, result_json, bundle_id, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                verification_id,
                compiler_plan_id,
                attempt_id,
                task_id,
                str(request_id or ""),
                str(result.get("terminal_state") or ""),
                str(result.get("coverage") or coverage),
                json.dumps(result),
                bundle_id,
                now,
            ),
        )
        self._sqlite.commit()

        return {
            **result,
            "verification_id": verification_id,
            "bundle_id": bundle_id,
            "plan_id": compiler_plan_id,
            "storage_plan_id": storage_plan_id,
            "task_id": task_id,
            "request_id": str(request_id or ""),
            "plan": plan,
            "bundle": bundle,
            "evidence_items": evidence_items,
            "notice": NOTICE,
            "created_at": now,
        }

    def list_plans(self, *, limit: int = 20) -> list[dict[str, Any]]:
        rows = self._sqlite.execute(
            """
            SELECT * FROM task_verification_plans
            ORDER BY created_at DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [self._plan_row_to_dict(row) for row in rows]

    def get_plan(self, plan_id: str) -> dict[str, Any] | None:
        row = self._sqlite.execute(
            """
            SELECT * FROM task_verification_plans
            WHERE plan_id = ?
               OR fingerprint = ?
               OR json_extract(plan_json, '$.plan_id') = ?
            ORDER BY created_at DESC LIMIT 1
            """,
            (plan_id, plan_id, plan_id),
        ).fetchone()
        if row is None:
            return None
        return self._plan_row_to_dict(row)

    def list_verifications(self, *, limit: int = 20) -> list[dict[str, Any]]:
        rows = self._sqlite.execute(
            """
            SELECT * FROM task_verifications
            ORDER BY created_at DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [self._verification_row_to_dict(row) for row in rows]

    def get_verification(self, verification_id: str) -> dict[str, Any] | None:
        row = self._sqlite.execute(
            "SELECT * FROM task_verifications WHERE verification_id = ?",
            (verification_id,),
        ).fetchone()
        if row is None:
            return None
        return self._verification_row_to_dict(row)

    def get_evidence_bundle(self, bundle_id: str) -> dict[str, Any] | None:
        row = self._sqlite.execute(
            "SELECT * FROM task_verification_evidence_bundles WHERE bundle_id = ?",
            (bundle_id,),
        ).fetchone()
        if row is None:
            return None
        data = dict(row)
        data["bundle"] = _parse_json(data.get("bundle_json")) or {}
        return data

    def list_benchmark_runs(self, *, limit: int = 20) -> list[dict[str, Any]]:
        rows = self._sqlite.execute(
            """
            SELECT * FROM task_verification_benchmark_runs
            ORDER BY created_at DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [self._benchmark_row_to_dict(row) for row in rows]

    def get_benchmark_run(self, run_id: str) -> dict[str, Any] | None:
        row = self._sqlite.execute(
            "SELECT * FROM task_verification_benchmark_runs WHERE run_id = ?",
            (run_id,),
        ).fetchone()
        if row is None:
            return None
        return self._benchmark_row_to_dict(row)

    def list_coverage_audits(self, *, limit: int = 20) -> list[dict[str, Any]]:
        rows = self._sqlite.execute(
            """
            SELECT * FROM task_verification_coverage_audits
            ORDER BY created_at DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [self._coverage_audit_row_to_dict(row) for row in rows]

    def run_benchmark_suite(self, request_id: str) -> dict[str, Any]:
        metrics = run_benchmark()
        accuracy = float(metrics.get("expected_state_accuracy") or 0.0)
        false_pass = int(metrics.get("false_verified_pass_count") or 0)
        false_fail = int(metrics.get("false_verified_fail_count") or 0)
        if accuracy == 1.0 and false_pass == 0 and false_fail == 0:
            terminal_decision = TERMINAL_ARCHITECTURE_VALIDATED
        else:
            terminal_decision = TERMINAL_ARCHITECTURE_FAILED

        now = _utc_now()
        run_id = "tvb-" + _stable_digest(
            {
                "request_id": request_id,
                "suite_fingerprint": _suite_fingerprint(),
                "metrics": metrics,
                "created_at": now,
            }
        )[:24]
        self._sqlite.execute(
            """
            INSERT INTO task_verification_benchmark_runs (
                run_id, request_id, suite_id, suite_version, suite_fingerprint,
                metrics_json, adapter_versions_json, terminal_decision, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_id,
                request_id,
                SUITE_ID,
                str(SUITE_VERSION),
                _suite_fingerprint(),
                json.dumps(metrics),
                json.dumps(ADAPTER_VERSIONS),
                terminal_decision,
                now,
            ),
        )
        self._sqlite.commit()
        return {
            "run_id": run_id,
            "request_id": request_id,
            "suite_id": SUITE_ID,
            "suite_version": SUITE_VERSION,
            "suite_fingerprint": _suite_fingerprint(),
            "metrics": metrics,
            "adapter_versions": dict(ADAPTER_VERSIONS),
            "terminal_decision": terminal_decision,
            "notice": NOTICE,
            "created_at": now,
        }

    def run_coverage_audit(self, request_id: str) -> dict[str, Any]:
        audit = audit_task_catalog(_default_audit_catalog())
        terminal_decision = str(audit.get("terminal_conclusion") or "")
        now = _utc_now()
        audit_id = "tvca-" + _stable_digest(
            {
                "request_id": request_id,
                "audit": audit,
                "created_at": now,
            }
        )[:24]
        self._sqlite.execute(
            """
            INSERT INTO task_verification_coverage_audits (
                audit_id, request_id, audit_json, terminal_decision, created_at
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (audit_id, request_id, json.dumps(audit), terminal_decision, now),
        )
        self._sqlite.commit()
        return {
            "audit_id": audit_id,
            "request_id": request_id,
            "audit": audit,
            "terminal_decision": terminal_decision,
            "notice": NOTICE,
            "created_at": now,
        }

    def get_latest_research_line_status(self) -> dict[str, Any]:
        row = self._sqlite.execute(
            """
            SELECT * FROM task_verification_research_line
            ORDER BY created_at DESC LIMIT 1
            """
        ).fetchone()
        if row is None:
            payload = research_line_closure_record()
            now = _utc_now()
            record_id = "tvrl-" + _stable_digest({**payload, "created_at": now})[:24]
            self._sqlite.execute(
                """
                INSERT INTO task_verification_research_line (
                    record_id, status, payload_json, created_at
                ) VALUES (?, ?, ?, ?)
                """,
                (
                    record_id,
                    str(payload.get("status") or ""),
                    json.dumps(payload),
                    now,
                ),
            )
            self._sqlite.commit()
            return {**payload, "record_id": record_id, "created_at": now}
        data = dict(row)
        payload = _parse_json(data.get("payload_json")) or {}
        return {
            **payload,
            "record_id": str(data.get("record_id") or ""),
            "status": str(data.get("status") or payload.get("status") or ""),
            "created_at": str(data.get("created_at") or ""),
        }

    def _plan_row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["plan"] = _parse_json(data.pop("plan_json", None)) or {}
        data["plan_valid"] = bool(data.get("plan_valid"))
        data["notice"] = NOTICE
        return data

    def _verification_row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["result"] = _parse_json(data.pop("result_json", None)) or {}
        data["notice"] = NOTICE
        return data

    def _benchmark_row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["metrics"] = _parse_json(data.pop("metrics_json", None)) or {}
        data["adapter_versions"] = _parse_json(data.pop("adapter_versions_json", None)) or {}
        if data.get("suite_version") is not None:
            try:
                data["suite_version"] = int(data["suite_version"])
            except (TypeError, ValueError):
                pass
        data["notice"] = NOTICE
        return data

    def _coverage_audit_row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["audit"] = _parse_json(data.pop("audit_json", None)) or {}
        data["notice"] = NOTICE
        return data

    @staticmethod
    def assert_no_forbidden_mutations(table_name: str) -> None:
        lowered = table_name.lower()
        if any(forbidden in lowered for forbidden in _FORBIDDEN_MUTATION_TABLES):
            raise RuntimeError(f"forbidden_mutation_table:{table_name}")
