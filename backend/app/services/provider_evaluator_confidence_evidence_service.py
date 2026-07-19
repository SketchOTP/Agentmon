"""Append-only provider/evaluator confidence evidence (D-086)."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from typing import Any

from app.services.provider_service import StructuredOutputTrace

RELIABILITY_STATE_KEY = "evaluator_reliability"

SCHEMA_VERSION = "1"
DEFAULT_LIMIT = 50
MAX_LIMIT = 100
_RELIABILITY_WATCH_THRESHOLD = 0.8
_RELIABILITY_UNTRUSTED_THRESHOLD = 0.6


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _stable_digest(payload: object) -> str:
    encoded = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()[:16]


def _output_fingerprint(value: Any) -> str:
    if hasattr(value, "model_dump_json"):
        raw = value.model_dump_json()
    elif isinstance(value, dict):
        raw = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)
    elif value is None:
        raw = ""
    else:
        raw = str(value)
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


def _parse_json_list(raw: str | None) -> list[str]:
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return []
    if not isinstance(parsed, list):
        return []
    return [str(item) for item in parsed]


def _parse_json_dict(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _reliability_status_from_score(score: float | None) -> str:
    if score is None:
        return "missing"
    if score >= _RELIABILITY_WATCH_THRESHOLD:
        return "reliable"
    if score >= _RELIABILITY_UNTRUSTED_THRESHOLD:
        return "watch"
    return "untrusted"


def _load_reliability_snapshot(sqlite: sqlite3.Connection) -> dict[str, Any]:
    row = sqlite.execute(
        "SELECT value_json FROM system_state WHERE key = ?",
        (RELIABILITY_STATE_KEY,),
    ).fetchone()
    if row is None:
        return {}
    return _parse_json_dict(str(row["value_json"]))


def _latest_capability_tier(
    sqlite: sqlite3.Connection, provider_id: str | None
) -> str | None:
    if not provider_id:
        return None
    row = sqlite.execute(
        """
        SELECT capability_tier FROM provider_capability_tests
        WHERE provider_id = ? AND test_name = 'chat_capability_probe' AND passed = 1
        ORDER BY tested_at DESC
        LIMIT 1
        """,
        (provider_id,),
    ).fetchone()
    return str(row["capability_tier"]) if row and row["capability_tier"] else None


class ProviderEvaluatorConfidenceEvidenceService:
    def __init__(self, sqlite: sqlite3.Connection) -> None:
        self._sqlite = sqlite

    @staticmethod
    def deterministic_evidence_id(
        *,
        evaluation_type: str,
        evaluation_id: str,
        evaluator_agent_id: str | None,
        provider_id: str | None,
        model_id: str | None,
        output_fingerprint: str,
        schema_version: str = SCHEMA_VERSION,
    ) -> str:
        digest = _stable_digest(
            {
                "evaluation_type": evaluation_type,
                "evaluation_id": evaluation_id,
                "evaluator_agent_id": evaluator_agent_id or "",
                "provider_id": provider_id or "",
                "model_id": model_id or "",
                "output_fingerprint": output_fingerprint,
                "schema_version": schema_version,
            }
        )
        return f"pece_{digest}"

    def persist_from_structured_trace(
        self,
        *,
        evaluation_type: str,
        evaluation_id: str,
        task_id: str | None,
        evaluator_agent_id: str | None,
        trace: StructuredOutputTrace,
        golden_eval_run_id: str | None = None,
        runtime_confidence: float | None = None,
        observed_at: str | None = None,
        evidence_source: str = "runtime_observation",
        metadata: dict[str, Any] | None = None,
    ) -> str:
        reliability_snapshot = _load_reliability_snapshot(self._sqlite)
        reliability_score = reliability_snapshot.get("reliability_score")
        score_val = float(reliability_score) if reliability_score is not None else None
        reliability_status = _reliability_status_from_score(score_val)
        calibration_reference = reliability_snapshot.get("run_id")
        calibration_status = "missing"
        if calibration_reference:
            calibration_status = "calibrated"

        provider_id = trace.provider_id
        model_name = trace.model_name
        model_id = trace.model_id or model_name
        capability_tier = trace.provider_capability_tier
        if capability_tier is None and provider_id:
            capability_tier = _latest_capability_tier(self._sqlite, provider_id)

        missing_fields: list[str] = []
        if runtime_confidence is None:
            missing_fields.append("runtime_confidence")
        if score_val is None:
            missing_fields.append("reliability_score")
        if not calibration_reference:
            missing_fields.append("calibration_reference")

        fingerprint = trace.output_fingerprint or _output_fingerprint(evaluation_id)
        evidence_id = self.deterministic_evidence_id(
            evaluation_type=evaluation_type,
            evaluation_id=evaluation_id,
            evaluator_agent_id=evaluator_agent_id,
            provider_id=provider_id,
            model_id=model_id,
            output_fingerprint=fingerprint,
        )
        now = observed_at or _utc_now()
        meta = dict(metadata or {})
        if trace.requested_provider_id and trace.requested_provider_id != provider_id:
            meta["requested_provider_id"] = trace.requested_provider_id

        self._sqlite.execute(
            """
            INSERT OR IGNORE INTO provider_evaluator_confidence_evidence (
                evidence_id, evaluation_type, evaluation_id, task_id, golden_eval_run_id,
                evaluator_agent_id, provider_id, model_id, model_name, provider_role,
                provider_capability_tier, structured_output_requested, structured_output_valid,
                schema_validation_status, runtime_confidence, reliability_status,
                reliability_score, calibration_status, calibration_reference,
                fallback_used, retry_count, evidence_source, missing_fields_json,
                metadata_json, output_fingerprint, observed_at, created_at, schema_version
            ) VALUES (
                ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
            )
            """,
            (
                evidence_id,
                evaluation_type,
                evaluation_id,
                task_id,
                golden_eval_run_id,
                evaluator_agent_id,
                provider_id,
                model_id,
                model_name,
                trace.provider_role,
                capability_tier,
                int(trace.structured_output_requested),
                int(trace.structured_output_valid),
                trace.schema_validation_status,
                runtime_confidence,
                reliability_status,
                score_val,
                calibration_status,
                str(calibration_reference) if calibration_reference else None,
                int(trace.fallback_used),
                int(trace.retry_count),
                evidence_source,
                json.dumps(missing_fields, separators=(",", ":")),
                json.dumps(meta, separators=(",", ":"), default=str),
                fingerprint,
                now,
                now,
                SCHEMA_VERSION,
            ),
        )
        return evidence_id

    def persist_golden_eval_run(
        self,
        *,
        run_id: str,
        provider_id: str | None,
        model_name: str,
        reliability_score: float,
        fixtures_passed: int,
        fixtures_total: int,
        structured_output_valid: bool,
        fallback_used: bool = False,
        retry_count: int = 0,
        observed_at: str | None = None,
    ) -> str:
        fingerprint = _stable_digest(
            {
                "run_id": run_id,
                "reliability_score": reliability_score,
                "fixtures_passed": fixtures_passed,
                "fixtures_total": fixtures_total,
            }
        )
        reliability_status = _reliability_status_from_score(reliability_score)
        capability_tier = _latest_capability_tier(self._sqlite, provider_id)
        missing_fields: list[str] = ["runtime_confidence", "evaluator_agent_id"]

        evidence_id = self.deterministic_evidence_id(
            evaluation_type="golden_eval",
            evaluation_id=run_id,
            evaluator_agent_id="task_evaluator",
            provider_id=provider_id,
            model_id=model_name,
            output_fingerprint=fingerprint,
        )
        now = observed_at or _utc_now()
        self._sqlite.execute(
            """
            INSERT OR IGNORE INTO provider_evaluator_confidence_evidence (
                evidence_id, evaluation_type, evaluation_id, task_id, golden_eval_run_id,
                evaluator_agent_id, provider_id, model_id, model_name, provider_role,
                provider_capability_tier, structured_output_requested, structured_output_valid,
                schema_validation_status, runtime_confidence, reliability_status,
                reliability_score, calibration_status, calibration_reference,
                fallback_used, retry_count, evidence_source, missing_fields_json,
                metadata_json, output_fingerprint, observed_at, created_at, schema_version
            ) VALUES (
                ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
            )
            """,
            (
                evidence_id,
                "golden_eval",
                run_id,
                None,
                run_id,
                "task_evaluator",
                provider_id,
                model_name,
                model_name,
                "chat",
                capability_tier,
                1,
                int(structured_output_valid),
                "valid" if structured_output_valid else "invalid",
                None,
                reliability_status,
                reliability_score,
                "calibrated",
                run_id,
                int(fallback_used),
                int(retry_count),
                "runtime_observation",
                json.dumps(missing_fields, separators=(",", ":")),
                json.dumps(
                    {
                        "fixtures_passed": fixtures_passed,
                        "fixtures_total": fixtures_total,
                    },
                    separators=(",", ":"),
                ),
                fingerprint,
                now,
                now,
                SCHEMA_VERSION,
            ),
        )
        self._sqlite.execute(
            """
            UPDATE golden_eval_runs SET confidence_evidence_id = ?
            WHERE id = ? AND (confidence_evidence_id IS NULL OR confidence_evidence_id = '')
            """,
            (evidence_id, run_id),
        )
        return evidence_id

    def get_by_id(self, evidence_id: str) -> dict[str, Any] | None:
        row = self._sqlite.execute(
            "SELECT * FROM provider_evaluator_confidence_evidence WHERE evidence_id = ?",
            (evidence_id,),
        ).fetchone()
        return self._row_to_record(row) if row else None

    def list_evidence(
        self,
        *,
        evaluation_type: str | None = None,
        evaluation_id: str | None = None,
        task_id: str | None = None,
        golden_eval_run_id: str | None = None,
        provider_id: str | None = None,
        model_id: str | None = None,
        reliability_status: str | None = None,
        schema_validation_status: str | None = None,
        limit: int = DEFAULT_LIMIT,
        include_legacy_missing: bool = True,
    ) -> dict[str, Any]:
        limit = max(1, min(limit, MAX_LIMIT))
        clauses: list[str] = []
        params: list[Any] = []
        for column, value in (
            ("evaluation_type", evaluation_type),
            ("evaluation_id", evaluation_id),
            ("task_id", task_id),
            ("golden_eval_run_id", golden_eval_run_id),
            ("provider_id", provider_id),
            ("model_id", model_id),
            ("reliability_status", reliability_status),
            ("schema_validation_status", schema_validation_status),
        ):
            if value is not None:
                clauses.append(f"{column} = ?")
                params.append(value)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self._sqlite.execute(
            f"""
            SELECT * FROM provider_evaluator_confidence_evidence
            {where}
            ORDER BY observed_at DESC, evidence_id ASC
            LIMIT ?
            """,
            (*params, limit),
        ).fetchall()
        records = [self._row_to_record(row) for row in rows]

        legacy_records: list[dict[str, Any]] = []
        if include_legacy_missing and not any(
            (evaluation_type, evaluation_id, task_id, golden_eval_run_id)
        ):
            legacy_records = self._legacy_missing_records(limit=max(0, limit - len(records)))

        combined = records + legacy_records
        combined = combined[:limit]
        summary = self.build_summary()
        return {
            "records": combined,
            "total": len(combined),
            "summary": summary,
            "inspection_note": (
                "Read-only evaluation trust evidence inspection. No trust overrides or mutations."
            ),
        }

    def build_summary(self) -> dict[str, int]:
        evidence_count_row = self._sqlite.execute(
            "SELECT COUNT(*) AS n FROM provider_evaluator_confidence_evidence"
        ).fetchone()
        evidence_count = int(evidence_count_row["n"]) if evidence_count_row else 0

        untrusted_row = self._sqlite.execute(
            """
            SELECT COUNT(*) AS n FROM provider_evaluator_confidence_evidence
            WHERE reliability_status IN ('untrusted', 'missing')
            """
        ).fetchone()
        untrusted_count = int(untrusted_row["n"]) if untrusted_row else 0

        invalid_struct_row = self._sqlite.execute(
            """
            SELECT COUNT(*) AS n FROM provider_evaluator_confidence_evidence
            WHERE structured_output_valid = 0 OR schema_validation_status = 'invalid'
            """
        ).fetchone()
        invalid_struct_count = int(invalid_struct_row["n"]) if invalid_struct_row else 0

        eval_without = self._sqlite.execute(
            """
            SELECT COUNT(*) AS n FROM evaluations e
            WHERE NOT EXISTS (
                SELECT 1 FROM provider_evaluator_confidence_evidence pe
                WHERE pe.evaluation_type = 'task_evaluator' AND pe.evaluation_id = e.id
            )
            """
        ).fetchone()
        truth_without = self._sqlite.execute(
            """
            SELECT COUNT(*) AS n FROM truth_audits t
            WHERE NOT EXISTS (
                SELECT 1 FROM provider_evaluator_confidence_evidence pe
                WHERE pe.evaluation_type = 'truth_auditor' AND pe.evaluation_id = t.id
            )
            """
        ).fetchone()
        golden_without = self._sqlite.execute(
            """
            SELECT COUNT(*) AS n FROM golden_eval_runs g
            WHERE g.status = 'completed'
              AND NOT EXISTS (
                SELECT 1 FROM provider_evaluator_confidence_evidence pe
                WHERE pe.golden_eval_run_id = g.id
            )
            """
        ).fetchone()

        legacy_eval = int(eval_without["n"]) if eval_without else 0
        legacy_truth = int(truth_without["n"]) if truth_without else 0
        legacy_golden = int(golden_without["n"]) if golden_without else 0
        legacy_total = legacy_eval + legacy_truth + legacy_golden

        governed_total_row = self._sqlite.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM evaluations) +
                (SELECT COUNT(*) FROM truth_audits) +
                (SELECT COUNT(*) FROM golden_eval_runs WHERE status = 'completed') AS n
            """
        ).fetchone()
        governed_total = int(governed_total_row["n"]) if governed_total_row else 0
        missing_count = max(0, governed_total - evidence_count)

        golden_missing_row = self._sqlite.execute(
            """
            SELECT COUNT(*) AS n FROM golden_eval_runs g
            WHERE g.status = 'completed'
              AND (g.confidence_evidence_id IS NULL OR g.confidence_evidence_id = '')
            """
        ).fetchone()
        golden_missing = int(golden_missing_row["n"]) if golden_missing_row else 0

        return {
            "evaluation_evidence_count": evidence_count,
            "evaluations_missing_confidence_count": missing_count,
            "untrusted_evaluation_count": untrusted_count,
            "invalid_structured_evaluation_count": invalid_struct_count,
            "legacy_evaluation_missing_evidence_count": legacy_total,
            "golden_eval_runs_missing_confidence_count": golden_missing,
            "task_evaluations_selected": legacy_eval + max(0, evidence_count),
            "task_evaluations_with_confidence_evidence": max(
                0, evidence_count - legacy_truth - legacy_golden
            ),
            "trusted_task_evaluation_coverage_ratio": 0.0,
            "truth_audits_selected": legacy_truth,
            "truth_audits_with_confidence_evidence": 0,
            "trusted_truth_audit_coverage_ratio": 0.0,
            "untrusted_critical_truth_claims": 0,
        }

    def collect_audit_source(self, agent_id: str) -> dict[str, Any]:
        summary = self.build_summary()
        row = self._sqlite.execute(
            """
            SELECT MAX(observed_at) AS latest
            FROM provider_evaluator_confidence_evidence
            """
        ).fetchone()
        evidence_count = summary["evaluation_evidence_count"]
        identity = _stable_digest(
            {
                "evidence_count": evidence_count,
                "missing": summary["evaluations_missing_confidence_count"],
                "legacy": summary["legacy_evaluation_missing_evidence_count"],
            }
        )
        return {
            "service": "provider_evaluator_confidence_evidence_service",
            "available": evidence_count > 0,
            "table_or_graph": "provider_evaluator_confidence_evidence",
            "record_ids": [],
            "aggregation_id": f"pece_{identity}",
            "value": {
                "evaluation_evidence_count": evidence_count,
                "evaluations_missing_confidence_count": summary[
                    "evaluations_missing_confidence_count"
                ],
                "legacy_evaluation_missing_evidence_count": summary[
                    "legacy_evaluation_missing_evidence_count"
                ],
                "evaluator_confidence_persisted": evidence_count > 0,
                "golden_eval_runs_missing_confidence_count": summary[
                    "golden_eval_runs_missing_confidence_count"
                ],
            },
            "generated_at": row["latest"] if row else None,
            "freshness_window_days": None,
            "authoritative": evidence_count > 0,
            "identity": identity,
        }

    def _legacy_missing_records(self, *, limit: int) -> list[dict[str, Any]]:
        if limit <= 0:
            return []
        records: list[dict[str, Any]] = []
        eval_rows = self._sqlite.execute(
            """
            SELECT e.id, e.created_at, ta.task_id, ta.agent_id
            FROM evaluations e
            JOIN task_attempts ta ON ta.id = e.task_attempt_id
            WHERE NOT EXISTS (
                SELECT 1 FROM provider_evaluator_confidence_evidence pe
                WHERE pe.evaluation_type = 'task_evaluator' AND pe.evaluation_id = e.id
            )
            ORDER BY e.created_at DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        for row in eval_rows:
            records.append(self._legacy_record("task_evaluator", row["id"], row))
            if len(records) >= limit:
                return records
        remaining = limit - len(records)
        if remaining <= 0:
            return records
        truth_rows = self._sqlite.execute(
            """
            SELECT t.id, t.created_at, ta.task_id, ta.agent_id
            FROM truth_audits t
            JOIN task_attempts ta ON ta.id = t.task_attempt_id
            WHERE NOT EXISTS (
                SELECT 1 FROM provider_evaluator_confidence_evidence pe
                WHERE pe.evaluation_type = 'truth_auditor' AND pe.evaluation_id = t.id
            )
            ORDER BY t.created_at DESC
            LIMIT ?
            """,
            (remaining,),
        ).fetchall()
        for row in truth_rows:
            records.append(self._legacy_record("truth_auditor", row["id"], row))
        return records[:limit]

    @staticmethod
    def _legacy_record(evaluation_type: str, evaluation_id: str, row: sqlite3.Row) -> dict[str, Any]:
        observed = str(row["created_at"])
        digest = _stable_digest(
            {"legacy": True, "evaluation_type": evaluation_type, "evaluation_id": evaluation_id}
        )
        return {
            "evidence_id": f"pece_legacy_{digest}",
            "evaluation_type": evaluation_type,
            "evaluation_id": evaluation_id,
            "task_id": row["task_id"],
            "golden_eval_run_id": None,
            "evaluator_agent_id": None,
            "provider_id": None,
            "model_id": None,
            "model_name": None,
            "provider_role": None,
            "provider_capability_tier": None,
            "structured_output_requested": False,
            "structured_output_valid": False,
            "schema_validation_status": "missing",
            "runtime_confidence": None,
            "reliability_status": "missing",
            "reliability_score": None,
            "calibration_status": "missing",
            "calibration_reference": None,
            "fallback_used": False,
            "retry_count": 0,
            "evidence_source": "legacy_missing",
            "missing_fields": [
                "provider_id",
                "model_name",
                "evaluator_agent_id",
                "runtime_confidence",
                "reliability_status",
                "calibration_reference",
                "structured_output_valid",
            ],
            "metadata": {"agent_id": row["agent_id"]},
            "output_fingerprint": "",
            "observed_at": observed,
            "created_at": observed,
            "schema_version": SCHEMA_VERSION,
            "legacy_status": "legacy_missing",
        }

    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "evidence_id": row["evidence_id"],
            "evaluation_type": row["evaluation_type"],
            "evaluation_id": row["evaluation_id"],
            "task_id": row["task_id"],
            "golden_eval_run_id": row["golden_eval_run_id"],
            "evaluator_agent_id": row["evaluator_agent_id"],
            "provider_id": row["provider_id"],
            "model_id": row["model_id"],
            "model_name": row["model_name"],
            "provider_role": row["provider_role"],
            "provider_capability_tier": row["provider_capability_tier"],
            "structured_output_requested": bool(row["structured_output_requested"]),
            "structured_output_valid": bool(row["structured_output_valid"]),
            "schema_validation_status": row["schema_validation_status"],
            "runtime_confidence": row["runtime_confidence"],
            "reliability_status": row["reliability_status"],
            "reliability_score": row["reliability_score"],
            "calibration_status": row["calibration_status"],
            "calibration_reference": row["calibration_reference"],
            "fallback_used": bool(row["fallback_used"]),
            "retry_count": int(row["retry_count"] or 0),
            "evidence_source": row["evidence_source"],
            "missing_fields": _parse_json_list(row["missing_fields_json"]),
            "metadata": _parse_json_dict(row["metadata_json"]),
            "output_fingerprint": row["output_fingerprint"],
            "observed_at": row["observed_at"],
            "created_at": row["created_at"],
            "schema_version": row["schema_version"],
            "legacy_status": None,
        }
