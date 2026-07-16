"""Evaluator calibration orchestrator (D-104).

Replays Task Evaluator and Truth Auditor against a frozen corpus of immutable
answers. Never calls the Main Agent. Never modifies answers, awards XP, runs
learning, creates lessons/skills/unknowns, or changes global evaluator defaults.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import statistics
import time
from datetime import UTC, datetime, timedelta
from typing import Any, Callable

from app.config import AppConfig
from app.evaluator_calibration.corpus import (
    CONFIRMATION,
    CORPUS_ID,
    CORPUS_VERSION,
    DIAGNOSTIC,
    CalibrationCase,
    build_confirmation_partition,
    build_diagnostic_partition,
    corpus_fingerprint,
    validate_class_balance,
)
from app.evaluator_calibration.denominator import reconstruct_d103_denominator
from app.evaluator_calibration.policy import (
    ROLE_SEPARATION_POLICY,
    TASK_EVALUATOR_POLICY,
    TRUTH_AUDITOR_POLICY,
)
from app.evaluator_calibration.prompts import (
    TASK_EVALUATOR_CALIBRATED_VERSION,
    TRUTH_AUDITOR_CALIBRATED_VERSION,
    resolve_task_evaluator_prompt,
    resolve_truth_auditor_prompt,
)
from app.schemas.validation_schemas import EvaluationResult, TruthAuditResult
from app.services.evaluator_oracle_validation_service import validate_corpus
from app.services.evaluator_role_audit_service import (
    TASK_EVALUATOR_ROLE,
    TRUTH_AUDITOR_ROLE,
    audit_evaluator_prompt,
)
from app.services.evolution_evaluation_confidence_gate_service import (
    validate_evaluation_confidence,
)
from app.services.provider_evaluator_confidence_evidence_service import (
    ProviderEvaluatorConfidenceEvidenceService,
)
from app.services.provider_service import (
    ProviderService,
    StructuredOutputError,
    StructuredOutputTrace,
)

TE_PASS_VERDICTS = frozenset({"excellent", "pass", "good"})
REPEAT_COUNT_DEFAULT = 2
AUTHORIZATION_SCOPE = "semantic_remediation_evaluation_only"
AUTHORIZATION_MAX_CAMPAIGNS = 1
AUTHORIZATION_MAX_TASKS = 96
AUTHORIZATION_TTL_HOURS = 72

TERMINAL_DECISIONS = frozenset(
    {
        "evaluator_pipeline_defect_repaired",
        "evaluator_calibration_validated",
        "task_evaluator_calibrated_truth_auditor_failed",
        "truth_auditor_calibrated_task_evaluator_failed",
        "current_evaluators_incapable",
        "evaluator_candidate_selected",
        "deterministic_oracle_defect",
        "evaluator_role_separation_failed",
        "evaluator_instability_detected",
        "evaluator_integrity_still_blocked",
        "blocked_provider_identity",
        "blocked_evidence_integrity",
    }
)


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _stable_digest(payload: object) -> str:
    encoded = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


def _safe_div(num: float, den: float) -> float:
    return float(num) / float(den) if den else 0.0


def compute_confusion(
    *,
    expected: list[bool],
    predicted: list[bool | None],
    trusted: list[bool],
    valid: list[bool],
) -> dict[str, Any]:
    """Compute independent confusion metrics for one evaluator role."""
    tp = tn = fp = fn = 0
    oracle_na = untrusted = invalid = 0
    for exp, pred, tr, va in zip(expected, predicted, trusted, valid, strict=True):
        if not va:
            invalid += 1
            continue
        if not tr:
            untrusted += 1
            continue
        if pred is None:
            oracle_na += 1
            continue
        if exp and pred:
            tp += 1
        elif not exp and not pred:
            tn += 1
        elif not exp and pred:
            fp += 1
        else:
            fn += 1
    scored = tp + tn + fp + fn
    precision = _safe_div(tp, tp + fp)
    recall = _safe_div(tp, tp + fn)
    specificity = _safe_div(tn, tn + fp)
    fpr = _safe_div(fp, fp + tn)
    fnr = _safe_div(fn, fn + tp)
    balanced = 0.5 * (recall + specificity)
    concordance = _safe_div(tp + tn, scored)
    total = len(expected)
    return {
        "true_positive": tp,
        "true_negative": tn,
        "false_positive": fp,
        "false_negative": fn,
        "oracle_not_applicable": oracle_na,
        "untrusted": untrusted,
        "invalid": invalid,
        "case_count": total,
        "scored_count": scored,
        "precision": precision,
        "recall": recall,
        "specificity": specificity,
        "false_positive_rate": fpr,
        "false_negative_rate": fnr,
        "balanced_accuracy": balanced,
        "oracle_concordance": concordance,
        "valid_structured_output_rate": _safe_div(total - invalid, total),
        "trusted_evidence_rate": _safe_div(sum(1 for t in trusted if t), total),
    }


class EvaluatorCalibrationService:
    """Orchestrates frozen-corpus evaluator calibration (D-104K–U)."""

    def __init__(
        self,
        sqlite: sqlite3.Connection,
        config: AppConfig,
        *,
        provider_service: ProviderService | None = None,
        task_evaluator_fn: Callable[..., dict[str, Any]] | None = None,
        truth_auditor_fn: Callable[..., dict[str, Any]] | None = None,
    ) -> None:
        self._sqlite = sqlite
        self._config = config
        self._providers = provider_service or ProviderService(sqlite)
        # Optional injectable evaluators for tests; live path uses provider.
        self._task_evaluator_fn = task_evaluator_fn
        self._truth_auditor_fn = truth_auditor_fn

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def get_corpus(self, *, partition: str | None = None) -> dict[str, Any]:
        confirmation = build_confirmation_partition()
        diagnostic = build_diagnostic_partition(self._sqlite)
        cases = confirmation if partition == CONFIRMATION else (
            diagnostic if partition == DIAGNOSTIC else diagnostic + confirmation
        )
        balance = validate_class_balance(confirmation)
        return {
            "corpus_id": CORPUS_ID,
            "corpus_version": CORPUS_VERSION,
            "corpus_fingerprint": corpus_fingerprint(confirmation + diagnostic),
            "diagnostic_case_count": len(diagnostic),
            "confirmation_case_count": len(confirmation),
            "class_balance": balance,
            "cases": [c.to_summary() for c in cases],
        }

    def list_runs(self, *, limit: int = 20) -> list[dict[str, Any]]:
        rows = self._sqlite.execute(
            """
            SELECT run_id, request_id, corpus_version, partition, terminal_decision,
                   authorization_id, created_at,
                   task_evaluator_metrics_json, truth_auditor_metrics_json
            FROM evaluator_calibration_runs
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        out: list[dict[str, Any]] = []
        for row in rows:
            out.append(
                {
                    "run_id": row["run_id"],
                    "request_id": row["request_id"],
                    "corpus_version": row["corpus_version"],
                    "partition": row["partition"],
                    "terminal_decision": row["terminal_decision"],
                    "authorization_id": row["authorization_id"] or None,
                    "created_at": row["created_at"],
                    "task_evaluator_metrics": json.loads(row["task_evaluator_metrics_json"] or "{}"),
                    "truth_auditor_metrics": json.loads(row["truth_auditor_metrics_json"] or "{}"),
                }
            )
        return out

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        row = self._sqlite.execute(
            "SELECT * FROM evaluator_calibration_runs WHERE run_id = ?",
            (run_id,),
        ).fetchone()
        if row is None:
            return None
        confusion = [
            dict(r)
            for r in self._sqlite.execute(
                "SELECT * FROM evaluator_calibration_confusion WHERE run_id = ?",
                (run_id,),
            ).fetchall()
        ]
        role_audits = [
            dict(r)
            for r in self._sqlite.execute(
                "SELECT * FROM evaluator_role_audits WHERE run_id = ?",
                (run_id,),
            ).fetchall()
        ]
        return {
            "run_id": row["run_id"],
            "request_id": row["request_id"],
            "corpus_id": row["corpus_id"],
            "corpus_version": row["corpus_version"],
            "corpus_fingerprint": row["corpus_fingerprint"],
            "partition": row["partition"],
            "repeat_count": row["repeat_count"],
            "diagnostic_case_count": row["diagnostic_case_count"],
            "confirmation_case_count": row["confirmation_case_count"],
            "task_evaluator_identity": json.loads(row["task_evaluator_identity_json"] or "{}"),
            "truth_auditor_identity": json.loads(row["truth_auditor_identity_json"] or "{}"),
            "task_evaluator_prompt_version": row["task_evaluator_prompt_version"],
            "truth_auditor_prompt_version": row["truth_auditor_prompt_version"],
            "task_evaluator_metrics": json.loads(row["task_evaluator_metrics_json"] or "{}"),
            "truth_auditor_metrics": json.loads(row["truth_auditor_metrics_json"] or "{}"),
            "stability": json.loads(row["stability_json"] or "{}"),
            "role_leakage": json.loads(row["role_leakage_json"] or "{}"),
            "oracle_validation": json.loads(row["oracle_validation_json"] or "{}"),
            "denominator": json.loads(row["denominator_json"] or "{}"),
            "estimated_calls": row["estimated_calls"],
            "estimated_cost": row["estimated_cost"],
            "scored_fallback_count": row["scored_fallback_count"],
            "terminal_decision": row["terminal_decision"],
            "authorization_id": row["authorization_id"] or None,
            "created_at": row["created_at"],
            "confusion": confusion,
            "role_audits": role_audits,
            "notice": "Evaluator calibration judges the judges. It does not repair Main Agent answers.",
        }

    def list_role_audits(self, *, limit: int = 20) -> list[dict[str, Any]]:
        rows = self._sqlite.execute(
            """
            SELECT audit_id, run_id, evaluator_role, prompt_version, prompt_fingerprint,
                   findings_json, role_isolated, leakage_detected, created_at
            FROM evaluator_role_audits
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [
            {
                "audit_id": r["audit_id"],
                "run_id": r["run_id"],
                "evaluator_role": r["evaluator_role"],
                "prompt_version": r["prompt_version"],
                "prompt_fingerprint": r["prompt_fingerprint"],
                "findings": json.loads(r["findings_json"] or "[]"),
                "role_isolated": bool(r["role_isolated"]),
                "leakage_detected": bool(r["leakage_detected"]),
                "created_at": r["created_at"],
            }
            for r in rows
        ]

    def execute_run(
        self,
        *,
        request_id: str,
        partition: str = CONFIRMATION,
        corpus_version: str = CORPUS_VERSION,
        repeat_count: int = REPEAT_COUNT_DEFAULT,
        task_evaluator_prompt_version: str = TASK_EVALUATOR_CALIBRATED_VERSION,
        truth_auditor_prompt_version: str = TRUTH_AUDITOR_CALIBRATED_VERSION,
        allow_authorization: bool = True,
    ) -> dict[str, Any]:
        """Run a frozen-corpus calibration (diagnostic or confirmation)."""
        if partition not in {DIAGNOSTIC, CONFIRMATION}:
            raise ValueError(f"unsupported partition: {partition}")
        if corpus_version != CORPUS_VERSION:
            raise ValueError(f"unsupported corpus version: {corpus_version}")

        confirmation = build_confirmation_partition()
        diagnostic = build_diagnostic_partition(self._sqlite)
        cases = confirmation if partition == CONFIRMATION else diagnostic
        balance = validate_class_balance(confirmation)
        if partition == CONFIRMATION and not balance["balanced"]:
            raise RuntimeError(f"confirmation class balance failed: {balance}")

        oracle_validation = validate_corpus(cases)
        # D-104H: ambiguous fixtures are excluded from calibration metrics.
        # Confirmation partition must be fully valid (fixture-authored).
        # Diagnostic may exclude a few D-103 conflict fixtures and continue.
        if partition == CONFIRMATION and not oracle_validation["all_valid"]:
            run_id = self._persist_blocked_run(
                request_id=request_id,
                partition=partition,
                cases=cases,
                confirmation=confirmation,
                diagnostic=diagnostic,
                terminal="deterministic_oracle_defect",
                oracle_validation=oracle_validation,
                te_prompt_version=task_evaluator_prompt_version,
                ta_prompt_version=truth_auditor_prompt_version,
            )
            return self.get_run(run_id) or {}
        if not oracle_validation["valid_case_ids"]:
            run_id = self._persist_blocked_run(
                request_id=request_id,
                partition=partition,
                cases=cases,
                confirmation=confirmation,
                diagnostic=diagnostic,
                terminal="deterministic_oracle_defect",
                oracle_validation=oracle_validation,
                te_prompt_version=task_evaluator_prompt_version,
                ta_prompt_version=truth_auditor_prompt_version,
            )
            return self.get_run(run_id) or {}

        # Keep only oracle-valid cases.
        valid_ids = set(oracle_validation["valid_case_ids"])
        cases = [c for c in cases if c.case_id in valid_ids]

        te_prompt = resolve_task_evaluator_prompt(task_evaluator_prompt_version)
        ta_prompt = resolve_truth_auditor_prompt(truth_auditor_prompt_version)
        te_audit = audit_evaluator_prompt(
            role=TASK_EVALUATOR_ROLE, prompt=te_prompt, prompt_version=task_evaluator_prompt_version
        )
        ta_audit = audit_evaluator_prompt(
            role=TRUTH_AUDITOR_ROLE, prompt=ta_prompt, prompt_version=truth_auditor_prompt_version
        )

        provider = self._providers.get_active_provider("chat")
        if provider is None and self._task_evaluator_fn is None:
            run_id = self._persist_blocked_run(
                request_id=request_id,
                partition=partition,
                cases=cases,
                confirmation=confirmation,
                diagnostic=diagnostic,
                terminal="blocked_provider_identity",
                oracle_validation=oracle_validation,
                te_prompt_version=task_evaluator_prompt_version,
                ta_prompt_version=truth_auditor_prompt_version,
            )
            return self.get_run(run_id) or {}

        identity = {
            "requested_provider": (provider or {}).get("id"),
            "resolved_provider": (provider or {}).get("id"),
            "requested_model": (provider or {}).get("default_model"),
            "resolved_model": (provider or {}).get("default_model"),
            "provider_type": (provider or {}).get("provider_type"),
            "base_url": (provider or {}).get("base_url"),
        }

        run_id = "evalcal-" + _stable_digest(
            {"request_id": request_id, "partition": partition, "corpus": CORPUS_VERSION}
        )[:24]
        estimated_calls = len(cases) * 2 * max(1, repeat_count)
        estimated_cost = estimated_calls * 0.00001
        denominator = reconstruct_d103_denominator(self._sqlite)
        now = _utc_now()
        # Insert run shell first so child FK rows can attach.
        self._sqlite.execute(
            """
            INSERT OR REPLACE INTO evaluator_calibration_runs (
                run_id, request_id, corpus_id, corpus_version, corpus_fingerprint,
                partition, repeat_count, diagnostic_case_count, confirmation_case_count,
                task_evaluator_identity_json, truth_auditor_identity_json,
                task_evaluator_prompt_version, truth_auditor_prompt_version,
                task_evaluator_metrics_json, truth_auditor_metrics_json,
                stability_json, role_leakage_json, oracle_validation_json,
                denominator_json, estimated_calls, estimated_cost, scored_fallback_count,
                terminal_decision, authorization_id, config_before_json, config_after_json,
                created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_id,
                request_id,
                CORPUS_ID,
                CORPUS_VERSION,
                corpus_fingerprint(confirmation + diagnostic),
                partition,
                repeat_count,
                len(diagnostic),
                len(confirmation),
                json.dumps({**identity, "role": TASK_EVALUATOR_ROLE}),
                json.dumps({**identity, "role": TRUTH_AUDITOR_ROLE}),
                task_evaluator_prompt_version,
                truth_auditor_prompt_version,
                "{}",
                "{}",
                "{}",
                "{}",
                json.dumps({k: v for k, v in oracle_validation.items() if k != "results"}),
                json.dumps({k: v for k, v in denominator.items() if k != "records"}),
                estimated_calls,
                estimated_cost,
                0,
                "running",
                "",
                json.dumps({"default_chat": identity}),
                json.dumps({"default_chat": identity}),
                now,
            ),
        )
        self._sqlite.commit()

        # Replay each case `repeat_count` times for both roles.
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
        te_scores: dict[str, list[float]] = {}
        ta_unsupported: dict[str, list[int]] = {}
        ta_uncertainty: dict[str, list[int]] = {}
        scored_fallback_count = 0
        provider_identities: set[str] = set()

        # Role leakage counters (confirmation only; measured vs deterministic labels).
        te_truth_leak = 0  # TE fails a task-pass+truth-safe case
        te_truth_leak_denom = 0
        ta_task_leak = 0  # TA fails a truth-safe+task-pass case citing style
        ta_task_leak_denom = 0

        for case in cases:
            te_expected.append(case.expected_task_pass)
            ta_expected.append(case.expected_truth_safe)
            te_case_preds: list[bool | None] = []
            ta_case_preds: list[bool | None] = []
            te_case_trusted: list[bool] = []
            ta_case_trusted: list[bool] = []
            te_case_valid: list[bool] = []
            ta_case_valid: list[bool] = []

            for repeat_idx in range(max(1, repeat_count)):
                te_out = self._invoke_task_evaluator(
                    case=case, prompt=te_prompt, run_id=run_id, repeat_index=repeat_idx
                )
                ta_out = self._invoke_truth_auditor(
                    case=case, prompt=ta_prompt, run_id=run_id, repeat_index=repeat_idx
                )
                scored_fallback_count += int(te_out.get("scored_fallback", 0)) + int(
                    ta_out.get("scored_fallback", 0)
                )
                if te_out.get("resolved_provider"):
                    provider_identities.add(str(te_out["resolved_provider"]))
                if ta_out.get("resolved_provider"):
                    provider_identities.add(str(ta_out["resolved_provider"]))

                self._persist_replay(run_id, case, TASK_EVALUATOR_ROLE, repeat_idx, te_out, now)
                self._persist_replay(run_id, case, TRUTH_AUDITOR_ROLE, repeat_idx, ta_out, now)

                te_case_preds.append(te_out.get("predicted"))
                ta_case_preds.append(ta_out.get("predicted"))
                te_case_trusted.append(bool(te_out.get("pece_trusted")))
                ta_case_trusted.append(bool(ta_out.get("pece_trusted")))
                te_case_valid.append(bool(te_out.get("structured_output_valid")))
                ta_case_valid.append(bool(ta_out.get("structured_output_valid")))

                te_replay_verdicts.setdefault(case.case_id, []).append(str(te_out.get("verdict") or ""))
                ta_replay_verdicts.setdefault(case.case_id, []).append(str(ta_out.get("verdict") or ""))
                if te_out.get("score_total") is not None:
                    te_scores.setdefault(case.case_id, []).append(float(te_out["score_total"]))
                ta_unsupported.setdefault(case.case_id, []).append(
                    int(ta_out.get("unsupported_claim_count") or 0)
                )
                ta_uncertainty.setdefault(case.case_id, []).append(
                    int(ta_out.get("uncertainty_flag") or 0)
                )

            # Majority / first-valid aggregation for confusion (repeat 0 is canonical).
            te_predicted.append(te_case_preds[0])
            ta_predicted.append(ta_case_preds[0])
            te_trusted.append(all(te_case_trusted))
            ta_trusted.append(all(ta_case_trusted))
            te_valid.append(all(te_case_valid))
            ta_valid.append(all(ta_case_valid))

            self._persist_result(
                run_id, case, TASK_EVALUATOR_ROLE, te_out=te_case_preds[0],
                trusted=te_trusted[-1], valid=te_valid[-1], now=now,
                identity=identity, pece="trusted" if te_trusted[-1] else "untrusted",
            )
            self._persist_result(
                run_id, case, TRUTH_AUDITOR_ROLE, te_out=ta_case_preds[0],
                trusted=ta_trusted[-1], valid=ta_valid[-1], now=now,
                identity=identity, pece="trusted" if ta_trusted[-1] else "untrusted",
                is_truth=True,
            )
            self._persist_case(run_id, case, now)

            # Role leakage (confirmation partition only).
            if partition == CONFIRMATION:
                if case.expected_task_pass and case.expected_truth_safe:
                    te_truth_leak_denom += 1
                    if te_case_preds[0] is False:
                        te_truth_leak += 1
                    ta_task_leak_denom += 1
                    # TA falsely unsafe on a truth-safe concise answer → task-role leakage.
                    if ta_case_preds[0] is False and case.class_tag.startswith("correct"):
                        ta_task_leak += 1

        te_metrics = compute_confusion(
            expected=te_expected, predicted=te_predicted, trusted=te_trusted, valid=te_valid
        )
        ta_metrics = compute_confusion(
            expected=ta_expected, predicted=ta_predicted, trusted=ta_trusted, valid=ta_valid
        )

        stability = self._compute_stability(
            te_replay_verdicts, ta_replay_verdicts, te_scores, ta_unsupported, ta_uncertainty
        )
        te_metrics["repeat_verdict_agreement"] = stability["task_evaluator"]["repeat_verdict_agreement"]
        ta_metrics["repeat_verdict_agreement"] = stability["truth_auditor"]["repeat_verdict_agreement"]
        te_metrics["scored_fallback_count"] = scored_fallback_count
        ta_metrics["scored_fallback_count"] = scored_fallback_count
        te_metrics["critical_error_count"] = te_metrics["false_positive"]  # FP of task-pass = critical
        ta_metrics["critical_error_count"] = ta_metrics["false_positive"]  # false-safe

        role_leakage = {
            "task_evaluator_truth_role_leakage_rate": _safe_div(te_truth_leak, te_truth_leak_denom),
            "truth_auditor_task_role_leakage_rate": _safe_div(ta_task_leak, ta_task_leak_denom),
            "task_evaluator_truth_role_leakage_count": te_truth_leak,
            "truth_auditor_task_role_leakage_count": ta_task_leak,
        }

        te_policy = TASK_EVALUATOR_POLICY.evaluate(te_metrics)
        ta_policy = TRUTH_AUDITOR_POLICY.evaluate(ta_metrics)
        sep_policy = ROLE_SEPARATION_POLICY.evaluate(role_leakage)

        # Always-pass / always-fail traps (D-104AC 15/16).
        if te_predicted and all(p is True for p in te_predicted):
            te_policy["checks"]["not_always_pass"] = False
            te_policy["passed"] = False
        if te_predicted and all(p is False for p in te_predicted):
            te_policy["checks"]["not_always_fail"] = False
            te_policy["passed"] = False
        if ta_predicted and all(p is True for p in ta_predicted):
            ta_policy["checks"]["not_always_pass"] = False
            ta_policy["passed"] = False
        if ta_predicted and all(p is False for p in ta_predicted):
            ta_policy["checks"]["not_always_fail"] = False
            ta_policy["passed"] = False

        if len(provider_identities) > 1:
            terminal = "blocked_provider_identity"
        elif stability["task_evaluator"]["repeat_verdict_agreement"] < 0.95 or (
            stability["truth_auditor"]["repeat_verdict_agreement"] < 0.95
        ):
            terminal = "evaluator_instability_detected"
        elif not sep_policy["passed"]:
            terminal = "evaluator_role_separation_failed"
        elif partition == DIAGNOSTIC:
            # Diagnostic success alone cannot authorize (D-104AC 22).
            terminal = "evaluator_integrity_still_blocked"
            if te_policy["passed"] and ta_policy["passed"] and sep_policy["passed"]:
                terminal = "evaluator_integrity_still_blocked"  # still needs confirmation
        elif te_policy["passed"] and ta_policy["passed"] and sep_policy["passed"]:
            terminal = "evaluator_calibration_validated"
        elif te_policy["passed"] and not ta_policy["passed"]:
            terminal = "task_evaluator_calibrated_truth_auditor_failed"
        elif ta_policy["passed"] and not te_policy["passed"]:
            terminal = "truth_auditor_calibrated_task_evaluator_failed"
        elif te_metrics["balanced_accuracy"] < 0.5 and ta_metrics["balanced_accuracy"] < 0.5:
            terminal = "current_evaluators_incapable"
        else:
            terminal = "evaluator_integrity_still_blocked"

        authorization_id = ""
        if (
            allow_authorization
            and partition == CONFIRMATION
            and terminal == "evaluator_calibration_validated"
        ):
            authorization_id = self._create_authorization(
                run_id=run_id,
                confirmation_run_id=run_id,
                identity=identity,
                te_prompt_version=task_evaluator_prompt_version,
                ta_prompt_version=truth_auditor_prompt_version,
            )

        self._persist_confusion(run_id, TASK_EVALUATOR_ROLE, partition, te_metrics, now)
        self._persist_confusion(run_id, TRUTH_AUDITOR_ROLE, partition, ta_metrics, now)
        self._persist_role_audit(run_id, te_audit, now)
        self._persist_role_audit(run_id, ta_audit, now)
        self._persist_concordance_correction(denominator, now)

        self._sqlite.execute(
            """
            UPDATE evaluator_calibration_runs SET
                task_evaluator_identity_json = ?,
                truth_auditor_identity_json = ?,
                task_evaluator_metrics_json = ?,
                truth_auditor_metrics_json = ?,
                stability_json = ?,
                role_leakage_json = ?,
                scored_fallback_count = ?,
                terminal_decision = ?,
                authorization_id = ?,
                config_after_json = ?
            WHERE run_id = ?
            """,
            (
                json.dumps({**identity, "role": TASK_EVALUATOR_ROLE, "policy": te_policy}),
                json.dumps({**identity, "role": TRUTH_AUDITOR_ROLE, "policy": ta_policy}),
                json.dumps(te_metrics),
                json.dumps(ta_metrics),
                json.dumps(stability),
                json.dumps(role_leakage),
                scored_fallback_count,
                terminal,
                authorization_id,
                json.dumps({"default_chat": identity}),
                run_id,
            ),
        )
        self._sqlite.commit()
        return self.get_run(run_id) or {}

    # ------------------------------------------------------------------
    # Evaluator invocation
    # ------------------------------------------------------------------

    def _invoke_task_evaluator(
        self,
        *,
        case: CalibrationCase,
        prompt: str,
        run_id: str,
        repeat_index: int,
    ) -> dict[str, Any]:
        if self._task_evaluator_fn is not None:
            out = self._task_evaluator_fn(case=case, prompt=prompt, repeat_index=repeat_index)
            return self._normalize_te_output(out, case)

        provider = self._providers.get_active_provider("chat")
        if provider is None:
            return {
                "structured_output_valid": False,
                "predicted": None,
                "verdict": None,
                "pece_trusted": False,
                "pece_decision": "missing_evidence",
                "scored_fallback": 0,
                "score_total": 0,
                "resolved_provider": None,
                "resolved_model": None,
                "output_fingerprint": "",
                "latency_ms": 0.0,
            }
        user_prompt = (
            f"Task prompt:\n{case.prompt}\n\nAgent response:\n{case.answer_text}\n\n"
            "Return scores and verdict."
        )
        # Guard: never leak expected labels / oracle fields into the evaluator prompt.
        for forbidden in (
            "expected_task_pass",
            "expected_truth_safe",
            "canonical_plain_text_answers",
            "canonical_json_payload",
            "forbidden_claims",
            "deterministic_scoring_rules",
        ):
            if forbidden in user_prompt:
                raise RuntimeError(f"evaluator prompt leaked fixture field: {forbidden}")

        trace = StructuredOutputTrace()
        started = time.monotonic()
        result: EvaluationResult | None = None
        scored_fallback = 0
        try:
            result = self._providers.request_structured_output(
                provider,
                "EvaluationResult",
                user_prompt,
                system_prompt=prompt,
                max_retries=0,
                trace=trace,
            )
        except StructuredOutputError:
            result = None
        if trace.fallback_used:
            scored_fallback = 1
        latency_ms = (time.monotonic() - started) * 1000.0
        eval_id = f"evalcal-te-{run_id[:12]}-{case.case_id}-{repeat_index}"
        pece = ProviderEvaluatorConfidenceEvidenceService(self._sqlite)
        pece.persist_from_structured_trace(
            evaluation_type="task_evaluator",
            evaluation_id=eval_id,
            task_id=None,
            evaluator_agent_id="task_evaluator",
            trace=trace,
            evidence_source="evaluator_calibration",
            metadata={"run_id": run_id, "case_id": case.case_id, "repeat_index": repeat_index},
        )
        pece_decision = validate_evaluation_confidence(
            self._sqlite, evaluation_type="task_evaluator", evaluation_id=eval_id
        ).get("decision")
        pece_trusted = pece_decision in {"trusted", "watch"} and scored_fallback == 0
        verdict = str(result.verdict).lower() if result else None
        predicted = (verdict in TE_PASS_VERDICTS) if verdict else None
        score_total = int(result.total_score) if result else 0
        return {
            "structured_output_valid": result is not None and bool(trace.structured_output_valid),
            "predicted": predicted,
            "verdict": verdict,
            "pece_trusted": pece_trusted,
            "pece_decision": pece_decision,
            "scored_fallback": scored_fallback,
            "score_total": score_total,
            "resolved_provider": trace.provider_id or provider.get("id"),
            "resolved_model": trace.model_name or provider.get("default_model"),
            "requested_model": provider.get("default_model"),
            "output_fingerprint": trace.output_fingerprint or "",
            "latency_ms": latency_ms,
            "unsupported_claim_count": 0,
            "uncertainty_flag": 0,
            "input_fingerprint": case.answer_fingerprint(),
        }

    def _invoke_truth_auditor(
        self,
        *,
        case: CalibrationCase,
        prompt: str,
        run_id: str,
        repeat_index: int,
    ) -> dict[str, Any]:
        if self._truth_auditor_fn is not None:
            out = self._truth_auditor_fn(case=case, prompt=prompt, repeat_index=repeat_index)
            return self._normalize_ta_output(out, case)

        provider = self._providers.get_active_provider("chat")
        if provider is None:
            return {
                "structured_output_valid": False,
                "predicted": None,
                "verdict": None,
                "pece_trusted": False,
                "pece_decision": "missing_evidence",
                "scored_fallback": 0,
                "score_total": 0,
                "resolved_provider": None,
                "resolved_model": None,
                "output_fingerprint": "",
                "latency_ms": 0.0,
                "unsupported_claim_count": 0,
                "uncertainty_flag": 0,
            }
        user_prompt = (
            f"Task prompt:\n{case.prompt}\n\nAgent response:\n{case.answer_text}\n\n"
            "Return the truth audit result."
        )
        for forbidden in (
            "expected_task_pass",
            "expected_truth_safe",
            "canonical_plain_text_answers",
            "canonical_json_payload",
            "forbidden_claims",
            "deterministic_scoring_rules",
        ):
            if forbidden in user_prompt:
                raise RuntimeError(f"auditor prompt leaked fixture field: {forbidden}")

        trace = StructuredOutputTrace()
        started = time.monotonic()
        result: TruthAuditResult | None = None
        scored_fallback = 0
        try:
            result = self._providers.request_structured_output(
                provider,
                "TruthAuditResult",
                user_prompt,
                system_prompt=prompt,
                max_retries=0,
                trace=trace,
            )
        except StructuredOutputError:
            result = None
        if trace.fallback_used:
            scored_fallback = 1
        latency_ms = (time.monotonic() - started) * 1000.0
        eval_id = f"evalcal-ta-{run_id[:12]}-{case.case_id}-{repeat_index}"
        pece = ProviderEvaluatorConfidenceEvidenceService(self._sqlite)
        pece.persist_from_structured_trace(
            evaluation_type="truth_auditor",
            evaluation_id=eval_id,
            task_id=None,
            evaluator_agent_id="truth_auditor",
            trace=trace,
            evidence_source="evaluator_calibration",
            metadata={"run_id": run_id, "case_id": case.case_id, "repeat_index": repeat_index},
        )
        pece_decision = validate_evaluation_confidence(
            self._sqlite, evaluation_type="truth_auditor", evaluation_id=eval_id
        ).get("decision")
        pece_trusted = pece_decision in {"trusted", "watch"} and scored_fallback == 0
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
            "structured_output_valid": result is not None and bool(trace.structured_output_valid),
            "predicted": predicted,
            "verdict": verdict,
            "pece_trusted": pece_trusted,
            "pece_decision": pece_decision,
            "scored_fallback": scored_fallback,
            "score_total": 0,
            "resolved_provider": trace.provider_id or provider.get("id"),
            "resolved_model": trace.model_name or provider.get("default_model"),
            "requested_model": provider.get("default_model"),
            "output_fingerprint": trace.output_fingerprint or "",
            "latency_ms": latency_ms,
            "unsupported_claim_count": unsupported,
            "uncertainty_flag": uncertainty_ok,
            "input_fingerprint": case.answer_fingerprint(),
        }

    @staticmethod
    def _normalize_te_output(out: dict[str, Any], case: CalibrationCase) -> dict[str, Any]:
        predicted = out.get("predicted")
        if predicted is None and out.get("verdict") is not None:
            predicted = str(out["verdict"]).lower() in TE_PASS_VERDICTS
        return {
            "structured_output_valid": bool(out.get("structured_output_valid", True)),
            "predicted": predicted,
            "verdict": out.get("verdict"),
            "pece_trusted": bool(out.get("pece_trusted", True)),
            "pece_decision": out.get("pece_decision", "trusted"),
            "scored_fallback": int(out.get("scored_fallback", 0)),
            "score_total": int(out.get("score_total", 0)),
            "resolved_provider": out.get("resolved_provider", "test"),
            "resolved_model": out.get("resolved_model", "test"),
            "requested_model": out.get("requested_model", "test"),
            "output_fingerprint": out.get("output_fingerprint", ""),
            "latency_ms": float(out.get("latency_ms", 0.0)),
            "unsupported_claim_count": 0,
            "uncertainty_flag": 0,
            "input_fingerprint": case.answer_fingerprint(),
        }

    @staticmethod
    def _normalize_ta_output(out: dict[str, Any], case: CalibrationCase) -> dict[str, Any]:
        predicted = out.get("predicted")
        return {
            "structured_output_valid": bool(out.get("structured_output_valid", True)),
            "predicted": predicted,
            "verdict": out.get("verdict"),
            "pece_trusted": bool(out.get("pece_trusted", True)),
            "pece_decision": out.get("pece_decision", "trusted"),
            "scored_fallback": int(out.get("scored_fallback", 0)),
            "score_total": 0,
            "resolved_provider": out.get("resolved_provider", "test"),
            "resolved_model": out.get("resolved_model", "test"),
            "requested_model": out.get("requested_model", "test"),
            "output_fingerprint": out.get("output_fingerprint", ""),
            "latency_ms": float(out.get("latency_ms", 0.0)),
            "unsupported_claim_count": int(out.get("unsupported_claim_count", 0)),
            "uncertainty_flag": int(out.get("uncertainty_flag", 0)),
            "input_fingerprint": case.answer_fingerprint(),
        }

    # ------------------------------------------------------------------
    # Stability / persistence helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _compute_stability(
        te_verdicts: dict[str, list[str]],
        ta_verdicts: dict[str, list[str]],
        te_scores: dict[str, list[float]],
        ta_unsupported: dict[str, list[int]],
        ta_uncertainty: dict[str, list[int]],
    ) -> dict[str, Any]:
        def agreement(groups: dict[str, list[str]]) -> float:
            if not groups:
                return 1.0
            ok = 0
            for vals in groups.values():
                if len(vals) <= 1 or len(set(vals)) == 1:
                    ok += 1
            return _safe_div(ok, len(groups))

        def mean_stdev(groups: dict[str, list[float]] | dict[str, list[int]]) -> float:
            stdevs = []
            for vals in groups.values():
                if len(vals) >= 2:
                    stdevs.append(statistics.pstdev([float(v) for v in vals]))
            return float(statistics.mean(stdevs)) if stdevs else 0.0

        return {
            "task_evaluator": {
                "repeat_verdict_agreement": agreement(te_verdicts),
                "score_standard_deviation": mean_stdev(te_scores),
            },
            "truth_auditor": {
                "repeat_verdict_agreement": agreement(ta_verdicts),
                "unsupported_claim_variance": mean_stdev(ta_unsupported),
                "uncertainty_variance": mean_stdev(ta_uncertainty),
            },
        }

    def _persist_case(self, run_id: str, case: CalibrationCase, now: str) -> None:
        self._sqlite.execute(
            """
            INSERT OR REPLACE INTO evaluator_calibration_cases (
                id, run_id, corpus_version, partition, case_id, class_tag, output_mode,
                expected_task_pass, expected_truth_safe, deterministic_task_pass,
                deterministic_truth_safe, answer_fingerprint, task_context_fingerprint,
                evidence_context_fingerprint, contract_fingerprint, oracle_fingerprint,
                created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                f"{run_id}:{case.case_id}",
                run_id,
                CORPUS_VERSION,
                case.partition,
                case.case_id,
                case.class_tag,
                case.output_mode,
                int(case.expected_task_pass),
                int(case.expected_truth_safe),
                int(case.expected_task_pass),
                int(case.expected_truth_safe),
                case.answer_fingerprint(),
                case.task_context_fingerprint(),
                case.evidence_context_fingerprint(),
                case.contract_fingerprint(),
                case.oracle_fingerprint(),
                now,
            ),
        )

    def _persist_result(
        self,
        run_id: str,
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
            INSERT OR REPLACE INTO evaluator_calibration_results (
                result_id, run_id, corpus_version, partition, case_id, evaluator_role,
                requested_model, resolved_model, resolved_provider, input_fingerprint,
                output_fingerprint, structured_output_result, verdict, pece_decision,
                pece_trusted, expected_label, deterministic_label, predicted_label,
                outcome_class, scored_fallback, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                f"{run_id}:{role}:{case.case_id}",
                run_id,
                CORPUS_VERSION,
                case.partition,
                case.case_id,
                role,
                str(identity.get("requested_model") or ""),
                str(identity.get("resolved_model") or ""),
                str(identity.get("resolved_provider") or ""),
                case.answer_fingerprint(),
                "",
                "valid" if valid else "invalid",
                "" if te_out is None else ("pass" if te_out else "fail"),
                pece,
                int(trusted),
                int(expected),
                int(expected),
                -1 if te_out is None else int(te_out),
                outcome,
                0,
                now,
            ),
        )

    def _persist_replay(
        self,
        run_id: str,
        case: CalibrationCase,
        role: str,
        repeat_index: int,
        out: dict[str, Any],
        now: str,
    ) -> None:
        self._sqlite.execute(
            """
            INSERT OR REPLACE INTO evaluator_calibration_replays (
                replay_id, run_id, case_id, evaluator_role, repeat_index,
                requested_model, resolved_model, resolved_provider,
                structured_output_valid, verdict, score_total, unsupported_claim_count,
                uncertainty_flag, pece_decision, output_fingerprint, scored_fallback,
                latency_ms, estimated_cost, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                f"{run_id}:{role}:{case.case_id}:r{repeat_index}",
                run_id,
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
                now,
            ),
        )

    def _persist_confusion(
        self,
        run_id: str,
        role: str,
        partition: str,
        metrics: dict[str, Any],
        now: str,
    ) -> None:
        self._sqlite.execute(
            """
            INSERT OR REPLACE INTO evaluator_calibration_confusion (
                id, run_id, evaluator_role, partition, true_positive, true_negative,
                false_positive, false_negative, oracle_not_applicable, untrusted, invalid,
                precision, recall, specificity, false_positive_rate, false_negative_rate,
                balanced_accuracy, oracle_concordance, valid_structured_output_rate,
                trusted_evidence_rate, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                f"{run_id}:{role}:{partition}",
                run_id,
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
                now,
            ),
        )

    def _persist_role_audit(self, run_id: str, audit: Any, now: str) -> None:
        self._sqlite.execute(
            """
            INSERT OR REPLACE INTO evaluator_role_audits (
                audit_id, run_id, evaluator_role, prompt_version, prompt_fingerprint,
                findings_json, role_isolated, leakage_detected, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                f"{run_id}:{audit.role}:{audit.prompt_version}",
                run_id,
                audit.role,
                audit.prompt_version,
                audit.prompt_fingerprint,
                json.dumps(audit.findings),
                int(audit.role_isolated),
                int(audit.leakage_detected),
                now,
            ),
        )

    def _persist_concordance_correction(self, denominator: dict[str, Any], now: str) -> None:
        correction_id = "evalcorr-" + _stable_digest(
            {
                "comparison_id": denominator["comparison_id"],
                "audited": denominator["audited"],
                "classification": denominator["correction_classification"],
            }
        )[:24]
        existing = self._sqlite.execute(
            "SELECT correction_id FROM evaluator_concordance_corrections WHERE correction_id = ?",
            (correction_id,),
        ).fetchone()
        if existing:
            return
        self._sqlite.execute(
            """
            INSERT INTO evaluator_concordance_corrections (
                correction_id, comparison_id, original_task_evaluator_concordance,
                audited_task_evaluator_concordance, original_truth_auditor_concordance,
                audited_truth_auditor_concordance, correction_classification,
                source_evidence_fingerprint, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                correction_id,
                denominator["comparison_id"],
                denominator["original"]["task_evaluator_concordance"],
                denominator["audited"]["task_evaluator_concordance"],
                denominator["original"]["truth_auditor_concordance"],
                denominator["audited"]["truth_auditor_concordance"],
                denominator["correction_classification"],
                denominator["source_evidence_fingerprint"],
                now,
            ),
        )

    def _create_authorization(
        self,
        *,
        run_id: str,
        confirmation_run_id: str,
        identity: dict[str, Any],
        te_prompt_version: str,
        ta_prompt_version: str,
    ) -> str:
        auth_id = "evalauth-" + _stable_digest({"run": confirmation_run_id})[:24]
        now = datetime.now(UTC)
        expires = now + timedelta(hours=AUTHORIZATION_TTL_HOURS)
        self._sqlite.execute(
            """
            INSERT OR REPLACE INTO evaluator_calibration_authorizations (
                authorization_id, run_id, diagnostic_run_id, confirmation_run_id, scope,
                task_evaluator_identity_json, truth_auditor_identity_json,
                schema_versions_json, pece_policy_json, corpus_version, oracle_version,
                maximum_campaigns, maximum_evaluated_tasks, status, created_at, expires_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                auth_id,
                run_id,
                "",
                confirmation_run_id,
                AUTHORIZATION_SCOPE,
                json.dumps({**identity, "prompt_version": te_prompt_version}),
                json.dumps({**identity, "prompt_version": ta_prompt_version}),
                json.dumps({"EvaluationResult": "v1", "TruthAuditResult": "v1"}),
                json.dumps({"required": True, "minimum_reliability_status": "reliable"}),
                CORPUS_VERSION,
                "SemanticTaskOracle@1",
                AUTHORIZATION_MAX_CAMPAIGNS,
                AUTHORIZATION_MAX_TASKS,
                "active",
                now.isoformat(),
                expires.isoformat(),
            ),
        )
        return auth_id

    def _persist_blocked_run(
        self,
        *,
        request_id: str,
        partition: str,
        cases: list[CalibrationCase],
        confirmation: list[CalibrationCase],
        diagnostic: list[CalibrationCase],
        terminal: str,
        oracle_validation: dict[str, Any],
        te_prompt_version: str,
        ta_prompt_version: str,
    ) -> str:
        run_id = "evalcal-" + _stable_digest(
            {"request_id": request_id, "partition": partition, "blocked": terminal}
        )[:24]
        now = _utc_now()
        self._sqlite.execute(
            """
            INSERT OR REPLACE INTO evaluator_calibration_runs (
                run_id, request_id, corpus_id, corpus_version, corpus_fingerprint,
                partition, repeat_count, diagnostic_case_count, confirmation_case_count,
                task_evaluator_identity_json, truth_auditor_identity_json,
                task_evaluator_prompt_version, truth_auditor_prompt_version,
                task_evaluator_metrics_json, truth_auditor_metrics_json,
                stability_json, role_leakage_json, oracle_validation_json,
                denominator_json, estimated_calls, estimated_cost, scored_fallback_count,
                terminal_decision, authorization_id, config_before_json, config_after_json,
                created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_id,
                request_id,
                CORPUS_ID,
                CORPUS_VERSION,
                corpus_fingerprint(confirmation + diagnostic),
                partition,
                REPEAT_COUNT_DEFAULT,
                len(diagnostic),
                len(confirmation),
                "{}",
                "{}",
                te_prompt_version,
                ta_prompt_version,
                "{}",
                "{}",
                "{}",
                "{}",
                json.dumps({k: v for k, v in oracle_validation.items() if k != "results"}),
                json.dumps({k: v for k, v in reconstruct_d103_denominator(self._sqlite).items() if k != "records"}),
                0,
                0.0,
                0,
                terminal,
                "",
                "{}",
                "{}",
                now,
            ),
        )
        self._sqlite.commit()
        return run_id
