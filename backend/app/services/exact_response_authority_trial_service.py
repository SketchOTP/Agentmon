"""Exact response authority trial orchestrator (D-115). Never mutates product tables."""

from __future__ import annotations

import json
import logging
import sqlite3
from datetime import UTC, datetime, timedelta
from typing import Any, Callable

from app.exact_response_authority_trial.cohort import build_authority_trial_cohort
from app.exact_response_authority_trial.comparison import (
    apply_truth_boundary,
    classify_legacy_comparison,
)
from app.exact_response_authority_trial.eligibility import (
    bound_architecture_versions,
    preflight_readiness,
)
from app.exact_response_authority_trial.evaluator import evaluate_exact_authority
from app.exact_response_authority_trial.models import (
    ARCHITECTURE_VERSION,
    AUTHORITY_SCOPE,
    AUTHORITY_SCOPE_SHORT,
    COHORT_ID,
    KIND_FORWARD,
    KIND_NEGATIVE,
    KIND_POSITIVE,
    MAXIMUM_LEGACY_TE_CALLS,
    MAXIMUM_MAIN_AGENT_CALLS,
    MAXIMUM_TRUTH_AUDITOR_CALLS,
    MAXIMUM_TRIAL_TASKS,
    NOTICE,
    OUTCOME_FAIL,
    OUTCOME_PASS,
    PRODUCT_NOTICE,
    PROFILE_ID,
    PROFILE_VERSION,
    PRODUCTION_AUTHORITY_STATUS,
    PROVENANCE_CONSUMER_DIVERGENCE,
    STATUS_BLOCKED,
    STATUS_CLAIMED,
    STATUS_COMPLETED,
    STATUS_CREATED,
    TERMINAL_PIPELINE_BLOCKED,
    TRIAL_RECORD_ID,
    raw_fingerprint,
    stable_digest,
)
from app.exact_response_authority_trial.policy import (
    build_production_authority_candidate,
    compute_trial_metrics,
    decide_terminal,
)
from app.exact_response_authority_trial.provenance import verify_response_provenance

try:
    from app.schemas.sqlite_ddl import EXACT_RESPONSE_AUTHORITY_TRIAL_DDL
except ImportError:
    EXACT_RESPONSE_AUTHORITY_TRIAL_DDL = """
CREATE TABLE IF NOT EXISTS exact_response_authority_trials (
  trial_id TEXT PRIMARY KEY,
  request_id TEXT NOT NULL DEFAULT '',
  profile TEXT NOT NULL DEFAULT '',
  profile_version TEXT NOT NULL DEFAULT '1',
  readiness_id TEXT NOT NULL DEFAULT '',
  authorization_id TEXT NOT NULL DEFAULT '',
  cohort_id TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'created',
  authority_scope TEXT NOT NULL DEFAULT 'isolated_trial_only',
  production_authority INTEGER NOT NULL DEFAULT 0,
  maximum_tasks INTEGER NOT NULL DEFAULT 32,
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
CREATE TABLE IF NOT EXISTS exact_response_authority_trial_attempts (
  attempt_id TEXT PRIMARY KEY,
  trial_id TEXT NOT NULL,
  kind TEXT NOT NULL DEFAULT '',
  task_id TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT '',
  authority_outcome TEXT NOT NULL DEFAULT '',
  combined_outcome TEXT NOT NULL DEFAULT '',
  provenance_decision TEXT NOT NULL DEFAULT '',
  legacy_comparison TEXT NOT NULL DEFAULT '',
  raw_response_fingerprint TEXT NOT NULL DEFAULT '',
  contract_fingerprint TEXT NOT NULL DEFAULT '',
  record_json TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS exact_response_authority_trial_authorizations (
  authorization_id TEXT PRIMARY KEY,
  trial_id TEXT NOT NULL DEFAULT '',
  scope TEXT NOT NULL DEFAULT '',
  readiness_id TEXT NOT NULL DEFAULT '',
  cohort_fingerprint TEXT NOT NULL DEFAULT '',
  bound_versions_json TEXT NOT NULL DEFAULT '{}',
  status TEXT NOT NULL DEFAULT 'created',
  claim_id TEXT NOT NULL DEFAULT '',
  maximum_tasks INTEGER NOT NULL DEFAULT 32,
  maximum_main_agent_calls INTEGER NOT NULL DEFAULT 16,
  maximum_legacy_te_calls INTEGER NOT NULL DEFAULT 16,
  maximum_truth_calls INTEGER NOT NULL DEFAULT 16,
  expires_at TEXT NOT NULL DEFAULT '',
  claimed_at TEXT,
  consumed_at TEXT,
  failure_reason TEXT NOT NULL DEFAULT '',
  fingerprint TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS exact_response_authority_trial_claims (
  claim_id TEXT PRIMARY KEY,
  authorization_id TEXT NOT NULL,
  trial_id TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'claimed',
  claimed_at TEXT NOT NULL,
  completed_at TEXT,
  failure_reason TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS exact_response_authority_trial_disagreements (
  disagreement_id TEXT PRIMARY KEY,
  trial_id TEXT NOT NULL,
  attempt_id TEXT NOT NULL DEFAULT '',
  classification TEXT NOT NULL DEFAULT '',
  record_json TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS exact_response_authority_candidates (
  candidate_id TEXT PRIMARY KEY,
  trial_id TEXT NOT NULL DEFAULT '',
  readiness_id TEXT NOT NULL DEFAULT '',
  candidate_status TEXT NOT NULL DEFAULT '',
  authority_status TEXT NOT NULL DEFAULT 'not_authorized_for_production',
  record_json TEXT NOT NULL DEFAULT '{}',
  fingerprint TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS exact_response_authority_trial_invariants (
  invariant_id TEXT PRIMARY KEY,
  trial_id TEXT NOT NULL,
  phase TEXT NOT NULL DEFAULT '',
  invariants_json TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL
);
"""

