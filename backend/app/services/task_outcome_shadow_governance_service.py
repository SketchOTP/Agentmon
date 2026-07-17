"""Shadow task-outcome governance orchestrator (D-113). Never mutates product tables."""

from __future__ import annotations

import json
import logging
import sqlite3
from datetime import UTC, datetime
from typing import Any

from app.schemas.sqlite_ddl import TASK_OUTCOME_SHADOW_GOVERNANCE_DDL
from app.services.task_verification_service import TaskVerificationService
from app.task_outcome_shadow_governance.attempt_builder import (
    build_attempt_context,
    build_task_authoritative_from_row,
)
from app.task_outcome_shadow_governance.candidates import derive_governance_candidate
from app.task_outcome_shadow_governance.cohort import (
    SELECTION_POLICY_VERSION,
    normalize_category,
    select_cohort,
)
from app.task_outcome_shadow_governance.concordance import (
    classify_combined_truth_state,
    classify_concordance,
    is_high_severity,
)
from app.task_outcome_shadow_governance.eligibility import assess_eligibility
from app.task_outcome_shadow_governance.idempotency import (
    RERUN_EXISTING_RESULT,
    decide_rerun,
    shadow_run_fingerprint,
)
from app.task_outcome_shadow_governance.legacy import (
    normalize_legacy_verdict,
    normalize_truth_status,
    trusted_critical_truth_failure,
)
from app.task_outcome_shadow_governance.metrics import compute_shadow_metrics
from app.task_outcome_shadow_governance.models import (
    ARCHITECTURE_VERSION,
    AUTHORITY_STATUS,
    COHORT_ID,
    GOVERNANCE_EFFECT,
    RECORD_ID,
    SHADOW_FAILED_INTERNAL,
    SHADOW_SKIPPED_INELIGIBLE,
    stable_digest,
)
from app.task_outcome_shadow_governance.policy import NOTICE, UNVERIFIED_NOTICE, decide_terminal
from app.task_verification.plan_compiler import compile_task_verification_plan

logger = logging.getLogger(__name__)

_SHADOW_TABLES = frozenset(
    {
        "task_outcome_shadow_governance",
        "task_outcome_governance_candidates",
        "task_outcome_shadow_cohorts",
        "task_outcome_shadow_internal_failures",
    }
)

_TERMINAL_TASK_STATUSES = frozenset({"completed", "unscorable"})


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _parse_json(raw: Any) -> Any:
    if raw is None:
        return None
    if isinstance(raw, (dict, list)):
        return raw
    try:
        return json.loads(str(raw))
    except (json.JSONDecodeError, TypeError):
        return None


def _row_dict(row: sqlite3.Row | dict[str, Any] | None) -> dict[str, Any]:
    if row is None:
        return {}
    return dict(row)


