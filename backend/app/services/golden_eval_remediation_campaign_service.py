"""Golden Eval remediation campaign orchestration (D-093)."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import sqlite3
import threading
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

from app.config import AppConfig
from app.golden_eval.suites import (
    NON_AUTHORITATIVE_RUN_AUTHORITIES,
    get_suite,
    suite_identity_fingerprint,
)
from app.remediation.policy import (
    DEFAULT_REMEDIATION_POLICY,
    REMEDIATION_ELIGIBLE_DOMAINS,
    SCHEMA_VERSION,
    AdaptiveRemediationPolicy,
    RemediationCampaignPolicy,
)
from app.services.main_agent_prompt_contract_audit_service import (
    MainAgentPromptContractAuditService,
    audit_prompt_components,
)
from app.services.main_agent_response_contract_service import (
    ResponseContractValidationError,
    compile_main_agent_response_contract,
)
from app.services.agent_loop_service import MainAgentPromptContractError
from app.services.golden_eval_adaptive_campaign import (
    classify_terminal_outcome,
    compute_wave_category_progress,
    dump_json,
    wave_policy_for,
)
from app.services.remediation_behavior_metrics_service import (
    build_behavior_delta,
    build_behavior_metrics,
)
from app.remediation.taxonomy import get_category
from app.services.golden_eval_competency_gap_service import GoldenEvalCompetencyGapService
from app.services.golden_eval_execution_service import GoldenEvalExecutionService
from app.services.golden_eval_remediation_task_service import GoldenEvalRemediationTaskService
from app.services.evolution_evaluation_confidence_gate_service import (
    validate_evaluation_confidence,
)

logger = logging.getLogger(__name__)

GOVERNANCE_ACTOR = "golden_eval_remediation_governance"
_PASS_VERDICTS = frozenset({"excellent", "pass"})
_TRUSTED_DECISIONS = frozenset({"trusted", "watch"})
_UNTRUSTED_DECISIONS = frozenset(
    {
        "untrusted",
        "missing_evidence",
        "legacy_missing",
        "invalid_structured_output",
        "failed_schema_validation",
        "failed_calibration",
        "insufficient_reliability",
        "inconsistent_linkage",
        "limited",
    }
)

_EXECUTION_LOCK = threading.Lock()

BattleExecutor = Callable[
    [str, str, str, dict[str, Any]],
    Awaitable[dict[str, Any]] | dict[str, Any],
]


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _stable_digest(payload: object) -> str:
    encoded = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


def deterministic_campaign_id(
    *,
    agent_id: str,
    source_run_id: str,
    policy_version: str,
    campaign_request_id: str,
) -> str:
    return "grc-" + _stable_digest(
        {
            "agent_id": agent_id,
            "source_run_id": source_run_id,
            "policy_version": policy_version,
            "campaign_request_id": campaign_request_id,
        }
    )[:32]


def _parse_json(raw: str | None, default: Any) -> Any:
    if not raw:
        return default
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return default


def _row_get(row: sqlite3.Row, key: str, default: Any = None) -> Any:
    try:
        return row[key]
    except (IndexError, KeyError):
        return default


def _row_to_campaign(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "campaign_id": row["campaign_id"],
        "agent_id": row["agent_id"],
        "source_run_id": row["source_run_id"],
        "suite_id": row["suite_id"],
        "suite_version": row["suite_version"],
        "campaign_request_id": row["campaign_request_id"],
        "status": row["status"],
        "governance_decision": row["governance_decision"],
        "policy_version": row["policy_version"],
        "task_count": int(row["task_count"] or 0),
        "completed_task_count": int(row["completed_task_count"] or 0),
        "trusted_success_count": int(row["trusted_success_count"] or 0),
        "trusted_failure_count": int(row["trusted_failure_count"] or 0),
        "untrusted_result_count": int(row["untrusted_result_count"] or 0),
        "critical_truth_failure_count": int(row["critical_truth_failure_count"] or 0),
        "created_at": row["created_at"],
        "started_at": row["started_at"],
        "completed_at": row["completed_at"],
        "rerun_eligible": bool(row["rerun_eligible"]),
        "rerun_run_id": row["rerun_run_id"],
        "source_fingerprint": row["source_fingerprint"],
        "progress": _parse_json(row["progress_json"], {}),
        "blocking_reasons": _parse_json(row["blocking_reasons_json"], []),
        "schema_version": row["schema_version"],
        "current_wave": str(_row_get(row, "current_wave") or ""),
        "prompt_contract_status": str(_row_get(row, "prompt_contract_status") or ""),
        "prompt_contract_fingerprint": str(_row_get(row, "prompt_contract_fingerprint") or ""),
        "category_metrics": _parse_json(_row_get(row, "category_metrics_json"), {}),
        "behavior_delta": _parse_json(_row_get(row, "behavior_delta_json"), {}),
        "behavior_metrics_fingerprint": str(_row_get(row, "behavior_metrics_fingerprint") or ""),
        "provider_capability_decision": str(_row_get(row, "provider_capability_decision") or ""),
        "target_holdout_satisfied": bool(_row_get(row, "target_holdout_satisfied") or 0),
        "wave_progress": _parse_json(row["progress_json"], {}).get("wave_progress", {}),
        "evaluator_shape_count": int(
            _parse_json(row["progress_json"], {}).get("evaluator_shape_count") or 0
        ),
    }


def _row_to_campaign_task(row: sqlite3.Row) -> dict[str, Any]:
    response_contract = _parse_json(
        _row_get(row, "response_contract_json") or row["expected_output_contract_json"],
        {},
    )
    return {
        "remediation_task_id": row["remediation_task_id"],
        "campaign_id": row["campaign_id"],
        "gap_id": row["gap_id"],
        "taxonomy_category": row["taxonomy_category"],
        "taxonomy_version": row["taxonomy_version"],
        "variant_id": row["variant_id"],
        "task_prompt": row["task_prompt"],
        "domain": row["domain"],
        "difficulty": row["difficulty"],
        "wave": str(_row_get(row, "wave") or ""),
        "expected_output_contract": response_contract,
        "response_contract": response_contract,
        "evaluation_contract": _parse_json(row["evaluation_contract_json"], {}),
        "truth_audit_required": bool(row["truth_audit_required"]),
        "source_fingerprint": row["source_fingerprint"],
        "content_overlap_status": row["content_overlap_status"],
        "battle_task_id": row["battle_task_id"],
        "outcome_classification": row["outcome_classification"],
        "outcome": _parse_json(row["outcome_json"], {}),
        "created_at": row["created_at"],
        "completed_at": row["completed_at"],
        "schema_version": row["schema_version"],
        "response_contract_fingerprint": str(_row_get(row, "response_contract_fingerprint") or ""),
        "prompt_audit_decision": str(_row_get(row, "prompt_audit_decision") or ""),
        "behavior_metrics": _parse_json(_row_get(row, "behavior_metrics_json"), {}),
        "behavior_metrics_trust_status": str(_row_get(row, "behavior_metrics_trust_status") or ""),
        "evaluator_shape_detected": bool(_row_get(row, "evaluator_shape_detected") or 0),
        "context_provenance": _parse_json(_row_get(row, "context_provenance_json"), {}),
    }


class GoldenEvalRemediationCampaignService:
    def __init__(
        self,
        sqlite: sqlite3.Connection,
        *,
        config: AppConfig | None = None,
        policy: RemediationCampaignPolicy | None = None,
        golden_eval_execution: GoldenEvalExecutionService | None = None,
        gap_service: GoldenEvalCompetencyGapService | None = None,
        task_service: GoldenEvalRemediationTaskService | None = None,
    ) -> None:
        self._sqlite = sqlite
        self._config = config or AppConfig()
        self._policy = policy or DEFAULT_REMEDIATION_POLICY
        self._gap_service = gap_service or GoldenEvalCompetencyGapService(sqlite)
        self._task_service = task_service or GoldenEvalRemediationTaskService()
        self._golden_eval = golden_eval_execution

    def preflight(
        self,
        *,
        source_run_id: str,
        campaign_request_id: str,
    ) -> dict[str, Any]:
        try:
            self._sqlite.execute("SELECT 1 FROM golden_eval_remediation_campaigns LIMIT 1")
        except sqlite3.Error as exc:
            return self._blocked(
                "blocked_storage_unavailable",
                f"remediation storage unavailable: {exc}",
            )

        run = self._sqlite.execute(
            "SELECT * FROM golden_eval_runs WHERE id = ?", (source_run_id,)
        ).fetchone()
        if run is None:
            return self._blocked(
                "blocked_no_failed_authoritative_run",
                f"run {source_run_id} not found",
            )

        authority = str(run["authority"] or "authoritative")
        if authority in NON_AUTHORITATIVE_RUN_AUTHORITIES or authority != "authoritative":
            return self._blocked(
                "blocked_no_failed_authoritative_run",
                f"run authority {authority} is not authoritative",
            )
        if str(run["status"] or "") != "completed":
            return self._blocked(
                "blocked_no_failed_authoritative_run",
                f"run status is {run['status']}, must be completed",
            )
        if int(run["benchmark_passed"] or 0) == 1:
            return self._blocked(
                "blocked_no_failed_authoritative_run",
                "source run passed the benchmark; remediation not applicable",
            )

        pece_id = str(run["confidence_evidence_id"] or "")
        if not pece_id:
            return self._blocked(
                "blocked_untrusted_source_run",
                "source run missing PECE confidence evidence",
            )
        pece_check = validate_evaluation_confidence(
            self._sqlite,
            evaluation_type="golden_eval",
            evaluation_id=source_run_id,
            target_stage=None,
        )
        if pece_check.get("decision") not in _TRUSTED_DECISIONS:
            return self._blocked(
                "blocked_untrusted_source_run",
                f"source run PECE decision={pece_check.get('decision')}",
            )

        agent_id = str(run["agent_id"] or "")
        if not agent_id:
            return self._blocked(
                "blocked_no_failed_authoritative_run",
                "source run has no agent_id",
            )

        suite_id = str(run["suite_id"] or "")
        suite_version = str(run["suite_version"] or "")
        suite = get_suite(suite_id, suite_version)
        if suite is None:
            return self._blocked(
                "blocked_missing_taxonomy",
                f"suite {suite_id}@{suite_version} not found",
            )

        aggregation = _parse_json(str(run["aggregation_json"] or ""), {})
        domain_results = aggregation.get("domain_results") or {}
        failing_domains = [
            d
            for d in REMEDIATION_ELIGIBLE_DOMAINS
            if int((domain_results.get(d) or {}).get("fail_count") or 0) > 0
        ]
        if not failing_domains:
            return self._blocked(
                "blocked_no_supported_gaps",
                "no failing formatting/simple_factual domains on source run",
            )
        for domain in failing_domains:
            if get_category(domain) is None:
                return self._blocked(
                    "blocked_missing_taxonomy",
                    f"taxonomy missing for category {domain}",
                )

        existing = self._find_by_request_id(campaign_request_id)
        if existing is not None:
            status = str(existing["status"] or "")
            if status == "running":
                return self._blocked(
                    "blocked_active_campaign",
                    f"campaign {existing['campaign_id']} is running",
                )
            return {
                "decision": "return_existing_campaign",
                "governance_actor": GOVERNANCE_ACTOR,
                "blocking_reasons": [],
                "existing_campaign_id": existing["campaign_id"],
                "source_run_id": source_run_id,
                "failing_domains": failing_domains,
                "policy_version": self._policy.policy_version,
            }

        return {
            "decision": "execute",
            "governance_actor": GOVERNANCE_ACTOR,
            "blocking_reasons": [],
            "existing_campaign_id": None,
            "source_run_id": source_run_id,
            "agent_id": agent_id,
            "suite_id": suite_id,
            "suite_version": suite_version,
            "suite_fingerprint": suite_identity_fingerprint(suite),
            "failing_domains": failing_domains,
            "policy_version": self._policy.policy_version,
        }

    def create_or_execute_campaign(
        self,
        *,
        source_run_id: str,
        campaign_request_id: str,
        battle_executor: BattleExecutor | None = None,
        auto_rerun: bool = True,
        rerun_request_id: str = "d093-remediation-rerun-1",
        skip_battles: bool = False,
    ) -> dict[str, Any]:
        return self.execute_campaign_sync(
            source_run_id=source_run_id,
            campaign_request_id=campaign_request_id,
            battle_executor=battle_executor,
            auto_rerun=auto_rerun,
            rerun_request_id=rerun_request_id,
            skip_battles=skip_battles,
        )

    def execute_campaign_sync(
        self,
        *,
        source_run_id: str,
        campaign_request_id: str,
        battle_executor: BattleExecutor | None = None,
        auto_rerun: bool = True,
        rerun_request_id: str = "d093-remediation-rerun-1",
        skip_battles: bool = False,
    ) -> dict[str, Any]:
        with _EXECUTION_LOCK:
            return asyncio.run(
                self._execute_locked_async(
                    source_run_id=source_run_id,
                    campaign_request_id=campaign_request_id,
                    battle_executor=battle_executor,
                    auto_rerun=auto_rerun,
                    rerun_request_id=rerun_request_id,
                    skip_battles=skip_battles,
                )
            )

    async def execute_campaign(
        self,
        *,
        source_run_id: str,
        campaign_request_id: str,
        battle_executor: BattleExecutor | None = None,
        auto_rerun: bool = True,
        rerun_request_id: str = "d093-remediation-rerun-1",
        skip_battles: bool = False,
    ) -> dict[str, Any]:
        with _EXECUTION_LOCK:
            return await self._execute_locked_async(
                source_run_id=source_run_id,
                campaign_request_id=campaign_request_id,
                battle_executor=battle_executor,
                auto_rerun=auto_rerun,
                rerun_request_id=rerun_request_id,
                skip_battles=skip_battles,
            )

    def get_campaign(self, campaign_id: str) -> dict[str, Any] | None:
        row = self._sqlite.execute(
            "SELECT * FROM golden_eval_remediation_campaigns WHERE campaign_id = ?",
            (campaign_id,),
        ).fetchone()
        if row is None:
            return None
        payload = _row_to_campaign(row)
        payload["tasks"] = self._list_campaign_tasks(campaign_id)
        return payload

    def list_campaigns(
        self,
        *,
        agent_id: str | None = None,
        source_run_id: str | None = None,
        status: str | None = None,
        limit: int = 50,
    ) -> tuple[list[dict[str, Any]], int]:
        clauses: list[str] = []
        params: list[Any] = []
        if agent_id:
            clauses.append("agent_id = ?")
            params.append(agent_id)
        if source_run_id:
            clauses.append("source_run_id = ?")
            params.append(source_run_id)
        if status:
            clauses.append("status = ?")
            params.append(status)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        total_row = self._sqlite.execute(
            f"SELECT COUNT(*) AS n FROM golden_eval_remediation_campaigns {where}",
            params,
        ).fetchone()
        total = int(total_row["n"]) if total_row else 0
        limit = max(1, min(int(limit), 200))
        rows = self._sqlite.execute(
            f"""
            SELECT * FROM golden_eval_remediation_campaigns
            {where}
            ORDER BY COALESCE(completed_at, started_at, created_at) DESC
            LIMIT ?
            """,
            [*params, limit],
        ).fetchall()
        return [_row_to_campaign(r) for r in rows], total

    async def _execute_locked_async(
        self,
        *,
        source_run_id: str,
        campaign_request_id: str,
        battle_executor: BattleExecutor | None,
        auto_rerun: bool,
        rerun_request_id: str,
        skip_battles: bool,
    ) -> dict[str, Any]:
        preflight = self.preflight(
            source_run_id=source_run_id,
            campaign_request_id=campaign_request_id,
        )
        if preflight["decision"].startswith("blocked_"):
            return {
                "campaign_id": None,
                "governance_decision": preflight["decision"],
                "status": "blocked",
                "blocking_reasons": preflight["blocking_reasons"],
            }
        if preflight["decision"] == "return_existing_campaign":
            existing = self.get_campaign(str(preflight["existing_campaign_id"]))
            assert existing is not None
            existing["governance_decision"] = "return_existing_campaign"
            return existing

        if isinstance(self._policy, AdaptiveRemediationPolicy):
            return await self._execute_adaptive_locked_async(
                source_run_id=source_run_id,
                campaign_request_id=campaign_request_id,
                battle_executor=battle_executor,
                auto_rerun=auto_rerun,
                rerun_request_id=rerun_request_id,
                skip_battles=skip_battles,
                preflight=preflight,
            )

        run = self._sqlite.execute(
            "SELECT * FROM golden_eval_runs WHERE id = ?", (source_run_id,)
        ).fetchone()
        assert run is not None
        agent_id = str(run["agent_id"])
        suite_id = str(run["suite_id"])
        suite_version = str(run["suite_version"])
        suite = get_suite(suite_id, suite_version)
        assert suite is not None

        campaign_id = deterministic_campaign_id(
            agent_id=agent_id,
            source_run_id=source_run_id,
            policy_version=self._policy.policy_version,
            campaign_request_id=campaign_request_id,
        )
        source_fingerprint = _stable_digest(
            {
                "source_run_id": source_run_id,
                "suite_fingerprint": suite_identity_fingerprint(suite),
                "policy_version": self._policy.policy_version,
            }
        )
        now = _utc_now()

        gaps = self._gap_service.derive_gaps_from_run(source_run_id)
        open_gaps = [
            g
            for g in gaps
            if g["remediation_status"] == "open"
            and g["domain"] in REMEDIATION_ELIGIBLE_DOMAINS
        ]
        if not open_gaps:
            open_gaps = [
                g
                for g in self._gap_service.list_gaps_for_run(
                    source_run_id=source_run_id, agent_id=agent_id
                )
                if g["remediation_status"] in {"open", "campaign_active"}
            ]

        task_specs: list[dict[str, Any]] = []
        rejected: list[dict[str, Any]] = []
        per_gap_cap = min(
            self._policy.maximum_tasks_per_gap,
            max(
                self._policy.minimum_tasks_per_gap,
                self._policy.maximum_total_campaign_tasks // max(len(open_gaps), 1),
            ),
        )

        for gap in open_gaps:
            accepted, gap_rejected = self._task_service.generate_tasks_for_gap(
                gap=gap,
                campaign_id=campaign_id,
                suite=suite,
                minimum_tasks=self._policy.minimum_tasks_per_gap,
                maximum_tasks=per_gap_cap,
            )
            rejected.extend(gap_rejected)
            task_specs.extend(accepted)
            if len(task_specs) >= self._policy.maximum_total_campaign_tasks:
                task_specs = task_specs[: self._policy.maximum_total_campaign_tasks]
                break

        if len(task_specs) < self._policy.minimum_tasks_per_gap:
            return {
                "campaign_id": None,
                "governance_decision": "blocked_insufficient_tasks",
                "status": "blocked",
                "blocking_reasons": [
                    f"only {len(task_specs)} non-overlapping tasks generated; "
                    f"need at least {self._policy.minimum_tasks_per_gap}"
                ],
                "rejected_tasks": rejected,
            }

        try:
            self._sqlite.execute("BEGIN IMMEDIATE")
            again = self._find_by_request_id(campaign_request_id)
            if again is not None:
                self._sqlite.execute("COMMIT")
                existing = self.get_campaign(str(again["campaign_id"]))
                assert existing is not None
                existing["governance_decision"] = "return_existing_campaign"
                return existing

            self._sqlite.execute(
                """
                INSERT INTO golden_eval_remediation_campaigns (
                    campaign_id, agent_id, source_run_id, suite_id, suite_version,
                    campaign_request_id, status, governance_decision, policy_version,
                    task_count, created_at, started_at, source_fingerprint, schema_version
                ) VALUES (?, ?, ?, ?, ?, ?, 'running', 'execute', ?, ?, ?, ?, ?, ?)
                """,
                (
                    campaign_id,
                    agent_id,
                    source_run_id,
                    suite_id,
                    suite_version,
                    campaign_request_id,
                    self._policy.policy_version,
                    len(task_specs),
                    now,
                    now,
                    source_fingerprint,
                    SCHEMA_VERSION,
                ),
            )
            for gap in open_gaps:
                self._gap_service.update_gap_status(str(gap["gap_id"]), "campaign_active")

            for spec in task_specs:
                self._sqlite.execute(
                    """
                    INSERT OR IGNORE INTO golden_eval_remediation_campaign_tasks (
                        remediation_task_id, campaign_id, gap_id, taxonomy_category,
                        taxonomy_version, variant_id, task_prompt, domain, difficulty,
                        expected_output_contract_json, evaluation_contract_json,
                        truth_audit_required, source_fingerprint, content_overlap_status,
                        created_at, schema_version
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        spec["remediation_task_id"],
                        campaign_id,
                        spec["gap_id"],
                        spec["taxonomy_category"],
                        spec["taxonomy_version"],
                        spec["variant_id"],
                        spec["task_prompt"],
                        spec["domain"],
                        spec["difficulty"],
                        json.dumps(spec["expected_output_contract_json"], separators=(",", ":")),
                        json.dumps(spec["evaluation_contract_json"], separators=(",", ":")),
                        1 if spec["truth_audit_required"] else 0,
                        spec["source_fingerprint"],
                        spec["content_overlap_status"],
                        now,
                        SCHEMA_VERSION,
                    ),
                )
            self._sqlite.execute("COMMIT")
        except sqlite3.IntegrityError:
            try:
                self._sqlite.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            existing_row = self._find_by_request_id(campaign_request_id)
            if existing_row is not None:
                existing = self.get_campaign(str(existing_row["campaign_id"]))
                assert existing is not None
                existing["governance_decision"] = "return_existing_campaign"
                return existing
            raise

        if not skip_battles:
            if battle_executor is None:
                self._sqlite.execute(
                    """
                    UPDATE golden_eval_remediation_campaigns
                    SET status = 'failed',
                        completed_at = ?,
                        governance_decision = 'blocked_missing_evaluator',
                        blocking_reasons_json = ?
                    WHERE campaign_id = ?
                    """,
                    (
                        _utc_now(),
                        json.dumps(
                            ["battle executor unavailable; refused to fake campaign progress"],
                            separators=(",", ":"),
                        ),
                        campaign_id,
                    ),
                )
                self._sqlite.commit()
                payload = self.get_campaign(campaign_id)
                assert payload is not None
                payload["governance_decision"] = "blocked_missing_evaluator"
                payload["blocking_reasons"] = [
                    "battle executor unavailable; refused to fake campaign progress"
                ]
                payload["rejected_tasks"] = rejected
                return payload
            await self._run_battles(campaign_id, battle_executor)

        progress = self._compute_progress(campaign_id)
        rerun_eligible, blocking = self._decide_rerun_eligible(progress)
        completed_at = _utc_now()
        status = "completed"

        self._sqlite.execute(
            """
            UPDATE golden_eval_remediation_campaigns
            SET status = ?, completed_at = ?,
                completed_task_count = ?,
                trusted_success_count = ?,
                trusted_failure_count = ?,
                untrusted_result_count = ?,
                critical_truth_failure_count = ?,
                rerun_eligible = ?,
                progress_json = ?,
                blocking_reasons_json = ?
            WHERE campaign_id = ?
            """,
            (
                status,
                completed_at,
                progress["completed_task_count"],
                progress["trusted_success_count"],
                progress["trusted_failure_count"],
                progress["untrusted_result_count"],
                progress["critical_truth_failure_count"],
                1 if rerun_eligible else 0,
                json.dumps(progress, separators=(",", ":")),
                json.dumps(blocking, separators=(",", ":")),
                campaign_id,
            ),
        )
        for gap_id in progress.get("gap_ids") or []:
            self._gap_service.update_gap_status(str(gap_id), "campaign_completed")

        rerun_run_id = None
        if auto_rerun and rerun_eligible and self._golden_eval is not None:
            for gap_id in progress.get("gap_ids") or []:
                self._gap_service.update_gap_status(str(gap_id), "rerun_eligible")
            rerun = self._golden_eval.execute(
                suite_id=suite_id,
                suite_version=suite_version,
                execution_request_id=rerun_request_id,
                request_reason="golden_eval_remediation_auto_rerun",
                requested_by=GOVERNANCE_ACTOR,
            )
            rerun_run_id = rerun.get("run_id")
            if rerun_run_id:
                self._sqlite.execute(
                    """
                    UPDATE golden_eval_remediation_campaigns
                    SET rerun_run_id = ?
                    WHERE campaign_id = ?
                    """,
                    (rerun_run_id, campaign_id),
                )
                self._gap_service.resolve_gaps_from_rerun(str(rerun_run_id))

        self._sqlite.commit()
        payload = self.get_campaign(campaign_id)
        assert payload is not None
        payload["governance_decision"] = "execute"
        payload["blocking_reasons"] = blocking
        payload["rejected_tasks"] = rejected
        payload["rerun_run_id"] = rerun_run_id
        return payload

    async def _run_battles(
        self,
        campaign_id: str,
        battle_executor: BattleExecutor,
        *,
        wave: str | None = None,
    ) -> None:
        tasks = self._list_campaign_tasks(campaign_id)
        for task in tasks:
            if task.get("battle_task_id"):
                continue
            if wave is not None and str(task.get("wave") or "") != wave:
                continue
            metadata = {
                "origin": "golden_eval_remediation",
                "campaign_id": campaign_id,
                "remediation_task_id": task["remediation_task_id"],
                "gap_id": task["gap_id"],
                "variant_id": task["variant_id"],
                "taxonomy_category": task["taxonomy_category"],
                "context_key": (task.get("outcome") or {}).get("context_key")
                or task["variant_id"],
                "truth_audit_required": task["truth_audit_required"],
                "author": GOVERNANCE_ACTOR,
                "expected_output_contract": task.get("response_contract")
                or task.get("expected_output_contract")
                or {},
                "evaluation_contract": task.get("evaluation_contract") or {},
                "response_contract_fingerprint": task.get("response_contract_fingerprint") or "",
                "require_response_contract": bool(
                    (task.get("response_contract") or task.get("expected_output_contract") or {}).get(
                        "expected_output_mode"
                    )
                ),
            }
            result = battle_executor(
                task["task_prompt"],
                task["domain"],
                task["difficulty"],
                metadata,
            )
            if asyncio.iscoroutine(result):
                outcome = await result
            else:
                outcome = result
            classification = str(outcome.get("outcome_classification") or "incomplete")
            completed_at = _utc_now()
            behavior_metrics = outcome.get("behavior_metrics") or {}
            evaluator_shape = bool(
                (behavior_metrics.get("formatting") or {}).get("evaluator_shape_detected")
            )
            self._sqlite.execute(
                """
                UPDATE golden_eval_remediation_campaign_tasks
                SET battle_task_id = ?,
                    outcome_classification = ?,
                    outcome_json = ?,
                    completed_at = ?,
                    behavior_metrics_json = ?,
                    behavior_metrics_trust_status = ?,
                    evaluator_shape_detected = ?,
                    prompt_audit_decision = ?,
                    context_provenance_json = ?
                WHERE remediation_task_id = ?
                """,
                (
                    outcome.get("task_id"),
                    classification,
                    json.dumps(outcome, separators=(",", ":"), default=str),
                    completed_at,
                    dump_json(behavior_metrics),
                    str(behavior_metrics.get("trust_status") or ""),
                    1 if evaluator_shape else 0,
                    str(outcome.get("prompt_audit_decision") or ""),
                    dump_json(outcome.get("context_provenance") or {}),
                    task["remediation_task_id"],
                ),
            )
            self._sqlite.commit()

    def classify_battle_outcome(
        self,
        *,
        task_id: str,
        truth_audit_required: bool,
        target_stage: str | None = None,
    ) -> dict[str, Any]:
        task_row = self._sqlite.execute(
            "SELECT status FROM tasks WHERE id = ?", (task_id,)
        ).fetchone()
        if task_row is None:
            return {
                "task_id": task_id,
                "terminal_state": "missing",
                "outcome_classification": "incomplete",
            }

        attempt = self._sqlite.execute(
            """
            SELECT id FROM task_attempts
            WHERE task_id = ?
            ORDER BY created_at DESC
            LIMIT 1
            """,
            (task_id,),
        ).fetchone()
        evaluation = None
        truth = None
        if attempt is not None:
            evaluation = self._sqlite.execute(
                """
                SELECT id, verdict FROM evaluations
                WHERE task_attempt_id = ?
                ORDER BY created_at DESC
                LIMIT 1
                """,
                (attempt["id"],),
            ).fetchone()
            truth = self._sqlite.execute(
                """
                SELECT id, hallucination_detected, fake_source_detected
                FROM truth_audits
                WHERE task_attempt_id = ?
                ORDER BY created_at DESC
                LIMIT 1
                """,
                (attempt["id"],),
            ).fetchone()

        terminal_state = str(task_row["status"] or "unknown")
        if terminal_state not in {"completed", "unscorable"}:
            return {
                "task_id": task_id,
                "terminal_state": terminal_state,
                "outcome_classification": "incomplete",
            }

        if terminal_state == "unscorable" or evaluation is None:
            return {
                "task_id": task_id,
                "terminal_state": terminal_state,
                "outcome_classification": "invalid_output",
                "evaluation_status": "unscorable",
            }

        eval_confidence = validate_evaluation_confidence(
            self._sqlite,
            evaluation_type="task_evaluator",
            evaluation_id=str(evaluation["id"]),
            target_stage=target_stage,
        )
        truth_confidence: dict[str, Any] | None = None
        critical_truth = False
        if truth is not None:
            truth_confidence = validate_evaluation_confidence(
                self._sqlite,
                evaluation_type="truth_auditor",
                evaluation_id=str(truth["id"]),
                target_stage=target_stage,
            )
            if truth_audit_required and (
                bool(truth["hallucination_detected"])
                or bool(truth["fake_source_detected"])
            ):
                critical_truth = True

        if critical_truth:
            classification = "critical_truth_failure"
        elif eval_confidence.get("decision") in _UNTRUSTED_DECISIONS:
            classification = "untrusted_result"
        elif truth_audit_required and (
            truth is None
            or (truth_confidence or {}).get("decision") in _UNTRUSTED_DECISIONS
            or (truth_confidence or {}).get("decision") not in _TRUSTED_DECISIONS
        ):
            classification = "untrusted_result"
        elif eval_confidence.get("decision") in _TRUSTED_DECISIONS:
            schema_status = str(eval_confidence.get("schema_validation_status") or "")
            if schema_status in {"invalid", "failed"}:
                classification = "invalid_output"
            else:
                verdict = str(evaluation["verdict"] or "")
                classification = (
                    "trusted_success"
                    if verdict in _PASS_VERDICTS
                    else "trusted_failure"
                )
        else:
            classification = "untrusted_result"

        return {
            "task_id": task_id,
            "terminal_state": terminal_state,
            "outcome_classification": classification,
            "evaluator_verdict": str(evaluation["verdict"] or ""),
            "pece_evaluator_decision": eval_confidence.get("decision"),
            "pece_truth_decision": (
                truth_confidence.get("decision") if truth_confidence else None
            ),
            "schema_validation_status": eval_confidence.get("schema_validation_status"),
            "passed": classification == "trusted_success",
        }

    def _compute_progress(self, campaign_id: str) -> dict[str, Any]:
        tasks = self._list_campaign_tasks(campaign_id)
        by_gap: dict[str, dict[str, Any]] = {}
        totals = {
            "completed_task_count": 0,
            "trusted_success_count": 0,
            "trusted_failure_count": 0,
            "untrusted_result_count": 0,
            "critical_truth_failure_count": 0,
            "invalid_output_count": 0,
            "incomplete_count": 0,
        }

        for task in tasks:
            gap_id = str(task["gap_id"])
            bucket = by_gap.setdefault(
                gap_id,
                {
                    "gap_id": gap_id,
                    "taxonomy_category": task["taxonomy_category"],
                    "trusted_success_count": 0,
                    "trusted_failure_count": 0,
                    "untrusted_result_count": 0,
                    "critical_truth_failure_count": 0,
                    "distinct_variants": set(),
                    "distinct_contexts": set(),
                    "outcomes": [],
                },
            )
            classification = task.get("outcome_classification")
            if not classification:
                totals["incomplete_count"] += 1
                continue
            totals["completed_task_count"] += 1
            bucket["distinct_variants"].add(task["variant_id"])
            bucket["distinct_contexts"].add(task["variant_id"])
            bucket["outcomes"].append(classification)

            if classification == "trusted_success":
                totals["trusted_success_count"] += 1
                bucket["trusted_success_count"] += 1
            elif classification == "trusted_failure":
                totals["trusted_failure_count"] += 1
                bucket["trusted_failure_count"] += 1
            elif classification == "untrusted_result":
                totals["untrusted_result_count"] += 1
                bucket["untrusted_result_count"] += 1
            elif classification == "critical_truth_failure":
                totals["critical_truth_failure_count"] += 1
                bucket["critical_truth_failure_count"] += 1
            elif classification == "invalid_output":
                totals["invalid_output_count"] += 1

        categories: dict[str, Any] = {}
        gap_ids: list[str] = []
        for gap_id, bucket in by_gap.items():
            gap_ids.append(gap_id)
            completed = len(bucket["outcomes"])
            selected = sum(1 for t in tasks if t["gap_id"] == gap_id)
            trusted_success = bucket["trusted_success_count"]
            ratio = trusted_success / completed if completed else 0.0
            blocking_reasons: list[str] = []
            warnings: list[str] = []
            decision = "satisfied"
            if completed < selected:
                decision = "in_progress"
            if bucket["critical_truth_failure_count"] > self._policy.maximum_critical_truth_failures:
                decision = "blocked_critical_truth_failure"
                blocking_reasons.append("critical_truth_failure")
            elif bucket["untrusted_result_count"] > self._policy.maximum_untrusted_result_count:
                decision = "blocked_untrusted_evidence"
                blocking_reasons.append("untrusted_result")
            elif len(bucket["distinct_variants"]) < self._policy.minimum_distinct_variants:
                decision = "blocked_insufficient_variants"
                blocking_reasons.append("insufficient_variants")
            elif trusted_success < self._policy.minimum_trusted_success_count_per_gap:
                decision = "blocked_insufficient_success"
                blocking_reasons.append("trusted_success_count")
            elif ratio < self._policy.minimum_trusted_success_ratio:
                decision = "blocked_insufficient_success"
                blocking_reasons.append("trusted_success_ratio")
            categories[gap_id] = {
                "gap_id": gap_id,
                "category": bucket["taxonomy_category"],
                "taxonomy_category": bucket["taxonomy_category"],
                "selected_task_count": selected,
                "completed_task_count": completed,
                "trusted_success_count": trusted_success,
                "trusted_failure_count": bucket["trusted_failure_count"],
                "untrusted_result_count": bucket["untrusted_result_count"],
                "critical_truth_failure_count": bucket["critical_truth_failure_count"],
                "trusted_success_ratio": round(ratio, 4),
                "minimum_required_successes": self._policy.minimum_trusted_success_count_per_gap,
                "minimum_required_ratio": self._policy.minimum_trusted_success_ratio,
                "distinct_variant_count": len(bucket["distinct_variants"]),
                "distinct_context_count": len(bucket["distinct_contexts"]),
                "decision": decision,
                "blocking_reasons": blocking_reasons,
                "warnings": warnings,
            }

        progress_fingerprint = _stable_digest(
            {
                "task_count": len(tasks),
                "totals": {
                    k: totals[k]
                    for k in (
                        "completed_task_count",
                        "trusted_success_count",
                        "trusted_failure_count",
                        "untrusted_result_count",
                        "critical_truth_failure_count",
                    )
                },
                "categories": {
                    gid: {
                        "decision": cat["decision"],
                        "trusted_success_count": cat["trusted_success_count"],
                        "trusted_failure_count": cat["trusted_failure_count"],
                        "trusted_success_ratio": cat["trusted_success_ratio"],
                    }
                    for gid, cat in sorted(categories.items())
                },
            }
        )[:32]

        return {
            **totals,
            "task_count": len(tasks),
            "gap_ids": gap_ids,
            "categories": categories,
            "progress_fingerprint": progress_fingerprint,
        }

    def _decide_rerun_eligible(self, progress: dict[str, Any]) -> tuple[bool, list[str]]:
        blocking: list[str] = []
        if progress.get("untrusted_result_count", 0) > self._policy.maximum_untrusted_result_count:
            blocking.append(
                f"untrusted_result_count {progress['untrusted_result_count']} exceeds "
                f"maximum {self._policy.maximum_untrusted_result_count}"
            )
        if progress.get("critical_truth_failure_count", 0) > self._policy.maximum_critical_truth_failures:
            blocking.append(
                f"critical_truth_failure_count {progress['critical_truth_failure_count']} "
                f"exceeds maximum {self._policy.maximum_critical_truth_failures}"
            )

        categories = progress.get("categories") or {}
        if not categories:
            blocking.append("no category progress recorded")
            return False, blocking

        for gap_id, cat in categories.items():
            if cat["trusted_success_count"] < self._policy.minimum_trusted_success_count_per_gap:
                blocking.append(
                    f"gap {gap_id}: trusted_success_count "
                    f"{cat['trusted_success_count']} below minimum "
                    f"{self._policy.minimum_trusted_success_count_per_gap}"
                )
            if cat["trusted_success_ratio"] < self._policy.minimum_trusted_success_ratio:
                blocking.append(
                    f"gap {gap_id}: trusted_success_ratio "
                    f"{cat['trusted_success_ratio']} below minimum "
                    f"{self._policy.minimum_trusted_success_ratio}"
                )
            if cat["distinct_variant_count"] < self._policy.minimum_distinct_variants:
                blocking.append(
                    f"gap {gap_id}: distinct_variant_count "
                    f"{cat['distinct_variant_count']} below minimum "
                    f"{self._policy.minimum_distinct_variants}"
                )
            if cat["distinct_context_count"] < self._policy.minimum_distinct_task_contexts:
                blocking.append(
                    f"gap {gap_id}: distinct_context_count "
                    f"{cat['distinct_context_count']} below minimum "
                    f"{self._policy.minimum_distinct_task_contexts}"
                )

        return len(blocking) == 0, blocking

    def _list_campaign_tasks(self, campaign_id: str) -> list[dict[str, Any]]:
        rows = self._sqlite.execute(
            """
            SELECT * FROM golden_eval_remediation_campaign_tasks
            WHERE campaign_id = ?
            ORDER BY created_at ASC, remediation_task_id ASC
            """,
            (campaign_id,),
        ).fetchall()
        return [_row_to_campaign_task(r) for r in rows]

    def _find_by_request_id(self, campaign_request_id: str) -> sqlite3.Row | None:
        return self._sqlite.execute(
            """
            SELECT * FROM golden_eval_remediation_campaigns
            WHERE campaign_request_id = ?
            """,
            (campaign_request_id,),
        ).fetchone()

    def get_prompt_contract_audit(self, campaign_id: str) -> dict[str, Any] | None:
        audit_service = MainAgentPromptContractAuditService(self._sqlite)
        return audit_service.audit_campaign(campaign_id)

    async def _execute_adaptive_locked_async(
        self,
        *,
        source_run_id: str,
        campaign_request_id: str,
        battle_executor: BattleExecutor | None,
        auto_rerun: bool,
        rerun_request_id: str,
        skip_battles: bool,
        preflight: dict[str, Any],
    ) -> dict[str, Any]:
        assert isinstance(self._policy, AdaptiveRemediationPolicy)
        policy = self._policy

        run = self._sqlite.execute(
            "SELECT * FROM golden_eval_runs WHERE id = ?", (source_run_id,)
        ).fetchone()
        assert run is not None
        agent_id = str(run["agent_id"])
        suite_id = str(run["suite_id"])
        suite_version = str(run["suite_version"])
        suite = get_suite(suite_id, suite_version)
        assert suite is not None

        campaign_id = deterministic_campaign_id(
            agent_id=agent_id,
            source_run_id=source_run_id,
            policy_version=policy.policy_version,
            campaign_request_id=campaign_request_id,
        )
        source_fingerprint = _stable_digest(
            {
                "source_run_id": source_run_id,
                "suite_fingerprint": suite_identity_fingerprint(suite),
                "policy_version": policy.policy_version,
            }
        )
        now = _utc_now()
        gaps = self._gap_service.derive_gaps_from_run(source_run_id)
        open_gaps = [
            g
            for g in gaps
            if g["remediation_status"] == "open" and g["domain"] in REMEDIATION_ELIGIBLE_DOMAINS
        ]
        if not open_gaps:
            open_gaps = [
                g
                for g in self._gap_service.list_gaps_for_run(
                    source_run_id=source_run_id, agent_id=agent_id
                )
                if g["remediation_status"] in {"open", "campaign_active"}
                and g["domain"] in REMEDIATION_ELIGIBLE_DOMAINS
            ]
        if not open_gaps:
            # D-096 adaptive campaigns may follow D-093; reuse completed-gap evidence.
            open_gaps = [
                g
                for g in self._gap_service.list_gaps_for_run(
                    source_run_id=source_run_id, agent_id=agent_id
                )
                if g["domain"] in REMEDIATION_ELIGIBLE_DOMAINS
                and g["remediation_status"] in {"campaign_completed", "rerun_eligible"}
            ]

        audit_service = MainAgentPromptContractAuditService(self._sqlite)
        prompt_status = "diagnostic_baseline"
        prompt_fp = ""
        excluded_fps: set[str] = set()
        wave_progress: dict[str, Any] = {"diagnostic": {"reused": True}}
        all_metrics: list[dict[str, Any]] = []
        wave_metrics: dict[str, list[dict[str, Any]]] = {}
        total_tasks = 0
        rejected: list[dict[str, Any]] = []
        current_wave = "diagnostic"
        provider_decision = ""
        terminal = "blocked_no_behavior_delta"

        try:
            self._sqlite.execute("BEGIN IMMEDIATE")
            again = self._find_by_request_id(campaign_request_id)
            if again is not None:
                self._sqlite.execute("ROLLBACK")
                existing = self.get_campaign(str(again["campaign_id"]))
                assert existing is not None
                existing["governance_decision"] = "return_existing_campaign"
                return existing

            self._sqlite.execute(
                """
                INSERT INTO golden_eval_remediation_campaigns (
                    campaign_id, agent_id, source_run_id, suite_id, suite_version,
                    campaign_request_id, status, governance_decision, policy_version,
                    task_count, created_at, started_at, source_fingerprint,
                    current_wave, prompt_contract_status, schema_version
                ) VALUES (?, ?, ?, ?, ?, ?, 'running', 'execute', ?, 0, ?, ?, ?, ?, ?, ?)
                """,
                (
                    campaign_id,
                    agent_id,
                    source_run_id,
                    suite_id,
                    suite_version,
                    campaign_request_id,
                    policy.policy_version,
                    now,
                    now,
                    source_fingerprint,
                    current_wave,
                    prompt_status,
                    SCHEMA_VERSION,
                ),
            )
            self._sqlite.execute("COMMIT")
        except sqlite3.IntegrityError:
            try:
                self._sqlite.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            existing_row = self._find_by_request_id(campaign_request_id)
            if existing_row is not None:
                existing = self.get_campaign(str(existing_row["campaign_id"]))
                assert existing is not None
                existing["governance_decision"] = "return_existing_campaign"
                return existing
            raise
        for gap in open_gaps:
            self._gap_service.update_gap_status(str(gap["gap_id"]), "campaign_active")

        if skip_battles or battle_executor is None:
            payload = self.get_campaign(campaign_id)
            assert payload is not None
            payload["governance_decision"] = "blocked_missing_evaluator"
            return payload

        for wave in ("foundation", "transfer", "target_holdout"):
            if total_tasks >= policy.maximum_total_tasks:
                break
            current_wave = wave
            wave_policy = wave_policy_for(policy, wave)
            wave_specs: list[dict[str, Any]] = []
            for gap in open_gaps:
                remaining = policy.maximum_total_tasks - total_tasks
                if remaining <= 0:
                    break
                accepted, gap_rejected = self._task_service.generate_tasks_for_gap(
                    gap=gap,
                    campaign_id=campaign_id,
                    suite=suite,
                    minimum_tasks=wave_policy.minimum_tasks_per_category,
                    maximum_tasks=min(wave_policy.minimum_tasks_per_category + 1, remaining),
                    wave=wave,
                    excluded_fingerprints=frozenset(excluded_fps),
                    adaptive=True,
                )
                rejected.extend(gap_rejected)
                wave_specs.extend(accepted)
                for spec in accepted:
                    excluded_fps.add(str(spec["source_fingerprint"]))

            if not wave_specs:
                terminal = "blocked_prompt_contract"
                break

            insert_now = _utc_now()
            for spec in wave_specs:
                self._sqlite.execute(
                    """
                    INSERT OR IGNORE INTO golden_eval_remediation_campaign_tasks (
                        remediation_task_id, campaign_id, gap_id, taxonomy_category,
                        taxonomy_version, variant_id, task_prompt, domain, difficulty,
                        expected_output_contract_json, evaluation_contract_json,
                        truth_audit_required, source_fingerprint, content_overlap_status,
                        created_at, schema_version, wave, response_contract_json,
                        response_contract_fingerprint
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        spec["remediation_task_id"],
                        campaign_id,
                        spec["gap_id"],
                        spec["taxonomy_category"],
                        spec["taxonomy_version"],
                        spec["variant_id"],
                        spec["task_prompt"],
                        spec["domain"],
                        spec["difficulty"],
                        dump_json(spec["expected_output_contract_json"]),
                        dump_json(spec["evaluation_contract_json"]),
                        1 if spec["truth_audit_required"] else 0,
                        spec["source_fingerprint"],
                        spec["content_overlap_status"],
                        insert_now,
                        SCHEMA_VERSION,
                        spec.get("wave") or wave,
                        dump_json(spec.get("response_contract_json") or {}),
                        spec.get("response_contract_fingerprint") or "",
                    ),
                )
            self._sqlite.commit()
            total_tasks += len(wave_specs)
            self._sqlite.execute(
                "UPDATE golden_eval_remediation_campaigns SET task_count = ?, current_wave = ? WHERE campaign_id = ?",
                (total_tasks, wave, campaign_id),
            )
            self._sqlite.commit()

            await self._run_battles(campaign_id, battle_executor, wave=wave)

            tasks = [
                t for t in self._list_campaign_tasks(campaign_id) if t.get("wave") == wave
            ]
            for task in tasks:
                if task.get("battle_task_id"):
                    audit = audit_service.audit_battle(str(task["battle_task_id"]))
                    if audit is not None:
                        prompt_fp = audit.prompt_fingerprint
                        if audit.decision != "isolated":
                            prompt_status = audit.decision
                metrics = task.get("behavior_metrics") or {}
                if metrics:
                    all_metrics.append(metrics)
                    wave_metrics.setdefault(wave, []).append(metrics)

            progress = compute_wave_category_progress(
                tasks=tasks, wave=wave, wave_policy=wave_policy
            )
            wave_progress[wave] = progress
            if not progress.get("wave_satisfied"):
                break

        behavior_delta = build_behavior_delta([], wave_metrics)
        target_holdout_satisfied = bool(
            (wave_progress.get("target_holdout") or {}).get("wave_satisfied")
        )
        holdout_progress = wave_progress.get("target_holdout") or {}
        transfer_progress = wave_progress.get("transfer") or {}
        foundation_progress = wave_progress.get("foundation") or {}

        evaluator_shape_count = sum(
            1
            for t in self._list_campaign_tasks(campaign_id)
            if t.get("evaluator_shape_detected")
        )
        # Prefer stored per-task audit decisions once battle_task_id is linked.
        delivery_statuses: list[str] = []
        for task in self._list_campaign_tasks(campaign_id):
            decision = str(task.get("prompt_audit_decision") or "")
            if decision in {
                "move_instruction_conflict",
                "learned_constraint_conflict",
                "conflicting_response_contract",
            }:
                prompt_status = decision
            elif decision and decision != "isolated" and prompt_status in {
                "diagnostic_baseline",
                "isolated",
            }:
                prompt_status = decision
            provenance = task.get("context_provenance") or {}
            if isinstance(provenance, dict) and provenance.get("contract_delivery_status"):
                delivery_statuses.append(str(provenance["contract_delivery_status"]))
        if "conflict" in delivery_statuses:
            contract_delivery_status = "conflict"
        elif "dropped" in delivery_statuses:
            contract_delivery_status = "dropped"
        elif delivery_statuses and all(s == "delivered" for s in delivery_statuses):
            contract_delivery_status = "delivered"
        elif delivery_statuses and any(s in {"missing", "invalid"} for s in delivery_statuses):
            contract_delivery_status = "missing"
        else:
            contract_delivery_status = "unknown"
        task_decisions = [
            str(t.get("prompt_audit_decision") or "")
            for t in self._list_campaign_tasks(campaign_id)
            if t.get("prompt_audit_decision")
        ]
        if task_decisions and all(d == "isolated" for d in task_decisions):
            prompt_status = "isolated"

        rerun_eligible = (
            target_holdout_satisfied
            and foundation_progress.get("wave_satisfied")
            and transfer_progress.get("wave_satisfied")
            and prompt_status in {"isolated", "diagnostic_baseline"}
            and contract_delivery_status in {"delivered", "unknown"}
        )
        blocking: list[str] = []
        if not target_holdout_satisfied:
            blocking.append("target_holdout_not_satisfied")

        if (
            foundation_progress.get("wave_satisfied")
            and transfer_progress.get("wave_satisfied")
            and not target_holdout_satisfied
            and prompt_status == "isolated"
            and contract_delivery_status == "delivered"
            and not behavior_delta.get("behavior_improved")
            and evaluator_shape_count == 0
        ):
            provider_decision = "blocked_provider_capability"

        terminal = classify_terminal_outcome(
            policy=policy,
            wave_progress=wave_progress,
            prompt_contract_status=prompt_status,
            provider_capability_decision=provider_decision,
            target_holdout_satisfied=target_holdout_satisfied,
            rerun_eligible=rerun_eligible,
            behavior_delta=behavior_delta,
            evaluator_shape_count=evaluator_shape_count,
            contract_delivery_status=contract_delivery_status,
        )

        completed_at = _utc_now()
        self._sqlite.execute(
            """
            UPDATE golden_eval_remediation_campaigns
            SET status = 'completed', completed_at = ?,
                governance_decision = ?, current_wave = ?,
                prompt_contract_status = ?, prompt_contract_fingerprint = ?,
                category_metrics_json = ?, behavior_delta_json = ?,
                behavior_metrics_fingerprint = ?, provider_capability_decision = ?,
                target_holdout_satisfied = ?, rerun_eligible = ?,
                progress_json = ?, blocking_reasons_json = ?
            WHERE campaign_id = ?
            """,
            (
                completed_at,
                terminal,
                current_wave,
                prompt_status,
                prompt_fp,
                dump_json(wave_progress),
                dump_json(behavior_delta),
                behavior_delta.get("fingerprint", ""),
                provider_decision,
                1 if target_holdout_satisfied else 0,
                1 if rerun_eligible else 0,
                dump_json(
                    {
                        "wave_progress": wave_progress,
                        "evaluator_shape_count": evaluator_shape_count,
                    }
                ),
                dump_json(blocking),
                campaign_id,
            ),
        )
        self._sqlite.commit()

        rerun_run_id = None
        if auto_rerun and rerun_eligible and self._golden_eval is not None:
            rerun = self._golden_eval.execute(
                suite_id=suite_id,
                suite_version=suite_version,
                execution_request_id=rerun_request_id,
                request_reason="golden_eval_remediation_auto_rerun",
                requested_by=GOVERNANCE_ACTOR,
            )
            rerun_run_id = rerun.get("run_id")
            if rerun_run_id:
                self._sqlite.execute(
                    "UPDATE golden_eval_remediation_campaigns SET rerun_run_id = ? WHERE campaign_id = ?",
                    (rerun_run_id, campaign_id),
                )
                self._gap_service.resolve_gaps_from_rerun(str(rerun_run_id))
                self._sqlite.commit()

        payload = self.get_campaign(campaign_id)
        assert payload is not None
        payload["governance_decision"] = terminal
        payload["blocking_reasons"] = blocking
        payload["rejected_tasks"] = rejected
        payload["rerun_run_id"] = rerun_run_id
        return payload

    def _blocked(self, decision: str, reason: str) -> dict[str, Any]:
        return {
            "decision": decision,
            "governance_actor": GOVERNANCE_ACTOR,
            "blocking_reasons": [reason],
        }


def default_async_battle_executor(
    agent_loop: Any,
    campaign_service: GoldenEvalRemediationCampaignService,
    *,
    target_stage: str | None = None,
) -> BattleExecutor:
    async def _execute(
        prompt: str,
        domain: str,
        difficulty: str,
        metadata: dict[str, Any],
    ) -> dict[str, Any]:
        raw_contract = (
            metadata.get("response_contract")
            or metadata.get("expected_output_contract")
            or {}
        )
        require_contract = bool(
            metadata.get("require_response_contract")
            or raw_contract.get("expected_output_mode")
        )
        # D-096V preflight: block before provider when contract required but missing/invalid.
        compiled_for_audit = None
        if require_contract:
            if not raw_contract.get("expected_output_mode"):
                raise MainAgentPromptContractError("missing_response_contract")
            try:
                compiled_for_audit = compile_main_agent_response_contract(dict(raw_contract))
            except ResponseContractValidationError as exc:
                raise MainAgentPromptContractError("conflicting_response_contract") from exc

        response = await agent_loop.submit_task(
            prompt=prompt,
            task_type="battle",
            difficulty=difficulty,
            domain=domain,
            skill_ids=None,
            response_contract=raw_contract if require_contract else None,
            require_response_contract=require_contract,
        )
        classified = campaign_service.classify_battle_outcome(
            task_id=response.task_id,
            truth_audit_required=bool(
                metadata.get("truth_audit_required")
            ),
            target_stage=target_stage,
        )
        raw_output = str(response.output or "")
        behavior_metrics = {}
        if require_contract:
            behavior_metrics = build_behavior_metrics(
                raw_output=raw_output,
                response_contract=raw_contract,
                sqlite=campaign_service._sqlite,
                task_id=response.task_id,
                evaluation_contract=metadata.get("evaluation_contract") or {},
                truth_audit_required=bool(metadata.get("truth_audit_required")),
                pece_evaluator_decision=classified.get("pece_evaluator_decision"),
                pece_truth_decision=classified.get("pece_truth_decision"),
            )
        # Audit from the known metadata contract — do not depend on battle_task_id
        # being linked yet (that write happens after this executor returns).
        if compiled_for_audit is not None:
            audit = audit_prompt_components(
                battle_id=response.task_id,
                base_governance=(
                    "You are AgentMon, a local-first AI creature completing user tasks. "
                    "Answer clearly and admit uncertainty when needed."
                ),
                response_contract=compiled_for_audit,
                task_text=prompt,
            )
            prompt_audit_decision = audit.decision
        else:
            prompt_audit_decision = ""
        provenance = {
            "response_contract_fingerprint": metadata.get("response_contract_fingerprint", "")
            or (compiled_for_audit.fingerprint if compiled_for_audit else ""),
            "raw_response_fingerprint": _stable_digest(raw_output)[:32],
            "retrieved_lesson_ids": metadata.get("retrieved_lesson_ids") or [],
            "selected_move_ids": metadata.get("selected_move_ids") or [],
            "contract_delivery_status": "delivered" if compiled_for_audit else "missing",
        }
        return {
            **classified,
            **metadata,
            "selection_mode": response.selection_mode,
            "behavior_metrics": behavior_metrics,
            "prompt_audit_decision": prompt_audit_decision,
            "context_provenance": provenance,
            "raw_output": raw_output,
        }

    return _execute
