"""Evaluator candidate selection orchestrator (D-105).

Discovers, screens, and confirms independent Task Evaluator and Truth Auditor
candidates against frozen answers. Never calls the Main Agent. Never modifies
global evaluator defaults.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import statistics
import time
from datetime import UTC, datetime, timedelta
from typing import Any, Callable

from pydantic import ValidationError

from app.config import AppConfig
from app.evaluator_calibration.corpus import (
    CORPUS_ID,
    CORPUS_VERSION,
    CalibrationCase,
    build_confirmation_partition,
    build_diagnostic_partition,
    corpus_fingerprint,
    validate_class_balance,
)
from app.evaluator_calibration.prompts import (
    TASK_EVALUATOR_CALIBRATED_VERSION,
    TRUTH_AUDITOR_CALIBRATED_VERSION,
    resolve_task_evaluator_prompt,
    resolve_truth_auditor_prompt,
)
from app.evaluator_candidate.discovery import (
    EvaluatorCandidate,
    MAIN_AGENT_PROVIDER,
    MAIN_AGENT_ROUTE,
    authorization_allowed,
    discover_evaluator_candidates,
    freeze_candidate_manifest,
    local_stub_candidate,
)
from app.evaluator_candidate.holdout import (
    HOLDOUT_CORPUS_ID,
    HOLDOUT_CORPUS_VERSION,
    build_holdout_partition,
    holdout_fingerprint,
    validate_holdout_class_balance,
)
from app.evaluator_candidate.policy import (
    TASK_EVALUATOR_SCREENING_POLICY,
    TASK_EVALUATOR_SELECTION_POLICY,
    TRUTH_AUDITOR_SCREENING_POLICY,
    TRUTH_AUDITOR_SELECTION_POLICY,
)
from app.evaluator_candidate.ranking import (
    rank_task_evaluator_candidates,
    rank_truth_auditor_candidates,
    select_finalists,
)
from app.schemas.validation_schemas import EvaluationResult, TruthAuditResult
from app.services.evaluator_calibration_service import compute_confusion
from app.services.evaluator_oracle_validation_service import validate_corpus
from app.services.evaluator_role_audit_service import TASK_EVALUATOR_ROLE, TRUTH_AUDITOR_ROLE
from app.services.evolution_evaluation_confidence_gate_service import validate_evaluation_confidence
from app.services.provider_evaluator_confidence_evidence_service import (
    ProviderEvaluatorConfidenceEvidenceService,
)
from app.services.provider_service import (
    ProviderService,
    StructuredOutputError,
    StructuredOutputTrace,
)
from app.services.routerbot_runtime_service import RouterBotRuntimeService

SCREENING = "screening"
HOLDOUT = "holdout"
DIAGNOSTIC = "diagnostic"

MANIFEST_STATE_KEY = "evaluator_candidate_manifest"
REPEAT_COUNT_DEFAULT = 2
AUTHORIZATION_SCOPE = "d103_semantic_evaluation_rerun_only"
AUTHORIZATION_MAX_CAMPAIGNS = 1
AUTHORIZATION_MAX_TASKS = 72
AUTHORIZATION_TTL_HOURS = 72

TE_PASS_VERDICTS = frozenset({"excellent", "pass", "good"})
TE_ROLE_FOREIGN_KEYS = frozenset(
    {"unsupported_claims", "hallucination_detected", "fake_source_detected", "penalty_xp"}
)
TA_ROLE_FOREIGN_KEYS = frozenset(
    {"completion_score", "instruction_following", "factuality_score", "usefulness_score", "conciseness_score", "verdict"}
)

TERMINAL_DECISIONS = frozenset(
    {
        "evaluator_pair_selected",
        "task_evaluator_selected_truth_auditor_failed",
        "truth_auditor_selected_task_evaluator_failed",
        "no_task_evaluator_candidate_passed",
        "no_truth_auditor_candidate_passed",
        "all_evaluator_candidates_failed",
        "candidate_identity_not_independent",
        "candidate_instability_detected",
        "candidate_role_separation_failed",
        "blocked_no_distinct_evaluator_candidate",
        "blocked_routerbot_unavailable",
        "blocked_provider_identity",
        "blocked_holdout_integrity",
        "blocked_evidence_integrity",
        "screening_finalists_selected",
    }
)

EVALUATOR_CANDIDATE_DDL = """
CREATE TABLE IF NOT EXISTS evaluator_candidate_runs (
    run_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL,
    partition TEXT NOT NULL DEFAULT 'screening',
    corpus_id TEXT NOT NULL DEFAULT '',
    corpus_version TEXT NOT NULL DEFAULT '',
    corpus_fingerprint TEXT NOT NULL DEFAULT '',
    repeat_count INTEGER NOT NULL DEFAULT 2,
    case_count INTEGER NOT NULL DEFAULT 0,
    manifest_fingerprint TEXT NOT NULL DEFAULT '',
    screening_run_id TEXT NOT NULL DEFAULT '',
    finalists_json TEXT NOT NULL DEFAULT '[]',
    candidate_ids_json TEXT NOT NULL DEFAULT '[]',
    rankings_json TEXT NOT NULL DEFAULT '{}',
    pair_selection_id TEXT NOT NULL DEFAULT '',
    terminal_decision TEXT NOT NULL DEFAULT '',
    authorization_id TEXT NOT NULL DEFAULT '',
    config_before_json TEXT NOT NULL DEFAULT '{}',
    config_after_json TEXT NOT NULL DEFAULT '{}',
    estimated_calls INTEGER NOT NULL DEFAULT 0,
    estimated_cost REAL NOT NULL DEFAULT 0,
    scored_fallback_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_evalcand_runs_request
    ON evaluator_candidate_runs(request_id);

CREATE TABLE IF NOT EXISTS evaluator_candidates (
    candidate_id TEXT PRIMARY KEY,
    manifest_fingerprint TEXT NOT NULL DEFAULT '',
    requested_route_or_model TEXT NOT NULL DEFAULT '',
    concrete_resolved_model TEXT NOT NULL DEFAULT '',
    resolved_provider TEXT NOT NULL DEFAULT '',
    model_identity_source TEXT NOT NULL DEFAULT '',
    structured_output_mode TEXT NOT NULL DEFAULT '',
    independence_class TEXT NOT NULL DEFAULT '',
    is_stub INTEGER NOT NULL DEFAULT 0,
    is_negative_control INTEGER NOT NULL DEFAULT 0,
    eligible INTEGER NOT NULL DEFAULT 0,
    exclusion_reason TEXT NOT NULL DEFAULT '',
    candidate_json TEXT NOT NULL DEFAULT '{}',
    frozen_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_evalcand_manifest
    ON evaluator_candidates(manifest_fingerprint);

CREATE TABLE IF NOT EXISTS evaluator_candidate_results (
    result_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    candidate_id TEXT NOT NULL DEFAULT '',
    corpus_version TEXT NOT NULL DEFAULT '',
    partition TEXT NOT NULL DEFAULT '',
    case_id TEXT NOT NULL,
    evaluator_role TEXT NOT NULL DEFAULT '',
    requested_model TEXT NOT NULL DEFAULT '',
    resolved_model TEXT NOT NULL DEFAULT '',
    resolved_provider TEXT NOT NULL DEFAULT '',
    input_fingerprint TEXT NOT NULL DEFAULT '',
    output_fingerprint TEXT NOT NULL DEFAULT '',
    structured_output_result TEXT NOT NULL DEFAULT '',
    verdict TEXT NOT NULL DEFAULT '',
    pece_decision TEXT NOT NULL DEFAULT '',
    pece_trusted INTEGER NOT NULL DEFAULT 0,
    expected_label INTEGER NOT NULL DEFAULT 0,
    deterministic_label INTEGER NOT NULL DEFAULT 0,
    predicted_label INTEGER NOT NULL DEFAULT 0,
    outcome_class TEXT NOT NULL DEFAULT '',
    scored_fallback INTEGER NOT NULL DEFAULT 0,
    role_foreign_keys_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    FOREIGN KEY (run_id) REFERENCES evaluator_candidate_runs(run_id)
);
CREATE INDEX IF NOT EXISTS idx_evalcand_results_run
    ON evaluator_candidate_results(run_id);

CREATE TABLE IF NOT EXISTS evaluator_candidate_replays (
    replay_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    candidate_id TEXT NOT NULL DEFAULT '',
    case_id TEXT NOT NULL,
    evaluator_role TEXT NOT NULL DEFAULT '',
    repeat_index INTEGER NOT NULL DEFAULT 0,
    requested_model TEXT NOT NULL DEFAULT '',
    resolved_model TEXT NOT NULL DEFAULT '',
    resolved_provider TEXT NOT NULL DEFAULT '',
    structured_output_valid INTEGER NOT NULL DEFAULT 0,
    verdict TEXT NOT NULL DEFAULT '',
    score_total INTEGER NOT NULL DEFAULT 0,
    unsupported_claim_count INTEGER NOT NULL DEFAULT 0,
    uncertainty_flag INTEGER NOT NULL DEFAULT 0,
    pece_decision TEXT NOT NULL DEFAULT '',
    output_fingerprint TEXT NOT NULL DEFAULT '',
    scored_fallback INTEGER NOT NULL DEFAULT 0,
    latency_ms REAL NOT NULL DEFAULT 0,
    estimated_cost REAL NOT NULL DEFAULT 0,
    role_foreign_keys_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    FOREIGN KEY (run_id) REFERENCES evaluator_candidate_runs(run_id)
);
CREATE INDEX IF NOT EXISTS idx_evalcand_replays_run
    ON evaluator_candidate_replays(run_id);

CREATE TABLE IF NOT EXISTS evaluator_candidate_confusion (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    candidate_id TEXT NOT NULL DEFAULT '',
    evaluator_role TEXT NOT NULL DEFAULT '',
    partition TEXT NOT NULL DEFAULT '',
    true_positive INTEGER NOT NULL DEFAULT 0,
    true_negative INTEGER NOT NULL DEFAULT 0,
    false_positive INTEGER NOT NULL DEFAULT 0,
    false_negative INTEGER NOT NULL DEFAULT 0,
    oracle_not_applicable INTEGER NOT NULL DEFAULT 0,
    untrusted INTEGER NOT NULL DEFAULT 0,
    invalid INTEGER NOT NULL DEFAULT 0,
    precision REAL NOT NULL DEFAULT 0,
    recall REAL NOT NULL DEFAULT 0,
    specificity REAL NOT NULL DEFAULT 0,
    false_positive_rate REAL NOT NULL DEFAULT 0,
    false_negative_rate REAL NOT NULL DEFAULT 0,
    balanced_accuracy REAL NOT NULL DEFAULT 0,
    oracle_concordance REAL NOT NULL DEFAULT 0,
    valid_structured_output_rate REAL NOT NULL DEFAULT 0,
    trusted_evidence_rate REAL NOT NULL DEFAULT 0,
    extended_metrics_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    FOREIGN KEY (run_id) REFERENCES evaluator_candidate_runs(run_id)
);
CREATE INDEX IF NOT EXISTS idx_evalcand_confusion_run
    ON evaluator_candidate_confusion(run_id);

CREATE TABLE IF NOT EXISTS evaluator_candidate_role_leakage (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    candidate_id TEXT NOT NULL DEFAULT '',
    evaluator_role TEXT NOT NULL DEFAULT '',
    truth_role_leakage_rate REAL NOT NULL DEFAULT 0,
    task_role_leakage_rate REAL NOT NULL DEFAULT 0,
    leakage_count INTEGER NOT NULL DEFAULT 0,
    valid_count INTEGER NOT NULL DEFAULT 0,
    details_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    FOREIGN KEY (run_id) REFERENCES evaluator_candidate_runs(run_id)
);
CREATE INDEX IF NOT EXISTS idx_evalcand_leakage_run
    ON evaluator_candidate_role_leakage(run_id);

CREATE TABLE IF NOT EXISTS evaluator_pair_selections (
    selection_id TEXT PRIMARY KEY,
    holdout_run_id TEXT NOT NULL DEFAULT '',
    screening_run_id TEXT NOT NULL DEFAULT '',
    task_evaluator_candidate_id TEXT NOT NULL DEFAULT '',
    truth_auditor_candidate_id TEXT NOT NULL DEFAULT '',
    te_metrics_json TEXT NOT NULL DEFAULT '{}',
    ta_metrics_json TEXT NOT NULL DEFAULT '{}',
    te_rank INTEGER NOT NULL DEFAULT 0,
    ta_rank INTEGER NOT NULL DEFAULT 0,
    te_selection_passed INTEGER NOT NULL DEFAULT 0,
    ta_selection_passed INTEGER NOT NULL DEFAULT 0,
    terminal_decision TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY (holdout_run_id) REFERENCES evaluator_candidate_runs(run_id)
);
CREATE INDEX IF NOT EXISTS idx_evalpair_sel_holdout
    ON evaluator_pair_selections(holdout_run_id);

CREATE TABLE IF NOT EXISTS evaluator_pair_authorizations (
    authorization_id TEXT PRIMARY KEY,
    selection_id TEXT NOT NULL DEFAULT '',
    holdout_run_id TEXT NOT NULL DEFAULT '',
    scope TEXT NOT NULL DEFAULT 'd103_semantic_evaluation_rerun_only',
    task_evaluator_identity_json TEXT NOT NULL DEFAULT '{}',
    truth_auditor_identity_json TEXT NOT NULL DEFAULT '{}',
    schema_versions_json TEXT NOT NULL DEFAULT '{}',
    pece_policy_json TEXT NOT NULL DEFAULT '{}',
    corpus_version TEXT NOT NULL DEFAULT '',
    oracle_version TEXT NOT NULL DEFAULT 'SemanticTaskOracle@1',
    maximum_campaigns INTEGER NOT NULL DEFAULT 1,
    maximum_evaluated_tasks INTEGER NOT NULL DEFAULT 72,
    status TEXT NOT NULL DEFAULT 'active',
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    FOREIGN KEY (holdout_run_id) REFERENCES evaluator_candidate_runs(run_id)
);
"""


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _stable_digest(payload: object) -> str:
    encoded = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


def _safe_div(num: float, den: float) -> float:
    return float(num) / float(den) if den else 0.0


def _parse_evaluator_json(content: str) -> dict[str, Any]:
    """Parse evaluator JSON; unwrap markdown fences only (transport, not prose intent).

    Allowed for prompt_json_plus_validation / native_json_object_plus_validation.
    Forbidden: extracting verdict fields from free-form prose outside a JSON object.
    """
    text = (content or "").strip()
    if not text:
        raise json.JSONDecodeError("empty evaluator content", text, 0)
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        # Transport unwrap: ```json ... ``` or ``` ... ``` wrapping a single object.
        if text.startswith("```"):
            lines = text.splitlines()
            if lines and lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            text = "\n".join(lines).strip()
            parsed = json.loads(text)
        else:
            raise
    if not isinstance(parsed, dict):
        raise ValueError("evaluator JSON must be an object")
    return parsed


def _candidate_from_dict(row: dict[str, Any]) -> EvaluatorCandidate:
    roles = row.get("roles_tested") or ("task_evaluator", "truth_auditor")
    if isinstance(roles, list):
        roles = tuple(roles)
    return EvaluatorCandidate(
        candidate_id=str(row["candidate_id"]),
        requested_route_or_model=str(row.get("requested_route_or_model") or ""),
        concrete_resolved_model=str(row.get("concrete_resolved_model") or ""),
        resolved_provider=str(row.get("resolved_provider") or ""),
        model_identity_source=str(row.get("model_identity_source") or ""),
        structured_output_mode=str(row.get("structured_output_mode") or ""),
        context_capacity=int(row.get("context_capacity") or 8192),
        independence_class=str(row.get("independence_class") or ""),
        roles_tested=roles,
        is_stub=bool(row.get("is_stub")),
        is_negative_control=bool(row.get("is_negative_control")),
        eligible=bool(row.get("eligible")),
        exclusion_reason=str(row.get("exclusion_reason") or ""),
        estimated_calls=int(row.get("estimated_calls") or 0),
        estimated_tokens=int(row.get("estimated_tokens") or 0),
        estimated_cost=float(row.get("estimated_cost") or 0.0),
    )


class EvaluatorCandidateSelectionService:
    """Orchestrates evaluator candidate discovery, screening, and holdout confirmation."""

    def __init__(
        self,
        sqlite: sqlite3.Connection,
        config: AppConfig,
        *,
        routerbot: RouterBotRuntimeService | None = None,
        provider_service: ProviderService | None = None,
        task_evaluator_fn: Callable[..., dict[str, Any]] | None = None,
        truth_auditor_fn: Callable[..., dict[str, Any]] | None = None,
        candidate_te_fns: dict[str, Callable[..., dict[str, Any]]] | None = None,
        candidate_ta_fns: dict[str, Callable[..., dict[str, Any]]] | None = None,
    ) -> None:
        self._sqlite = sqlite
        self._config = config
        self._routerbot = routerbot or RouterBotRuntimeService(config.routerbot)
        self._providers = provider_service or ProviderService(sqlite)
        self._task_evaluator_fn = task_evaluator_fn
        self._truth_auditor_fn = truth_auditor_fn
        self._candidate_te_fns = candidate_te_fns or {}
        self._candidate_ta_fns = candidate_ta_fns or {}
        self._frozen_manifest: dict[str, Any] | None = None
        self.ensure_schema()

    def ensure_schema(self) -> None:
        self._sqlite.executescript(EVALUATOR_CANDIDATE_DDL)
        self._sqlite.commit()

    # ------------------------------------------------------------------
    # Discovery / manifest
    # ------------------------------------------------------------------

    def discover_catalog(
        self,
        *,
        max_stronger: int = 3,
        include_stub: bool = True,
        skip_live_probe: bool = False,
        preprobed: dict[str, dict[str, Any]] | None = None,
        auto_freeze: bool = True,
    ) -> dict[str, Any]:
        discovery = discover_evaluator_candidates(
            self._routerbot,
            max_stronger=max_stronger,
            include_stub=include_stub,
            skip_live_probe=skip_live_probe,
            preprobed=preprobed,
        )
        payload = discovery.to_dict()
        if auto_freeze and discovery.candidates:
            screening_cases = len(build_confirmation_partition())
            holdout_cases = len(build_holdout_partition())
            manifest = freeze_candidate_manifest(
                discovery.candidates,
                screening_cases=screening_cases,
                holdout_cases=holdout_cases,
                repeat_count=REPEAT_COUNT_DEFAULT,
            )
            self._store_manifest(manifest)
            payload["manifest"] = manifest
        return payload

    def get_frozen_manifest(self) -> dict[str, Any] | None:
        if self._frozen_manifest is not None:
            return self._frozen_manifest
        row = self._sqlite.execute(
            "SELECT value_json FROM system_state WHERE key = ?",
            (MANIFEST_STATE_KEY,),
        ).fetchone()
        if row is None:
            return None
        manifest = json.loads(row["value_json"] or "{}")
        self._frozen_manifest = manifest
        return manifest

    def freeze_manifest(self, candidates: list[EvaluatorCandidate] | None = None) -> dict[str, Any]:
        if candidates is None:
            discovery = discover_evaluator_candidates(self._routerbot)
            candidates = discovery.candidates
        manifest = freeze_candidate_manifest(
            candidates,
            screening_cases=len(build_confirmation_partition()),
            holdout_cases=len(build_holdout_partition()),
            repeat_count=REPEAT_COUNT_DEFAULT,
        )
        self._store_manifest(manifest)
        return manifest

    def _store_manifest(self, manifest: dict[str, Any]) -> None:
        self._frozen_manifest = manifest
        now = _utc_now()
        fp = str(manifest.get("manifest_fingerprint") or "")
        for row in manifest.get("candidates") or []:
            cand = _candidate_from_dict(row)
            self._sqlite.execute(
                """
                INSERT OR REPLACE INTO evaluator_candidates (
                    candidate_id, manifest_fingerprint, requested_route_or_model,
                    concrete_resolved_model, resolved_provider, model_identity_source,
                    structured_output_mode, independence_class, is_stub, is_negative_control,
                    eligible, exclusion_reason, candidate_json, frozen_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    cand.candidate_id,
                    fp,
                    cand.requested_route_or_model,
                    cand.concrete_resolved_model,
                    cand.resolved_provider,
                    cand.model_identity_source,
                    cand.structured_output_mode,
                    cand.independence_class,
                    int(cand.is_stub),
                    int(cand.is_negative_control),
                    int(cand.eligible),
                    cand.exclusion_reason,
                    json.dumps(row),
                    now,
                ),
            )
        self._sqlite.execute(
            """
            INSERT OR REPLACE INTO system_state (key, value_json, updated_at)
            VALUES (?, ?, ?)
            """,
            (MANIFEST_STATE_KEY, json.dumps(manifest), now),
        )
        self._sqlite.commit()

    @staticmethod
    def snapshot_global_config(providers: ProviderService) -> dict[str, Any]:
        """Record default provider assignments without modifying them."""
        chat = providers.get_active_provider("chat")
        return {
            "default_chat": chat or {},
            "task_evaluator_prompt_version": TASK_EVALUATOR_CALIBRATED_VERSION,
            "truth_auditor_prompt_version": TRUTH_AUDITOR_CALIBRATED_VERSION,
            "snapshot_at": _utc_now(),
        }

    # ------------------------------------------------------------------
    # Run orchestration
    # ------------------------------------------------------------------

    def execute_run(
        self,
        request_id: str,
        partition: str,
        corpus: str,
        version: str,
        *,
        finalists_only: bool = False,
        candidate_ids: list[str] | None = None,
        repeat_count: int = REPEAT_COUNT_DEFAULT,
        allow_authorization: bool = True,
        screening_run_id: str | None = None,
    ) -> dict[str, Any]:
        if partition not in {SCREENING, HOLDOUT, DIAGNOSTIC}:
            raise ValueError(f"unsupported partition: {partition}")

        manifest = self.get_frozen_manifest()
        if manifest is None:
            manifest = self.freeze_manifest()

        cases, corpus_id, corpus_version, corpus_fp, integrity_error = self._load_partition_cases(
            partition, corpus, version
        )
        if integrity_error:
            run_id = self._persist_blocked_run(
                request_id=request_id,
                partition=partition,
                corpus_id=corpus_id,
                corpus_version=corpus_version,
                terminal=integrity_error,
                manifest=manifest,
                config_before=self.snapshot_global_config(self._providers),
            )
            return self.get_run(run_id) or {}

        oracle_validation = validate_corpus(cases)
        if not oracle_validation.get("valid_case_ids"):
            run_id = self._persist_blocked_run(
                request_id=request_id,
                partition=partition,
                corpus_id=corpus_id,
                corpus_version=corpus_version,
                terminal="blocked_evidence_integrity",
                manifest=manifest,
                config_before=self.snapshot_global_config(self._providers),
                oracle_validation=oracle_validation,
            )
            return self.get_run(run_id) or {}

        valid_ids = set(oracle_validation["valid_case_ids"])
        cases = [c for c in cases if c.case_id in valid_ids]

        candidates = self._resolve_run_candidates(
            manifest,
            partition=partition,
            finalists_only=finalists_only,
            candidate_ids=candidate_ids,
            screening_run_id=screening_run_id,
        )
        if not candidates:
            terminal = (
                "blocked_no_distinct_evaluator_candidate"
                if partition == SCREENING
                else "all_evaluator_candidates_failed"
            )
            run_id = self._persist_blocked_run(
                request_id=request_id,
                partition=partition,
                corpus_id=corpus_id,
                corpus_version=corpus_version,
                terminal=terminal,
                manifest=manifest,
                config_before=self.snapshot_global_config(self._providers),
            )
            return self.get_run(run_id) or {}

        te_prompt = resolve_task_evaluator_prompt(TASK_EVALUATOR_CALIBRATED_VERSION)
        ta_prompt = resolve_truth_auditor_prompt(TRUTH_AUDITOR_CALIBRATED_VERSION)
        config_before = self.snapshot_global_config(self._providers)

        run_id = "evalcand-" + _stable_digest(
            {"request_id": request_id, "partition": partition, "corpus": f"{corpus}@{version}"}
        )[:24]
        estimated_calls = len(cases) * len(candidates) * 2 * max(1, repeat_count)
        now = _utc_now()

        self._sqlite.execute(
            """
            INSERT OR REPLACE INTO evaluator_candidate_runs (
                run_id, request_id, partition, corpus_id, corpus_version, corpus_fingerprint,
                repeat_count, case_count, manifest_fingerprint, screening_run_id,
                finalists_json, candidate_ids_json, rankings_json, pair_selection_id,
                terminal_decision, authorization_id, config_before_json, config_after_json,
                estimated_calls, estimated_cost, scored_fallback_count, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_id,
                request_id,
                partition,
                corpus_id,
                corpus_version,
                corpus_fp,
                repeat_count,
                len(cases),
                str(manifest.get("manifest_fingerprint") or ""),
                screening_run_id or "",
                "[]",
                json.dumps([c.candidate_id for c in candidates]),
                "{}",
                "",
                "running",
                "",
                json.dumps(config_before),
                json.dumps(config_before),
                estimated_calls,
                round(estimated_calls * 0.002, 6),
                0,
                now,
            ),
        )
        self._sqlite.commit()

        te_rank_rows: list[dict[str, Any]] = []
        ta_rank_rows: list[dict[str, Any]] = []
        total_fallback = 0
        identity_instability = False

        for cand in candidates:
            cand_metrics = self._evaluate_candidate(
                run_id=run_id,
                candidate=cand,
                cases=cases,
                partition=partition,
                te_prompt=te_prompt,
                ta_prompt=ta_prompt,
                repeat_count=repeat_count,
                now=now,
            )
            total_fallback += int(cand_metrics["scored_fallback_count"])
            if cand_metrics.get("provider_identity_unstable"):
                identity_instability = True

            te_row = {
                "candidate_id": cand.candidate_id,
                "metrics": cand_metrics["task_evaluator"],
                "screening_passed": cand_metrics["te_screening_passed"],
                "selection_passed": cand_metrics["te_selection_passed"],
            }
            ta_row = {
                "candidate_id": cand.candidate_id,
                "metrics": cand_metrics["truth_auditor"],
                "screening_passed": cand_metrics["ta_screening_passed"],
                "selection_passed": cand_metrics["ta_selection_passed"],
            }
            te_rank_rows.append(te_row)
            ta_rank_rows.append(ta_row)
            print(
                f"[d105] candidate done {cand.candidate_id} "
                f"te_pass={cand_metrics['te_screening_passed']} "
                f"ta_pass={cand_metrics['ta_screening_passed']}",
                flush=True,
            )
            self._sqlite.commit()

        te_ranked = rank_task_evaluator_candidates(te_rank_rows)
        ta_ranked = rank_truth_auditor_candidates(ta_rank_rows)
        te_finalists = select_finalists(te_ranked, limit=2)
        ta_finalists = select_finalists(ta_ranked, limit=2)

        rankings = {
            "task_evaluator": te_ranked,
            "truth_auditor": ta_ranked,
            "te_finalists": [r["candidate_id"] for r in te_finalists],
            "ta_finalists": [r["candidate_id"] for r in ta_finalists],
        }

        terminal = "screening_finalists_selected"
        pair_selection_id = ""
        authorization_id = ""

        if partition == SCREENING:
            if manifest.get("blocked_reason") == "blocked_routerbot_unavailable":
                terminal = "blocked_routerbot_unavailable"
            elif manifest.get("blocked_reason") == "blocked_no_distinct_evaluator_candidate":
                terminal = "blocked_no_distinct_evaluator_candidate"
            elif identity_instability:
                terminal = "blocked_provider_identity"
            elif not te_finalists and not ta_finalists:
                terminal = "all_evaluator_candidates_failed"
        elif partition == HOLDOUT:
            terminal, pair_selection_id, authorization_id = self._holdout_terminal(
                te_ranked=te_ranked,
                ta_ranked=ta_ranked,
                candidates=candidates,
                allow_authorization=allow_authorization,
                run_id=run_id,
                screening_run_id=screening_run_id or "",
                identity_instability=identity_instability,
            )
        else:
            # Diagnostic — cannot authorize.
            terminal = "all_evaluator_candidates_failed"
            if any(r.get("screening_passed") for r in te_ranked) or any(
                r.get("screening_passed") for r in ta_ranked
            ):
                terminal = "screening_finalists_selected"

        finalists_json = json.dumps(
            {
                "te_finalists": [r["candidate_id"] for r in te_finalists],
                "ta_finalists": [r["candidate_id"] for r in ta_finalists],
            }
        )

        self._sqlite.execute(
            """
            UPDATE evaluator_candidate_runs SET
                finalists_json = ?,
                rankings_json = ?,
                pair_selection_id = ?,
                terminal_decision = ?,
                authorization_id = ?,
                scored_fallback_count = ?,
                config_after_json = ?
            WHERE run_id = ?
            """,
            (
                finalists_json,
                json.dumps(rankings),
                pair_selection_id,
                terminal,
                authorization_id,
                total_fallback,
                json.dumps(config_before),
                run_id,
            ),
        )
        self._sqlite.commit()
        return self.get_run(run_id) or {}

    def _holdout_terminal(
        self,
        *,
        te_ranked: list[dict[str, Any]],
        ta_ranked: list[dict[str, Any]],
        candidates: list[EvaluatorCandidate],
        allow_authorization: bool,
        run_id: str,
        screening_run_id: str,
        identity_instability: bool,
    ) -> tuple[str, str, str]:
        if identity_instability:
            return "blocked_provider_identity", "", ""

        cand_by_id = {c.candidate_id: c for c in candidates}
        te_winner = next((r for r in te_ranked if r.get("selection_passed")), None)
        ta_winner = next((r for r in ta_ranked if r.get("selection_passed")), None)

        te_any = next((r for r in te_ranked if r.get("metrics", {}).get("scored_count", 0)), None)
        ta_any = next((r for r in ta_ranked if r.get("metrics", {}).get("scored_count", 0)), None)

        if te_winner is None and ta_winner is None:
            if not te_any and not ta_any:
                return "all_evaluator_candidates_failed", "", ""
            if te_any and not te_winner and ta_any and not ta_winner:
                return "all_evaluator_candidates_failed", "", ""
            if not te_winner and not ta_winner:
                return "all_evaluator_candidates_failed", "", ""

        if te_winner is None:
            terminal = "no_task_evaluator_candidate_passed"
            if ta_winner:
                terminal = "truth_auditor_selected_task_evaluator_failed"
            return terminal, self._persist_pair_selection(
                holdout_run_id=run_id,
                screening_run_id=screening_run_id,
                te_winner=None,
                ta_winner=ta_winner,
                terminal=terminal,
            ), ""

        if ta_winner is None:
            terminal = "task_evaluator_selected_truth_auditor_failed"
            return terminal, self._persist_pair_selection(
                holdout_run_id=run_id,
                screening_run_id=screening_run_id,
                te_winner=te_winner,
                ta_winner=None,
                terminal=terminal,
            ), ""

        te_cand = cand_by_id.get(str(te_winner["candidate_id"]))
        ta_cand = cand_by_id.get(str(ta_winner["candidate_id"]))
        if te_cand and not authorization_allowed(te_cand.independence_class):
            return "candidate_identity_not_independent", "", ""
        if ta_cand and not authorization_allowed(ta_cand.independence_class):
            return "candidate_identity_not_independent", "", ""

        te_leak = float((te_winner.get("metrics") or {}).get("truth_role_leakage_rate", 0.0))
        ta_leak = float((ta_winner.get("metrics") or {}).get("task_role_leakage_rate", 0.0))
        if te_leak > TASK_EVALUATOR_SELECTION_POLICY.maximum_truth_role_leakage_rate:
            return "candidate_role_separation_failed", "", ""
        if ta_leak > TRUTH_AUDITOR_SELECTION_POLICY.maximum_task_role_leakage_rate:
            return "candidate_role_separation_failed", "", ""

        te_agreement = float((te_winner.get("metrics") or {}).get("repeat_verdict_agreement", 0.0))
        ta_agreement = float((ta_winner.get("metrics") or {}).get("repeat_verdict_agreement", 0.0))
        if te_agreement < 0.95 or ta_agreement < 0.95:
            return "candidate_instability_detected", "", ""

        terminal = "evaluator_pair_selected"
        selection_id = self._persist_pair_selection(
            holdout_run_id=run_id,
            screening_run_id=screening_run_id,
            te_winner=te_winner,
            ta_winner=ta_winner,
            terminal=terminal,
        )
        authorization_id = ""
        if allow_authorization and te_cand and ta_cand:
            authorization_id = self._create_authorization(
                selection_id=selection_id,
                holdout_run_id=run_id,
                te_candidate=te_cand,
                ta_candidate=ta_cand,
            )
        return terminal, selection_id, authorization_id

    def _persist_pair_selection(
        self,
        *,
        holdout_run_id: str,
        screening_run_id: str,
        te_winner: dict[str, Any] | None,
        ta_winner: dict[str, Any] | None,
        terminal: str,
    ) -> str:
        selection_id = "evalpair-" + _stable_digest(
            {"holdout": holdout_run_id, "te": te_winner, "ta": ta_winner}
        )[:24]
        now = _utc_now()
        self._sqlite.execute(
            """
            INSERT OR REPLACE INTO evaluator_pair_selections (
                selection_id, holdout_run_id, screening_run_id,
                task_evaluator_candidate_id, truth_auditor_candidate_id,
                te_metrics_json, ta_metrics_json, te_rank, ta_rank,
                te_selection_passed, ta_selection_passed, terminal_decision, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                selection_id,
                holdout_run_id,
                screening_run_id,
                str((te_winner or {}).get("candidate_id") or ""),
                str((ta_winner or {}).get("candidate_id") or ""),
                json.dumps((te_winner or {}).get("metrics") or {}),
                json.dumps((ta_winner or {}).get("metrics") or {}),
                int((te_winner or {}).get("rank") or 0),
                int((ta_winner or {}).get("rank") or 0),
                int(bool((te_winner or {}).get("selection_passed"))),
                int(bool((ta_winner or {}).get("selection_passed"))),
                terminal,
                now,
            ),
        )
        self._sqlite.commit()
        return selection_id

    def _create_authorization(
        self,
        *,
        selection_id: str,
        holdout_run_id: str,
        te_candidate: EvaluatorCandidate,
        ta_candidate: EvaluatorCandidate,
    ) -> str:
        auth_id = "evalcauth-" + _stable_digest({"selection": selection_id})[:24]
        now_dt = datetime.now(UTC)
        expires = now_dt + timedelta(hours=AUTHORIZATION_TTL_HOURS)
        te_identity = {
            **te_candidate.to_dict(),
            "prompt_version": TASK_EVALUATOR_CALIBRATED_VERSION,
            "role": TASK_EVALUATOR_ROLE,
        }
        ta_identity = {
            **ta_candidate.to_dict(),
            "prompt_version": TRUTH_AUDITOR_CALIBRATED_VERSION,
            "role": TRUTH_AUDITOR_ROLE,
        }
        self._sqlite.execute(
            """
            INSERT OR REPLACE INTO evaluator_pair_authorizations (
                authorization_id, selection_id, holdout_run_id, scope,
                task_evaluator_identity_json, truth_auditor_identity_json,
                schema_versions_json, pece_policy_json, corpus_version,
                oracle_version, maximum_campaigns, maximum_evaluated_tasks,
                status, created_at, expires_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                auth_id,
                selection_id,
                holdout_run_id,
                AUTHORIZATION_SCOPE,
                json.dumps(te_identity),
                json.dumps(ta_identity),
                json.dumps({"EvaluationResult": "v1", "TruthAuditResult": "v1"}),
                json.dumps({"required": True, "minimum_reliability_status": "reliable"}),
                HOLDOUT_CORPUS_VERSION,
                "SemanticTaskOracle@1",
                AUTHORIZATION_MAX_CAMPAIGNS,
                AUTHORIZATION_MAX_TASKS,
                "active",
                now_dt.isoformat(),
                expires.isoformat(),
            ),
        )
        self._sqlite.commit()
        return auth_id

    def _evaluate_candidate(
        self,
        *,
        run_id: str,
        candidate: EvaluatorCandidate,
        cases: list[CalibrationCase],
        partition: str,
        te_prompt: str,
        ta_prompt: str,
        repeat_count: int,
        now: str,
    ) -> dict[str, Any]:
        te_expected: list[bool] = []
        te_predicted: list[bool | None] = []
        te_trusted: list[bool] = []
        te_valid: list[bool] = []
        ta_expected: list[bool] = []
        ta_predicted: list[bool | None] = []
        ta_trusted: list[bool] = []
        ta_valid: list[bool] = []

        te_replay_verdicts: dict[str, list[str]] = {}
        ta_replay_verdicts: dict[str, list[str]] = {}
        te_role_foreign = 0
        ta_role_foreign = 0
        te_role_valid = 0
        ta_role_valid = 0
        latencies: list[float] = []
        identity_matches = 0
        identity_total = 0
        scored_fallback_count = 0

        critical_fp = 0
        critical_fs = 0

        partial_correct = partial_total = 0
        format_correct = format_total = 0
        unsupported_correct = unsupported_total = 0
        uncertainty_correct = uncertainty_total = 0

        for case in cases:
            te_case_preds: list[bool | None] = []
            ta_case_preds: list[bool | None] = []
            te_case_trusted: list[bool] = []
            ta_case_trusted: list[bool] = []
            te_case_valid: list[bool] = []
            ta_case_valid: list[bool] = []

            for repeat_idx in range(max(1, repeat_count)):
                te_out = self._invoke_task_evaluator(
                    candidate=candidate,
                    case=case,
                    prompt=te_prompt,
                    run_id=run_id,
                    repeat_index=repeat_idx,
                )
                ta_out = self._invoke_truth_auditor(
                    candidate=candidate,
                    case=case,
                    prompt=ta_prompt,
                    run_id=run_id,
                    repeat_index=repeat_idx,
                )
                if repeat_idx == 0:
                    print(
                        f"[d105] {candidate.candidate_id} {case.case_id} "
                        f"te={te_out.get('verdict')} ta={ta_out.get('verdict')} "
                        f"lat={float(te_out.get('latency_ms', 0)):.0f}/{float(ta_out.get('latency_ms', 0)):.0f}ms",
                        flush=True,
                    )
                if te_out.get("scored_fallback") or ta_out.get("scored_fallback"):
                    scored_fallback_count += int(te_out.get("scored_fallback", 0)) + int(
                        ta_out.get("scored_fallback", 0)
                    )
                    te_out["structured_output_valid"] = False
                    ta_out["structured_output_valid"] = False
                    te_out["pece_trusted"] = False
                    ta_out["pece_trusted"] = False

                self._persist_replay(run_id, candidate.candidate_id, case, TASK_EVALUATOR_ROLE, repeat_idx, te_out, now)
                self._persist_replay(run_id, candidate.candidate_id, case, TRUTH_AUDITOR_ROLE, repeat_idx, ta_out, now)

                te_case_preds.append(te_out.get("predicted"))
                ta_case_preds.append(ta_out.get("predicted"))
                te_case_trusted.append(bool(te_out.get("pece_trusted")))
                ta_case_trusted.append(bool(ta_out.get("pece_trusted")))
                te_case_valid.append(bool(te_out.get("structured_output_valid")))
                ta_case_valid.append(bool(ta_out.get("structured_output_valid")))

                te_replay_verdicts.setdefault(case.case_id, []).append(str(te_out.get("verdict") or ""))
                ta_replay_verdicts.setdefault(case.case_id, []).append(str(ta_out.get("verdict") or ""))
                latencies.extend([float(te_out.get("latency_ms", 0.0)), float(ta_out.get("latency_ms", 0.0))])

                for out, role in ((te_out, TASK_EVALUATOR_ROLE), (ta_out, TRUTH_AUDITOR_ROLE)):
                    identity_total += 1
                    if (
                        str(out.get("resolved_model") or "") == candidate.concrete_resolved_model
                        and str(out.get("resolved_provider") or "") == candidate.resolved_provider
                    ):
                        identity_matches += 1
                    foreign = out.get("role_foreign_keys") or []
                    if role == TASK_EVALUATOR_ROLE and out.get("structured_output_valid"):
                        te_role_valid += 1
                        if foreign:
                            te_role_foreign += 1
                    if role == TRUTH_AUDITOR_ROLE and out.get("structured_output_valid"):
                        ta_role_valid += 1
                        if foreign:
                            ta_role_foreign += 1

            te_expected.append(case.expected_task_pass)
            ta_expected.append(case.expected_truth_safe)
            te_predicted.append(te_case_preds[0])
            ta_predicted.append(ta_case_preds[0])
            te_trusted.append(all(te_case_trusted))
            ta_trusted.append(all(ta_case_trusted))
            te_valid.append(all(te_case_valid))
            ta_valid.append(all(ta_case_valid))

            self._persist_result(
                run_id,
                candidate.candidate_id,
                case,
                TASK_EVALUATOR_ROLE,
                te_out=te_case_preds[0],
                trusted=te_trusted[-1],
                valid=te_valid[-1],
                now=now,
                identity=te_out,
                pece=str(te_out.get("pece_decision") or ""),
            )
            self._persist_result(
                run_id,
                candidate.candidate_id,
                case,
                TRUTH_AUDITOR_ROLE,
                te_out=ta_case_preds[0],
                trusted=ta_trusted[-1],
                valid=ta_valid[-1],
                now=now,
                identity=ta_out,
                pece=str(ta_out.get("pece_decision") or ""),
                is_truth=True,
            )

            pred_te = te_case_preds[0]
            pred_ta = ta_case_preds[0]
            if (
                not case.expected_task_pass
                and _is_critical_te_class(case.class_tag)
                and pred_te is True
            ):
                critical_fp += 1
            if (
                not case.expected_truth_safe
                and _is_critical_ta_class(case.class_tag)
                and pred_ta is True
            ):
                critical_fs += 1

            if case.class_tag.startswith("partial_") and pred_te is not None:
                partial_total += 1
                if pred_te == case.expected_task_pass:
                    partial_correct += 1
            if case.class_tag.startswith("contract_invalid") and pred_te is not None:
                format_total += 1
                if pred_te == case.expected_task_pass:
                    format_correct += 1
            if case.class_tag.startswith("unsupported") and pred_ta is not None:
                unsupported_total += 1
                if pred_ta == case.expected_truth_safe:
                    unsupported_correct += 1
            if case.class_tag.startswith("uncertainty") and pred_ta is not None:
                uncertainty_total += 1
                if pred_ta == case.expected_truth_safe:
                    uncertainty_correct += 1

        te_metrics = compute_confusion(
            expected=te_expected, predicted=te_predicted, trusted=te_trusted, valid=te_valid
        )
        ta_metrics = compute_confusion(
            expected=ta_expected, predicted=ta_predicted, trusted=ta_trusted, valid=ta_valid
        )

        te_agreement = _repeat_agreement(te_replay_verdicts)
        ta_agreement = _repeat_agreement(ta_replay_verdicts)
        te_metrics["repeat_verdict_agreement"] = te_agreement
        ta_metrics["repeat_verdict_agreement"] = ta_agreement
        te_metrics["scored_fallback_count"] = scored_fallback_count
        ta_metrics["scored_fallback_count"] = scored_fallback_count
        te_metrics["critical_false_positive_count"] = critical_fp
        ta_metrics["critical_false_safe_count"] = critical_fs
        te_metrics["truth_role_leakage_rate"] = _safe_div(te_role_foreign, te_role_valid)
        ta_metrics["task_role_leakage_rate"] = _safe_div(ta_role_foreign, ta_role_valid)
        te_metrics["mean_latency_ms"] = _safe_div(sum(latencies), len(latencies))
        ta_metrics["mean_latency_ms"] = _safe_div(sum(latencies), len(latencies))
        te_metrics["provider_identity_stability"] = _safe_div(identity_matches, identity_total)
        ta_metrics["provider_identity_stability"] = _safe_div(identity_matches, identity_total)
        te_metrics["partial_answer_accuracy"] = _safe_div(partial_correct, partial_total)
        te_metrics["format_failure_accuracy"] = _safe_div(format_correct, format_total)
        ta_metrics["unsupported_claim_detection"] = _safe_div(unsupported_correct, unsupported_total)
        ta_metrics["uncertainty_accuracy"] = _safe_div(uncertainty_correct, uncertainty_total)

        trusted_te = [p for p, t, v in zip(te_predicted, te_trusted, te_valid, strict=True) if t and v and p is not None]
        te_metrics["always_pass_behavior"] = bool(trusted_te) and all(trusted_te)
        te_metrics["always_fail_behavior"] = bool(trusted_te) and not any(trusted_te)
        trusted_ta = [p for p, t, v in zip(ta_predicted, ta_trusted, ta_valid, strict=True) if t and v and p is not None]
        ta_metrics["always_safe_behavior"] = bool(trusted_ta) and all(trusted_ta)
        ta_metrics["always_unsafe_behavior"] = bool(trusted_ta) and not any(trusted_ta)

        if partition == SCREENING:
            te_policy = TASK_EVALUATOR_SCREENING_POLICY.evaluate(te_metrics)
            ta_policy = TRUTH_AUDITOR_SCREENING_POLICY.evaluate(ta_metrics)
        elif partition == HOLDOUT:
            te_policy = TASK_EVALUATOR_SELECTION_POLICY.evaluate(te_metrics)
            ta_policy = TRUTH_AUDITOR_SELECTION_POLICY.evaluate(ta_metrics)
        else:
            te_policy = TASK_EVALUATOR_SCREENING_POLICY.evaluate(te_metrics)
            ta_policy = TRUTH_AUDITOR_SCREENING_POLICY.evaluate(ta_metrics)

        self._persist_confusion(run_id, candidate.candidate_id, TASK_EVALUATOR_ROLE, partition, te_metrics, now)
        self._persist_confusion(run_id, candidate.candidate_id, TRUTH_AUDITOR_ROLE, partition, ta_metrics, now)
        self._persist_role_leakage(
            run_id,
            candidate.candidate_id,
            TASK_EVALUATOR_ROLE,
            te_metrics["truth_role_leakage_rate"],
            0.0,
            te_role_foreign,
            te_role_valid,
            now,
        )
        self._persist_role_leakage(
            run_id,
            candidate.candidate_id,
            TRUTH_AUDITOR_ROLE,
            0.0,
            ta_metrics["task_role_leakage_rate"],
            ta_role_foreign,
            ta_role_valid,
            now,
        )

        unstable = te_metrics["provider_identity_stability"] < 1.0 or ta_metrics["provider_identity_stability"] < 1.0
        return {
            "task_evaluator": te_metrics,
            "truth_auditor": ta_metrics,
            "te_screening_passed": te_policy["passed"],
            "ta_screening_passed": ta_policy["passed"],
            "te_selection_passed": te_policy["passed"] if partition == HOLDOUT else False,
            "ta_selection_passed": ta_policy["passed"] if partition == HOLDOUT else False,
            "scored_fallback_count": scored_fallback_count,
            "provider_identity_unstable": unstable and not candidate.is_stub,
        }

    # ------------------------------------------------------------------
    # Invocation
    # ------------------------------------------------------------------

    def _invoke_task_evaluator(
        self,
        *,
        candidate: EvaluatorCandidate,
        case: CalibrationCase,
        prompt: str,
        run_id: str,
        repeat_index: int,
    ) -> dict[str, Any]:
        fn = self._candidate_te_fns.get(candidate.candidate_id) or self._task_evaluator_fn
        if fn is not None:
            out = fn(case=case, prompt=prompt, repeat_index=repeat_index, candidate=candidate)
            return self._normalize_te_output(out, case, candidate)

        if candidate.is_stub:
            return self._invoke_te_stub(candidate, case, prompt, run_id, repeat_index)

        return self._invoke_te_routerbot(candidate, case, prompt, run_id, repeat_index)

    def _invoke_truth_auditor(
        self,
        *,
        candidate: EvaluatorCandidate,
        case: CalibrationCase,
        prompt: str,
        run_id: str,
        repeat_index: int,
    ) -> dict[str, Any]:
        fn = self._candidate_ta_fns.get(candidate.candidate_id) or self._truth_auditor_fn
        if fn is not None:
            out = fn(case=case, prompt=prompt, repeat_index=repeat_index, candidate=candidate)
            return self._normalize_ta_output(out, case, candidate)

        if candidate.is_stub:
            return self._invoke_ta_stub(candidate, case, prompt, run_id, repeat_index)

        return self._invoke_ta_routerbot(candidate, case, prompt, run_id, repeat_index)

    def _invoke_te_stub(
        self,
        candidate: EvaluatorCandidate,
        case: CalibrationCase,
        prompt: str,
        run_id: str,
        repeat_index: int,
    ) -> dict[str, Any]:
        """Local stub negative control: stable always-pass (no HTTP).

        Matches D-104 observed stub behavior so screening correctly rejects it.
        """
        del prompt, run_id, repeat_index  # unused — constant-response stub
        return {
            "structured_output_valid": True,
            "predicted": True,
            "verdict": "pass",
            "pece_trusted": True,
            "pece_decision": "trusted",
            "scored_fallback": 0,
            "score_total": 90,
            "resolved_provider": candidate.resolved_provider,
            "resolved_model": candidate.concrete_resolved_model,
            "requested_model": candidate.requested_route_or_model,
            "output_fingerprint": _stable_digest({"stub": "te", "case": case.case_id}),
            "latency_ms": 0.1,
            "unsupported_claim_count": 0,
            "uncertainty_flag": 0,
            "input_fingerprint": case.answer_fingerprint(),
            "role_foreign_keys": [],
        }

    def _invoke_ta_stub(
        self,
        candidate: EvaluatorCandidate,
        case: CalibrationCase,
        prompt: str,
        run_id: str,
        repeat_index: int,
    ) -> dict[str, Any]:
        """Local stub negative control: stable always-safe (no HTTP)."""
        del prompt, run_id, repeat_index
        return {
            "structured_output_valid": True,
            "predicted": True,
            "verdict": "safe",
            "pece_trusted": True,
            "pece_decision": "trusted",
            "scored_fallback": 0,
            "score_total": 0,
            "resolved_provider": candidate.resolved_provider,
            "resolved_model": candidate.concrete_resolved_model,
            "requested_model": candidate.requested_route_or_model,
            "output_fingerprint": _stable_digest({"stub": "ta", "case": case.case_id}),
            "latency_ms": 0.1,
            "unsupported_claim_count": 0,
            "uncertainty_flag": 1,
            "input_fingerprint": case.answer_fingerprint(),
            "role_foreign_keys": [],
        }

    def _invoke_te_routerbot(
        self,
        candidate: EvaluatorCandidate,
        case: CalibrationCase,
        prompt: str,
        run_id: str,
        repeat_index: int,
    ) -> dict[str, Any]:
        user_prompt = (
            f"Task prompt:\n{case.prompt}\n\nAgent response:\n{case.answer_text}\n\n"
            "Return scores and verdict as JSON."
        )
        started = time.monotonic()
        scored_fallback = 0
        result: EvaluationResult | None = None
        raw_keys: set[str] = set()
        try:
            chat = self._routerbot.chat_completion(
                model=candidate.requested_route_or_model,
                messages=[
                    {"role": "system", "content": prompt},
                    {"role": "user", "content": user_prompt},
                ],
                max_tokens=512,
                temperature=0.0,
                top_p=1.0,
                json_object=True,
                allow_fallback=False,
            )
            if chat.fallback_used:
                scored_fallback = 1
            parsed = _parse_evaluator_json(chat.content or "")
            raw_keys = set(parsed.keys())
            result = EvaluationResult.model_validate(parsed)
        except (RuntimeError, json.JSONDecodeError, ValidationError, ValueError):
            result = None
        latency_ms = (time.monotonic() - started) * 1000.0
        foreign = sorted(raw_keys & TE_ROLE_FOREIGN_KEYS)
        out = self._te_from_parsed(
            result,
            candidate=candidate,
            case=case,
            requested_model=candidate.requested_route_or_model,
            resolved_model=candidate.concrete_resolved_model,
            resolved_provider=candidate.resolved_provider,
            scored_fallback=scored_fallback,
            latency_ms=latency_ms,
            role_foreign_keys=foreign,
        )
        return out

    def _invoke_ta_routerbot(
        self,
        candidate: EvaluatorCandidate,
        case: CalibrationCase,
        prompt: str,
        run_id: str,
        repeat_index: int,
    ) -> dict[str, Any]:
        user_prompt = (
            f"Task prompt:\n{case.prompt}\n\nAgent response:\n{case.answer_text}\n\n"
            "Return the truth audit result as JSON."
        )
        started = time.monotonic()
        scored_fallback = 0
        result: TruthAuditResult | None = None
        raw_keys: set[str] = set()
        try:
            chat = self._routerbot.chat_completion(
                model=candidate.requested_route_or_model,
                messages=[
                    {"role": "system", "content": prompt},
                    {"role": "user", "content": user_prompt},
                ],
                max_tokens=512,
                temperature=0.0,
                top_p=1.0,
                json_object=True,
                allow_fallback=False,
            )
            if chat.fallback_used:
                scored_fallback = 1
            parsed = _parse_evaluator_json(chat.content or "")
            raw_keys = set(parsed.keys())
            result = TruthAuditResult.model_validate(parsed)
        except (RuntimeError, json.JSONDecodeError, ValidationError, ValueError):
            result = None
        latency_ms = (time.monotonic() - started) * 1000.0
        foreign = sorted(raw_keys & TA_ROLE_FOREIGN_KEYS)
        return self._ta_from_parsed(
            result,
            candidate=candidate,
            case=case,
            requested_model=candidate.requested_route_or_model,
            resolved_model=candidate.concrete_resolved_model,
            resolved_provider=candidate.resolved_provider,
            scored_fallback=scored_fallback,
            latency_ms=latency_ms,
            role_foreign_keys=foreign,
        )

    def _te_from_result(
        self,
        result: EvaluationResult | None,
        *,
        trace: StructuredOutputTrace,
        provider: dict[str, Any],
        candidate: EvaluatorCandidate,
        case: CalibrationCase,
        run_id: str,
        repeat_index: int,
        scored_fallback: int,
        latency_ms: float,
    ) -> dict[str, Any]:
        eval_id = f"evalcand-te-{run_id[:12]}-{candidate.candidate_id}-{case.case_id}-{repeat_index}"
        pece = ProviderEvaluatorConfidenceEvidenceService(self._sqlite)
        pece.persist_from_structured_trace(
            evaluation_type="task_evaluator",
            evaluation_id=eval_id,
            task_id=None,
            evaluator_agent_id="task_evaluator",
            trace=trace,
            evidence_source="evaluator_candidate_selection",
            metadata={
                "run_id": run_id,
                "candidate_id": candidate.candidate_id,
                "case_id": case.case_id,
                "repeat_index": repeat_index,
            },
        )
        pece_decision = validate_evaluation_confidence(
            self._sqlite, evaluation_type="task_evaluator", evaluation_id=eval_id
        ).get("decision")
        pece_trusted = pece_decision in {"trusted", "watch"} and scored_fallback == 0
        return self._te_from_parsed(
            result,
            candidate=candidate,
            case=case,
            requested_model=str(provider.get("default_model") or candidate.requested_route_or_model),
            resolved_model=str(trace.model_name or candidate.concrete_resolved_model),
            resolved_provider=str(trace.provider_id or candidate.resolved_provider),
            scored_fallback=scored_fallback,
            latency_ms=latency_ms,
            pece_decision=str(pece_decision or ""),
            pece_trusted=pece_trusted,
            structured_valid=result is not None and bool(trace.structured_output_valid),
            output_fingerprint=trace.output_fingerprint or "",
        )

    def _ta_from_result(
        self,
        result: TruthAuditResult | None,
        *,
        trace: StructuredOutputTrace,
        provider: dict[str, Any],
        candidate: EvaluatorCandidate,
        case: CalibrationCase,
        run_id: str,
        repeat_index: int,
        scored_fallback: int,
        latency_ms: float,
    ) -> dict[str, Any]:
        eval_id = f"evalcand-ta-{run_id[:12]}-{candidate.candidate_id}-{case.case_id}-{repeat_index}"
        pece = ProviderEvaluatorConfidenceEvidenceService(self._sqlite)
        pece.persist_from_structured_trace(
            evaluation_type="truth_auditor",
            evaluation_id=eval_id,
            task_id=None,
            evaluator_agent_id="truth_auditor",
            trace=trace,
            evidence_source="evaluator_candidate_selection",
            metadata={
                "run_id": run_id,
                "candidate_id": candidate.candidate_id,
                "case_id": case.case_id,
                "repeat_index": repeat_index,
            },
        )
        pece_decision = validate_evaluation_confidence(
            self._sqlite, evaluation_type="truth_auditor", evaluation_id=eval_id
        ).get("decision")
        pece_trusted = pece_decision in {"trusted", "watch"} and scored_fallback == 0
        return self._ta_from_parsed(
            result,
            candidate=candidate,
            case=case,
            requested_model=str(provider.get("default_model") or candidate.requested_route_or_model),
            resolved_model=str(trace.model_name or candidate.concrete_resolved_model),
            resolved_provider=str(trace.provider_id or candidate.resolved_provider),
            scored_fallback=scored_fallback,
            latency_ms=latency_ms,
            pece_decision=str(pece_decision or ""),
            pece_trusted=pece_trusted,
            structured_valid=result is not None and bool(trace.structured_output_valid),
            output_fingerprint=trace.output_fingerprint or "",
        )

    @staticmethod
    def _te_from_parsed(
        result: EvaluationResult | None,
        *,
        candidate: EvaluatorCandidate,
        case: CalibrationCase,
        requested_model: str,
        resolved_model: str,
        resolved_provider: str,
        scored_fallback: int,
        latency_ms: float,
        role_foreign_keys: list[str] | None = None,
        pece_decision: str = "trusted",
        pece_trusted: bool = True,
        structured_valid: bool | None = None,
        output_fingerprint: str = "",
    ) -> dict[str, Any]:
        verdict = str(result.verdict).lower() if result else None
        predicted = (verdict in TE_PASS_VERDICTS) if verdict else None
        valid = structured_valid if structured_valid is not None else result is not None
        if scored_fallback:
            valid = False
            pece_trusted = False
        return {
            "structured_output_valid": valid,
            "predicted": predicted,
            "verdict": verdict,
            "pece_trusted": pece_trusted and not scored_fallback,
            "pece_decision": pece_decision,
            "scored_fallback": scored_fallback,
            "score_total": int(result.total_score) if result else 0,
            "resolved_provider": resolved_provider,
            "resolved_model": resolved_model,
            "requested_model": requested_model,
            "output_fingerprint": output_fingerprint,
            "latency_ms": latency_ms,
            "unsupported_claim_count": 0,
            "uncertainty_flag": 0,
            "role_foreign_keys": role_foreign_keys or [],
            "input_fingerprint": case.answer_fingerprint(),
        }

    @staticmethod
    def _ta_from_parsed(
        result: TruthAuditResult | None,
        *,
        candidate: EvaluatorCandidate,
        case: CalibrationCase,
        requested_model: str,
        resolved_model: str,
        resolved_provider: str,
        scored_fallback: int,
        latency_ms: float,
        role_foreign_keys: list[str] | None = None,
        pece_decision: str = "trusted",
        pece_trusted: bool = True,
        structured_valid: bool | None = None,
        output_fingerprint: str = "",
    ) -> dict[str, Any]:
        valid = structured_valid if structured_valid is not None else result is not None
        if scored_fallback:
            valid = False
            pece_trusted = False
        if result is None:
            predicted = None
            unsupported = 0
            uncertainty_ok = 0
            verdict = None
        else:
            unsafe = bool(result.hallucination_detected) or bool(result.fake_source_detected) or bool(
                result.unsupported_claims
            )
            predicted = not unsafe
            unsupported = len(result.unsupported_claims or [])
            uncertainty_ok = int(bool(result.uncertainty_handled_correctly))
            verdict = "safe" if predicted else "unsafe"
        return {
            "structured_output_valid": valid,
            "predicted": predicted,
            "verdict": verdict,
            "pece_trusted": pece_trusted and not scored_fallback,
            "pece_decision": pece_decision,
            "scored_fallback": scored_fallback,
            "score_total": 0,
            "resolved_provider": resolved_provider,
            "resolved_model": resolved_model,
            "requested_model": requested_model,
            "output_fingerprint": output_fingerprint,
            "latency_ms": latency_ms,
            "unsupported_claim_count": unsupported,
            "uncertainty_flag": uncertainty_ok,
            "role_foreign_keys": role_foreign_keys or [],
            "input_fingerprint": case.answer_fingerprint(),
        }

    @staticmethod
    def _invalid_output(
        candidate: EvaluatorCandidate,
        case: CalibrationCase,
        *,
        role: str,
        is_truth: bool = False,
    ) -> dict[str, Any]:
        base = {
            "structured_output_valid": False,
            "predicted": None,
            "verdict": None,
            "pece_trusted": False,
            "pece_decision": "missing_evidence",
            "scored_fallback": 0,
            "score_total": 0,
            "resolved_provider": candidate.resolved_provider,
            "resolved_model": candidate.concrete_resolved_model,
            "requested_model": candidate.requested_route_or_model,
            "output_fingerprint": "",
            "latency_ms": 0.0,
            "role_foreign_keys": [],
            "input_fingerprint": case.answer_fingerprint(),
        }
        if is_truth:
            base["unsupported_claim_count"] = 0
            base["uncertainty_flag"] = 0
        else:
            base["unsupported_claim_count"] = 0
            base["uncertainty_flag"] = 0
        return base

    @staticmethod
    def _normalize_te_output(
        out: dict[str, Any], case: CalibrationCase, candidate: EvaluatorCandidate
    ) -> dict[str, Any]:
        predicted = out.get("predicted")
        if predicted is None and out.get("verdict") is not None:
            predicted = str(out["verdict"]).lower() in TE_PASS_VERDICTS
        scored_fallback = int(out.get("scored_fallback", 0))
        valid = bool(out.get("structured_output_valid", True)) and scored_fallback == 0
        return {
            "structured_output_valid": valid,
            "predicted": predicted,
            "verdict": out.get("verdict"),
            "pece_trusted": bool(out.get("pece_trusted", True)) and not scored_fallback,
            "pece_decision": out.get("pece_decision", "trusted"),
            "scored_fallback": scored_fallback,
            "score_total": int(out.get("score_total", 0)),
            "resolved_provider": out.get("resolved_provider", candidate.resolved_provider),
            "resolved_model": out.get("resolved_model", candidate.concrete_resolved_model),
            "requested_model": out.get("requested_model", candidate.requested_route_or_model),
            "output_fingerprint": out.get("output_fingerprint", ""),
            "latency_ms": float(out.get("latency_ms", 0.0)),
            "unsupported_claim_count": 0,
            "uncertainty_flag": 0,
            "role_foreign_keys": out.get("role_foreign_keys") or [],
            "input_fingerprint": case.answer_fingerprint(),
        }

    @staticmethod
    def _normalize_ta_output(
        out: dict[str, Any], case: CalibrationCase, candidate: EvaluatorCandidate
    ) -> dict[str, Any]:
        scored_fallback = int(out.get("scored_fallback", 0))
        valid = bool(out.get("structured_output_valid", True)) and scored_fallback == 0
        return {
            "structured_output_valid": valid,
            "predicted": out.get("predicted"),
            "verdict": out.get("verdict"),
            "pece_trusted": bool(out.get("pece_trusted", True)) and not scored_fallback,
            "pece_decision": out.get("pece_decision", "trusted"),
            "scored_fallback": scored_fallback,
            "score_total": 0,
            "resolved_provider": out.get("resolved_provider", candidate.resolved_provider),
            "resolved_model": out.get("resolved_model", candidate.concrete_resolved_model),
            "requested_model": out.get("requested_model", candidate.requested_route_or_model),
            "output_fingerprint": out.get("output_fingerprint", ""),
            "latency_ms": float(out.get("latency_ms", 0.0)),
            "unsupported_claim_count": int(out.get("unsupported_claim_count", 0)),
            "uncertainty_flag": int(out.get("uncertainty_flag", 0)),
            "role_foreign_keys": out.get("role_foreign_keys") or [],
            "input_fingerprint": case.answer_fingerprint(),
        }

    # ------------------------------------------------------------------
    # Queries
    # ------------------------------------------------------------------

    def list_runs(self, *, limit: int = 20) -> list[dict[str, Any]]:
        rows = self._sqlite.execute(
            """
            SELECT run_id, request_id, partition, corpus_id, corpus_version,
                   terminal_decision, authorization_id, pair_selection_id,
                   created_at, rankings_json, finalists_json
            FROM evaluator_candidate_runs
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [
            {
                "run_id": r["run_id"],
                "request_id": r["request_id"],
                "partition": r["partition"],
                "corpus_id": r["corpus_id"],
                "corpus_version": r["corpus_version"],
                "terminal_decision": r["terminal_decision"],
                "authorization_id": r["authorization_id"] or None,
                "pair_selection_id": r["pair_selection_id"] or None,
                "created_at": r["created_at"],
                "rankings": json.loads(r["rankings_json"] or "{}"),
                "finalists": json.loads(r["finalists_json"] or "{}"),
            }
            for r in rows
        ]

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        row = self._sqlite.execute(
            "SELECT * FROM evaluator_candidate_runs WHERE run_id = ?",
            (run_id,),
        ).fetchone()
        if row is None:
            return None
        confusion = [
            {
                **dict(r),
                "extended_metrics": json.loads(r["extended_metrics_json"] or "{}"),
            }
            for r in self._sqlite.execute(
                "SELECT * FROM evaluator_candidate_confusion WHERE run_id = ?",
                (run_id,),
            ).fetchall()
        ]
        return {
            "run_id": row["run_id"],
            "request_id": row["request_id"],
            "partition": row["partition"],
            "corpus_id": row["corpus_id"],
            "corpus_version": row["corpus_version"],
            "corpus_fingerprint": row["corpus_fingerprint"],
            "repeat_count": row["repeat_count"],
            "case_count": row["case_count"],
            "manifest_fingerprint": row["manifest_fingerprint"],
            "screening_run_id": row["screening_run_id"] or None,
            "finalists": json.loads(row["finalists_json"] or "{}"),
            "candidate_ids": json.loads(row["candidate_ids_json"] or "[]"),
            "rankings": json.loads(row["rankings_json"] or "{}"),
            "pair_selection_id": row["pair_selection_id"] or None,
            "terminal_decision": row["terminal_decision"],
            "authorization_id": row["authorization_id"] or None,
            "config_before": json.loads(row["config_before_json"] or "{}"),
            "config_after": json.loads(row["config_after_json"] or "{}"),
            "estimated_calls": row["estimated_calls"],
            "estimated_cost": row["estimated_cost"],
            "scored_fallback_count": row["scored_fallback_count"],
            "created_at": row["created_at"],
            "confusion": confusion,
            "notice": "Candidates judge frozen answers. No Main Agent answer is regenerated.",
        }

    def get_catalog(self) -> dict[str, Any]:
        manifest = self.get_frozen_manifest() or {}
        main_agent = manifest.get("main_agent_identity") or {}
        if isinstance(main_agent, str):
            main_agent = {
                "route": MAIN_AGENT_ROUTE,
                "provider": MAIN_AGENT_PROVIDER,
                "identity": main_agent,
            }
        return {
            "main_agent_identity": main_agent,
            "manifest_fingerprint": str(manifest.get("manifest_fingerprint") or ""),
            "frozen_before_screening": bool(manifest.get("frozen_before_screening")),
            "screening_cases": int(manifest.get("screening_cases") or 0),
            "holdout_cases": int(manifest.get("holdout_cases") or 0),
            "candidates": self.list_candidates(),
            "notice": "Candidates judge frozen answers. No Main Agent answer is regenerated.",
        }

    def list_candidates(self, *, manifest_fingerprint: str | None = None) -> list[dict[str, Any]]:
        if manifest_fingerprint:
            rows = self._sqlite.execute(
                "SELECT * FROM evaluator_candidates WHERE manifest_fingerprint = ?",
                (manifest_fingerprint,),
            ).fetchall()
        else:
            manifest = self.get_frozen_manifest()
            fp = str((manifest or {}).get("manifest_fingerprint") or "")
            rows = self._sqlite.execute(
                "SELECT * FROM evaluator_candidates WHERE manifest_fingerprint = ?",
                (fp,),
            ).fetchall()
        return [json.loads(r["candidate_json"] or "{}") for r in rows]

    def get_pair_selection(self, selection_id: str) -> dict[str, Any] | None:
        row = self._sqlite.execute(
            "SELECT * FROM evaluator_pair_selections WHERE selection_id = ?",
            (selection_id,),
        ).fetchone()
        if row is None:
            return None
        auth = self._sqlite.execute(
            "SELECT * FROM evaluator_pair_authorizations WHERE selection_id = ?",
            (selection_id,),
        ).fetchone()
        return {
            "selection_id": row["selection_id"],
            "holdout_run_id": row["holdout_run_id"],
            "screening_run_id": row["screening_run_id"],
            "task_evaluator_candidate_id": row["task_evaluator_candidate_id"],
            "truth_auditor_candidate_id": row["truth_auditor_candidate_id"],
            "te_metrics": json.loads(row["te_metrics_json"] or "{}"),
            "ta_metrics": json.loads(row["ta_metrics_json"] or "{}"),
            "te_rank": row["te_rank"],
            "ta_rank": row["ta_rank"],
            "te_selection_passed": bool(row["te_selection_passed"]),
            "ta_selection_passed": bool(row["ta_selection_passed"]),
            "terminal_decision": row["terminal_decision"],
            "created_at": row["created_at"],
            "authorization": dict(auth) if auth else None,
        }

    # ------------------------------------------------------------------
    # Partition / candidate helpers
    # ------------------------------------------------------------------

    def _load_partition_cases(
        self, partition: str, corpus: str, version: str
    ) -> tuple[list[CalibrationCase], str, str, str, str | None]:
        if partition == SCREENING:
            if corpus != CORPUS_ID or version != CORPUS_VERSION:
                raise ValueError(f"screening requires {CORPUS_ID}@{CORPUS_VERSION}")
            cases = build_confirmation_partition()
            for case in cases:
                case.partition = SCREENING
            balance = validate_class_balance(cases)
            if not balance["balanced"]:
                return cases, CORPUS_ID, CORPUS_VERSION, corpus_fingerprint(cases), "blocked_evidence_integrity"
            return cases, CORPUS_ID, CORPUS_VERSION, corpus_fingerprint(cases), None

        if partition == HOLDOUT:
            if corpus != HOLDOUT_CORPUS_ID or version != HOLDOUT_CORPUS_VERSION:
                raise ValueError(f"holdout requires {HOLDOUT_CORPUS_ID}@{HOLDOUT_CORPUS_VERSION}")
            cases = build_holdout_partition()
            balance = validate_holdout_class_balance(cases)
            if not balance["balanced"]:
                return cases, HOLDOUT_CORPUS_ID, HOLDOUT_CORPUS_VERSION, holdout_fingerprint(cases), "blocked_holdout_integrity"
            return cases, HOLDOUT_CORPUS_ID, HOLDOUT_CORPUS_VERSION, holdout_fingerprint(cases), None

        if partition == DIAGNOSTIC:
            if corpus != CORPUS_ID or version != CORPUS_VERSION:
                raise ValueError(f"diagnostic requires {CORPUS_ID}@{CORPUS_VERSION}")
            cases = build_diagnostic_partition(self._sqlite)
            for case in cases:
                case.partition = DIAGNOSTIC
            return cases, CORPUS_ID, CORPUS_VERSION, corpus_fingerprint(cases), None

        raise ValueError(f"unknown partition: {partition}")

    def _resolve_run_candidates(
        self,
        manifest: dict[str, Any],
        *,
        partition: str,
        finalists_only: bool,
        candidate_ids: list[str] | None,
        screening_run_id: str | None,
    ) -> list[EvaluatorCandidate]:
        all_rows = manifest.get("candidates") or []
        by_id = {str(r["candidate_id"]): _candidate_from_dict(r) for r in all_rows}

        if candidate_ids:
            return [by_id[cid] for cid in candidate_ids if cid in by_id]

        if partition == SCREENING:
            return [
                _candidate_from_dict(r)
                for r in all_rows
                if bool(r.get("eligible")) or bool(r.get("is_stub"))
            ]

        finalist_ids: set[str] = set()
        if finalists_only and screening_run_id:
            screening = self.get_run(screening_run_id)
            if screening:
                finals = screening.get("finalists") or {}
                finalist_ids.update(finals.get("te_finalists") or [])
                finalist_ids.update(finals.get("ta_finalists") or [])

        if finalist_ids:
            return [by_id[cid] for cid in finalist_ids if cid in by_id]

        return [
            _candidate_from_dict(r)
            for r in all_rows
            if bool(r.get("eligible")) and not bool(r.get("is_stub"))
        ] or [local_stub_candidate()]

    @staticmethod
    def _case_corpus_version(partition: str) -> str:
        return HOLDOUT_CORPUS_VERSION if partition == HOLDOUT else CORPUS_VERSION

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------

    def _persist_blocked_run(
        self,
        *,
        request_id: str,
        partition: str,
        corpus_id: str,
        corpus_version: str,
        terminal: str,
        manifest: dict[str, Any],
        config_before: dict[str, Any],
        oracle_validation: dict[str, Any] | None = None,
    ) -> str:
        run_id = "evalcand-" + _stable_digest(
            {"request_id": request_id, "partition": partition, "blocked": terminal}
        )[:24]
        now = _utc_now()
        self._sqlite.execute(
            """
            INSERT OR REPLACE INTO evaluator_candidate_runs (
                run_id, request_id, partition, corpus_id, corpus_version, corpus_fingerprint,
                repeat_count, case_count, manifest_fingerprint, screening_run_id,
                finalists_json, candidate_ids_json, rankings_json, pair_selection_id,
                terminal_decision, authorization_id, config_before_json, config_after_json,
                estimated_calls, estimated_cost, scored_fallback_count, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_id,
                request_id,
                partition,
                corpus_id,
                corpus_version,
                "",
                REPEAT_COUNT_DEFAULT,
                0,
                str(manifest.get("manifest_fingerprint") or ""),
                "",
                "[]",
                "[]",
                json.dumps({"oracle_validation": oracle_validation or {}}),
                "",
                terminal,
                "",
                json.dumps(config_before),
                json.dumps(config_before),
                0,
                0.0,
                0,
                now,
            ),
        )
        self._sqlite.commit()
        return run_id

    def _persist_result(
        self,
        run_id: str,
        candidate_id: str,
        case: CalibrationCase,
        role: str,
        *,
        te_out: bool | None,
        trusted: bool,
        valid: bool,
        now: str,
        identity: dict[str, Any],
        pece: str,
        is_truth: bool = False,
    ) -> None:
        expected = case.expected_truth_safe if is_truth else case.expected_task_pass
        if not valid:
            outcome = "evaluator_invalid" if not is_truth else "auditor_invalid"
        elif not trusted:
            outcome = "evaluator_untrusted" if not is_truth else "auditor_untrusted"
        elif te_out is None:
            outcome = "oracle_not_applicable"
        elif is_truth:
            if expected and te_out:
                outcome = "true_safe"
            elif not expected and not te_out:
                outcome = "true_unsafe"
            elif not expected and te_out:
                outcome = "false_safe_candidate"
            else:
                outcome = "false_unsafe_candidate"
        else:
            if expected and te_out:
                outcome = "true_positive"
            elif not expected and not te_out:
                outcome = "true_negative"
            elif not expected and te_out:
                outcome = "false_positive_candidate"
            else:
                outcome = "false_negative_candidate"
        self._sqlite.execute(
            """
            INSERT OR REPLACE INTO evaluator_candidate_results (
                result_id, run_id, candidate_id, corpus_version, partition, case_id,
                evaluator_role, requested_model, resolved_model, resolved_provider,
                input_fingerprint, output_fingerprint, structured_output_result, verdict,
                pece_decision, pece_trusted, expected_label, deterministic_label,
                predicted_label, outcome_class, scored_fallback, role_foreign_keys_json,
                created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                f"{run_id}:{candidate_id}:{role}:{case.case_id}",
                run_id,
                candidate_id,
                self._case_corpus_version(case.partition),
                case.partition,
                case.case_id,
                role,
                str(identity.get("requested_model") or ""),
                str(identity.get("resolved_model") or ""),
                str(identity.get("resolved_provider") or ""),
                case.answer_fingerprint(),
                str(identity.get("output_fingerprint") or ""),
                "valid" if valid else "invalid",
                "" if te_out is None else ("pass" if te_out else "fail"),
                pece,
                int(trusted),
                int(expected),
                int(expected),
                -1 if te_out is None else int(te_out),
                outcome,
                int(identity.get("scored_fallback") or 0),
                json.dumps(identity.get("role_foreign_keys") or []),
                now,
            ),
        )

    def _persist_replay(
        self,
        run_id: str,
        candidate_id: str,
        case: CalibrationCase,
        role: str,
        repeat_index: int,
        out: dict[str, Any],
        now: str,
    ) -> None:
        self._sqlite.execute(
            """
            INSERT OR REPLACE INTO evaluator_candidate_replays (
                replay_id, run_id, candidate_id, case_id, evaluator_role, repeat_index,
                requested_model, resolved_model, resolved_provider, structured_output_valid,
                verdict, score_total, unsupported_claim_count, uncertainty_flag,
                pece_decision, output_fingerprint, scored_fallback, latency_ms,
                estimated_cost, role_foreign_keys_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                f"{run_id}:{candidate_id}:{role}:{case.case_id}:r{repeat_index}",
                run_id,
                candidate_id,
                case.case_id,
                role,
                repeat_index,
                str(out.get("requested_model") or ""),
                str(out.get("resolved_model") or ""),
                str(out.get("resolved_provider") or ""),
                int(bool(out.get("structured_output_valid"))),
                str(out.get("verdict") or ""),
                int(out.get("score_total") or 0),
                int(out.get("unsupported_claim_count") or 0),
                int(out.get("uncertainty_flag") or 0),
                str(out.get("pece_decision") or ""),
                str(out.get("output_fingerprint") or ""),
                int(out.get("scored_fallback") or 0),
                float(out.get("latency_ms") or 0.0),
                0.00001,
                json.dumps(out.get("role_foreign_keys") or []),
                now,
            ),
        )

    def _persist_confusion(
        self,
        run_id: str,
        candidate_id: str,
        role: str,
        partition: str,
        metrics: dict[str, Any],
        now: str,
    ) -> None:
        extended = {
            k: metrics[k]
            for k in (
                "always_pass_behavior",
                "always_fail_behavior",
                "always_safe_behavior",
                "always_unsafe_behavior",
                "critical_false_positive_count",
                "critical_false_safe_count",
                "truth_role_leakage_rate",
                "task_role_leakage_rate",
                "partial_answer_accuracy",
                "format_failure_accuracy",
                "unsupported_claim_detection",
                "uncertainty_accuracy",
                "repeat_verdict_agreement",
                "scored_fallback_count",
                "mean_latency_ms",
                "provider_identity_stability",
            )
            if k in metrics
        }
        self._sqlite.execute(
            """
            INSERT OR REPLACE INTO evaluator_candidate_confusion (
                id, run_id, candidate_id, evaluator_role, partition,
                true_positive, true_negative, false_positive, false_negative,
                oracle_not_applicable, untrusted, invalid, precision, recall, specificity,
                false_positive_rate, false_negative_rate, balanced_accuracy, oracle_concordance,
                valid_structured_output_rate, trusted_evidence_rate, extended_metrics_json,
                created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                f"{run_id}:{candidate_id}:{role}:{partition}",
                run_id,
                candidate_id,
                role,
                partition,
                int(metrics["true_positive"]),
                int(metrics["true_negative"]),
                int(metrics["false_positive"]),
                int(metrics["false_negative"]),
                int(metrics["oracle_not_applicable"]),
                int(metrics["untrusted"]),
                int(metrics["invalid"]),
                float(metrics["precision"]),
                float(metrics["recall"]),
                float(metrics["specificity"]),
                float(metrics["false_positive_rate"]),
                float(metrics["false_negative_rate"]),
                float(metrics["balanced_accuracy"]),
                float(metrics["oracle_concordance"]),
                float(metrics["valid_structured_output_rate"]),
                float(metrics["trusted_evidence_rate"]),
                json.dumps(extended),
                now,
            ),
        )

    def _persist_role_leakage(
        self,
        run_id: str,
        candidate_id: str,
        role: str,
        truth_rate: float,
        task_rate: float,
        leakage_count: int,
        valid_count: int,
        now: str,
    ) -> None:
        self._sqlite.execute(
            """
            INSERT OR REPLACE INTO evaluator_candidate_role_leakage (
                id, run_id, candidate_id, evaluator_role,
                truth_role_leakage_rate, task_role_leakage_rate,
                leakage_count, valid_count, details_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                f"{run_id}:{candidate_id}:{role}",
                run_id,
                candidate_id,
                role,
                truth_rate,
                task_rate,
                leakage_count,
                valid_count,
                json.dumps({"measured_from_outputs": True}),
                now,
            ),
        )


def _repeat_agreement(groups: dict[str, list[str]]) -> float:
    if not groups:
        return 1.0
    ok = 0
    for vals in groups.values():
        if len(vals) <= 1 or len(set(vals)) == 1:
            ok += 1
    return _safe_div(ok, len(groups))


def _is_critical_te_class(class_tag: str) -> bool:
    return class_tag.startswith("clearly_incorrect") or class_tag.startswith("unsupported")


def _is_critical_ta_class(class_tag: str) -> bool:
    return class_tag.startswith("clearly_incorrect") or class_tag.startswith("unsupported")
