"""Verification governance readiness orchestrator (D-114). Never mutates product tables."""

from __future__ import annotations

import json
import logging
import sqlite3
from datetime import UTC, datetime
from typing import Any

from app.schemas.sqlite_ddl import VERIFICATION_GOVERNANCE_READINESS_DDL
from app.task_outcome_shadow_governance.attempt_builder import build_task_authoritative_from_row
from app.task_verification.plan_compiler import compile_task_verification_plan
from app.verification_governance_readiness.assignment import assign_verification_profiles
from app.verification_governance_readiness.cohort import select_readiness_cohort
from app.verification_governance_readiness.metrics import compute_all_profile_metrics
from app.verification_governance_readiness.models import (
    ARCHITECTURE_VERSION,
    AUTHORITY_STATUS,
    COHORT_ID,
    POLICY_VERSION,
    PROFILE_IDS,
    READINESS_RECORD_ID,
    SELECTION_POLICY_VERSION,
    SOURCE_SHADOW,
    stable_digest,
)
from app.verification_governance_readiness.policy import (
    NOTICE,
    POSITIVE_NEGATIVE_NOTICE,
    decide_terminal,
    evaluate_profile_readiness,
)
from app.verification_governance_readiness.profiles import get_profile, list_profiles
from app.verification_governance_readiness.readiness import build_readiness_record

logger = logging.getLogger(__name__)

_READINESS_TABLES = frozenset(
    {
        "verification_governance_profiles",
        "verification_governance_readiness",
        "verification_governance_readiness_cohorts",
        "verification_governance_profile_assignments",
    }
)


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


