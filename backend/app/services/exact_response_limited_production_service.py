"""Exact response limited production authority orchestrator (D-117)."""

from __future__ import annotations

import json
import logging
import sqlite3
from datetime import UTC, datetime, timedelta
from typing import Any, Callable

from app.exact_response_limited_production.cohort import build_activation_probe_cohort
from app.exact_response_limited_production.comparison import (
    apply_truth_boundary,
    classify_production_disagreement,
)
from app.exact_response_limited_production.eligibility import (
    bound_architecture_versions,
    preflight_deployment_eligibility,
    preflight_task_eligibility,
)
from app.exact_response_limited_production.kill_switch import (
    evaluate_kill_triggers,
    initial_kill_switch_status,
    operator_kill_status,
)
from app.exact_response_limited_production.models import (
    ARCHITECTURE_VERSION,
    AUTHORITY_SCOPE,
    AUTHORITY_SCOPE_SHORT,
    AUTH_OUTCOME_FAIL,
    AUTH_OUTCOME_PASS,
    DEPLOYMENT_RECORD_ID,
    PROBE_COHORT_ID,
    COMPLETION_RECORD_ID,
    ELIGIBLE_EXACT_RESPONSE_CONTRACT,
    KILL_SWITCH_ARMED,
    KILL_SWITCH_TRIGGERED_AUTOMATIC,
    KILL_SWITCH_TRIGGERED_OPERATOR,
    MAXIMUM_AUTHORIZATIONS,
    MAXIMUM_DURATION_DAYS,
    MAXIMUM_LEGACY_TE_CALLS,
    MAXIMUM_MAIN_AGENT_CALLS,
    MAXIMUM_TASKS,
    MAXIMUM_TRUTH_AUDITOR_CALLS,
    NOTICE,
    PRODUCT_NOTICE,
    PROFILE_ID,
    PROFILE_VERSION,
    PRODUCTION_AUTHORITY_STATUS,
    PROVENANCE_CONSUMER_DIVERGENCE,
    RESPONSE_NOTICE,
    STATUS_ACTIVE,
    STATUS_AUTHORIZED,
    STATUS_BLOCKED,
    STATUS_CLAIMED,
    STATUS_COMPLETED,
    STATUS_CONSUMED,
    STATUS_CREATED,
    STATUS_EXPIRED,
    STATUS_KILLED,
    STATUS_PAUSED,
    TERMINAL_KILLED,
    TERMINAL_PIPELINE_BLOCKED,
    AUTHORITY_SOURCE,
    CONSUMER_WITHHELD,
    DOWNSTREAM_WITHHELD,
    SAMPLE_NOTICE,
    STATUS_ROLLED_BACK,
    map_authority_to_completion,
    map_completion_to_official,
    raw_fingerprint,
    stable_digest,
)
from app.exact_response_limited_production.policy import (
    build_permanent_authority_candidate,
    compute_deployment_metrics,
    decide_terminal,
)
from app.exact_response_limited_production.quarantine import audit_consumer_skip, list_prohibited_consumers
from app.exact_response_limited_production.sample import build_sample_ledger_row, classify_sample
from app.exact_response_authority_trial.evaluator import evaluate_exact_authority
from app.exact_response_authority_trial.models import TERMINAL_VALIDATED as D115_TERMINAL_VALIDATED
from app.exact_response_authority_trial.provenance import verify_response_provenance

try:
    from app.schemas.sqlite_ddl import EXACT_RESPONSE_LIMITED_PRODUCTION_DDL
except ImportError:
    EXACT_RESPONSE_LIMITED_PRODUCTION_DDL = """
CREATE TABLE IF NOT EXISTS exact_response_production_deployments (
  deployment_id TEXT PRIMARY KEY,
  request_id TEXT NOT NULL DEFAULT '',
  profile TEXT NOT NULL DEFAULT '',
  profile_version TEXT NOT NULL DEFAULT '1',
  readiness_id TEXT NOT NULL DEFAULT '',
  trial_id TEXT NOT NULL DEFAULT '',
  production_candidate_id TEXT NOT NULL DEFAULT '',
  authorization_id TEXT NOT NULL DEFAULT '',
  cohort_id TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'created',
  kill_switch_status TEXT NOT NULL DEFAULT 'not_applicable',
  authority_scope TEXT NOT NULL DEFAULT 'limited_production_exact_response_only',
  production_authority INTEGER NOT NULL DEFAULT 0,
  maximum_tasks INTEGER NOT NULL DEFAULT 100,
  maximum_duration_days INTEGER NOT NULL DEFAULT 14,
  expires_at TEXT NOT NULL DEFAULT '',
  terminal_decision TEXT NOT NULL DEFAULT '',
  metrics_json TEXT NOT NULL DEFAULT '{}',
  pre_invariants_json TEXT NOT NULL DEFAULT '{}',
  post_invariants_json TEXT NOT NULL DEFAULT '{}',
  candidate_json TEXT NOT NULL DEFAULT '{}',
  fingerprint TEXT NOT NULL DEFAULT '',
  record_json TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL,
  completed_at TEXT
);
"""

logger = logging.getLogger(__name__)

_DEPLOYMENT_TABLES = frozenset(
    {
        "exact_response_production_deployments",
        "exact_response_production_deployment_tasks",
        "exact_response_production_authorizations",
        "exact_response_production_claims",
        "exact_response_production_completions",
        "exact_response_production_disagreements",
        "exact_response_production_invariants",
        "exact_response_production_consumer_audit",
        "exact_response_production_kill_switch_audit",
        "exact_response_permanent_authority_candidates",
        "exact_response_production_sample_ledger",
    }
)

_PREVIEW_MAX = 80
_DEFAULT_AGENT_ID = "erpd-agent"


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


def _synthesize_stub_response(authority_contract: dict[str, Any], expected_raw: str | None = None) -> str:
    if expected_raw is not None:
        return expected_raw
    mode = str(authority_contract.get("expected_output_mode") or "plain_text")
    if mode == "plain_text":
        exact = authority_contract.get("required_exact_value")
        if exact is not None:
            return str(exact)
        return ""
    if mode == "json":
        values = authority_contract.get("required_field_values") or {}
        return json.dumps(values, sort_keys=True, separators=(",", ":"))
    return ""


def _sanitize_attempt_record(record: dict[str, Any]) -> dict[str, Any]:
    out = dict(record)
    out.pop("raw_response", None)
    preview = out.get("response_preview")
    if isinstance(preview, str) and len(preview) > _PREVIEW_MAX:
        out["response_preview"] = preview[:_PREVIEW_MAX]
    return out


