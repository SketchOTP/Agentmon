"""Database query adapter — read-only approved queries only (D-112)."""

from __future__ import annotations

import re
from typing import Any

from app.task_verification.adapters.base import build_evidence
from app.task_verification.models import BLOCKED, INSUFFICIENT, INVALID, SUPPORTS_FAIL, SUPPORTS_PASS, stable_digest

ADAPTER_ID = "database-query-verifier-v1"
ADAPTER_VERSION = "1"

_MUTATING_SQL = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|TRUNCATE|MERGE|REPLACE)\b",
    re.IGNORECASE,
)


class DatabaseQueryAdapter:
    adapter_id = ADAPTER_ID
    adapter_version = ADAPTER_VERSION
    supported_modes = ("database_query",)

    def run(self, requirement: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        query_id = str(requirement.get("query_id") or "")
        allowlist = {
            str(q.get("query_id") or ""): q
            for q in (context.get("approved_database_queries") or [])
            if isinstance(q, dict) and q.get("approved")
        }
        if query_id not in allowlist:
            return build_evidence(
                requirement=requirement,
                adapter_id=ADAPTER_ID,
                adapter_version=ADAPTER_VERSION,
                status=INVALID,
                observations={"reason": "query_not_allowlisted", "query_id": query_id},
                context=context,
            )

        spec = allowlist[query_id]
        sql = str(spec.get("sql") or "")
        if _MUTATING_SQL.search(sql):
            return build_evidence(
                requirement=requirement,
                adapter_id=ADAPTER_ID,
                adapter_version=ADAPTER_VERSION,
                status=INVALID,
                observations={"reason": "mutating_sql_rejected", "query_id": query_id},
                context=context,
            )

        if bool(spec.get("model_generated")):
            return build_evidence(
                requirement=requirement,
                adapter_id=ADAPTER_ID,
                adapter_version=ADAPTER_VERSION,
                status=INVALID,
                observations={"reason": "model_generated_sql_rejected", "query_id": query_id},
                context=context,
            )

        simulated = (context.get("simulated_database_results") or {}).get(query_id)
        if simulated is None:
            executor = context.get("database_executor")
            if callable(executor):
                try:
                    simulated = executor(sql, query_id=query_id)
                except Exception as exc:
                    return build_evidence(
                        requirement=requirement,
                        adapter_id=ADAPTER_ID,
                        adapter_version=ADAPTER_VERSION,
                        status=BLOCKED,
                        observations={"reason": "query_execution_failed", "error": str(exc)},
                        context=context,
                    )
            else:
                return build_evidence(
                    requirement=requirement,
                    adapter_id=ADAPTER_ID,
                    adapter_version=ADAPTER_VERSION,
                    status=INSUFFICIENT,
                    observations={"reason": "no_database_executor", "query_id": query_id},
                    context=context,
                )

        row_count = int(simulated.get("row_count", len(simulated.get("rows") or [])))
        min_rows = requirement.get("expected_row_count_min", spec.get("expected_row_count_min"))
        max_rows = requirement.get("expected_row_count_max", spec.get("expected_row_count_max"))
        failures: list[str] = []
        if min_rows is not None and row_count < int(min_rows):
            failures.append("row_count_below_min")
        if max_rows is not None and row_count > int(max_rows):
            failures.append("row_count_above_max")

        status = SUPPORTS_FAIL if failures else SUPPORTS_PASS
        exec_ref = "db-" + stable_digest({"query_id": query_id, "row_count": row_count})[:24]

        return build_evidence(
            requirement=requirement,
            adapter_id=ADAPTER_ID,
            adapter_version=ADAPTER_VERSION,
            status=status,
            observations={
                "query_id": query_id,
                "row_count": row_count,
                "failures": failures,
                "result_fingerprint": stable_digest(simulated),
            },
            context=context,
            execution_reference=exec_ref,
        )