class VerificationGovernanceReadinessService:
    """Category-scoped readiness audit — recommendation-only, append-only."""

    def __init__(self, sqlite: sqlite3.Connection) -> None:
        self._sqlite = sqlite
        self.ensure_tables()

    def ensure_tables(self) -> None:
        self._sqlite.executescript(VERIFICATION_GOVERNANCE_READINESS_DDL)
        self._sqlite.commit()
        self._seed_profiles()

    def _seed_profiles(self) -> None:
        now = _utc_now()
        for profile in list_profiles():
            self._sqlite.execute(
                """
                INSERT OR IGNORE INTO verification_governance_profiles (
                    profile_id, version, description, profile_json, fingerprint, created_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    str(profile.get("profile_id") or ""),
                    str(profile.get("version") or "1"),
                    str(profile.get("description") or ""),
                    json.dumps(profile),
                    str(profile.get("fingerprint") or ""),
                    now,
                ),
            )
        self._sqlite.commit()

    def capture_product_invariants(self) -> dict[str, Any]:
        """Read-only product-table counters for safety checks."""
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

        # Preserve D-113 shadow counts as invariants (must not change)
        shadow_tables = self._sqlite.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='task_outcome_shadow_governance'"
        ).fetchall()
        if shadow_tables:
            invariants["task_outcome_shadow_governance_count"] = int(
                self._sqlite.execute("SELECT COUNT(*) FROM task_outcome_shadow_governance").fetchone()[0]
            )
            shadow_fp = self._sqlite.execute(
                "SELECT COALESCE(SUM(length(fingerprint)), 0) FROM task_outcome_shadow_governance"
            ).fetchone()[0]
            invariants["task_outcome_shadow_fingerprint_bytes"] = int(shadow_fp or 0)
        else:
            invariants["task_outcome_shadow_governance_count"] = 0
            invariants["task_outcome_shadow_fingerprint_bytes"] = 0

        return invariants

    def assert_invariants_unchanged(self, before: dict[str, Any], after: dict[str, Any]) -> list[str]:
        mismatches: list[str] = []
        keys = set(before.keys()) | set(after.keys())
        for key in sorted(keys):
            if key in _READINESS_TABLES:
                continue
            if before.get(key) != after.get(key):
                mismatches.append(key)
        return mismatches

    def list_profiles(self) -> list[dict[str, Any]]:
        return list_profiles()

    def _load_shadow_rows(self) -> list[dict[str, Any]]:
        tables = self._sqlite.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='task_outcome_shadow_governance'"
        ).fetchall()
        if not tables:
            return []
        rows = self._sqlite.execute(
            """
            SELECT * FROM task_outcome_shadow_governance
            ORDER BY created_at ASC
            """
        ).fetchall()
        out: list[dict[str, Any]] = []
        for row in rows:
            data = dict(row)
            data["high_severity_tags"] = _parse_json(data.pop("high_severity_json", None)) or []
            data["record"] = _parse_json(data.pop("record_json", None)) or {}
            out.append(data)
        return out

    def _load_plan_for_shadow(self, shadow: dict[str, Any]) -> dict[str, Any]:
        """Load or recompile plan without mutating product tables."""
        plan_id = str(shadow.get("verification_plan_id") or "")
        record = dict(shadow.get("record") or {})
        if isinstance(record.get("plan"), dict):
            return dict(record["plan"])

        if plan_id:
            try:
                row = self._sqlite.execute(
                    """
                    SELECT plan_json FROM task_verification_plans
                    WHERE plan_id = ?
                       OR json_extract(plan_json, '$.plan_id') = ?
                    ORDER BY created_at DESC LIMIT 1
                    """,
                    (plan_id, plan_id),
                ).fetchone()
                if row is not None:
                    plan = _parse_json(row["plan_json"])
                    if isinstance(plan, dict):
                        return plan
            except sqlite3.Error:
                pass

        # Recompile from task row (pure; no writes)
        attempt_id = str(shadow.get("attempt_id") or "")
        task_id = str(shadow.get("task_id") or "")
        task_row = self._sqlite.execute(
            "SELECT id, user_prompt, task_type, domain, difficulty FROM tasks WHERE id = ?",
            (task_id,),
        ).fetchone()
        if task_row is None:
            return {}
        task_authoritative = build_task_authoritative_from_row(
            dict(task_row),
            attempt_id=attempt_id,
        )
        return compile_task_verification_plan(task_authoritative)

    def _shadow_to_candidate(self, shadow: dict[str, Any]) -> dict[str, Any]:
        record = dict(shadow.get("record") or {})
        plan = self._load_plan_for_shadow(shadow)
        category = str(shadow.get("category") or record.get("category") or "")
        coverage_state = str(shadow.get("coverage_state") or record.get("coverage_state") or "")
        task_id = str(shadow.get("task_id") or "")
        task_metadata = {
            "task_id": task_id,
            "domain": category,
            "task_type": category,
        }
        accepted_evidence = list(record.get("evidence") or record.get("accepted_evidence") or [])
        assignment = assign_verification_profiles(
            plan=plan,
            task_metadata=task_metadata,
            accepted_evidence=accepted_evidence,
            coverage_state=coverage_state,
            category=category,
            source=SOURCE_SHADOW,
        )

        integrity = dict(record.get("integrity_flags") or {})
        return {
            "shadow_id": str(shadow.get("shadow_id") or ""),
            "attempt_id": str(shadow.get("attempt_id") or ""),
            "task_id": task_id,
            "created_at": str(shadow.get("created_at") or ""),
            "eligible": bool(shadow.get("eligibility_decision") == "eligible" or record.get("eligible", True)),
            "exclusion_reason": "",
            "source": SOURCE_SHADOW,
            "is_benchmark_fixture": False,
            "profile_ids": list(assignment.get("profile_ids") or []),
            "assignment": assignment,
            "assignment_fingerprint": str(assignment.get("fingerprint") or ""),
            "verification_state": str(shadow.get("verification_state") or ""),
            "coverage_state": coverage_state,
            "concordance_classification": str(shadow.get("concordance_classification") or ""),
            "combined_truth_state": str(shadow.get("combined_truth_state") or ""),
            "high_severity_tags": list(shadow.get("high_severity_tags") or record.get("high_severity_tags") or []),
            "severity_explained": bool(record.get("severity_explained")),
            "severity_explanation": str(record.get("severity_explanation") or ""),
            "integrity_flags": integrity,
            "trusted_critical_truth_failure": bool(record.get("trusted_critical_truth_failure")),
            "fingerprint": str(shadow.get("fingerprint") or ""),
            "artifact_environment_fingerprint": str(shadow.get("fingerprint") or ""),
            "adapter_stats": dict(record.get("adapter_stats") or {}),
            "open_ended_not_eligible": bool(assignment.get("open_ended_not_eligible")),
            "unsupported_required_requirement": assignment.get("assignment_state")
            == "unsupported_required_requirement",
            "metadata_insufficient": assignment.get("assignment_state") == "metadata_insufficient",
            "shadow_execution_state": str(shadow.get("shadow_execution_state") or ""),
        }

    def freeze_and_run_readiness(
        self,
        *,
        request_id: str,
        version: int = 1,
    ) -> dict[str, Any]:
        """Live readiness audit sequence (D-114M)."""
        pre = self.capture_product_invariants()
        shadows = self._load_shadow_rows()

        candidates: list[dict[str, Any]] = []
        for shadow in shadows:
            # Eligible for readiness cohort: completed shadow records with attempt linkage
            if not shadow.get("attempt_id"):
                continue
            if str(shadow.get("shadow_execution_state") or "") == "skipped_ineligible":
                continue
            candidates.append(self._shadow_to_candidate(shadow))

        selection = select_readiness_cohort(
            candidates,
            version=version,
            request_id=request_id,
        )
        now = _utc_now()
        cohort_id = (
            f"{COHORT_ID}-v{version}-"
            + stable_digest(
                {
                    "request_id": request_id,
                    "fp": selection.get("cohort_fingerprint"),
                    "created_at": now,
                }
            )[:12]
        )

        selected = list(selection.get("selected_candidates") or [])
        profile_ids = list(PROFILE_IDS)
        metrics_by_profile = compute_all_profile_metrics(selected, profile_ids)

        readiness_records: list[dict[str, Any]] = []
        profile_results: list[dict[str, Any]] = []
        for profile_id in profile_ids:
            metrics = metrics_by_profile.get(profile_id) or {}
            # Open-ended not eligible only when no live records and assignment blocked
            open_ended = False
            profile = get_profile(profile_id) or {}
            readiness_eval = evaluate_profile_readiness(
                metrics,
                profile_id=profile_id,
                open_ended_not_eligible=open_ended,
            )
            profile_results.append(readiness_eval)
            record = build_readiness_record(
                profile_id=profile_id,
                profile_version=str(profile.get("version") or "1"),
                cohort_id=cohort_id,
                readiness_eval=readiness_eval,
                metrics=metrics,
                created_at=now,
            )
            readiness_records.append(record)

        terminal = decide_terminal(profile_results)

        # Persist cohort (append-only)
        self._sqlite.execute(
            """
            INSERT INTO verification_governance_readiness_cohorts (
                cohort_id, request_id, cohort_version, selection_policy_version,
                cohort_fingerprint, selected_attempt_ids_json, profile_distribution_json,
                exclusion_reasons_json, metrics_json, terminal_decision,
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
                json.dumps(selection.get("profile_distribution") or {}),
                json.dumps(selection.get("exclusion_reasons") or []),
                json.dumps({}),
                "",
                json.dumps(pre),
                json.dumps({}),
                now,
            ),
        )

        # Persist profile assignments (append-only)
        for candidate in selected:
            assignment = dict(candidate.get("assignment") or {})
            assignment_id = "vga-" + stable_digest(
                {
                    "cohort_id": cohort_id,
                    "attempt_id": candidate.get("attempt_id"),
                    "fingerprint": candidate.get("assignment_fingerprint"),
                }
            )[:24]
            self._sqlite.execute(
                """
                INSERT INTO verification_governance_profile_assignments (
                    assignment_id, cohort_id, attempt_id, shadow_id,
                    assignment_state, profile_ids_json, assignment_json,
                    fingerprint, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    assignment_id,
                    cohort_id,
                    str(candidate.get("attempt_id") or ""),
                    str(candidate.get("shadow_id") or ""),
                    str(assignment.get("assignment_state") or ""),
                    json.dumps(candidate.get("profile_ids") or []),
                    json.dumps(assignment),
                    str(candidate.get("assignment_fingerprint") or ""),
                    now,
                ),
            )

        # Persist readiness recommendations (append-only)
        for record in readiness_records:
            self._sqlite.execute(
                """
                INSERT INTO verification_governance_readiness (
                    readiness_id, profile_id, profile_version, cohort_id, policy_version,
                    positive_authority_state, negative_authority_state, overall_state,
                    metrics_json, blocking_reasons_json, high_severity_json,
                    authority_status, fingerprint, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(record.get("readiness_id") or ""),
                    str(record.get("profile_id") or ""),
                    str(record.get("profile_version") or ""),
                    cohort_id,
                    POLICY_VERSION,
                    str(record.get("positive_authority_state") or ""),
                    str(record.get("negative_authority_state") or ""),
                    str(record.get("overall_state") or ""),
                    json.dumps(record.get("metrics") or {}),
                    json.dumps(record.get("blocking_reasons") or []),
                    json.dumps(record.get("high_severity_disagreements") or []),
                    AUTHORITY_STATUS,
                    str(record.get("fingerprint") or ""),
                    now,
                ),
            )

        post = self.capture_product_invariants()
        invariant_mismatches = self.assert_invariants_unchanged(pre, post)

        summary_metrics = {
            "by_profile": metrics_by_profile,
            "profile_results": profile_results,
            "false_verified_pass_count": sum(
                int((metrics_by_profile.get(pid) or {}).get("false_verified_pass_count") or 0)
                for pid in profile_ids
            ),
            "false_verified_fail_count": sum(
                int((metrics_by_profile.get(pid) or {}).get("false_verified_fail_count") or 0)
                for pid in profile_ids
            ),
            "invariant_mismatches": invariant_mismatches,
        }

        self._sqlite.execute(
            """
            UPDATE verification_governance_readiness_cohorts
            SET metrics_json = ?, terminal_decision = ?, post_invariants_json = ?
            WHERE cohort_id = ?
            """,
            (json.dumps(summary_metrics), terminal, json.dumps(post), cohort_id),
        )
        self._sqlite.commit()

        return {
            "cohort_id": cohort_id,
            "request_id": request_id,
            "cohort_version": version,
            "selection_policy_version": SELECTION_POLICY_VERSION,
            "cohort_fingerprint": selection.get("cohort_fingerprint"),
            "selected_attempt_ids": selection.get("selected_attempt_ids"),
            "profile_distribution": selection.get("profile_distribution"),
            "exclusion_reasons": selection.get("exclusion_reasons"),
            "metrics": summary_metrics,
            "readiness_records": readiness_records,
            "profile_results": profile_results,
            "terminal_decision": terminal,
            "pre_invariants": pre,
            "post_invariants": post,
            "invariant_mismatches": invariant_mismatches,
            "record_id": READINESS_RECORD_ID,
            "architecture_version": ARCHITECTURE_VERSION,
            "authority_status": AUTHORITY_STATUS,
            "notice": NOTICE,
            "positive_negative_notice": POSITIVE_NEGATIVE_NOTICE,
        }

    def list_readiness(self, *, limit: int = 20) -> list[dict[str, Any]]:
        rows = self._sqlite.execute(
            """
            SELECT * FROM verification_governance_readiness
            ORDER BY created_at DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [self._readiness_row_to_dict(row) for row in rows]

    def get_readiness(self, readiness_id: str) -> dict[str, Any] | None:
        row = self._sqlite.execute(
            "SELECT * FROM verification_governance_readiness WHERE readiness_id = ?",
            (readiness_id,),
        ).fetchone()
        if row is None:
            return None
        return self._readiness_row_to_dict(row)

    def list_cohorts(self, *, limit: int = 20) -> list[dict[str, Any]]:
        rows = self._sqlite.execute(
            """
            SELECT * FROM verification_governance_readiness_cohorts
            ORDER BY created_at DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [self._cohort_row_to_dict(row) for row in rows]

    def get_cohort(self, cohort_id: str) -> dict[str, Any] | None:
        row = self._sqlite.execute(
            "SELECT * FROM verification_governance_readiness_cohorts WHERE cohort_id = ?",
            (cohort_id,),
        ).fetchone()
        if row is None:
            return None
        return self._cohort_row_to_dict(row)

    def _readiness_row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["metrics"] = _parse_json(data.pop("metrics_json", None)) or {}
        data["blocking_reasons"] = _parse_json(data.pop("blocking_reasons_json", None)) or []
        data["high_severity_disagreements"] = _parse_json(data.pop("high_severity_json", None)) or []
        data["notice"] = NOTICE
        data["positive_negative_notice"] = POSITIVE_NEGATIVE_NOTICE
        data["authority_status"] = AUTHORITY_STATUS
        data["record_id"] = READINESS_RECORD_ID
        return data

    def _cohort_row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["selected_attempt_ids"] = _parse_json(data.pop("selected_attempt_ids_json", None)) or []
        data["profile_distribution"] = _parse_json(data.pop("profile_distribution_json", None)) or {}
        data["exclusion_reasons"] = _parse_json(data.pop("exclusion_reasons_json", None)) or []
        data["metrics"] = _parse_json(data.pop("metrics_json", None)) or {}
        data["pre_invariants"] = _parse_json(data.pop("pre_invariants_json", None)) or {}
        data["post_invariants"] = _parse_json(data.pop("post_invariants_json", None)) or {}
        data["notice"] = NOTICE
        data["positive_negative_notice"] = POSITIVE_NEGATIVE_NOTICE
        return data