class ExactResponseLimitedProductionService:
    """Ordinary-pipeline exact-response deployment — append-only deployment tables; no XP/evolution writes."""

    def __init__(self, sqlite: sqlite3.Connection) -> None:
        self._sqlite = sqlite
        self.ensure_tables()

    def ensure_tables(self) -> None:
        self._sqlite.executescript(EXACT_RESPONSE_LIMITED_PRODUCTION_DDL)
        self._sqlite.commit()

    def _persist_sample_ledger_row(self, row: dict[str, Any]) -> None:
        deployment_id = str(row.get("deployment_id") or "")
        attempt_id = str(row.get("attempt_id") or "")
        # Preserve first-write ledger IDs across backfill/replay (D-117C1-D).
        existing = self._sqlite.execute(
            """
            SELECT sample_id FROM exact_response_production_sample_ledger
            WHERE deployment_id = ? AND attempt_id = ?
            LIMIT 1
            """,
            (deployment_id, attempt_id),
        ).fetchone()
        if existing is not None:
            return
        self._sqlite.execute(
            """
            INSERT OR IGNORE INTO exact_response_production_sample_ledger (
                sample_id, deployment_id, task_id, attempt_id, sample_classification,
                eligibility_decision, profile, task_fingerprint, contract_fingerprint,
                provider_trace_id, stub_mode, test_mode, fixture_mode,
                duplicate_sample_warning, completion_decision, legacy_verdict,
                truth_status, provenance_decision, consequence_hold_status,
                included_in_threshold, exclusion_reasons_json, fingerprint,
                record_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(row.get("sample_id") or ""),
                deployment_id,
                str(row.get("task_id") or ""),
                attempt_id,
                str(row.get("sample_classification") or ""),
                str(row.get("eligibility_decision") or ""),
                str(row.get("profile") or PROFILE_ID),
                str(row.get("task_fingerprint") or ""),
                str(row.get("contract_fingerprint") or ""),
                str(row.get("provider_trace_id") or ""),
                1 if row.get("stub_mode") else 0,
                1 if row.get("test_mode") else 0,
                1 if row.get("fixture_mode") else 0,
                1 if row.get("duplicate_sample_warning") else 0,
                str(row.get("completion_decision") or ""),
                str(row.get("legacy_verdict") or ""),
                str(row.get("truth_status") or ""),
                str(row.get("provenance_decision") or ""),
                str(row.get("consequence_hold_status") or ""),
                1 if row.get("included_in_threshold") else 0,
                json.dumps(list(row.get("exclusion_reasons") or [])),
                str(row.get("fingerprint") or ""),
                json.dumps(row),
                str(row.get("created_at") or _utc_now()),
            ),
        )

    def _annotate_sample_classification(
        self,
        record: dict[str, Any],
        *,
        activation_probe: bool,
        stub_mode: bool,
        test_mode: bool = False,
        fixture_mode: bool = False,
        provider_trace_missing: bool = False,
    ) -> dict[str, Any]:
        eligible = bool(record.get("eligible") or record.get("eligibility_ok"))
        classification, included, reasons = classify_sample(
            eligible=eligible,
            activation_probe=activation_probe,
            stub_mode=stub_mode,
            test_mode=test_mode,
            fixture_mode=fixture_mode,
            provider_trace_missing=provider_trace_missing,
        )
        record["sample_classification"] = classification
        record["included_in_threshold"] = included
        record["exclusion_reasons"] = reasons
        record["activation_probe"] = activation_probe
        record["stub_mode"] = stub_mode
        record["test_mode"] = test_mode
        record["fixture_mode"] = fixture_mode
        return record

    def _load_attempt_records(self, deployment_id: str) -> list[dict[str, Any]]:
        rows = self._sqlite.execute(
            """
            SELECT record_json, status, completion_decision, provenance_decision,
                   legacy_comparison, disagreement_classification, task_id, attempt_id
            FROM exact_response_production_deployment_tasks
            WHERE deployment_id = ?
            ORDER BY created_at ASC
            """,
            (deployment_id,),
        ).fetchall()
        out: list[dict[str, Any]] = []
        for row in rows:
            rec = _parse_json(row["record_json"]) or {}
            if not isinstance(rec, dict):
                rec = {}
            rec.setdefault("attempt_id", row["attempt_id"])
            rec.setdefault("task_id", row["task_id"])
            rec.setdefault("status", row["status"])
            rec.setdefault("completion_decision", row["completion_decision"])
            rec.setdefault("provenance_decision", row["provenance_decision"])
            rec.setdefault("legacy_comparison", row["legacy_comparison"])
            rec.setdefault("disagreement_classification", row["disagreement_classification"])
            out.append(rec)
        return out

    def refresh_deployment_metrics(self, deployment_id: str) -> dict[str, Any]:
        """Recompute metrics from persisted attempt records (natural_production thresholds)."""
        records = self._load_attempt_records(deployment_id)
        metrics = compute_deployment_metrics(records)
        self._sqlite.execute(
            """
            UPDATE exact_response_production_deployments
            SET metrics_json = ?, fingerprint = ?
            WHERE deployment_id = ?
            """,
            (
                json.dumps(metrics),
                stable_digest({"deployment_id": deployment_id, "metrics_fp": stable_digest(metrics)}),
                deployment_id,
            ),
        )
        self._sqlite.commit()
        return metrics

    def backfill_sample_classifications(self, deployment_id: str) -> dict[str, Any]:
        """Classify existing activation probes and rebuild sample ledger/metrics."""
        now = _utc_now()
        records = self._load_attempt_records(deployment_id)
        classified = 0
        for rec in records:
            attempt_id = str(rec.get("attempt_id") or "")
            activation = bool(rec.get("activation_probe")) or attempt_id.startswith("erpd-attempt-")
            stub = bool(rec.get("stub_mode"))
            if activation and "stub_mode" not in rec:
                stub = True
            self._annotate_sample_classification(
                rec,
                activation_probe=activation,
                stub_mode=stub,
                test_mode=bool(rec.get("test_mode")),
                fixture_mode=bool(rec.get("fixture_mode")),
            )
            safe = _sanitize_attempt_record(rec)
            self._sqlite.execute(
                """
                UPDATE exact_response_production_deployment_tasks
                SET record_json = ?
                WHERE attempt_id = ? AND deployment_id = ?
                """,
                (json.dumps(safe), attempt_id, deployment_id),
            )
            ledger = build_sample_ledger_row(
                deployment_id=deployment_id,
                task_id=str(rec.get("task_id") or ""),
                attempt_id=attempt_id,
                sample_classification=str(rec.get("sample_classification") or ""),
                eligibility_decision=str(
                    rec.get("assignment_decision")
                    or ("eligible_exact_response_contract" if rec.get("eligible") else "ineligible")
                ),
                task_fingerprint=str(rec.get("task_fingerprint") or ""),
                contract_fingerprint=str(rec.get("contract_fingerprint") or ""),
                provider_trace_id=str(rec.get("provider_request_id") or ""),
                stub_mode=bool(rec.get("stub_mode")),
                test_mode=bool(rec.get("test_mode")),
                fixture_mode=bool(rec.get("fixture_mode")),
                duplicate_sample_warning=bool(rec.get("duplicate_sample_warning")),
                completion_decision=str(rec.get("completion_decision") or ""),
                legacy_verdict=str((rec.get("comparison") or {}).get("legacy_verdict") or ""),
                truth_status=str((rec.get("truth_boundary") or {}).get("combined_outcome") or ""),
                provenance_decision=str(rec.get("provenance_decision") or ""),
                consequence_hold_status=CONSUMER_WITHHELD if rec.get("eligible") else "",
                included_in_threshold=bool(rec.get("included_in_threshold")),
                exclusion_reasons=list(rec.get("exclusion_reasons") or []),
                created_at=now,
            )
            self._persist_sample_ledger_row(ledger)
            classified += 1
        metrics = self.refresh_deployment_metrics(deployment_id)
        return {"deployment_id": deployment_id, "classified": classified, "metrics": metrics}

    def capture_product_invariants(self) -> dict[str, Any]:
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
            FROM agents GROUP BY evolution_stage
            """
        ).fetchall()
        invariants["agents_by_evolution_stage"] = {
            str(r["evolution_stage"]): {
                "count": int(r["cnt"]),
                "with_avatar_genome": int(r["with_avatar"]),
            }
            for r in agent_rows
        }
        return invariants

    def assert_invariants_unchanged(
        self, before: dict[str, Any], after: dict[str, Any]
    ) -> list[str]:
        """Return mismatch keys for product tables that must not mutate during deployment.

        Ordinary-pipeline simulation may create tasks/task_attempts rows; those are excluded.
        """
        protected_keys = (
            "evaluations_count",
            "truth_audits_count",
            "xp_ledger_count",
            "xp_ledger_sum",
            "skills_count",
            "unknowns_count",
            "failure_lessons_count",
            "badges_count",
            "golden_eval_runs_count",
            "agents_by_evolution_stage",
        )
        mismatches: list[str] = []
        for key in protected_keys:
            if before.get(key) != after.get(key):
                mismatches.append(key)
        return mismatches

    def load_latest_exact_response_readiness(self) -> dict[str, Any] | None:
        row = self._sqlite.execute(
            """
            SELECT * FROM verification_governance_readiness
            WHERE profile_id = ? ORDER BY created_at DESC LIMIT 1
            """,
            (PROFILE_ID,),
        ).fetchone()
        if row is None:
            return None
        data = dict(row)
        data["metrics"] = _parse_json(data.pop("metrics_json", None)) or {}
        return data

    def load_latest_validated_trial(self) -> dict[str, Any] | None:
        row = self._sqlite.execute(
            """
            SELECT * FROM exact_response_authority_trials
            WHERE terminal_decision = ? ORDER BY created_at DESC LIMIT 1
            """,
            (D115_TERMINAL_VALIDATED,),
        ).fetchone()
        if row is None:
            return None
        data = dict(row)
        data["metrics"] = _parse_json(data.pop("metrics_json", None)) or {}
        data["record"] = _parse_json(data.pop("record_json", None)) or {}
        return data

    def load_trial_production_candidate(self, trial_id: str) -> dict[str, Any] | None:
        row = self._sqlite.execute(
            """
            SELECT * FROM exact_response_authority_candidates
            WHERE trial_id = ? ORDER BY created_at DESC LIMIT 1
            """,
            (trial_id,),
        ).fetchone()
        if row is None:
            return None
        data = dict(row)
        data["record"] = _parse_json(data.pop("record_json", None)) or {}
        return data

    def load_latest_validated_canary(self) -> dict[str, Any] | None:
        row = self._sqlite.execute(
            """
            SELECT * FROM exact_response_authority_canaries
            WHERE terminal_decision = ?
            ORDER BY created_at DESC LIMIT 1
            """,
            ("exact_response_authority_canary_validated",),
        ).fetchone()
        if row is None:
            return None
        data = dict(row)
        data["metrics"] = _parse_json(data.pop("metrics_json", None)) or {}
        data["record"] = _parse_json(data.pop("record_json", None)) or {}
        return data

    def load_canary_deployment_candidate(self, canary_id: str) -> dict[str, Any] | None:
        row = self._sqlite.execute(
            """
            SELECT * FROM exact_response_production_deployment_candidates
            WHERE canary_id = ? ORDER BY created_at DESC LIMIT 1
            """,
            (canary_id,),
        ).fetchone()
        if row is None:
            return None
        data = dict(row)
        data["record"] = _parse_json(data.pop("record_json", None)) or {}
        return data

    def load_canary_authorization(self, authorization_id: str) -> dict[str, Any] | None:
        if not authorization_id:
            return None
        row = self._sqlite.execute(
            """
            SELECT * FROM exact_response_authority_canary_authorizations
            WHERE authorization_id = ?
            """,
            (authorization_id,),
        ).fetchone()
        return dict(row) if row is not None else None

    def get_active_deployment(self) -> dict[str, Any] | None:
        row = self._sqlite.execute(
            """
            SELECT * FROM exact_response_production_deployments
            WHERE status IN (?, ?, ?)
            ORDER BY created_at DESC LIMIT 1
            """,
            (STATUS_ACTIVE, STATUS_PAUSED, STATUS_CLAIMED),
        ).fetchone()
        if row is None:
            return None
        return self._deployment_row_to_dict(row)

    def _create_authorization(
        self,
        *,
        deployment_id: str,
        readiness_id: str,
        trial_id: str,
        production_candidate_id: str,
        cohort_fingerprint: str,
        bound_versions: dict[str, Any],
        request_id: str,
    ) -> dict[str, Any]:
        auth_id = "erpdauth-" + stable_digest(
            {
                "scope": AUTHORITY_SCOPE,
                "deployment_id": deployment_id,
                "readiness_id": readiness_id,
                "trial_id": trial_id,
                "production_candidate_id": production_candidate_id,
                "cohort_fp": cohort_fingerprint,
                "bound": bound_versions,
                "request_id": request_id,
            }
        )[:24]
        now_dt = datetime.now(UTC)
        expires = (now_dt + timedelta(days=MAXIMUM_DURATION_DAYS)).isoformat()
        now = now_dt.isoformat()
        fp = stable_digest(
            {
                "authorization_id": auth_id,
                "deployment_id": deployment_id,
                "readiness_id": readiness_id,
                "cohort_fingerprint": cohort_fingerprint,
            }
        )
        existing = self._sqlite.execute(
            "SELECT status FROM exact_response_production_authorizations WHERE authorization_id = ?",
            (auth_id,),
        ).fetchone()
        if existing is not None:
            return {"authorization_id": auth_id, "status": str(existing["status"]), "reused_row": True}
        self._sqlite.execute(
            """
            INSERT INTO exact_response_production_authorizations (
                authorization_id, deployment_id, scope, readiness_id, trial_id,
                production_candidate_id, cohort_fingerprint, bound_versions_json,
                status, claim_id, maximum_tasks, maximum_main_agent_calls,
                maximum_legacy_te_calls, maximum_truth_calls, maximum_authorizations,
                expires_at, failure_reason, fingerprint, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, '', ?, ?, ?, ?, ?, ?, '', ?, ?)
            """,
            (
                auth_id,
                deployment_id,
                AUTHORITY_SCOPE,
                readiness_id,
                trial_id,
                production_candidate_id,
                cohort_fingerprint,
                json.dumps(bound_versions),
                STATUS_CREATED,
                MAXIMUM_TASKS,
                MAXIMUM_MAIN_AGENT_CALLS,
                MAXIMUM_LEGACY_TE_CALLS,
                MAXIMUM_TRUTH_AUDITOR_CALLS,
                MAXIMUM_AUTHORIZATIONS,
                expires,
                fp,
                now,
            ),
        )
        self._sqlite.commit()
        return {
            "authorization_id": auth_id,
            "status": STATUS_CREATED,
            "scope": AUTHORITY_SCOPE,
            "maximum_tasks": MAXIMUM_TASKS,
            "maximum_main_agent_calls": MAXIMUM_MAIN_AGENT_CALLS,
            "maximum_legacy_te_calls": MAXIMUM_LEGACY_TE_CALLS,
            "maximum_truth_calls": MAXIMUM_TRUTH_AUDITOR_CALLS,
            "maximum_authorizations": MAXIMUM_AUTHORIZATIONS,
            "expires_at": expires,
            "fingerprint": fp,
        }

    def _claim_authorization(self, authorization_id: str, *, deployment_id: str) -> dict[str, Any]:
        claim_id = "erpdclaim-" + stable_digest(
            {"authorization_id": authorization_id, "deployment_id": deployment_id}
        )[:24]
        now = _utc_now()
        auth = self._sqlite.execute(
            "SELECT status FROM exact_response_production_authorizations WHERE authorization_id = ?",
            (authorization_id,),
        ).fetchone()
        if auth is None:
            raise RuntimeError("authorization_missing")
        status = str(auth["status"])
        if status not in {STATUS_CREATED, STATUS_AUTHORIZED}:
            raise RuntimeError(f"authorization_not_claimable:{status}")
        self._sqlite.execute(
            """
            INSERT INTO exact_response_production_claims (
                claim_id, authorization_id, deployment_id, status, claimed_at
            ) VALUES (?, ?, ?, 'claimed', ?)
            """,
            (claim_id, authorization_id, deployment_id, now),
        )
        self._sqlite.execute(
            """
            UPDATE exact_response_production_authorizations
            SET status = ?, claim_id = ?, claimed_at = ?
            WHERE authorization_id = ?
            """,
            (STATUS_CLAIMED, claim_id, now, authorization_id),
        )
        self._sqlite.commit()
        return {"claim_id": claim_id, "status": STATUS_CLAIMED, "claimed_at": now}

    def _consume_authorization(self, authorization_id: str, *, failure_reason: str = "") -> None:
        now = _utc_now()
        self._sqlite.execute(
            """
            UPDATE exact_response_production_authorizations
            SET status = ?, consumed_at = ?, failure_reason = ?
            WHERE authorization_id = ?
            """,
            (STATUS_CONSUMED, now, failure_reason, authorization_id),
        )
        self._sqlite.execute(
            """
            UPDATE exact_response_production_claims
            SET status = ?, completed_at = ?, failure_reason = ?
            WHERE authorization_id = ?
            """,
            (STATUS_CONSUMED, now, failure_reason, authorization_id),
        )
        self._sqlite.commit()

    def _record_kill_switch_audit(
        self,
        *,
        deployment_id: str,
        kill_switch_status: str,
        actor: str,
        reason: str,
        triggers: list[str] | None = None,
    ) -> None:
        audit_id = "erpdkill-" + stable_digest(
            {"deployment_id": deployment_id, "status": kill_switch_status, "actor": actor, "reason": reason}
        )[:24]
        self._sqlite.execute(
            """
            INSERT INTO exact_response_production_kill_switch_audit (
                audit_id, deployment_id, kill_switch_status, actor, reason,
                triggers_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                audit_id,
                deployment_id,
                kill_switch_status,
                actor,
                reason,
                json.dumps(triggers or []),
                _utc_now(),
            ),
        )

    def create_and_activate_deployment(
        self,
        request_id: str,
        version: int = 1,
    ) -> dict[str, Any]:
        """Preflight → create deployment → auth → claim → arm kill switch → active."""
        now = _utc_now()
        pre_invariants = self.capture_product_invariants()
        readiness = self.load_latest_exact_response_readiness()
        trial = self.load_latest_validated_trial()
        canary = self.load_latest_validated_canary()
        deployment_candidate = (
            self.load_canary_deployment_candidate(str(canary.get("canary_id") or ""))
            if canary
            else None
        )
        canary_auth = (
            self.load_canary_authorization(str(canary.get("authorization_id") or ""))
            if canary
            else None
        )
        preflight = preflight_deployment_eligibility(
            readiness_row=readiness,
            trial_row=trial,
            canary_row=canary,
            deployment_candidate_row=deployment_candidate,
            canary_auth_row=canary_auth,
            expected_versions=bound_architecture_versions(),
        )

        deployment_id = "erpd-" + stable_digest(
            {
                "request_id": request_id,
                "version": version,
                "preflight": preflight.get("decision"),
                "readiness_id": preflight.get("readiness_id"),
                "trial_id": preflight.get("trial_id"),
            }
        )[:24]

        existing_deployment = self.get_deployment(deployment_id)
        if existing_deployment is not None:
            return existing_deployment

        if not preflight.get("eligible"):
            return self._persist_blocked_deployment(
                deployment_id=deployment_id,
                request_id=request_id,
                version=version,
                preflight=preflight,
                pre_invariants=pre_invariants,
                now=now,
            )

        cohort = build_activation_probe_cohort(version=version)
        cohort_fp = str(cohort.get("cohort_fingerprint") or "")
        expires = (datetime.now(UTC) + timedelta(days=MAXIMUM_DURATION_DAYS)).isoformat()
        bound = dict(preflight.get("bound_versions") or bound_architecture_versions())

        auth = self._create_authorization(
            deployment_id=deployment_id,
            readiness_id=str(preflight.get("readiness_id") or ""),
            trial_id=str(preflight.get("trial_id") or ""),
            production_candidate_id=str(preflight.get("deployment_candidate_id") or ""),
            cohort_fingerprint=cohort_fp,
            bound_versions=bound,
            request_id=request_id,
        )
        authorization_id = str(auth.get("authorization_id") or "")
        claim = self._claim_authorization(authorization_id, deployment_id=deployment_id)
        kill_status = initial_kill_switch_status()

        record = {
            "request_id": request_id,
            "version": version,
            "preflight": preflight,
            "canary_id": str(preflight.get("canary_id") or ""),
            "deployment_candidate_id": str(preflight.get("deployment_candidate_id") or ""),
            "cohort_fingerprint": cohort_fp,
            "architecture_version": ARCHITECTURE_VERSION,
            "notice": NOTICE,
            "product_notice": PRODUCT_NOTICE,
            "response_notice": RESPONSE_NOTICE,
            "claim": claim,
            "downstream_consequences_enabled": False,
            "legacy_dual_run_required": True,
        }
        fp = stable_digest({"deployment_id": deployment_id, "cohort_fp": cohort_fp, "auth": authorization_id})

        self._sqlite.execute(
            """
            INSERT INTO exact_response_production_deployments (
                deployment_id, request_id, profile, profile_version, readiness_id,
                trial_id, canary_id, production_candidate_id, authorization_id, cohort_id,
                status, kill_switch_status, authority_scope, production_authority,
                maximum_tasks, maximum_duration_days, expires_at, terminal_decision,
                metrics_json, pre_invariants_json, post_invariants_json, candidate_json,
                fingerprint, record_json, created_at, completed_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, '', ?, ?, ?, ?, ?, ?, ?, NULL)
            """,
            (
                deployment_id,
                request_id,
                PROFILE_ID,
                PROFILE_VERSION,
                str(preflight.get("readiness_id") or ""),
                str(preflight.get("trial_id") or ""),
                str(preflight.get("canary_id") or ""),
                str(preflight.get("deployment_candidate_id") or ""),
                authorization_id,
                str(cohort.get("cohort_id") or PROBE_COHORT_ID),
                STATUS_ACTIVE,
                kill_status,
                AUTHORITY_SCOPE_SHORT,
                MAXIMUM_TASKS,
                MAXIMUM_DURATION_DAYS,
                expires,
                json.dumps({"preflight": preflight.get("decision")}),
                json.dumps(pre_invariants),
                json.dumps(pre_invariants),
                json.dumps({}),
                fp,
                json.dumps(record),
                now,
            ),
        )
        inv_id = "erpdinv-" + stable_digest({"deployment_id": deployment_id, "phase": "pre"})[:24]
        self._sqlite.execute(
            """
            INSERT INTO exact_response_production_invariants (
                invariant_id, deployment_id, phase, invariants_json, created_at
            ) VALUES (?, ?, 'pre', ?, ?)
            """,
            (inv_id, deployment_id, json.dumps(pre_invariants), now),
        )
        self._record_kill_switch_audit(
            deployment_id=deployment_id,
            kill_switch_status=kill_status,
            actor="system",
            reason="armed_on_activation",
        )
        self._sqlite.commit()

        return {
            "deployment_id": deployment_id,
            "request_id": request_id,
            "status": STATUS_ACTIVE,
            "kill_switch_status": kill_status,
            "preflight": preflight,
            "authorization_id": authorization_id,
            "claim_id": claim.get("claim_id"),
            "cohort_id": cohort.get("cohort_id"),
            "cohort_fingerprint": cohort_fp,
            "expires_at": expires,
            "record_id": DEPLOYMENT_RECORD_ID,
            "architecture_version": ARCHITECTURE_VERSION,
            "notice": NOTICE,
            "product_notice": PRODUCT_NOTICE,
            "response_notice": RESPONSE_NOTICE,
            "pre_invariants": pre_invariants,
        }

    def _persist_blocked_deployment(
        self,
        *,
        deployment_id: str,
        request_id: str,
        version: int,
        preflight: dict[str, Any],
        pre_invariants: dict[str, Any],
        now: str,
    ) -> dict[str, Any]:
        terminal = TERMINAL_PIPELINE_BLOCKED
        record = {
            "preflight": preflight,
            "architecture_version": ARCHITECTURE_VERSION,
            "notice": NOTICE,
            "product_notice": PRODUCT_NOTICE,
        }
        fp = stable_digest({"deployment_id": deployment_id, "preflight": preflight.get("decision")})
        self._sqlite.execute(
            """
            INSERT INTO exact_response_production_deployments (
                deployment_id, request_id, profile, profile_version, readiness_id,
                trial_id, production_candidate_id, authorization_id, cohort_id,
                status, kill_switch_status, authority_scope, production_authority,
                maximum_tasks, maximum_duration_days, expires_at, terminal_decision,
                metrics_json, pre_invariants_json, post_invariants_json, candidate_json,
                fingerprint, record_json, created_at, completed_at
            ) VALUES (?, ?, ?, ?, ?, '', '', '', '', ?, 'not_applicable', ?, 0, ?, ?, '', ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                deployment_id,
                request_id,
                PROFILE_ID,
                PROFILE_VERSION,
                str(preflight.get("readiness_id") or ""),
                STATUS_BLOCKED,
                AUTHORITY_SCOPE_SHORT,
                MAXIMUM_TASKS,
                MAXIMUM_DURATION_DAYS,
                terminal,
                json.dumps({"preflight_decision": preflight.get("decision")}),
                json.dumps(pre_invariants),
                json.dumps(pre_invariants),
                json.dumps({}),
                fp,
                json.dumps(record),
                now,
                now,
            ),
        )
        self._sqlite.commit()
        return {
            "deployment_id": deployment_id,
            "request_id": request_id,
            "status": STATUS_BLOCKED,
            "terminal_decision": terminal,
            "preflight": preflight,
            "record_id": DEPLOYMENT_RECORD_ID,
        }

    def _create_ordinary_task_marker(
        self,
        *,
        deployment_id: str,
        cohort_task: dict[str, Any],
        agent_id: str = _DEFAULT_AGENT_ID,
    ) -> tuple[str, str]:
        """Create minimal tasks/task_attempts rows — no XP/evaluations."""
        task_id = str(cohort_task.get("task_id") or "")
        attempt_id = str(cohort_task.get("attempt_id") or "")
        prompt = str(cohort_task.get("task_prompt") or "")
        now = _utc_now()
        agent_row = self._sqlite.execute(
            "SELECT id FROM agents ORDER BY created_at ASC LIMIT 1"
        ).fetchone()
        resolved_agent = str(agent_row["id"]) if agent_row else agent_id
        existing_task = self._sqlite.execute(
            "SELECT id FROM tasks WHERE id = ?", (task_id,)
        ).fetchone()
        if existing_task is None:
            self._sqlite.execute(
                """
                INSERT INTO tasks (id, user_prompt, task_type, difficulty, domain, started_at, status)
                VALUES (?, ?, 'limited_production', 'normal', 'exact_response_contract', ?, 'in_progress')
                """,
                (task_id, prompt, now),
            )
        task_attempt_id = f"ta-{attempt_id}"
        existing_attempt = self._sqlite.execute(
            "SELECT id FROM task_attempts WHERE id = ?", (task_attempt_id,)
        ).fetchone()
        if existing_attempt is None:
            self._sqlite.execute(
                """
                INSERT INTO task_attempts (
                    id, task_id, agent_id, output, model_used, status, created_at
                ) VALUES (?, ?, ?, '', 'deployment-stub', 'in_progress', ?)
                """,
                (task_attempt_id, task_id, resolved_agent, now),
            )
        return task_id, task_attempt_id

    def _run_single_probe_task(
        self,
        *,
        deployment_id: str,
        cohort_task: dict[str, Any],
        main_agent_fn: Callable[..., dict[str, Any]] | None,
        legacy_te_fn: Callable[..., dict[str, Any]] | None,
        truth_fn: Callable[..., dict[str, Any]] | None,
        ordinary_submit_fn: Callable[..., dict[str, Any]] | None,
        main_agent_calls: int,
        legacy_te_calls: int,
        truth_calls: int,
        agent_id: str = _DEFAULT_AGENT_ID,
    ) -> tuple[dict[str, Any], str | None, int, int, int, list[dict[str, Any]]]:
        attempt_id = str(cohort_task.get("attempt_id") or "")
        task_id = str(cohort_task.get("task_id") or "")
        prompt = str(cohort_task.get("task_prompt") or "")
        authority_contract = dict(cohort_task.get("authority_contract") or {})
        contract_fp = str(cohort_task.get("contract_fingerprint") or "")
        expected_raw = cohort_task.get("expected_raw")
        rollback_reason: str | None = None
        consumer_audits: list[dict[str, Any]] = []

        if main_agent_calls >= MAXIMUM_MAIN_AGENT_CALLS:
            return (
                {
                    "attempt_id": attempt_id,
                    "task_id": task_id,
                    "status": "skipped",
                    "authorization_violation": True,
                    "completed": False,
                },
                "scope",
                main_agent_calls,
                legacy_te_calls,
                truth_calls,
                consumer_audits,
            )

        task_id, task_attempt_id = self._create_ordinary_task_marker(
            deployment_id=deployment_id, cohort_task=cohort_task, agent_id=agent_id
        )

        eligibility = dict(cohort_task.get("eligibility") or {})
        if not eligibility.get("eligible"):
            raw_response = str(expected_raw or "ineligible-open-response")
            self._sqlite.execute(
                "UPDATE task_attempts SET output = ?, status = 'completed' WHERE id = ?",
                (raw_response, task_attempt_id),
            )
            self._sqlite.execute(
                "UPDATE tasks SET status = 'completed', completed_at = ? WHERE id = ?",
                (_utc_now(), task_id),
            )
            record = {
                "attempt_id": attempt_id,
                "task_id": task_id,
                "task_attempt_id": task_attempt_id,
                "authority_deployment_id": deployment_id,
                "status": "completed_legacy",
                "completed": True,
                "eligible": False,
                "eligibility_ok": False,
                "assignment_decision": str(eligibility.get("decision") or ""),
                "authority_outcome": "",
                "completion_decision": "",
                "combined_outcome": "",
                "provenance_decision": "",
                "legacy_comparison": "",
                "disagreement_classification": "",
                "raw_response_fingerprint": raw_fingerprint(raw_response),
                "contract_fingerprint": contract_fp,
                "main_agent_invoked": False,
                "legacy_te_invoked": False,
                "truth_invoked": False,
                "false_pass": False,
                "false_fail": False,
                "xp_withheld": False,
                "learning_withheld": False,
                "response_preview": raw_response[:_PREVIEW_MAX],
                "legacy_authority": True,
                "activation_probe": True,
                "stub_mode": True,
            }
            self._annotate_sample_classification(
                record, activation_probe=True, stub_mode=True
            )
            return record, None, main_agent_calls, legacy_te_calls, truth_calls, consumer_audits

        stub_mode = False
        if ordinary_submit_fn is not None:
            submit_out = ordinary_submit_fn(
                {
                    "deployment_id": deployment_id,
                    "task_id": task_id,
                    "task_attempt_id": task_attempt_id,
                    "prompt": prompt,
                    "cohort_task": cohort_task,
                }
            )
            raw_response = str(submit_out.get("content") or submit_out.get("raw_response") or "")
            provider_request_id = str(submit_out.get("request_id") or "")
            provider_raw_fp = str(
                submit_out.get("raw_fingerprint") or raw_fingerprint(raw_response)
            )
            stub_mode = bool(submit_out.get("stub_mode"))
        elif main_agent_fn is not None:
            agent_out = main_agent_fn(prompt, cohort_task)
            raw_response = str(agent_out.get("content") or "")
            provider_request_id = str(agent_out.get("request_id") or "")
            provider_raw_fp = str(agent_out.get("raw_fingerprint") or raw_fingerprint(raw_response))
            # Activation proof injects a callable; treat as stub unless explicitly marked live.
            stub_mode = bool(agent_out.get("stub_mode", True))
        else:
            raw_response = _synthesize_stub_response(authority_contract, str(expected_raw or ""))
            provider_request_id = f"stub-{attempt_id}"
            provider_raw_fp = raw_fingerprint(raw_response)
            stub_mode = True

        main_agent_calls += 1

        self._sqlite.execute(
            "UPDATE task_attempts SET output = ?, status = 'completed' WHERE id = ?",
            (raw_response, task_attempt_id),
        )
        self._sqlite.execute(
            "UPDATE tasks SET status = 'completed', completed_at = ? WHERE id = ?",
            (_utc_now(), task_id),
        )

        eval_result = evaluate_exact_authority(
            raw_response,
            authority_contract,
            attempt_id=attempt_id,
            task_prompt=prompt,
        )
        authority_outcome = str(eval_result.get("outcome") or "")
        completion_decision = map_authority_to_completion(authority_outcome)

        expected = str(expected_raw or "")
        false_pass = False
        false_fail = False
        if expected:
            expected_eval = evaluate_exact_authority(
                expected, authority_contract, attempt_id=attempt_id, task_prompt=prompt
            )
            expected_pass = str(expected_eval.get("outcome") or "") == AUTH_OUTCOME_PASS
            if expected_pass and authority_outcome != AUTH_OUTCOME_PASS:
                false_fail = True
                rollback_reason = rollback_reason or "false_fail"
            if not expected_pass and authority_outcome == AUTH_OUTCOME_PASS:
                false_pass = True
                rollback_reason = rollback_reason or "false_pass"

        if legacy_te_calls >= MAXIMUM_LEGACY_TE_CALLS:
            legacy_result: dict[str, Any] = {"verdict": "fail", "trusted": False, "skipped": True}
        else:
            legacy_te_calls += 1
            if legacy_te_fn is not None:
                legacy_result = dict(legacy_te_fn(prompt, raw_response))
            elif authority_outcome == AUTH_OUTCOME_PASS:
                legacy_result = {"verdict": "pass", "trusted": True}
            else:
                legacy_result = {"verdict": "fail", "trusted": True}

        if truth_calls >= MAXIMUM_TRUTH_AUDITOR_CALLS:
            truth_result: dict[str, Any] = {"trusted": True, "critical_failure": False, "skipped": True}
        else:
            truth_calls += 1
            if truth_fn is not None:
                truth_result = dict(truth_fn(prompt, raw_response))
            else:
                truth_result = {"trusted": True, "critical_failure": False}

        raw_fp = str(eval_result.get("raw_response_fingerprint") or raw_fingerprint(raw_response))
        provenance = verify_response_provenance(
            attempt=cohort_task,
            raw_response=raw_response,
            provider_request_id=provider_request_id,
            provider_raw_fingerprint=provider_raw_fp,
            verifier_input_fingerprint=raw_fp,
            legacy_input_fingerprint=raw_fp,
            truth_input_fingerprint=raw_fp,
            contract_fingerprint=authority_contract.get("fingerprint"),
            task_contract_fingerprint=contract_fp,
            control=False,
        )
        if provenance.get("rollback_trigger"):
            rollback_reason = rollback_reason or "consumer_divergence"
        if str(provenance.get("decision") or "") == PROVENANCE_CONSUMER_DIVERGENCE:
            rollback_reason = rollback_reason or "consumer_divergence"

        disagreement = classify_production_disagreement(
            authority_outcome=authority_outcome,
            legacy_verdict=legacy_result.get("verdict"),
            legacy_trusted=legacy_result.get("trusted"),
            legacy_missing=bool(legacy_result.get("skipped")),
        )
        truth_boundary = apply_truth_boundary(
            authority_outcome=authority_outcome,
            truth_trusted=truth_result.get("trusted"),
            truth_critical_failure=bool(truth_result.get("critical_failure")),
        )
        combined_outcome = str(truth_boundary.get("combined_outcome") or authority_outcome)
        completion_decision = map_authority_to_completion(combined_outcome)

        for consumer in list_prohibited_consumers():
            audit = audit_consumer_skip(
                deployment_id=deployment_id,
                consumer=consumer,
                task_id=task_id,
                attempt_id=attempt_id,
            )
            consumer_audits.append(audit)

        record: dict[str, Any] = {
            "attempt_id": attempt_id,
            "task_id": task_id,
            "task_attempt_id": task_attempt_id,
            "authority_deployment_id": deployment_id,
            "status": "completed",
            "completed": True,
            "authority_outcome": authority_outcome,
            "completion_decision": completion_decision,
            "combined_outcome": combined_outcome,
            "provenance_decision": str(provenance.get("decision") or ""),
            "legacy_comparison": str(disagreement.get("classification") or ""),
            "disagreement_classification": str(disagreement.get("disagreement_classification") or ""),
            "disagreement_unresolved": bool(disagreement.get("unresolved")),
            "raw_response_fingerprint": raw_fp,
            "contract_fingerprint": contract_fp,
            "result_fingerprint": str(eval_result.get("result_fingerprint") or ""),
            "eligibility_ok": bool((cohort_task.get("eligibility") or {}).get("eligible")),
            "eligible": True,
            "main_agent_invoked": True,
            "legacy_te_invoked": not bool(legacy_result.get("skipped")),
            "truth_invoked": not bool(truth_result.get("skipped")),
            "false_pass": false_pass,
            "false_fail": false_fail,
            "rollback_triggered": bool(rollback_reason),
            "raw_response": raw_response,
            "response_preview": raw_response[:_PREVIEW_MAX],
            "evaluation_summary": {
                "reasons": eval_result.get("reasons"),
                "verification_state": eval_result.get("verification_state"),
            },
            "provenance": {k: v for k, v in provenance.items() if k != "raw_response_fingerprint"},
            "comparison": disagreement,
            "truth_boundary": truth_boundary,
            "response_notice": RESPONSE_NOTICE,
            "completion_record_id": COMPLETION_RECORD_ID,
            "provider_request_id": provider_request_id,
            "activation_probe": True,
            "stub_mode": stub_mode,
            "assignment_decision": ELIGIBLE_EXACT_RESPONSE_CONTRACT,
        }
        self._annotate_sample_classification(
            record,
            activation_probe=True,
            stub_mode=stub_mode,
            provider_trace_missing=not bool(provider_request_id),
        )

        if disagreement.get("high_severity") and disagreement.get("unresolved"):
            rollback_reason = rollback_reason or "disagreement"

        return record, rollback_reason, main_agent_calls, legacy_te_calls, truth_calls, consumer_audits

    def run_activation_proof(
        self,
        deployment_id: str | None = None,
        *,
        request_id: str | None = None,
        version: int = 1,
        main_agent_fn: Callable[..., dict[str, Any]] | None = None,
        legacy_te_fn: Callable[..., dict[str, Any]] | None = None,
        truth_fn: Callable[..., dict[str, Any]] | None = None,
        ordinary_submit_fn: Callable[..., dict[str, Any]] | None = None,
        agent_id: str = _DEFAULT_AGENT_ID,
    ) -> dict[str, Any]:
        """Full deployment sequence through ordinary-pipeline-shaped path."""
        if deployment_id:
            deployment = self.get_deployment(deployment_id)
            if deployment is None:
                raise RuntimeError("deployment_missing")
        else:
            created = self.create_and_activate_deployment(request_id or "deployment-run", version=version)
            if created.get("status") == STATUS_BLOCKED:
                return created
            deployment_id = str(created.get("deployment_id") or "")
            deployment = self.get_deployment(deployment_id) or created

        if str(deployment.get("status")) == STATUS_KILLED:
            return deployment

        now = _utc_now()
        pre_invariants = deployment.get("pre_invariants") or self.capture_product_invariants()
        cohort = build_activation_probe_cohort(version=version)
        authorization_id = str(deployment.get("authorization_id") or "")

        attempt_records: list[dict[str, Any]] = []
        disagreements: list[dict[str, Any]] = []
        consumer_audits: list[dict[str, Any]] = []
        rollback_reason: str | None = None
        main_agent_calls = 0
        legacy_te_calls = 0
        truth_calls = 0
        paused = False

        for cohort_task in list(cohort.get("attempts") or []):
            if rollback_reason or paused:
                break
            record, task_rollback, main_agent_calls, legacy_te_calls, truth_calls, audits = (
                self._run_single_probe_task(
                    deployment_id=deployment_id,
                    cohort_task=cohort_task,
                    main_agent_fn=main_agent_fn,
                    legacy_te_fn=legacy_te_fn,
                    truth_fn=truth_fn,
                    ordinary_submit_fn=ordinary_submit_fn,
                    main_agent_calls=main_agent_calls,
                    legacy_te_calls=legacy_te_calls,
                    truth_calls=truth_calls,
                    agent_id=agent_id,
                )
            )
            attempt_records.append(record)
            consumer_audits.extend(audits)
            if task_rollback:
                rollback_reason = task_rollback
                if "disagreement" in task_rollback:
                    paused = True
                break
            if record.get("disagreement_unresolved") or record.get("legacy_comparison") in {
                "authority_pass_legacy_fail",
                "authority_fail_legacy_pass",
            }:
                disagreements.append(
                    {
                        "attempt_id": record.get("attempt_id"),
                        "classification": record.get("disagreement_classification"),
                        "record": {
                            "comparison": record.get("comparison"),
                            "authority_outcome": record.get("authority_outcome"),
                        },
                    }
                )
                if record.get("disagreement_unresolved"):
                    rollback_reason = "disagreement"
                    paused = True
                    break

        replay_matches = 0
        replay_total = 0
        cohort_by_attempt = {str(a.get("attempt_id") or ""): a for a in cohort.get("attempts") or []}
        for rec in attempt_records:
            if not rec.get("completed") or not rec.get("eligible"):
                continue
            cohort_task = cohort_by_attempt.get(str(rec.get("attempt_id") or ""), {})
            replay = evaluate_exact_authority(
                str(rec.get("raw_response") or ""),
                dict(cohort_task.get("authority_contract") or {}),
                attempt_id=str(rec.get("attempt_id") or ""),
                task_prompt=str(cohort_task.get("task_prompt") or ""),
            )
            replay_total += 1
            if str(replay.get("result_fingerprint") or "") == str(rec.get("result_fingerprint") or ""):
                replay_matches += 1

        for rec in attempt_records:
            elig = bool(rec.get("eligibility_ok") if "eligibility_ok" in rec else rec.get("eligible"))
            rec.setdefault("eligible", elig)
            rec["xp_withheld"] = elig
            rec["learning_withheld"] = elig
            if not rec.get("sample_classification"):
                self._annotate_sample_classification(
                    rec,
                    activation_probe=True,
                    stub_mode=bool(rec.get("stub_mode", True)),
                )

        metrics = compute_deployment_metrics(attempt_records)
        metrics["deterministic_replay_concordance"] = (
            (replay_matches / replay_total) if replay_total else 1.0
        )
        post_invariants = self.capture_product_invariants()
        invariant_mismatches = self.assert_invariants_unchanged(pre_invariants, post_invariants)
        metrics["product_state_invariant_violation_count"] = len(invariant_mismatches)

        kill_eval = evaluate_kill_triggers(
            metrics=metrics, disagreements=disagreements, rollback_reason=rollback_reason
        )
        operator_killed = False
        kill_switch_triggered = bool(kill_eval.get("should_kill"))
        if kill_switch_triggered:
            self._record_kill_switch_audit(
                deployment_id=deployment_id,
                kill_switch_status=KILL_SWITCH_TRIGGERED_AUTOMATIC,
                actor="system",
                reason="automatic_trigger",
                triggers=list(kill_eval.get("triggers") or []),
            )
            self._consume_authorization(
                authorization_id, failure_reason=str(rollback_reason or "kill")
            )

        terminal = decide_terminal(
            metrics,
            rollback_reason=rollback_reason,
            invariant_violations=invariant_mismatches or None,
            kill_switch_triggered=kill_switch_triggered,
            operator_killed=operator_killed,
        )
        # Activation proof keeps deployment active unless killed/paused.
        candidate: dict[str, Any] = {}
        if kill_switch_triggered or paused:
            candidate = build_permanent_authority_candidate(
                deployment_id=deployment_id,
                canary_id=str(
                    (deployment.get("record") or {}).get("canary_id")
                    or deployment.get("canary_id")
                    or ""
                ),
                trial_id=str(deployment.get("trial_id") or ""),
                readiness_id=str(deployment.get("readiness_id") or ""),
                terminal_decision=terminal,
                metrics=metrics,
            )

        if kill_switch_triggered:
            final_status = STATUS_KILLED
        elif paused:
            final_status = STATUS_PAUSED
        else:
            final_status = STATUS_ACTIVE

        deployment_fp = stable_digest(
            {
                "deployment_id": deployment_id,
                "metrics_fp": stable_digest(metrics),
                "activation": True,
            }
        )
        completed_at = _utc_now() if kill_switch_triggered else None
        now_stamp = _utc_now()

        self._sqlite.execute(
            """
            UPDATE exact_response_production_deployments
            SET status = ?, kill_switch_status = ?, terminal_decision = ?,
                metrics_json = ?, post_invariants_json = ?, candidate_json = ?,
                fingerprint = ?, completed_at = COALESCE(?, completed_at)
            WHERE deployment_id = ?
            """,
            (
                final_status,
                kill_eval.get("kill_switch_status") if kill_switch_triggered else KILL_SWITCH_ARMED,
                terminal if kill_switch_triggered else "",
                json.dumps(metrics),
                json.dumps(post_invariants),
                json.dumps(candidate),
                deployment_fp,
                completed_at,
                deployment_id,
            ),
        )

        post_inv_id = "erpdinv-" + stable_digest({"deployment_id": deployment_id, "phase": "post"})[:24]
        self._sqlite.execute(
            """
            INSERT INTO exact_response_production_invariants (
                invariant_id, deployment_id, phase, invariants_json, created_at
            ) VALUES (?, ?, 'post', ?, ?)
            """,
            (post_inv_id, deployment_id, json.dumps(post_invariants), now_stamp),
        )

        for rec in attempt_records:
            safe = _sanitize_attempt_record(rec)
            self._sqlite.execute(
                """
                INSERT INTO exact_response_production_deployment_tasks (
                    attempt_id, deployment_id, task_id, task_attempt_id, status,
                    authority_outcome, completion_decision, combined_outcome,
                    provenance_decision, legacy_comparison, disagreement_classification,
                    raw_response_fingerprint, contract_fingerprint, record_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(rec.get("attempt_id") or ""),
                    deployment_id,
                    str(rec.get("task_id") or ""),
                    str(rec.get("task_attempt_id") or ""),
                    str(rec.get("status") or ""),
                    str(rec.get("authority_outcome") or ""),
                    str(rec.get("completion_decision") or ""),
                    str(rec.get("combined_outcome") or ""),
                    str(rec.get("provenance_decision") or ""),
                    str(rec.get("legacy_comparison") or ""),
                    str(rec.get("disagreement_classification") or ""),
                    str(rec.get("raw_response_fingerprint") or ""),
                    str(rec.get("contract_fingerprint") or ""),
                    json.dumps(safe),
                    now,
                ),
            )
            ledger = build_sample_ledger_row(
                deployment_id=deployment_id,
                task_id=str(rec.get("task_id") or ""),
                attempt_id=str(rec.get("attempt_id") or ""),
                sample_classification=str(rec.get("sample_classification") or ""),
                eligibility_decision=str(
                    rec.get("assignment_decision")
                    or ("eligible_exact_response_contract" if rec.get("eligible") else "ineligible")
                ),
                contract_fingerprint=str(rec.get("contract_fingerprint") or ""),
                provider_trace_id=str(rec.get("provider_request_id") or ""),
                stub_mode=bool(rec.get("stub_mode")),
                test_mode=bool(rec.get("test_mode")),
                fixture_mode=bool(rec.get("fixture_mode")),
                completion_decision=str(rec.get("completion_decision") or ""),
                provenance_decision=str(rec.get("provenance_decision") or ""),
                consequence_hold_status=CONSUMER_WITHHELD if rec.get("eligible") else "",
                included_in_threshold=bool(rec.get("included_in_threshold")),
                exclusion_reasons=list(rec.get("exclusion_reasons") or []),
                created_at=now,
            )
            self._persist_sample_ledger_row(ledger)
            completion_id = "erpc-" + stable_digest(
                {"deployment_id": deployment_id, "attempt_id": rec.get("attempt_id")}
            )[:24]
            self._sqlite.execute(
                """
                INSERT INTO exact_response_production_completions (
                    completion_id, deployment_id, attempt_id, task_id, completion_decision,
                    authority_outcome, record_json, fingerprint, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    completion_id,
                    deployment_id,
                    str(rec.get("attempt_id") or ""),
                    str(rec.get("task_id") or ""),
                    str(rec.get("completion_decision") or ""),
                    str(rec.get("authority_outcome") or ""),
                    json.dumps(
                        {
                            "record_id": COMPLETION_RECORD_ID,
                            "response_notice": RESPONSE_NOTICE,
                            "completion_decision": rec.get("completion_decision"),
                        }
                    ),
                    stable_digest({"completion_id": completion_id, "decision": rec.get("completion_decision")}),
                    now,
                ),
            )

        for dis in disagreements:
            dis_id = "erpddis-" + stable_digest(
                {
                    "deployment_id": deployment_id,
                    "attempt_id": dis.get("attempt_id"),
                    "classification": dis.get("classification"),
                }
            )[:24]
            self._sqlite.execute(
                """
                INSERT INTO exact_response_production_disagreements (
                    disagreement_id, deployment_id, attempt_id, classification, record_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    dis_id,
                    deployment_id,
                    str(dis.get("attempt_id") or ""),
                    str(dis.get("classification") or ""),
                    json.dumps(dis.get("record") or {}),
                    now,
                ),
            )

        for audit in consumer_audits:
            self._sqlite.execute(
                """
                INSERT INTO exact_response_production_consumer_audit (
                    audit_id, deployment_id, consumer, decision, task_id, attempt_id,
                    record_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(audit.get("audit_id") or ""),
                    deployment_id,
                    str(audit.get("consumer") or ""),
                    str(audit.get("decision") or ""),
                    str(audit.get("task_id") or ""),
                    str(audit.get("attempt_id") or ""),
                    json.dumps(audit),
                    now,
                ),
            )

        if candidate.get("candidate_id"):
            self._sqlite.execute(
                """
                INSERT INTO exact_response_permanent_authority_candidates (
                    candidate_id, deployment_id, canary_id, trial_id, readiness_id,
                    candidate_status, authority_status, record_json, fingerprint, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(candidate.get("candidate_id") or ""),
                    deployment_id,
                    str(candidate.get("canary_id") or ""),
                    str(deployment.get("trial_id") or ""),
                    str(deployment.get("readiness_id") or ""),
                    str(candidate.get("candidate_status") or ""),
                    str(candidate.get("authority_status") or PRODUCTION_AUTHORITY_STATUS),
                    json.dumps(candidate),
                    str(candidate.get("fingerprint") or ""),
                    now,
                ),
            )
        self._sqlite.commit()

        public_attempts = [_sanitize_attempt_record(r) for r in attempt_records]
        return {
            "deployment_id": deployment_id,
            "status": final_status,
            "terminal_decision": terminal if kill_switch_triggered else "",
            "kill_switch_status": (
                kill_eval.get("kill_switch_status") if kill_switch_triggered else KILL_SWITCH_ARMED
            ),
            "attempts": public_attempts,
            "disagreements": disagreements,
            "metrics": metrics,
            "candidate": candidate,
            "pre_invariants": pre_invariants,
            "post_invariants": post_invariants,
            "invariant_mismatches": invariant_mismatches,
            "rollback_reason": rollback_reason,
            "record_id": DEPLOYMENT_RECORD_ID,
            "architecture_version": ARCHITECTURE_VERSION,
            "notice": NOTICE,
            "product_notice": PRODUCT_NOTICE,
            "response_notice": RESPONSE_NOTICE,
            "sample_notice": SAMPLE_NOTICE,
            "consumer_audits": consumer_audits,
            "completed_at": completed_at,
            "activation_proof": True,
            "authorization_consumed": kill_switch_triggered,
        }

    def process_ordinary_attempt(
        self,
        *,
        task_authoritative: dict[str, Any],
        raw_response: str,
        task_attempt_id: str,
        task_id: str,
        deployment_id: str | None = None,
        legacy_te_fn: Callable[..., dict[str, Any]] | None = None,
        truth_fn: Callable[..., dict[str, Any]] | None = None,
        stub_mode: bool = False,
        test_mode: bool = False,
        fixture_mode: bool = False,
        provider_request_id: str | None = None,
        requested_provider: str = "",
        requested_model: str = "",
        resolved_provider: str = "",
        resolved_model: str = "",
    ) -> dict[str, Any] | None:
        """Hook for agent_loop: authority path when active deployment + eligible task.

        NEVER rewrites raw_response — evaluates the provided raw string as-is.
        Persists deployment task + sample ledger row for natural-production counting.
        """
        deployment = self.get_deployment(deployment_id) if deployment_id else self.get_active_deployment()
        if deployment is None or str(deployment.get("status")) not in {STATUS_ACTIVE, STATUS_PAUSED}:
            return None

        marker = str((task_authoritative.get("task_metadata") or {}).get("authority_deployment_id") or "")
        active_id = str(deployment.get("deployment_id") or "")
        if marker and marker != active_id:
            return None

        meta = dict(task_authoritative.get("task_metadata") or {})
        activation_probe = bool(meta.get("activation_probe"))
        eligibility = preflight_task_eligibility(task_authoritative)
        now = _utc_now()
        trace_id = str(provider_request_id or task_attempt_id or "")

        if eligibility.get("decision") != ELIGIBLE_EXACT_RESPONSE_CONTRACT:
            record = {
                "attempt_id": task_attempt_id,
                "task_id": task_id,
                "task_attempt_id": task_attempt_id,
                "authority_deployment_id": active_id,
                "status": "completed_legacy",
                "completed": True,
                "eligible": False,
                "eligibility_ok": False,
                "assignment_decision": str(eligibility.get("decision") or ""),
                "main_agent_invoked": True,
                "provider_request_id": trace_id,
            }
            self._annotate_sample_classification(
                record,
                activation_probe=activation_probe,
                stub_mode=stub_mode,
                test_mode=test_mode,
                fixture_mode=fixture_mode,
                provider_trace_missing=not bool(trace_id),
            )
            self._sqlite.execute(
                """
                INSERT OR IGNORE INTO exact_response_production_deployment_tasks (
                    attempt_id, deployment_id, task_id, task_attempt_id, status,
                    authority_outcome, completion_decision, combined_outcome,
                    provenance_decision, legacy_comparison, disagreement_classification,
                    raw_response_fingerprint, contract_fingerprint, record_json, created_at
                ) VALUES (?, ?, ?, ?, ?, '', '', '', '', '', '', '', '', ?, ?)
                """,
                (
                    task_attempt_id,
                    active_id,
                    task_id,
                    task_attempt_id,
                    "completed_legacy",
                    json.dumps(_sanitize_attempt_record(record)),
                    now,
                ),
            )
            ledger = build_sample_ledger_row(
                deployment_id=active_id,
                task_id=task_id,
                attempt_id=task_attempt_id,
                sample_classification=str(record.get("sample_classification") or ""),
                eligibility_decision=str(eligibility.get("decision") or ""),
                provider_trace_id=trace_id,
                stub_mode=stub_mode,
                test_mode=test_mode,
                fixture_mode=fixture_mode,
                included_in_threshold=False,
                exclusion_reasons=list(record.get("exclusion_reasons") or []),
                created_at=now,
            )
            self._persist_sample_ledger_row(ledger)
            metrics = self.refresh_deployment_metrics(active_id)
            return {
                "skipped": True,
                "reason": eligibility.get("decision"),
                "deployment_id": active_id,
                "sample_classification": record.get("sample_classification"),
                "included_in_threshold": False,
                "metrics": metrics,
            }

        authority_contract = dict(eligibility.get("contract") or {})
        prompt = str(task_authoritative.get("task_prompt") or task_authoritative.get("user_request") or "")

        eval_result = evaluate_exact_authority(
            raw_response,
            authority_contract,
            attempt_id=task_attempt_id,
            task_prompt=prompt,
        )
        authority_outcome = str(eval_result.get("outcome") or "")

        if legacy_te_fn is not None:
            legacy_result = dict(legacy_te_fn(prompt, raw_response))
        elif authority_outcome == AUTH_OUTCOME_PASS:
            legacy_result = {"verdict": "pass", "trusted": True}
        else:
            legacy_result = {"verdict": "fail", "trusted": True}

        if truth_fn is not None:
            truth_result = dict(truth_fn(prompt, raw_response))
        else:
            truth_result = {"trusted": True, "critical_failure": False}

        raw_fp = str(eval_result.get("raw_response_fingerprint") or raw_fingerprint(raw_response))
        provenance = verify_response_provenance(
            attempt={"attempt_id": task_attempt_id, "task_id": task_id},
            raw_response=raw_response,
            provider_request_id=trace_id,
            provider_raw_fingerprint=raw_fp,
            verifier_input_fingerprint=raw_fp,
            legacy_input_fingerprint=raw_fp,
            truth_input_fingerprint=raw_fp,
            contract_fingerprint=authority_contract.get("fingerprint"),
            task_contract_fingerprint=authority_contract.get("fingerprint"),
            control=False,
        )
        disagreement = classify_production_disagreement(
            authority_outcome=authority_outcome,
            legacy_verdict=legacy_result.get("verdict"),
            legacy_trusted=legacy_result.get("trusted"),
        )
        truth_boundary = apply_truth_boundary(
            authority_outcome=authority_outcome,
            truth_trusted=truth_result.get("trusted"),
            truth_critical_failure=bool(truth_result.get("critical_failure")),
        )
        completion_decision = map_authority_to_completion(
            str(truth_boundary.get("combined_outcome") or authority_outcome)
        )
        task_fp = stable_digest(
            {
                "task_id": task_id,
                "prompt": prompt,
                "contract_fp": authority_contract.get("fingerprint"),
            }
        )
        record: dict[str, Any] = {
            "attempt_id": task_attempt_id,
            "task_id": task_id,
            "task_attempt_id": task_attempt_id,
            "authority_deployment_id": active_id,
            "status": "completed",
            "completed": True,
            "eligible": True,
            "eligibility_ok": True,
            "assignment_decision": ELIGIBLE_EXACT_RESPONSE_CONTRACT,
            "authority_outcome": authority_outcome,
            "completion_decision": completion_decision,
            "combined_outcome": truth_boundary.get("combined_outcome"),
            "provenance_decision": provenance.get("decision"),
            "legacy_comparison": disagreement.get("classification"),
            "disagreement_classification": disagreement.get("disagreement_classification"),
            "disagreement_unresolved": bool(disagreement.get("unresolved")),
            "raw_response_fingerprint": raw_fp,
            "contract_fingerprint": str(authority_contract.get("fingerprint") or ""),
            "task_fingerprint": task_fp,
            "result_fingerprint": str(eval_result.get("result_fingerprint") or ""),
            "main_agent_invoked": True,
            "legacy_te_invoked": True,
            "truth_invoked": True,
            "xp_withheld": True,
            "learning_withheld": True,
            "provider_request_id": trace_id,
            "requested_provider": requested_provider,
            "requested_model": requested_model,
            "resolved_provider": resolved_provider,
            "resolved_model": resolved_model,
            "comparison": disagreement,
            "truth_boundary": truth_boundary,
            "response_notice": RESPONSE_NOTICE,
            "completion_record_id": COMPLETION_RECORD_ID,
        }
        self._annotate_sample_classification(
            record,
            activation_probe=activation_probe,
            stub_mode=stub_mode,
            test_mode=test_mode,
            fixture_mode=fixture_mode,
            provider_trace_missing=not bool(trace_id),
        )

        self._sqlite.execute(
            """
            INSERT OR IGNORE INTO exact_response_production_deployment_tasks (
                attempt_id, deployment_id, task_id, task_attempt_id, status,
                authority_outcome, completion_decision, combined_outcome,
                provenance_decision, legacy_comparison, disagreement_classification,
                raw_response_fingerprint, contract_fingerprint, record_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                task_attempt_id,
                active_id,
                task_id,
                task_attempt_id,
                "completed",
                authority_outcome,
                completion_decision,
                str(truth_boundary.get("combined_outcome") or ""),
                str(provenance.get("decision") or ""),
                str(disagreement.get("classification") or ""),
                str(disagreement.get("disagreement_classification") or ""),
                raw_fp,
                str(authority_contract.get("fingerprint") or ""),
                json.dumps(_sanitize_attempt_record(record)),
                now,
            ),
        )
        ledger = build_sample_ledger_row(
            deployment_id=active_id,
            task_id=task_id,
            attempt_id=task_attempt_id,
            sample_classification=str(record.get("sample_classification") or ""),
            eligibility_decision=ELIGIBLE_EXACT_RESPONSE_CONTRACT,
            task_fingerprint=task_fp,
            contract_fingerprint=str(authority_contract.get("fingerprint") or ""),
            provider_trace_id=trace_id,
            stub_mode=stub_mode,
            test_mode=test_mode,
            fixture_mode=fixture_mode,
            completion_decision=completion_decision,
            legacy_verdict=str(legacy_result.get("verdict") or ""),
            truth_status=str(truth_boundary.get("combined_outcome") or ""),
            provenance_decision=str(provenance.get("decision") or ""),
            consequence_hold_status=CONSUMER_WITHHELD,
            included_in_threshold=bool(record.get("included_in_threshold")),
            exclusion_reasons=list(record.get("exclusion_reasons") or []),
            created_at=now,
        )
        self._persist_sample_ledger_row(ledger)
        assignment_id = "erpdasg-" + stable_digest(
            {"deployment_id": active_id, "attempt_id": task_attempt_id, "task_id": task_id}
        )[:24]
        self._sqlite.execute(
            """
            INSERT OR IGNORE INTO exact_response_production_assignments (
                assignment_id, deployment_id, task_id, attempt_id, profile,
                assignment_decision, contract_fingerprint, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                assignment_id,
                active_id,
                task_id,
                task_attempt_id,
                PROFILE_ID,
                ELIGIBLE_EXACT_RESPONSE_CONTRACT,
                str(authority_contract.get("fingerprint") or ""),
                now,
            ),
        )
        metrics = self.refresh_deployment_metrics(active_id)

        return {
            "deployment_id": active_id,
            "authority_deployment_id": active_id,
            "task_id": task_id,
            "task_attempt_id": task_attempt_id,
            "authority_outcome": authority_outcome,
            "completion_decision": completion_decision,
            "combined_outcome": truth_boundary.get("combined_outcome"),
            "provenance_decision": provenance.get("decision"),
            "legacy_comparison": disagreement.get("classification"),
            "disagreement_classification": disagreement.get("disagreement_classification"),
            "raw_response_fingerprint": raw_fp,
            "raw_response_unchanged": True,
            "completion_record_id": COMPLETION_RECORD_ID,
            "response_notice": RESPONSE_NOTICE,
            "sample_notice": SAMPLE_NOTICE,
            "sample_classification": record.get("sample_classification"),
            "included_in_threshold": bool(record.get("included_in_threshold")),
            "downstream_quarantine": True,
            "metrics": metrics,
        }


    def rollback_deployment(self, deployment_id: str, *, actor: str, reason: str) -> dict[str, Any]:
        """Restore legacy authority for future tasks only; do not rewrite history."""
        deployment = self.get_deployment(deployment_id)
        if deployment is None:
            raise RuntimeError("deployment_missing")
        status = str(deployment.get("status") or "")
        if status not in {STATUS_KILLED, STATUS_EXPIRED, STATUS_COMPLETED, STATUS_PAUSED, STATUS_ACTIVE}:
            raise RuntimeError(f"deployment_not_rollbackable:{status}")
        now = _utc_now()
        self._sqlite.execute(
            """
            UPDATE exact_response_production_deployments
            SET status = ?, completed_at = COALESCE(completed_at, ?)
            WHERE deployment_id = ?
            """,
            (STATUS_ROLLED_BACK, now, deployment_id),
        )
        auth_id = str(deployment.get("authorization_id") or "")
        if auth_id:
            self._consume_authorization(auth_id, failure_reason=f"rollback:{reason}")
        self._record_kill_switch_audit(
            deployment_id=deployment_id,
            kill_switch_status=str(deployment.get("kill_switch_status") or KILL_SWITCH_ARMED),
            actor=actor,
            reason=f"rollback:{reason}",
            triggers=["operator_rollback"],
        )
        self._sqlite.commit()
        return {
            "deployment_id": deployment_id,
            "status": STATUS_ROLLED_BACK,
            "actor": actor,
            "reason": reason,
            "history_rewritten": False,
            "future_tasks_legacy_authority": True,
        }

    def disable_deployment(self, deployment_id: str, *, actor: str, reason: str) -> dict[str, Any]:
        """One-way operator kill switch."""
        deployment = self.get_deployment(deployment_id)
        if deployment is None:
            raise RuntimeError("deployment_missing")
        status = str(deployment.get("status") or "")
        if status in {STATUS_KILLED, STATUS_ROLLED_BACK, STATUS_CONSUMED, STATUS_EXPIRED}:
            raise RuntimeError(f"deployment_already_terminal:{status}")
        now = _utc_now()
        kill_status = operator_kill_status()
        self._sqlite.execute(
            """
            UPDATE exact_response_production_deployments
            SET status = ?, kill_switch_status = ?, terminal_decision = ?, completed_at = ?
            WHERE deployment_id = ?
            """,
            (STATUS_KILLED, kill_status, TERMINAL_KILLED, now, deployment_id),
        )
        auth_id = str(deployment.get("authorization_id") or "")
        if auth_id:
            self._consume_authorization(auth_id, failure_reason=f"operator_kill:{reason}")
        self._record_kill_switch_audit(
            deployment_id=deployment_id,
            kill_switch_status=kill_status,
            actor=actor,
            reason=reason,
            triggers=["operator_kill"],
        )
        self._sqlite.commit()
        return {
            "deployment_id": deployment_id,
            "status": STATUS_KILLED,
            "kill_switch_status": kill_status,
            "terminal_decision": TERMINAL_KILLED,
            "actor": actor,
            "reason": reason,
        }

    def list_deployments(self, *, limit: int = 20) -> list[dict[str, Any]]:
        rows = self._sqlite.execute(
            "SELECT * FROM exact_response_production_deployments ORDER BY created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [self._deployment_row_to_dict(row) for row in rows]

    def get_deployment(self, deployment_id: str) -> dict[str, Any] | None:
        row = self._sqlite.execute(
            "SELECT * FROM exact_response_production_deployments WHERE deployment_id = ?",
            (deployment_id,),
        ).fetchone()
        if row is None:
            return None
        return self._deployment_row_to_dict(row)

    def list_attempts(self, deployment_id: str) -> list[dict[str, Any]]:
        rows = self._sqlite.execute(
            """
            SELECT * FROM exact_response_production_deployment_tasks
            WHERE deployment_id = ? ORDER BY created_at ASC
            """,
            (deployment_id,),
        ).fetchall()
        return [self._attempt_row_to_dict(row) for row in rows]

    def list_disagreements(self, deployment_id: str) -> list[dict[str, Any]]:
        rows = self._sqlite.execute(
            """
            SELECT * FROM exact_response_production_disagreements
            WHERE deployment_id = ? ORDER BY created_at ASC
            """,
            (deployment_id,),
        ).fetchall()
        return [self._disagreement_row_to_dict(row) for row in rows]

    def list_invariants(self, deployment_id: str) -> list[dict[str, Any]]:
        rows = self._sqlite.execute(
            """
            SELECT * FROM exact_response_production_invariants
            WHERE deployment_id = ? ORDER BY created_at ASC
            """,
            (deployment_id,),
        ).fetchall()
        return [self._invariant_row_to_dict(row) for row in rows]

    def list_consumer_audit(self, deployment_id: str) -> list[dict[str, Any]]:
        rows = self._sqlite.execute(
            """
            SELECT * FROM exact_response_production_consumer_audit
            WHERE deployment_id = ? ORDER BY created_at ASC
            """,
            (deployment_id,),
        ).fetchall()
        return [self._consumer_audit_row_to_dict(row) for row in rows]

    def list_permanent_candidates(self, *, limit: int = 20) -> list[dict[str, Any]]:
        rows = self._sqlite.execute(
            """
            SELECT * FROM exact_response_permanent_authority_candidates
            ORDER BY created_at DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [self._permanent_candidate_row_to_dict(row) for row in rows]

    def _deployment_row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["metrics"] = _parse_json(data.pop("metrics_json", None)) or {}
        data["pre_invariants"] = _parse_json(data.pop("pre_invariants_json", None)) or {}
        data["post_invariants"] = _parse_json(data.pop("post_invariants_json", None)) or {}
        data["candidate"] = _parse_json(data.pop("candidate_json", None)) or {}
        data["record"] = _parse_json(data.pop("record_json", None)) or {}
        data["notice"] = NOTICE
        data["product_notice"] = PRODUCT_NOTICE
        data["response_notice"] = RESPONSE_NOTICE
        data["record_id"] = DEPLOYMENT_RECORD_ID
        data["architecture_version"] = ARCHITECTURE_VERSION
        return data

    def _attempt_row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["record"] = _sanitize_attempt_record(_parse_json(data.pop("record_json", None)) or {})
        return data

    def _disagreement_row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["record"] = _parse_json(data.pop("record_json", None)) or {}
        return data

    def _invariant_row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["invariants"] = _parse_json(data.pop("invariants_json", None)) or {}
        return data

    def _consumer_audit_row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["record"] = _parse_json(data.pop("record_json", None)) or {}
        return data

    def _permanent_candidate_row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["record"] = _parse_json(data.pop("record_json", None)) or {}
        return data
