"""Golden Eval competency gap derivation and resolution (D-093)."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import UTC, datetime
from typing import Any

from app.golden_eval.suites import NON_AUTHORITATIVE_RUN_AUTHORITIES, active_case_list, get_suite
from app.remediation.policy import REMEDIATION_ELIGIBLE_DOMAINS, SCHEMA_VERSION

GAP_STATUSES = frozenset(
    {
        "open",
        "campaign_active",
        "campaign_completed",
        "rerun_eligible",
        "resolved",
        "superseded",
        "blocked",
    }
)


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _stable_digest(payload: object) -> str:
    encoded = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


def deterministic_gap_id(
    *,
    agent_id: str,
    source_run_id: str,
    capability_category: str,
    domain: str,
    schema_version: str = SCHEMA_VERSION,
) -> str:
    return "geg-" + _stable_digest(
        {
            "agent_id": agent_id,
            "source_run_id": source_run_id,
            "capability_category": capability_category,
            "domain": domain,
            "schema_version": schema_version,
        }
    )[:32]


def _severity(failed: int, total: int) -> str:
    if total <= 0:
        return "unknown"
    ratio = failed / total
    if ratio >= 0.75:
        return "critical"
    if ratio >= 0.5:
        return "high"
    if ratio >= 0.25:
        return "moderate"
    return "low"


def _public_failure_summary(
    *,
    domain: str,
    failed_case_count: int,
    total_applicable_case_count: int,
    severity: str,
) -> str:
    return (
        f"Golden Eval domain '{domain}' failed {failed_case_count}/"
        f"{total_applicable_case_count} applicable cases "
        f"(severity={severity}; classification=domain_underperformance)"
    )


def _row_to_gap(row: sqlite3.Row) -> dict[str, Any]:
    fingerprints: list[str] = []
    try:
        fingerprints = json.loads(row["source_case_fingerprints_json"] or "[]")
    except json.JSONDecodeError:
        fingerprints = []
    return {
        "gap_id": row["gap_id"],
        "agent_id": row["agent_id"],
        "source_run_id": row["source_run_id"],
        "suite_id": row["suite_id"],
        "suite_version": row["suite_version"],
        "capability_category": row["capability_category"],
        "domain": row["domain"],
        "severity": row["severity"],
        "failed_case_count": int(row["failed_case_count"] or 0),
        "total_applicable_case_count": int(row["total_applicable_case_count"] or 0),
        "source_case_fingerprints": fingerprints,
        "public_failure_summary": row["public_failure_summary"],
        "remediation_status": row["remediation_status"],
        "created_at": row["created_at"],
        "resolved_at": row["resolved_at"],
        "resolution_run_id": row["resolution_run_id"],
        "schema_version": row["schema_version"],
    }


class GoldenEvalCompetencyGapService:
    def __init__(self, sqlite: sqlite3.Connection) -> None:
        self._sqlite = sqlite

    def get_gap(self, gap_id: str) -> dict[str, Any] | None:
        row = self._sqlite.execute(
            "SELECT * FROM golden_eval_competency_gaps WHERE gap_id = ?",
            (gap_id,),
        ).fetchone()
        return _row_to_gap(row) if row else None

    def list_gaps_for_run(
        self,
        *,
        source_run_id: str,
        agent_id: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses = ["source_run_id = ?"]
        params: list[Any] = [source_run_id]
        if agent_id:
            clauses.append("agent_id = ?")
            params.append(agent_id)
        rows = self._sqlite.execute(
            f"""
            SELECT * FROM golden_eval_competency_gaps
            WHERE {' AND '.join(clauses)}
            ORDER BY capability_category, domain
            """,
            params,
        ).fetchall()
        return [_row_to_gap(r) for r in rows]

    def derive_gaps_from_run(self, run_id: str) -> list[dict[str, Any]]:
        row = self._sqlite.execute(
            "SELECT * FROM golden_eval_runs WHERE id = ?", (run_id,)
        ).fetchone()
        if row is None:
            raise ValueError(f"golden eval run not found: {run_id}")

        agent_id = str(row["agent_id"] or "")
        if not agent_id:
            raise ValueError(f"run {run_id} has no agent_id")

        suite_id = str(row["suite_id"] or "")
        suite_version = str(row["suite_version"] or "")
        suite = get_suite(suite_id, suite_version)
        if suite is None:
            raise ValueError(f"suite {suite_id}@{suite_version} not found")

        aggregation: dict[str, Any] = {}
        try:
            aggregation = json.loads(row["aggregation_json"] or "{}")
        except json.JSONDecodeError:
            aggregation = {}

        results: list[dict[str, Any]] = []
        try:
            results = json.loads(row["results_json"] or "[]")
        except json.JSONDecodeError:
            results = []

        cases_by_id = {str(c["case_id"]): c for c in active_case_list(suite)}
        domain_results = aggregation.get("domain_results") or {}
        created: list[dict[str, Any]] = []
        now = _utc_now()

        for domain, bucket in domain_results.items():
            domain_name = str(domain or "")
            if domain_name not in REMEDIATION_ELIGIBLE_DOMAINS:
                continue
            fail_count = int(bucket.get("fail_count") or 0)
            if fail_count <= 0:
                continue
            sample_count = int(bucket.get("sample_count") or 0)
            severity = _severity(fail_count, sample_count)
            fingerprints: list[str] = []
            for result in results:
                if str(result.get("category") or result.get("domain") or "") != domain_name:
                    continue
                if result.get("passed"):
                    continue
                case_id = str(result.get("case_id") or result.get("fixture_id") or "")
                case = cases_by_id.get(case_id)
                if case and case.get("content_fingerprint"):
                    fingerprints.append(str(case["content_fingerprint"]))
                elif case_id:
                    fingerprints.append(_stable_digest({"case_id": case_id})[:32])

            gap_id = deterministic_gap_id(
                agent_id=agent_id,
                source_run_id=run_id,
                capability_category=domain_name,
                domain=domain_name,
            )
            summary = _public_failure_summary(
                domain=domain_name,
                failed_case_count=fail_count,
                total_applicable_case_count=sample_count,
                severity=severity,
            )
            self._sqlite.execute(
                """
                INSERT OR IGNORE INTO golden_eval_competency_gaps (
                    gap_id, agent_id, source_run_id, suite_id, suite_version,
                    capability_category, domain, severity, failed_case_count,
                    total_applicable_case_count, source_case_fingerprints_json,
                    public_failure_summary, remediation_status, created_at, schema_version
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'open', ?, ?)
                """,
                (
                    gap_id,
                    agent_id,
                    run_id,
                    suite_id,
                    suite_version,
                    domain_name,
                    domain_name,
                    severity,
                    fail_count,
                    sample_count,
                    json.dumps(sorted(set(fingerprints)), separators=(",", ":")),
                    summary,
                    now,
                    SCHEMA_VERSION,
                ),
            )
            gap = self.get_gap(gap_id)
            if gap is not None:
                created.append(gap)

        self._sqlite.commit()
        return created

    def update_gap_status(self, gap_id: str, status: str) -> None:
        if status not in GAP_STATUSES:
            raise ValueError(f"invalid gap status: {status}")
        self._sqlite.execute(
            """
            UPDATE golden_eval_competency_gaps
            SET remediation_status = ?
            WHERE gap_id = ?
            """,
            (status, gap_id),
        )
        self._sqlite.commit()

    def resolve_gaps_from_rerun(self, rerun_run_id: str) -> list[dict[str, Any]]:
        """Resolve open gaps only when domain passes on authoritative trusted rerun."""
        row = self._sqlite.execute(
            "SELECT * FROM golden_eval_runs WHERE id = ?", (rerun_run_id,)
        ).fetchone()
        if row is None:
            raise ValueError(f"rerun not found: {rerun_run_id}")

        authority = str(row["authority"] or "authoritative")
        if authority in NON_AUTHORITATIVE_RUN_AUTHORITIES:
            return []
        if str(row["status"] or "") != "completed":
            return []
        if not row["confidence_evidence_id"]:
            return []

        agent_id = str(row["agent_id"] or "")
        aggregation: dict[str, Any] = {}
        try:
            aggregation = json.loads(row["aggregation_json"] or "{}")
        except json.JSONDecodeError:
            aggregation = {}

        domain_results = aggregation.get("domain_results") or {}
        resolved: list[dict[str, Any]] = []
        now = _utc_now()

        for domain, bucket in domain_results.items():
            domain_name = str(domain or "")
            if domain_name not in REMEDIATION_ELIGIBLE_DOMAINS:
                continue
            fail_count = int(bucket.get("fail_count") or 0)
            if fail_count > 0:
                continue
            pass_count = int(bucket.get("pass_count") or 0)
            if pass_count <= 0:
                continue

            gaps = self._sqlite.execute(
                """
                SELECT gap_id FROM golden_eval_competency_gaps
                WHERE agent_id = ? AND domain = ?
                  AND remediation_status IN (
                      'open', 'campaign_active', 'campaign_completed', 'rerun_eligible'
                  )
                ORDER BY created_at DESC
                """,
                (agent_id, domain_name),
            ).fetchall()

            for gap_row in gaps:
                gap_id = str(gap_row["gap_id"])
                self._sqlite.execute(
                    """
                    UPDATE golden_eval_competency_gaps
                    SET remediation_status = 'resolved',
                        resolved_at = ?,
                        resolution_run_id = ?
                    WHERE gap_id = ?
                    """,
                    (now, rerun_run_id, gap_id),
                )
                gap = self.get_gap(gap_id)
                if gap is not None:
                    resolved.append(gap)

        self._sqlite.commit()
        return resolved