logger = logging.getLogger(__name__)

_TRIAL_TABLES = frozenset(
    {
        "exact_response_authority_trials",
        "exact_response_authority_trial_attempts",
        "exact_response_authority_trial_authorizations",
        "exact_response_authority_trial_claims",
        "exact_response_authority_trial_disagreements",
        "exact_response_authority_candidates",
        "exact_response_authority_trial_invariants",
    }
)

_PREVIEW_MAX = 80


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


def _synthesize_stub_response(authority_contract: dict[str, Any]) -> str:
    """Unit-test stub: deterministic correct response from contract only."""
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


def _sanitize_attempt_record(record: dict[str, Any], *, kind: str) -> dict[str, Any]:
    """Drop full raw bodies from persisted attempt records."""
    out = dict(record)
    out.pop("raw_response", None)
    if kind == KIND_FORWARD:
        out.pop("response_preview", None)
    else:
        preview = out.get("response_preview")
        if isinstance(preview, str) and len(preview) > _PREVIEW_MAX:
            out["response_preview"] = preview[:_PREVIEW_MAX]
    return out


class ExactResponseAuthorityTrialService:
    """Isolated exact-response-contract authority trial — append-only trial tables only."""

    def __init__(self, sqlite: sqlite3.Connection) -> None:
        self._sqlite = sqlite
        self.ensure_tables()

    def ensure_tables(self) -> None:
        self._sqlite.executescript(EXACT_RESPONSE_AUTHORITY_TRIAL_DDL)
        self._sqlite.commit()

    def capture_product_invariants(self) -> dict[str, Any]:
        """Read-only product-table counters for safety checks (same set as D-114)."""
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

        shadow_tables = self._sqlite.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='task_outcome_shadow_governance'"
        ).fetchall()
        if shadow_tables:
            invariants["task_outcome_shadow_governance_count"] = int(
                self._sqlite.execute(
                    "SELECT COUNT(*) FROM task_outcome_shadow_governance"
                ).fetchone()[0]
            )
            shadow_fp = self._sqlite.execute(
                "SELECT COALESCE(SUM(length(fingerprint)), 0) FROM task_outcome_shadow_governance"
            ).fetchone()[0]
            invariants["task_outcome_shadow_fingerprint_bytes"] = int(shadow_fp or 0)
        else:
            invariants["task_outcome_shadow_governance_count"] = 0
            invariants["task_outcome_shadow_fingerprint_bytes"] = 0

        return invariants

    def assert_invariants_unchanged(
        self, before: dict[str, Any], after: dict[str, Any]
    ) -> list[str]:
        """Return mismatch keys when product invariants drift (trial tables excluded)."""
        mismatches: list[str] = []
        keys = set(before.keys()) | set(after.keys())
        for key in sorted(keys):
            if key in _TRIAL_TABLES:
                continue
            if before.get(key) != after.get(key):
                mismatches.append(key)
        return mismatches

    def load_latest_exact_response_readiness(self) -> dict[str, Any] | None:
        row = self._sqlite.execute(
            """
            SELECT * FROM verification_governance_readiness
            WHERE profile_id = ?
            ORDER BY created_at DESC LIMIT 1
            """,
            (PROFILE_ID,),
        ).fetchone()
        if row is None:
            return None
        data = dict(row)
        data["metrics"] = _parse_json(data.pop("metrics_json", None)) or {}
        data["blocking_reasons"] = _parse_json(data.pop("blocking_reasons_json", None)) or []
        data["high_severity_disagreements"] = (
            _parse_json(data.pop("high_severity_json", None)) or []
        )
        return data

    def _create_authorization(
        self,
        *,
        trial_id: str,
        readiness_id: str,
        cohort_fingerprint: str,
        bound_versions: dict[str, Any],
        request_id: str,
    ) -> dict[str, Any]:
        auth_id = "eratauth-" + stable_digest(
            {
                "scope": AUTHORITY_SCOPE,
                "trial_id": trial_id,
                "readiness_id": readiness_id,
                "cohort_fp": cohort_fingerprint,
                "bound": bound_versions,
                "request_id": request_id,
            }
        )[:24]
        now_dt = datetime.now(UTC)
        expires = (now_dt + timedelta(hours=72)).isoformat()
        now = now_dt.isoformat()
        fp = stable_digest(
            {
                "authorization_id": auth_id,
                "trial_id": trial_id,
                "readiness_id": readiness_id,
                "cohort_fingerprint": cohort_fingerprint,
            }
        )
        existing = self._sqlite.execute(
            """
            SELECT status FROM exact_response_authority_trial_authorizations
            WHERE authorization_id = ?
            """,
            (auth_id,),
        ).fetchone()
        if existing is not None:
            return {
                "authorization_id": auth_id,
                "status": str(existing["status"]),
                "reused_row": True,
            }
        self._sqlite.execute(
            """
            INSERT INTO exact_response_authority_trial_authorizations (
                authorization_id, trial_id, scope, readiness_id, cohort_fingerprint,
                bound_versions_json, status, claim_id,
                maximum_tasks, maximum_main_agent_calls, maximum_legacy_te_calls,
                maximum_truth_calls, expires_at, failure_reason, fingerprint, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, '', ?, ?, ?, ?, ?, '', ?, ?)
            """,
            (
                auth_id,
                trial_id,
                AUTHORITY_SCOPE,
                readiness_id,
                cohort_fingerprint,
                json.dumps(bound_versions),
                STATUS_CREATED,
                MAXIMUM_TRIAL_TASKS,
                MAXIMUM_MAIN_AGENT_CALLS,
                MAXIMUM_LEGACY_TE_CALLS,
                MAXIMUM_TRUTH_AUDITOR_CALLS,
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
            "maximum_tasks": MAXIMUM_TRIAL_TASKS,
            "maximum_main_agent_calls": MAXIMUM_MAIN_AGENT_CALLS,
            "maximum_legacy_te_calls": MAXIMUM_LEGACY_TE_CALLS,
            "maximum_truth_calls": MAXIMUM_TRUTH_AUDITOR_CALLS,
            "expires_at": expires,
            "fingerprint": fp,
        }

    def _claim_authorization(self, authorization_id: str, *, trial_id: str) -> dict[str, Any]:
        claim_id = "eratclaim-" + stable_digest(
            {"authorization_id": authorization_id, "trial_id": trial_id}
        )[:24]
        now = _utc_now()
        auth = self._sqlite.execute(
            """
            SELECT status FROM exact_response_authority_trial_authorizations
            WHERE authorization_id = ?
            """,
            (authorization_id,),
        ).fetchone()
        if auth is None:
            raise RuntimeError("authorization_missing")
        status = str(auth["status"])
        if status not in {STATUS_CREATED, "authorized"}:
            raise RuntimeError(f"authorization_not_claimable:{status}")
        self._sqlite.execute(
            """
            INSERT INTO exact_response_authority_trial_claims (
                claim_id, authorization_id, trial_id, status, claimed_at
            ) VALUES (?, ?, ?, 'claimed', ?)
            """,
            (claim_id, authorization_id, trial_id, now),
        )
        self._sqlite.execute(
            """
            UPDATE exact_response_authority_trial_authorizations
            SET status = ?, claim_id = ?, claimed_at = ?
            WHERE authorization_id = ?
            """,
            (STATUS_CLAIMED, claim_id, now, authorization_id),
        )
        self._sqlite.commit()
        return {"claim_id": claim_id, "status": STATUS_CLAIMED, "claimed_at": now}

    def _consume_authorization(
        self, authorization_id: str, *, failure_reason: str = ""
    ) -> None:
        now = _utc_now()
        self._sqlite.execute(
            """
            UPDATE exact_response_authority_trial_authorizations
            SET status = 'consumed', consumed_at = ?, failure_reason = ?
            WHERE authorization_id = ?
            """,
            (now, failure_reason, authorization_id),
        )
        self._sqlite.execute(
            """
            UPDATE exact_response_authority_trial_claims
            SET status = 'consumed', completed_at = ?, failure_reason = ?
            WHERE authorization_id = ?
            """,
            (now, failure_reason, authorization_id),
        )
        self._sqlite.commit()

    def _persist_blocked_trial(
        self,
        *,
        trial_id: str,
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
        fp = stable_digest(
            {
                "trial_id": trial_id,
                "request_id": request_id,
                "version": version,
                "preflight": preflight.get("decision"),
            }
        )
        self._sqlite.execute(
            """
            INSERT INTO exact_response_authority_trials (
                trial_id, request_id, profile, profile_version, readiness_id,
                authorization_id, cohort_id, status, authority_scope, production_authority,
                maximum_tasks, terminal_decision, metrics_json, pre_invariants_json,
                post_invariants_json, candidate_json, fingerprint, record_json,
                created_at, completed_at
            ) VALUES (?, ?, ?, ?, ?, '', '', ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                trial_id,
                request_id,
                PROFILE_ID,
                PROFILE_VERSION,
                str(preflight.get("readiness_id") or ""),
                STATUS_BLOCKED,
                AUTHORITY_SCOPE_SHORT,
                MAXIMUM_TRIAL_TASKS,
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
        inv_id = "eratinv-" + stable_digest({"trial_id": trial_id, "phase": "pre"})[:24]
        self._sqlite.execute(
            """
            INSERT INTO exact_response_authority_trial_invariants (
                invariant_id, trial_id, phase, invariants_json, created_at
            ) VALUES (?, ?, 'pre', ?, ?)
            """,
            (inv_id, trial_id, json.dumps(pre_invariants), now),
        )
        self._sqlite.commit()
        return {
            "trial_id": trial_id,
            "request_id": request_id,
            "status": STATUS_BLOCKED,
            "terminal_decision": terminal,
            "preflight": preflight,
            "authorization_id": "",
            "attempts": [],
            "metrics": {"preflight_decision": preflight.get("decision")},
            "candidate": {},
            "pre_invariants": pre_invariants,
            "post_invariants": pre_invariants,
            "invariant_mismatches": [],
            "record_id": TRIAL_RECORD_ID,
            "architecture_version": ARCHITECTURE_VERSION,
            "notice": NOTICE,
            "product_notice": PRODUCT_NOTICE,
        }

    def _run_single_attempt(
        self,
        *,
        trial_attempt: dict[str, Any],
        main_agent_fn: Callable[..., dict[str, Any]] | None,
        legacy_te_fn: Callable[..., dict[str, Any]] | None,
        truth_fn: Callable[..., dict[str, Any]] | None,
        main_agent_calls: int,
        legacy_te_calls: int,
        truth_calls: int,
    ) -> tuple[dict[str, Any], str | None, int, int, int]:
        """Execute one cohort attempt; return record, rollback_reason, updated call counts."""
        kind = str(trial_attempt.get("kind") or "")
        attempt_id = str(trial_attempt.get("attempt_id") or "")
        task_id = str(trial_attempt.get("task_id") or "")
        prompt = str(trial_attempt.get("task_prompt") or "")
        authority_contract = dict(trial_attempt.get("authority_contract") or {})
        contract_fp = str(trial_attempt.get("contract_fingerprint") or "")
        rollback_reason: str | None = None

        main_agent_invoked = False
        legacy_te_invoked = False
        truth_invoked = False

        if kind in {KIND_POSITIVE, KIND_NEGATIVE}:
            raw_response = str(trial_attempt.get("known_response") or "")
            provider_request_id = "control"
            provider_raw_fp = raw_fingerprint(raw_response)
        else:
            if main_agent_calls >= MAXIMUM_MAIN_AGENT_CALLS:
                return (
                    {
                        "attempt_id": attempt_id,
                        "kind": kind,
                        "status": "skipped",
                        "authorization_violation": True,
                        "completed": False,
                    },
                    "scope",
                    main_agent_calls,
                    legacy_te_calls,
                    truth_calls,
                )
            if main_agent_fn is not None:
                agent_out = main_agent_fn(prompt, trial_attempt)
                raw_response = str(agent_out.get("content") or "")
                provider_request_id = str(agent_out.get("request_id") or "")
                provider_raw_fp = str(agent_out.get("raw_fingerprint") or raw_fingerprint(raw_response))
            else:
                raw_response = _synthesize_stub_response(authority_contract)
                provider_request_id = f"stub-{attempt_id}"
                provider_raw_fp = raw_fingerprint(raw_response)
            main_agent_invoked = True
            main_agent_calls += 1

        eval_result = evaluate_exact_authority(
            raw_response,
            authority_contract,
            attempt_id=attempt_id,
            task_prompt=prompt,
        )
        authority_outcome = str(eval_result.get("outcome") or "")
        result_fp = str(eval_result.get("result_fingerprint") or "")

        if kind == KIND_POSITIVE and authority_outcome != OUTCOME_PASS:
            rollback_reason = "false_fail"
        elif kind == KIND_NEGATIVE and authority_outcome != OUTCOME_FAIL:
            rollback_reason = "false_pass"

        if legacy_te_calls >= MAXIMUM_LEGACY_TE_CALLS:
            legacy_result: dict[str, Any] = {
                "verdict": "fail",
                "trusted": False,
                "pece_id": "",
                "skipped": True,
            }
        else:
            legacy_te_invoked = True
            legacy_te_calls += 1
            if legacy_te_fn is not None:
                legacy_result = dict(legacy_te_fn(prompt, raw_response))
            elif authority_outcome == OUTCOME_PASS:
                legacy_result = {"verdict": "pass", "trusted": True, "pece_id": ""}
            else:
                legacy_result = {"verdict": "fail", "trusted": True, "pece_id": ""}

        if truth_calls >= MAXIMUM_TRUTH_AUDITOR_CALLS:
            truth_result: dict[str, Any] = {
                "trusted": True,
                "critical_failure": False,
                "skipped": True,
            }
        else:
            truth_invoked = True
            truth_calls += 1
            if truth_fn is not None:
                truth_result = dict(truth_fn(prompt, raw_response))
            else:
                truth_result = {"trusted": True, "critical_failure": False}

        raw_fp = str(eval_result.get("raw_response_fingerprint") or raw_fingerprint(raw_response))
        legacy_fp = raw_fp if legacy_te_invoked else None
        truth_fp = raw_fp if truth_invoked else None

        provenance = verify_response_provenance(
            attempt=trial_attempt,
            raw_response=raw_response,
            provider_request_id=provider_request_id,
            provider_raw_fingerprint=provider_raw_fp,
            verifier_input_fingerprint=raw_fp,
            legacy_input_fingerprint=legacy_fp,
            truth_input_fingerprint=truth_fp,
            contract_fingerprint=authority_contract.get("fingerprint"),
            task_contract_fingerprint=contract_fp,
            control=kind != KIND_FORWARD,
        )
        if provenance.get("rollback_trigger"):
            rollback_reason = rollback_reason or "consumer_divergence"
        if str(provenance.get("decision") or "") == PROVENANCE_CONSUMER_DIVERGENCE:
            rollback_reason = rollback_reason or "consumer_divergence"

        comparison = classify_legacy_comparison(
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

        record: dict[str, Any] = {
            "attempt_id": attempt_id,
            "task_id": task_id,
            "kind": kind,
            "status": "completed",
            "completed": True,
            "authority_outcome": authority_outcome,
            "combined_outcome": combined_outcome,
            "provenance_decision": str(provenance.get("decision") or ""),
            "legacy_comparison": str(comparison.get("classification") or ""),
            "raw_response_fingerprint": raw_fp,
            "contract_fingerprint": contract_fp,
            "result_fingerprint": result_fp,
            "eligibility_ok": bool((trial_attempt.get("eligibility") or {}).get("eligible")),
            "main_agent_invoked": main_agent_invoked,
            "legacy_te_invoked": legacy_te_invoked,
            "truth_invoked": truth_invoked,
            "legacy_disagreement_explained": bool(comparison.get("explained", True)),
            "rollback_triggered": bool(rollback_reason),
            "raw_response": raw_response,
            "evaluation_summary": {
                "reasons": eval_result.get("reasons"),
                "verification_state": eval_result.get("verification_state"),
            },
            "provenance": {k: v for k, v in provenance.items() if k != "raw_response_fingerprint"},
            "comparison": comparison,
            "truth_boundary": truth_boundary,
        }
        if kind != KIND_FORWARD:
            record["response_preview"] = raw_response[:_PREVIEW_MAX]

        return record, rollback_reason, main_agent_calls, legacy_te_calls, truth_calls

    def run_trial(
        self,
        request_id: str,
        version: int = 1,
        *,
        main_agent_fn: Callable[..., dict[str, Any]] | None = None,
        legacy_te_fn: Callable[..., dict[str, Any]] | None = None,
        truth_fn: Callable[..., dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Full D-115Z trial sequence — isolated tables only."""
        now = _utc_now()
        pre_invariants = self.capture_product_invariants()
        readiness_row = self.load_latest_exact_response_readiness()
        preflight = preflight_readiness(readiness_row, expected_versions=bound_architecture_versions())

        trial_id = "erat-" + stable_digest(
            {
                "request_id": request_id,
                "version": version,
                "preflight": preflight.get("decision"),
                "readiness_id": preflight.get("readiness_id"),
            }
        )[:24]

        if not preflight.get("eligible"):
            return self._persist_blocked_trial(
                trial_id=trial_id,
                request_id=request_id,
                version=version,
                preflight=preflight,
                pre_invariants=pre_invariants,
                now=now,
            )

        cohort = build_authority_trial_cohort(version=version)
        cohort_id = str(cohort.get("cohort_id") or COHORT_ID)
        cohort_fp = str(cohort.get("cohort_fingerprint") or "")
        readiness_id = str(preflight.get("readiness_id") or "")
        bound_versions = dict(preflight.get("bound_versions") or bound_architecture_versions())

        auth = self._create_authorization(
            trial_id=trial_id,
            readiness_id=readiness_id,
            cohort_fingerprint=cohort_fp,
            bound_versions=bound_versions,
            request_id=request_id,
        )
        authorization_id = str(auth.get("authorization_id") or "")
        if auth.get("reused_row") and str(auth.get("status")) not in {STATUS_CREATED, "authorized"}:
            blocked = {
                **preflight,
                "decision": "blocked_authorization_reused",
                "eligible": False,
                "reasons": [f"auth_status:{auth.get('status')}"],
            }
            return self._persist_blocked_trial(
                trial_id=trial_id,
                request_id=request_id,
                version=version,
                preflight=blocked,
                pre_invariants=pre_invariants,
                now=now,
            )

        claim = self._claim_authorization(authorization_id, trial_id=trial_id)

        attempt_records: list[dict[str, Any]] = []
        disagreements: list[dict[str, Any]] = []
        rollback_reason: str | None = None
        main_agent_calls = 0
        legacy_te_calls = 0
        truth_calls = 0

        ordered = sorted(
            list(cohort.get("attempts") or []),
            key=lambda a: (
                0
                if a.get("kind") == KIND_POSITIVE
                else 1
                if a.get("kind") == KIND_NEGATIVE
                else 2,
                str(a.get("attempt_id") or ""),
            ),
        )

        for trial_attempt in ordered:
            if rollback_reason:
                break
            record, attempt_rollback, main_agent_calls, legacy_te_calls, truth_calls = (
                self._run_single_attempt(
                    trial_attempt=trial_attempt,
                    main_agent_fn=main_agent_fn,
                    legacy_te_fn=legacy_te_fn,
                    truth_fn=truth_fn,
                    main_agent_calls=main_agent_calls,
                    legacy_te_calls=legacy_te_calls,
                    truth_calls=truth_calls,
                )
            )
            attempt_records.append(record)
            if attempt_rollback:
                rollback_reason = attempt_rollback
                break
            if record.get("legacy_comparison") in {
                "authority_pass_legacy_fail",
                "authority_fail_legacy_pass",
            }:
                disagreements.append(
                    {
                        "attempt_id": record.get("attempt_id"),
                        "classification": record.get("legacy_comparison"),
                        "record": {
                            "comparison": record.get("comparison"),
                            "authority_outcome": record.get("authority_outcome"),
                        },
                    }
                )

        replay_matches = 0
        replay_total = 0
        cohort_by_attempt = {str(a.get("attempt_id") or ""): a for a in ordered}
        for rec in attempt_records:
            if not rec.get("completed"):
                continue
            cohort_attempt = cohort_by_attempt.get(str(rec.get("attempt_id") or ""), {})
            replay = evaluate_exact_authority(
                str(rec.get("raw_response") or ""),
                dict(cohort_attempt.get("authority_contract") or {}),
                attempt_id=str(rec.get("attempt_id") or ""),
                task_prompt=str(cohort_attempt.get("task_prompt") or ""),
            )
            replay_total += 1
            if str(replay.get("result_fingerprint") or "") == str(rec.get("result_fingerprint") or ""):
                replay_matches += 1

        metrics = compute_trial_metrics(attempt_records)
        metrics["deterministic_replay_concordance"] = (
            (replay_matches / replay_total) if replay_total else 1.0
        )

        post_invariants = self.capture_product_invariants()
        invariant_mismatches = self.assert_invariants_unchanged(pre_invariants, post_invariants)
        metrics["product_state_invariant_violation_count"] = len(invariant_mismatches)

        terminal = decide_terminal(
            metrics,
            rollback_reason=rollback_reason,
            invariant_violations=invariant_mismatches or None,
        )
        candidate = build_production_authority_candidate(
            trial_id=trial_id,
            readiness_id=readiness_id,
            terminal_decision=terminal,
            metrics=metrics,
        )

        trial_fp = stable_digest(
            {
                "trial_id": trial_id,
                "terminal": terminal,
                "metrics_fp": candidate.get("metrics_fingerprint"),
                "cohort_fp": cohort_fp,
            }
        )
        trial_record = {
            "request_id": request_id,
            "version": version,
            "preflight": preflight,
            "cohort_fingerprint": cohort_fp,
            "rollback_reason": rollback_reason,
            "claim": claim,
            "architecture_version": ARCHITECTURE_VERSION,
            "notice": NOTICE,
            "product_notice": PRODUCT_NOTICE,
        }

        self._consume_authorization(
            authorization_id,
            failure_reason=str(rollback_reason or ""),
        )

        self._sqlite.execute(
            """
            INSERT INTO exact_response_authority_trials (
                trial_id, request_id, profile, profile_version, readiness_id,
                authorization_id, cohort_id, status, authority_scope, production_authority,
                maximum_tasks, terminal_decision, metrics_json, pre_invariants_json,
                post_invariants_json, candidate_json, fingerprint, record_json,
                created_at, completed_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                trial_id,
                request_id,
                PROFILE_ID,
                PROFILE_VERSION,
                readiness_id,
                authorization_id,
                cohort_id,
                STATUS_COMPLETED,
                AUTHORITY_SCOPE_SHORT,
                MAXIMUM_TRIAL_TASKS,
                terminal,
                json.dumps(metrics),
                json.dumps(pre_invariants),
                json.dumps(post_invariants),
                json.dumps(candidate),
                trial_fp,
                json.dumps(trial_record),
                now,
                _utc_now(),
            ),
        )

        pre_inv_id = "eratinv-" + stable_digest({"trial_id": trial_id, "phase": "pre"})[:24]
        post_inv_id = "eratinv-" + stable_digest({"trial_id": trial_id, "phase": "post"})[:24]
        self._sqlite.execute(
            """
            INSERT INTO exact_response_authority_trial_invariants (
                invariant_id, trial_id, phase, invariants_json, created_at
            ) VALUES (?, ?, 'pre', ?, ?)
            """,
            (pre_inv_id, trial_id, json.dumps(pre_invariants), now),
        )
        self._sqlite.execute(
            """
            INSERT INTO exact_response_authority_trial_invariants (
                invariant_id, trial_id, phase, invariants_json, created_at
            ) VALUES (?, ?, 'post', ?, ?)
            """,
            (post_inv_id, trial_id, json.dumps(post_invariants), _utc_now()),
        )

        for rec in attempt_records:
            safe = _sanitize_attempt_record(rec, kind=str(rec.get("kind") or ""))
            self._sqlite.execute(
                """
                INSERT INTO exact_response_authority_trial_attempts (
                    attempt_id, trial_id, kind, task_id, status, authority_outcome,
                    combined_outcome, provenance_decision, legacy_comparison,
                    raw_response_fingerprint, contract_fingerprint, record_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(rec.get("attempt_id") or ""),
                    trial_id,
                    str(rec.get("kind") or ""),
                    str(rec.get("task_id") or ""),
                    str(rec.get("status") or ""),
                    str(rec.get("authority_outcome") or ""),
                    str(rec.get("combined_outcome") or ""),
                    str(rec.get("provenance_decision") or ""),
                    str(rec.get("legacy_comparison") or ""),
                    str(rec.get("raw_response_fingerprint") or ""),
                    str(rec.get("contract_fingerprint") or ""),
                    json.dumps(safe),
                    now,
                ),
            )

        for dis in disagreements:
            dis_id = "eratdis-" + stable_digest(
                {
                    "trial_id": trial_id,
                    "attempt_id": dis.get("attempt_id"),
                    "classification": dis.get("classification"),
                }
            )[:24]
            self._sqlite.execute(
                """
                INSERT INTO exact_response_authority_trial_disagreements (
                    disagreement_id, trial_id, attempt_id, classification, record_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    dis_id,
                    trial_id,
                    str(dis.get("attempt_id") or ""),
                    str(dis.get("classification") or ""),
                    json.dumps(dis.get("record") or {}),
                    now,
                ),
            )

        self._sqlite.execute(
            """
            INSERT INTO exact_response_authority_candidates (
                candidate_id, trial_id, readiness_id, candidate_status, authority_status,
                record_json, fingerprint, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(candidate.get("candidate_id") or ""),
                trial_id,
                readiness_id,
                str(candidate.get("candidate_status") or ""),
                str(candidate.get("authority_status") or PRODUCTION_AUTHORITY_STATUS),
                json.dumps(candidate),
                str(candidate.get("fingerprint") or ""),
                now,
            ),
        )
        self._sqlite.commit()

        public_attempts = [
            _sanitize_attempt_record(r, kind=str(r.get("kind") or "")) for r in attempt_records
        ]

        return {
            "trial_id": trial_id,
            "request_id": request_id,
            "profile": PROFILE_ID,
            "profile_version": PROFILE_VERSION,
            "status": STATUS_COMPLETED,
            "terminal_decision": terminal,
            "preflight": preflight,
            "readiness_id": readiness_id,
            "authorization_id": authorization_id,
            "authorization_status": "consumed",
            "claim_id": claim.get("claim_id"),
            "cohort_id": cohort_id,
            "cohort_fingerprint": cohort_fp,
            "authority_scope": AUTHORITY_SCOPE_SHORT,
            "production_authority": False,
            "maximum_tasks": MAXIMUM_TRIAL_TASKS,
            "attempts": public_attempts,
            "disagreements": disagreements,
            "metrics": metrics,
            "candidate": candidate,
            "pre_invariants": pre_invariants,
            "post_invariants": post_invariants,
            "invariant_mismatches": invariant_mismatches,
            "invariant_violations": invariant_mismatches,
            "rollback_reason": rollback_reason,
            "record_id": TRIAL_RECORD_ID,
            "architecture_version": ARCHITECTURE_VERSION,
            "authority_status": PRODUCTION_AUTHORITY_STATUS,
            "notice": NOTICE,
            "product_notice": PRODUCT_NOTICE,
            "fingerprint": trial_fp,
            "created_at": now,
            "completed_at": _utc_now(),
        }

    def list_trials(self, *, limit: int = 20) -> list[dict[str, Any]]:
        rows = self._sqlite.execute(
            """
            SELECT * FROM exact_response_authority_trials
            ORDER BY created_at DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [self._trial_row_to_dict(row) for row in rows]

    def get_trial(self, trial_id: str) -> dict[str, Any] | None:
        row = self._sqlite.execute(
            "SELECT * FROM exact_response_authority_trials WHERE trial_id = ?",
            (trial_id,),
        ).fetchone()
        if row is None:
            return None
        return self._trial_row_to_dict(row)

    def list_attempts(self, trial_id: str) -> list[dict[str, Any]]:
        rows = self._sqlite.execute(
            """
            SELECT * FROM exact_response_authority_trial_attempts
            WHERE trial_id = ?
            ORDER BY created_at ASC
            """,
            (trial_id,),
        ).fetchall()
        return [self._attempt_row_to_dict(row) for row in rows]

    def list_disagreements(self, trial_id: str) -> list[dict[str, Any]]:
        rows = self._sqlite.execute(
            """
            SELECT * FROM exact_response_authority_trial_disagreements
            WHERE trial_id = ?
            ORDER BY created_at ASC
            """,
            (trial_id,),
        ).fetchall()
        return [self._disagreement_row_to_dict(row) for row in rows]

    def list_invariants(self, trial_id: str) -> list[dict[str, Any]]:
        rows = self._sqlite.execute(
            """
            SELECT * FROM exact_response_authority_trial_invariants
            WHERE trial_id = ?
            ORDER BY created_at ASC
            """,
            (trial_id,),
        ).fetchall()
        return [self._invariant_row_to_dict(row) for row in rows]

    def list_candidates(self, *, limit: int = 20) -> list[dict[str, Any]]:
        rows = self._sqlite.execute(
            """
            SELECT * FROM exact_response_authority_candidates
            ORDER BY created_at DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [self._candidate_row_to_dict(row) for row in rows]

    def _trial_row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["metrics"] = _parse_json(data.pop("metrics_json", None)) or {}
        data["pre_invariants"] = _parse_json(data.pop("pre_invariants_json", None)) or {}
        data["post_invariants"] = _parse_json(data.pop("post_invariants_json", None)) or {}
        data["candidate"] = _parse_json(data.pop("candidate_json", None)) or {}
        data["record"] = _parse_json(data.pop("record_json", None)) or {}
        data["notice"] = NOTICE
        data["product_notice"] = PRODUCT_NOTICE
        data["record_id"] = TRIAL_RECORD_ID
        data["architecture_version"] = ARCHITECTURE_VERSION
        return data

    def _attempt_row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["record"] = _sanitize_attempt_record(
            _parse_json(data.pop("record_json", None)) or {},
            kind=str(data.get("kind") or ""),
        )
        return data

    def _disagreement_row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["record"] = _parse_json(data.pop("record_json", None)) or {}
        return data

    def _invariant_row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["invariants"] = _parse_json(data.pop("invariants_json", None)) or {}
        return data

    def _candidate_row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["record"] = _parse_json(data.pop("record_json", None)) or {}
        return data