class TaskOutcomeShadowGovernanceService:
    """Shadow verification, cohort freeze, and concordance audit persistence."""

    def __init__(self, sqlite: sqlite3.Connection) -> None:
        self._sqlite = sqlite
        self._verification = TaskVerificationService(sqlite)
        self.ensure_tables()

    def ensure_tables(self) -> None:
        self._sqlite.executescript(TASK_OUTCOME_SHADOW_GOVERNANCE_DDL)
        self._sqlite.commit()

    def capture_product_invariants(self) -> dict[str, Any]:
        """Read-only product-table counters for cohort safety checks."""
        invariants: dict[str, Any] = {}

        task_rows = self._sqlite.execute(
            "SELECT status, COUNT(*) AS cnt FROM tasks GROUP BY status"
        ).fetchall()
        invariants["tasks_by_status"] = {str(r["status"]): int(r["cnt"]) for r in task_rows}

        invariants["evaluations_count"] = int(
            self._sqlite.execute("SELECT COUNT(*) FROM evaluations").fetchone()[0]
        )
        invariants["truth_audits_count"] = int(
            self._sqlite.execute("SELECT COUNT(*) FROM truth_audits").fetchone()[0]
        )

        xp_row = self._sqlite.execute(
            "SELECT COUNT(*) AS cnt, COALESCE(SUM(xp_delta), 0) AS total FROM xp_ledger"
        ).fetchone()
        invariants["xp_ledger_count"] = int(xp_row["cnt"])
        invariants["xp_ledger_sum"] = int(xp_row["total"])

        invariants["skills_count"] = int(
            self._sqlite.execute("SELECT COUNT(*) FROM skills").fetchone()[0]
        )
        invariants["unknowns_count"] = int(
            self._sqlite.execute("SELECT COUNT(*) FROM unknowns").fetchone()[0]
        )
        invariants["failure_lessons_count"] = int(
            self._sqlite.execute("SELECT COUNT(*) FROM failure_lessons").fetchone()[0]
        )

        badge_tables = self._sqlite.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name IN ('badges', 'domain_badge_awards')"
        ).fetchall()
        badge_names = {str(r["name"]) for r in badge_tables}
        if "domain_badge_awards" in badge_names:
            invariants["badges_count"] = int(
                self._sqlite.execute("SELECT COUNT(*) FROM domain_badge_awards").fetchone()[0]
            )
        elif "badges" in badge_names:
            invariants["badges_count"] = int(
                self._sqlite.execute("SELECT COUNT(*) FROM badges").fetchone()[0]
            )
        else:
            invariants["badges_count"] = 0

        invariants["golden_eval_runs_count"] = int(
            self._sqlite.execute("SELECT COUNT(*) FROM golden_eval_runs").fetchone()[0]
        )

        agent_rows = self._sqlite.execute(
            """
            SELECT evolution_stage,
                   COUNT(*) AS cnt,
                   SUM(CASE WHEN current_avatar_genome_id IS NOT NULL AND current_avatar_genome_id != '' THEN 1 ELSE 0 END) AS with_avatar
            FROM agents
            GROUP BY evolution_stage
            """
        ).fetchall()
        invariants["agents_by_evolution_stage"] = {
            str(r["evolution_stage"]): {
                "count": int(r["cnt"]),
                "with_avatar_genome": int(r["with_avatar"]),
            }
            for r in agent_rows
        }

        invariants["provider_configs_count"] = int(
            self._sqlite.execute("SELECT COUNT(*) FROM provider_configs").fetchone()[0]
        )
        return invariants

    def assert_invariants_unchanged(self, before: dict[str, Any], after: dict[str, Any]) -> list[str]:
        """Return mismatch keys when product invariants drift (shadow tables excluded)."""
        mismatches: list[str] = []
        keys = set(before.keys()) | set(after.keys())
        for key in sorted(keys):
            if key in _SHADOW_TABLES:
                continue
            if before.get(key) != after.get(key):
                mismatches.append(key)
        return mismatches

    def list_completed_attempt_candidates(self) -> list[dict[str, Any]]:
        rows = self._sqlite.execute(
            """
            SELECT
                ta.id AS attempt_id,
                ta.task_id,
                ta.output,
                ta.status AS attempt_status,
                ta.created_at AS attempt_created_at,
                t.id AS task_row_id,
                t.status AS task_status,
                t.user_prompt,
                t.task_type,
                t.domain,
                t.difficulty,
                t.completed_at,
                e.id AS evaluation_id,
                e.verdict AS evaluation_verdict,
                tr.id AS truth_audit_id,
                tr.hallucination_detected,
                tr.fake_source_detected,
                tr.penalty_xp,
                tr.unsupported_claims_json
            FROM task_attempts ta
            JOIN tasks t ON t.id = ta.task_id
            LEFT JOIN evaluations e ON e.task_attempt_id = ta.id
            LEFT JOIN truth_audits tr ON tr.task_attempt_id = ta.id
            WHERE t.status IN ('completed', 'unscorable')
              AND ta.output IS NOT NULL
              AND TRIM(ta.output) != ''
            ORDER BY t.completed_at DESC, ta.created_at DESC
            """
        ).fetchall()
        return [_row_dict(row) for row in rows]

    def already_verified(self, attempt_id: str) -> bool:
        row = self._sqlite.execute(
            """
            SELECT 1 FROM task_outcome_shadow_governance
            WHERE attempt_id = ? AND architecture_version = ?
            LIMIT 1
            """,
            (attempt_id, ARCHITECTURE_VERSION),
        ).fetchone()
        return row is not None

    def _load_attempt_bundle(self, attempt_id: str) -> dict[str, Any] | None:
        row = self._sqlite.execute(
            """
            SELECT
                ta.id AS attempt_id,
                ta.task_id,
                ta.output,
                ta.status AS attempt_status,
                ta.created_at AS attempt_created_at,
                t.id AS task_row_id,
                t.status AS task_status,
                t.user_prompt,
                t.task_type,
                t.domain,
                t.difficulty,
                t.completed_at,
                e.id AS evaluation_id,
                e.verdict AS evaluation_verdict,
                tr.id AS truth_audit_id,
                tr.hallucination_detected,
                tr.fake_source_detected,
                tr.penalty_xp,
                tr.unsupported_claims_json
            FROM task_attempts ta
            JOIN tasks t ON t.id = ta.task_id
            LEFT JOIN evaluations e ON e.task_attempt_id = ta.id
            LEFT JOIN truth_audits tr ON tr.task_attempt_id = ta.id
            WHERE ta.id = ?
            LIMIT 1
            """,
            (attempt_id,),
        ).fetchone()
        return _row_dict(row) if row else None

    def _artifact_fingerprint(self, attempt_row: dict[str, Any]) -> str:
        return stable_digest(
            {
                "output_len": len(str(attempt_row.get("output") or "")),
                "output_hash": stable_digest(str(attempt_row.get("output") or "")),
            }
        )

    def _environment_fingerprint(self) -> str:
        return stable_digest({"shadow_mode": True, "architecture_version": ARCHITECTURE_VERSION})

    def _explain_high_severity(
        self,
        *,
        concordance: str,
        high_severity: list[str],
        verification: dict[str, Any],
        critical_truth_failure: bool,
    ) -> str:
        if not high_severity:
            return ""
        parts: list[str] = []
        if concordance == "verified_fail_legacy_pass":
            reasons = list(verification.get("reasons") or [])
            failed = list(verification.get("failed_requirements") or [])
            parts.append(
                "Evidence verification failed required checks while legacy evaluator reported pass."
            )
            if reasons:
                parts.append("reasons=" + ",".join(str(r) for r in reasons[:8]))
            if failed:
                ids = [
                    str(item.get("requirement_id") or item.get("verification_mode") or "?")
                    for item in failed
                    if isinstance(item, dict)
                ]
                if ids:
                    parts.append("failed_requirements=" + ",".join(ids[:8]))
        if "verified_pass_with_truth_failure" in high_severity or critical_truth_failure:
            parts.append(
                "Completion verified by evidence while trusted Truth Auditor reported critical failure."
            )
        for tag in high_severity:
            if tag in {
                "stale_evidence_accepted",
                "attempt_mismatched_evidence_accepted",
                "conflicting_evidence_incorrectly_aggregated",
                "false_verified_pass",
                "false_verified_fail",
            }:
                parts.append(f"integrity_tag={tag}")
        if not parts:
            parts.append(f"concordance={concordance}; tags={','.join(high_severity)}")
        return " | ".join(parts)

    def _integrity_flags_from_result(self, verification: dict[str, Any]) -> dict[str, bool]:
        reasons = list((verification.get("result") or verification).get("reasons") or [])
        # Prefer top-level reasons when present (verify_attempt return shape).
        if verification.get("reasons"):
            reasons = list(verification.get("reasons") or [])
        reason_text = " ".join(str(r) for r in reasons)
        return {
            "stale_evidence_accepted": False,
            "attempt_mismatched_evidence_accepted": False,
            "conflicting_evidence_incorrectly_aggregated": False,
            "false_verified_pass": False,
            "false_verified_fail": False,
            # Rejection signals are healthy integrity behavior, not acceptance bugs.
            "stale_evidence_rejected": "stale_evidence" in reason_text,
            "attempt_mismatch_rejected": "attempt_mismatch" in reason_text,
            "conflicting_evidence_detected": "conflicting_evidence" in reason_text,
        }

    def _persist_internal_failure(
        self,
        *,
        attempt_id: str,
        request_id: str,
        error_class: str,
        error_message: str,
    ) -> str:
        now = _utc_now()
        failure_id = "tosif-" + stable_digest(
            {
                "attempt_id": attempt_id,
                "request_id": request_id,
                "error_class": error_class,
                "created_at": now,
            }
        )[:24]
        self._sqlite.execute(
            """
            INSERT INTO task_outcome_shadow_internal_failures (
                failure_id, attempt_id, request_id, error_class, error_message, created_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (failure_id, attempt_id, request_id, error_class, error_message[:500], now),
        )
        self._sqlite.commit()
        return failure_id

    def _persist_shadow_record(
        self,
        *,
        shadow_id: str,
        row: dict[str, Any],
        candidate: dict[str, Any],
        record: dict[str, Any],
        high_severity: list[str],
        now: str,
    ) -> None:
        candidate_record_id = "togc-" + stable_digest(
            {"shadow_id": shadow_id, "attempt_id": row.get("attempt_id"), "created_at": now}
        )[:24]
        self._sqlite.execute(
            """
            INSERT INTO task_outcome_shadow_governance (
                shadow_id, task_id, attempt_id, verification_plan_id, verification_result_id,
                legacy_evaluation_id, legacy_truth_audit_id, verification_state, coverage_state,
                legacy_task_verdict, legacy_truth_status, concordance_classification,
                combined_truth_state, governance_effect, fingerprint, category,
                eligibility_decision, shadow_execution_state, high_severity_json, record_json,
                architecture_version, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                shadow_id,
                str(row.get("task_id") or ""),
                str(row.get("attempt_id") or ""),
                str(record.get("verification_plan_id") or ""),
                str(record.get("verification_result_id") or ""),
                str(row.get("evaluation_id") or ""),
                str(row.get("truth_audit_id") or ""),
                str(record.get("verification_state") or ""),
                str(record.get("coverage_state") or ""),
                str(record.get("legacy_task_verdict") or ""),
                str(record.get("legacy_truth_status") or ""),
                str(record.get("concordance_classification") or ""),
                str(record.get("combined_truth_state") or ""),
                GOVERNANCE_EFFECT,
                str(record.get("fingerprint") or ""),
                str(record.get("category") or ""),
                str(record.get("eligibility_decision") or ""),
                str(record.get("shadow_execution_state") or ""),
                json.dumps(high_severity),
                json.dumps(record),
                ARCHITECTURE_VERSION,
                now,
            ),
        )
        self._sqlite.execute(
            """
            INSERT INTO task_outcome_governance_candidates (
                candidate_record_id, shadow_id, attempt_id, state, authority_status,
                candidate_json, fingerprint, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                candidate_record_id,
                shadow_id,
                str(row.get("attempt_id") or ""),
                str(candidate.get("governance_candidate_state") or ""),
                AUTHORITY_STATUS,
                json.dumps(candidate),
                str(record.get("fingerprint") or ""),
                now,
            ),
        )
        self._sqlite.commit()

    def run_shadow_for_attempt(
        self,
        attempt_id: str,
        *,
        request_id: str | None = None,
        force: bool = False,
    ) -> dict[str, Any]:
        """Run shadow verification for one attempt; never raises for pipeline use."""
        req_id = str(request_id or f"shadow-{attempt_id}")
        try:
            row = self._load_attempt_bundle(attempt_id)
            if row is None:
                return {
                    "shadow_id": "",
                    "attempt_id": attempt_id,
                    "task_id": "",
                    "request_id": req_id,
                    "eligibility_decision": "missing_attempt",
                    "shadow_execution_state": SHADOW_SKIPPED_INELIGIBLE,
                    "governance_effect": GOVERNANCE_EFFECT,
                    "category": "open_ended",
                    "eligible": False,
                    "record_id": RECORD_ID,
                    "architecture_version": ARCHITECTURE_VERSION,
                    "notice": NOTICE,
                    "unverified_notice": UNVERIFIED_NOTICE,
                }

            task_id = str(row.get("task_id") or "")
            raw_response = str(row.get("output") or "")
            task_status = str(row.get("task_status") or "")
            is_terminal = task_status in _TERMINAL_TASK_STATUSES and bool(raw_response.strip())

            task_authoritative = build_task_authoritative_from_row(
                {
                    "id": row.get("task_row_id"),
                    "user_prompt": row.get("user_prompt"),
                    "task_type": row.get("task_type"),
                    "domain": row.get("domain"),
                    "difficulty": row.get("difficulty"),
                },
                attempt_id=attempt_id,
            )
            task_metadata = dict(task_authoritative.get("task_metadata") or {})

            eligibility = assess_eligibility(
                attempt=row,
                raw_response=raw_response,
                task_metadata=task_metadata,
                is_terminal=is_terminal,
                already_verified=False,
            )

            category = normalize_category(
                str(row.get("domain") or "") if row else "",
                str(row.get("task_type") or "") if row else "",
            )

            if eligibility != "eligible":
                return {
                    "shadow_id": "",
                    "attempt_id": attempt_id,
                    "task_id": task_id,
                    "request_id": req_id,
                    "eligibility_decision": eligibility,
                    "shadow_execution_state": SHADOW_SKIPPED_INELIGIBLE,
                    "governance_effect": GOVERNANCE_EFFECT,
                    "category": category,
                    "eligible": False,
                    "record_id": RECORD_ID,
                    "architecture_version": ARCHITECTURE_VERSION,
                    "notice": NOTICE,
                    "unverified_notice": UNVERIFIED_NOTICE,
                }

            attempt_context = build_attempt_context(
                {
                    "attempt_id": attempt_id,
                    "output": raw_response,
                    "user_prompt": row.get("user_prompt"),
                }
            )

            plan = compile_task_verification_plan(task_authoritative)
            plan_fp = str(plan.get("plan_fingerprint") or "")
            artifact_fp = self._artifact_fingerprint(row)
            env_fp = self._environment_fingerprint()
            fingerprint = shadow_run_fingerprint(
                attempt_id,
                ARCHITECTURE_VERSION,
                plan_fp,
                artifact_fp,
                env_fp,
            )

            existing = self._sqlite.execute(
                """
                SELECT shadow_id, fingerprint, record_json, shadow_execution_state
                FROM task_outcome_shadow_governance
                WHERE attempt_id = ? AND architecture_version = ?
                ORDER BY created_at DESC LIMIT 1
                """,
                (attempt_id, ARCHITECTURE_VERSION),
            ).fetchone()

            if existing and not force:
                rerun = decide_rerun(
                    existing_fingerprint=str(existing["fingerprint"] or ""),
                    new_fingerprint=fingerprint,
                    existing_env=env_fp,
                    new_env=env_fp,
                    existing_artifact=artifact_fp,
                    new_artifact=artifact_fp,
                )
                if rerun == RERUN_EXISTING_RESULT:
                    record = _parse_json(existing["record_json"]) or {}
                    record.update(
                        {
                            "shadow_id": str(existing["shadow_id"] or ""),
                            "attempt_id": attempt_id,
                            "task_id": task_id,
                            "request_id": req_id,
                            "shadow_execution_state": str(existing["shadow_execution_state"] or ""),
                            "governance_effect": GOVERNANCE_EFFECT,
                            "record_id": RECORD_ID,
                            "architecture_version": ARCHITECTURE_VERSION,
                            "notice": NOTICE,
                            "unverified_notice": UNVERIFIED_NOTICE,
                            "idempotent_reuse": True,
                        }
                    )
                    return record

            verification = self._verification.verify_attempt(
                task_authoritative,
                attempt_context,
                request_id=req_id,
                safe_adapters_only=True,
            )

            verification_state = str(verification.get("terminal_state") or "")
            coverage_state = str(verification.get("coverage") or "")

            truth_row = {
                "hallucination_detected": bool(row.get("hallucination_detected")),
                "fake_source_detected": bool(row.get("fake_source_detected")),
                "penalty_xp": row.get("penalty_xp"),
            }
            legacy_verdict = normalize_legacy_verdict(row.get("evaluation_verdict"))
            legacy_truth = normalize_truth_status(truth_row)
            critical_truth_failure = trusted_critical_truth_failure(truth_row)

            concordance = classify_concordance(
                verification_state=verification_state,
                coverage_state=coverage_state,
                legacy_task_verdict=legacy_verdict,
                legacy_truth_status=legacy_truth,
                trusted_critical_truth_failure=critical_truth_failure,
            )
            combined_truth = classify_combined_truth_state(
                verification_state=verification_state,
                trusted_critical_truth_failure=critical_truth_failure,
            )
            integrity_flags = self._integrity_flags_from_result(verification)
            high_severity = is_high_severity(
                concordance,
                trusted_critical_truth_failure=critical_truth_failure,
                integrity_flags=integrity_flags,
            )
            candidate = derive_governance_candidate(
                verification_state=verification_state,
                trusted_critical_truth_failure=critical_truth_failure,
            )
            severity_explanation = self._explain_high_severity(
                concordance=concordance,
                high_severity=high_severity,
                verification=verification,
                critical_truth_failure=critical_truth_failure,
            )

            now = _utc_now()
            shadow_id = "tosg-" + stable_digest(
                {
                    "attempt_id": attempt_id,
                    "fingerprint": fingerprint,
                    "created_at": now,
                }
            )[:24]

            record = {
                "shadow_id": shadow_id,
                "attempt_id": attempt_id,
                "task_id": task_id,
                "request_id": req_id,
                "verification_plan_id": str(verification.get("storage_plan_id") or verification.get("plan_id") or ""),
                "verification_result_id": str(verification.get("verification_id") or ""),
                "verification_state": verification_state,
                "coverage_state": coverage_state,
                "legacy_task_verdict": legacy_verdict,
                "legacy_truth_status": legacy_truth,
                "concordance_classification": concordance,
                "combined_truth_state": combined_truth,
                "governance_effect": GOVERNANCE_EFFECT,
                "fingerprint": fingerprint,
                "category": category,
                "eligibility_decision": eligibility,
                "shadow_execution_state": "completed",
                "governance_candidate_state": candidate.get("governance_candidate_state"),
                "trusted_critical_truth_failure": critical_truth_failure,
                "integrity_flags": integrity_flags,
                "verification_reasons": list(verification.get("reasons") or []),
                "failed_requirements": list(verification.get("failed_requirements") or []),
                "high_severity_tags": high_severity,
                "severity_explanation": severity_explanation,
                "severity_explained": bool(high_severity) and bool(severity_explanation),
                "eligible": True,
                "record_id": RECORD_ID,
                "architecture_version": ARCHITECTURE_VERSION,
                "notice": NOTICE,
                "unverified_notice": UNVERIFIED_NOTICE,
            }

            self._persist_shadow_record(
                shadow_id=shadow_id,
                row=row,
                candidate=candidate,
                record=record,
                high_severity=high_severity,
                now=now,
            )
            return record

        except Exception as exc:
            logger.exception("shadow verification failed attempt_id=%s", attempt_id)
            failure_id = self._persist_internal_failure(
                attempt_id=attempt_id,
                request_id=req_id,
                error_class=type(exc).__name__,
                error_message=str(exc),
            )
            return {
                "shadow_id": "",
                "attempt_id": attempt_id,
                "request_id": req_id,
                "failure_id": failure_id,
                "shadow_execution_state": SHADOW_FAILED_INTERNAL,
                "governance_effect": GOVERNANCE_EFFECT,
                "eligibility_decision": "",
                "record_id": RECORD_ID,
                "architecture_version": ARCHITECTURE_VERSION,
                "notice": NOTICE,
                "unverified_notice": UNVERIFIED_NOTICE,
                "error_class": type(exc).__name__,
            }

    def run_shadow_after_battle(
        self,
        *,
        attempt_id: str,
        task_id: str,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        """Fail-soft hook after legacy evaluation; never raises."""
        _ = task_id
        try:
            return self.run_shadow_for_attempt(attempt_id, request_id=request_id)
        except Exception as exc:
            logger.exception("run_shadow_after_battle failed attempt_id=%s", attempt_id)
            return {
                "attempt_id": attempt_id,
                "shadow_execution_state": SHADOW_FAILED_INTERNAL,
                "governance_effect": GOVERNANCE_EFFECT,
                "error_class": type(exc).__name__,
                "notice": NOTICE,
            }

    def freeze_and_run_cohort(
        self,
        *,
        request_id: str,
        version: int = 1,
        target_size: int = 24,
    ) -> dict[str, Any]:
        pre = self.capture_product_invariants()
        candidates_raw = self.list_completed_attempt_candidates()

        cohort_inputs: list[dict[str, Any]] = []
        for row in candidates_raw:
            attempt_id = str(row.get("attempt_id") or "")
            task_authoritative = build_task_authoritative_from_row(
                {
                    "id": row.get("task_row_id"),
                    "user_prompt": row.get("user_prompt"),
                    "task_type": row.get("task_type"),
                    "domain": row.get("domain"),
                    "difficulty": row.get("difficulty"),
                },
                attempt_id=attempt_id,
            )
            task_metadata = dict(task_authoritative.get("task_metadata") or {})
            raw_response = str(row.get("output") or "")
            task_status = str(row.get("task_status") or "")
            is_terminal = task_status in _TERMINAL_TASK_STATUSES and bool(raw_response.strip())
            eligibility = assess_eligibility(
                attempt=row,
                raw_response=raw_response,
                task_metadata=task_metadata,
                is_terminal=is_terminal,
                already_verified=self.already_verified(attempt_id),
            )
            category = normalize_category(str(row.get("domain") or ""), str(row.get("task_type") or ""))
            eligible = eligibility == "eligible"
            cohort_inputs.append(
                {
                    "attempt_id": attempt_id,
                    "category": category,
                    "completed_at": str(row.get("completed_at") or row.get("attempt_created_at") or ""),
                    "eligible": eligible,
                    "exclusion_reason": eligibility if not eligible else "",
                    "eligibility_decision": eligibility,
                }
            )

        selection = select_cohort(cohort_inputs, target_size=target_size, version=version)
        cohort_id = f"{COHORT_ID}-v{version}-" + stable_digest({"request_id": request_id})[:12]
        now = _utc_now()

        self._sqlite.execute(
            """
            INSERT INTO task_outcome_shadow_cohorts (
                cohort_id, request_id, cohort_version, selection_policy_version,
                cohort_fingerprint, selected_attempt_ids_json, category_distribution_json,
                eligibility_exclusions_json, metrics_json, terminal_decision,
                pre_invariants_json, post_invariants_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                cohort_id,
                request_id,
                version,
                SELECTION_POLICY_VERSION,
                str(selection.get("cohort_fingerprint") or ""),
                json.dumps(selection.get("selected_attempt_ids") or []),
                json.dumps(selection.get("category_distribution") or {}),
                json.dumps(selection.get("eligibility_exclusions") or []),
                json.dumps({}),
                "",
                json.dumps(pre),
                json.dumps({}),
                now,
            ),
        )
        self._sqlite.commit()

        shadow_records: list[dict[str, Any]] = []
        internal_failures = 0
        for attempt_id in selection.get("selected_attempt_ids") or []:
            result = self.run_shadow_for_attempt(
                str(attempt_id),
                request_id=f"{request_id}-cohort",
            )
            shadow_records.append(result)
            if result.get("shadow_execution_state") == SHADOW_FAILED_INTERNAL:
                internal_failures += 1

        metrics = compute_shadow_metrics(
            shadow_records,
            internal_failures=internal_failures,
            total_runs=len(selection.get("selected_attempt_ids") or []),
        )
        terminal = decide_terminal(metrics)
        post = self.capture_product_invariants()
        invariant_mismatches = self.assert_invariants_unchanged(pre, post)

        self._sqlite.execute(
            """
            UPDATE task_outcome_shadow_cohorts
            SET metrics_json = ?, terminal_decision = ?, post_invariants_json = ?
            WHERE cohort_id = ?
            """,
            (json.dumps({**metrics, "invariant_mismatches": invariant_mismatches}), terminal, json.dumps(post), cohort_id),
        )
        self._sqlite.commit()

        return {
            "cohort_id": cohort_id,
            "request_id": request_id,
            "cohort_version": version,
            "selection_policy_version": SELECTION_POLICY_VERSION,
            "cohort_fingerprint": selection.get("cohort_fingerprint"),
            "selected_attempt_ids": selection.get("selected_attempt_ids"),
            "category_distribution": selection.get("category_distribution"),
            "eligibility_exclusions": selection.get("eligibility_exclusions"),
            "metrics": metrics,
            "terminal_decision": terminal,
            "pre_invariants": pre,
            "post_invariants": post,
            "invariant_mismatches": invariant_mismatches,
            "shadow_records": shadow_records,
            "record_id": RECORD_ID,
            "architecture_version": ARCHITECTURE_VERSION,
            "notice": NOTICE,
            "unverified_notice": UNVERIFIED_NOTICE,
        }

    def list_shadows(self, *, limit: int = 20) -> list[dict[str, Any]]:
        rows = self._sqlite.execute(
            """
            SELECT * FROM task_outcome_shadow_governance
            ORDER BY created_at DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [self._shadow_row_to_dict(row) for row in rows]

    def get_shadow(self, shadow_id: str) -> dict[str, Any] | None:
        row = self._sqlite.execute(
            "SELECT * FROM task_outcome_shadow_governance WHERE shadow_id = ?",
            (shadow_id,),
        ).fetchone()
        if row is None:
            return None
        return self._shadow_row_to_dict(row)

    def list_cohorts(self, *, limit: int = 20) -> list[dict[str, Any]]:
        rows = self._sqlite.execute(
            """
            SELECT * FROM task_outcome_shadow_cohorts
            ORDER BY created_at DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [self._cohort_row_to_dict(row) for row in rows]

    def get_cohort(self, cohort_id: str) -> dict[str, Any] | None:
        row = self._sqlite.execute(
            "SELECT * FROM task_outcome_shadow_cohorts WHERE cohort_id = ?",
            (cohort_id,),
        ).fetchone()
        if row is None:
            return None
        return self._cohort_row_to_dict(row)

    def list_concordance(self, *, limit: int = 20) -> list[dict[str, Any]]:
        rows = self._sqlite.execute(
            """
            SELECT * FROM task_outcome_shadow_governance
            WHERE concordance_classification != ''
            ORDER BY created_at DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [self._shadow_row_to_dict(row) for row in rows]

    def list_disagreements(self, *, limit: int = 20) -> list[dict[str, Any]]:
        rows = self._sqlite.execute(
            """
            SELECT * FROM task_outcome_shadow_governance
            WHERE high_severity_json != '[]'
               OR concordance_classification IN (
                    'verified_pass_legacy_fail',
                    'verified_fail_legacy_pass',
                    'unverified_legacy_pass',
                    'unverified_legacy_fail',
                    'truth_conflict'
               )
            ORDER BY created_at DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [self._shadow_row_to_dict(row) for row in rows]

    def _shadow_row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["high_severity_tags"] = _parse_json(data.pop("high_severity_json", None)) or []
        data["record"] = _parse_json(data.pop("record_json", None)) or {}
        data["notice"] = NOTICE
        data["unverified_notice"] = UNVERIFIED_NOTICE
        return data

    def _cohort_row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["selected_attempt_ids"] = _parse_json(data.pop("selected_attempt_ids_json", None)) or []
        data["category_distribution"] = _parse_json(data.pop("category_distribution_json", None)) or {}
        data["eligibility_exclusions"] = _parse_json(data.pop("eligibility_exclusions_json", None)) or []
        data["metrics"] = _parse_json(data.pop("metrics_json", None)) or {}
        data["pre_invariants"] = _parse_json(data.pop("pre_invariants_json", None)) or {}
        data["post_invariants"] = _parse_json(data.pop("post_invariants_json", None)) or {}
        data["notice"] = NOTICE
        data["unverified_notice"] = UNVERIFIED_NOTICE
        return data
