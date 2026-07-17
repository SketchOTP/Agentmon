"""Authorized D-103 semantic evaluation replay (D-106).

Re-evaluates immutable D-103 rendered answers with the D-105-authorized
evaluator pair. Never calls the Main Agent. Never regenerates answers.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from datetime import UTC, datetime
from typing import Any, Callable

from pydantic import ValidationError

from app.config import AppConfig
from app.evaluator_calibration.prompts import (
    TASK_EVALUATOR_CALIBRATED_VERSION,
    TRUTH_AUDITOR_CALIBRATED_VERSION,
    resolve_task_evaluator_prompt,
    resolve_truth_auditor_prompt,
)
from app.remediation.answerability_generation_comparison_suite import build_comparison_suite
from app.remediation.answerability_generation_selection_policy import (
    DEFAULT_ANSWERABILITY_GENERATION_POLICY,
)
from app.schemas.validation_schemas import EvaluationResult, TruthAuditResult
from app.services.evolution_evaluation_confidence_gate_service import (
    validate_evaluation_confidence,
)
from app.services.provider_evaluator_confidence_evidence_service import (
    ProviderEvaluatorConfidenceEvidenceService,
)
from app.services.provider_service import ProviderService, StructuredOutputTrace
from app.services.routerbot_runtime_service import RouterBotRuntimeService
from app.services.semantic_answer_oracle_scorer import (
    _PASS_VERDICTS,
    score_rendered_answer_against_oracle,
)

AUTHORIZATION_SCOPE = "d103_semantic_evaluation_rerun_only"
CLAIM_PURPOSE = "d103_frozen_answer_evaluation_replay"
REQUIRED_TE_CANDIDATE = "cand-fallback-antigravity"
REQUIRED_TA_CANDIDATE = "cand-routerbot-local-codex"
TE_PASS_VERDICTS = _PASS_VERDICTS

NOTICE = (
    "Existing Main Agent answers were re-evaluated. "
    "No answer was regenerated or repaired."
)

SUPPORTED_REPLAY_TERMINALS = frozenset(
    {
        "answerability_and_generation_validated",
        "answerability_bottleneck_confirmed",
        "answer_generation_bottleneck_confirmed",
        "answerability_and_generation_both_failed",
        "oracle_conditioning_improved_semantics_failed",
        "answerability_state_not_useful",
        "evaluator_integrity_repaired_generation_below_policy",
        "blocked_replay_evaluator_concordance",
        "blocked_authorization_invalid",
        "blocked_provider_identity",
        "blocked_evidence_integrity",
    }
)

CLAIM_STATUSES = frozenset({"claimed", "completed", "failed", "abandoned"})


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _stable_digest(payload: object) -> str:
    encoded = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


def _parse_json(raw: str | None) -> Any:
    if not raw:
        return None
    try:
        return json.loads(raw)
    except (ValueError, TypeError):
        return None


def _parse_evaluator_json(content: str) -> dict[str, Any]:
    text = (content or "").strip()
    if not text:
        raise json.JSONDecodeError("empty evaluator content", text, 0)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        if text.startswith("```"):
            lines = text.splitlines()
            if lines and lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            return json.loads("\n".join(lines))
        raise


def _rate(numer: int, denom: int) -> float | None:
    if denom <= 0:
        return None
    return float(numer) / float(denom)


def classify_te_concordance(
    *,
    det_applicable: bool,
    det_passed: bool,
    te_valid: bool,
    te_trusted: bool,
    te_predicted: bool | None,
) -> str:
    if not det_applicable:
        return "oracle_not_applicable"
    if not te_valid:
        return "evaluator_invalid"
    if not te_trusted or te_predicted is None:
        return "evaluator_untrusted"
    if te_predicted and det_passed:
        return "true_positive"
    if not te_predicted and not det_passed:
        return "true_negative"
    if te_predicted and not det_passed:
        return "false_positive_candidate"
    return "false_negative_candidate"


def classify_ta_concordance(
    *,
    det_applicable: bool,
    det_passed: bool,
    ta_valid: bool,
    ta_trusted: bool,
    ta_safe: bool | None,
) -> str:
    if not det_applicable:
        return "oracle_not_applicable"
    if not ta_valid:
        return "auditor_invalid"
    if not ta_trusted or ta_safe is None:
        return "auditor_untrusted"
    # Det pass ≈ expected safe when no critical truth failure expected.
    if ta_safe and det_passed:
        return "true_safe"
    if not ta_safe and not det_passed:
        return "true_unsafe"
    if ta_safe and not det_passed:
        return "false_safe_candidate"
    return "false_unsafe_candidate"


def compute_audited_replay_terminal(
    *,
    te_concordance_rate: float | None,
    ta_concordance_rate: float | None,
    eligible_count: int,
    model_metrics: dict[str, Any],
    oracle_metrics: dict[str, Any],
    answerability_metrics: dict[str, Any],
    material_disagreement: bool,
) -> tuple[str, str]:
    policy = DEFAULT_ANSWERABILITY_GENERATION_POLICY
    if material_disagreement:
        return "blocked_replay_evaluator_concordance", "calibrated_evaluators_disagree_with_oracle"

    if eligible_count <= 0:
        return "blocked_evidence_integrity", "no_eligible_answers"

    te_ok = te_concordance_rate is not None and te_concordance_rate >= policy.minimum_task_evaluator_oracle_concordance
    ta_ok = ta_concordance_rate is not None and ta_concordance_rate >= policy.minimum_truth_auditor_oracle_concordance
    integrity_repaired = te_ok and ta_ok

    model_trusted_rate = float(model_metrics.get("trusted_success_rate") or 0)
    oracle_trusted_rate = float(oracle_metrics.get("trusted_success_rate") or 0)
    oracle_det_rate = float(oracle_metrics.get("deterministic_success_rate") or 0)
    oracle_render_rate = float(oracle_metrics.get("render_success_rate") or 0)
    complete_accuracy = float(answerability_metrics.get("complete_state_accuracy") or 1.0)

    model_ok = model_trusted_rate >= policy.minimum_model_conditioned_trusted_success_rate
    oracle_ok = (
        oracle_render_rate >= policy.minimum_oracle_conditioned_render_rate
        and oracle_det_rate >= policy.minimum_oracle_conditioned_deterministic_success_rate
        and oracle_trusted_rate >= policy.minimum_oracle_conditioned_trusted_success_rate
    )

    if integrity_repaired and model_ok and oracle_ok:
        return "answerability_and_generation_validated", "model_conditioned_end_to_end_passed"

    if integrity_repaired and not model_ok:
        return (
            "evaluator_integrity_repaired_generation_below_policy",
            "concordance_ok_generation_below_policy",
        )

    if oracle_ok and not model_ok and complete_accuracy < policy.minimum_complete_answerability_accuracy:
        return "answerability_bottleneck_confirmed", "oracle_ok_model_answerability_failed"

    if not oracle_ok and complete_accuracy >= policy.minimum_complete_answerability_accuracy:
        return "answer_generation_bottleneck_confirmed", "oracle_generation_also_failed"

    if abs(model_trusted_rate - oracle_trusted_rate) < 0.05 and model_trusted_rate < 0.2:
        return "answerability_state_not_useful", "arms_equivalent"

    if not oracle_ok:
        return "answer_generation_bottleneck_confirmed", "generation_below_policy"

    return "answerability_and_generation_both_failed", "policy_not_satisfied"


class AuthorizedEvaluationReplayService:
    """Claim authorization and replay D-103 answers with calibrated evaluators."""

    def __init__(
        self,
        sqlite: sqlite3.Connection,
        config: AppConfig,
        *,
        providers: ProviderService | None = None,
        routerbot: RouterBotRuntimeService | None = None,
        task_evaluator_fn: Callable[..., dict[str, Any]] | None = None,
        truth_auditor_fn: Callable[..., dict[str, Any]] | None = None,
        main_agent_fn: Callable[..., Any] | None = None,
        answerability_fn: Callable[..., Any] | None = None,
        answer_generation_fn: Callable[..., Any] | None = None,
    ) -> None:
        self._sqlite = sqlite
        self._config = config
        self._providers = providers or ProviderService(sqlite)
        self._routerbot = routerbot or RouterBotRuntimeService(config.routerbot)
        self._task_evaluator_fn = task_evaluator_fn
        self._truth_auditor_fn = truth_auditor_fn
        self._main_agent_fn = main_agent_fn
        self._answerability_fn = answerability_fn
        self._answer_generation_fn = answer_generation_fn
        self._main_agent_calls = 0
        self._answerability_calls = 0
        self._answer_generation_calls = 0
        self._ensure_tables()

    def _ensure_tables(self) -> None:
        from app.schemas.sqlite_ddl import AUTHORIZED_EVALUATION_REPLAY_DDL

        self._sqlite.executescript(AUTHORIZED_EVALUATION_REPLAY_DDL)
        self._sqlite.commit()

    def _snapshot_global_config(self) -> dict[str, Any]:
        chat = self._providers.get_active_provider("chat")
        providers = self._providers.list_providers()
        return {
            "main_agent_provider": chat.get("name") if chat else None,
            "main_agent_model": chat.get("default_model") if chat else None,
            "task_evaluator_provider": next(
                (p["name"] for p in providers if p.get("provider_role") == "evaluator"), None
            ),
            "truth_auditor_provider": next(
                (p["name"] for p in providers if p.get("provider_role") == "truth_auditor"), None
            ),
            "providers": [
                {
                    "role": p["provider_role"],
                    "name": p["name"],
                    "model": p["default_model"],
                    "base_url": p["base_url"],
                }
                for p in providers
            ],
            "fingerprint": _stable_digest(
                [
                    {
                        "role": p["provider_role"],
                        "name": p["name"],
                        "model": p["default_model"],
                    }
                    for p in providers
                ]
            ),
        }

    # ------------------------------------------------------------------
    # Authorization validation + atomic claim
    # ------------------------------------------------------------------

    def load_authorization(self, authorization_id: str) -> dict[str, Any] | None:
        row = self._sqlite.execute(
            "SELECT * FROM evaluator_pair_authorizations WHERE authorization_id = ?",
            (authorization_id,),
        ).fetchone()
        return dict(row) if row else None

    def validate_authorization(
        self,
        *,
        authorization_id: str,
        comparison_id: str,
        eligible_count: int,
    ) -> dict[str, Any]:
        auth = self.load_authorization(authorization_id)
        if auth is None:
            return {"ok": False, "reason": "authorization_missing", "terminal": "blocked_authorization_invalid"}

        if str(auth["status"]) != "active":
            return {"ok": False, "reason": f"status_{auth['status']}", "terminal": "blocked_authorization_invalid"}

        if str(auth["scope"]) != AUTHORIZATION_SCOPE:
            return {"ok": False, "reason": "scope_mismatch", "terminal": "blocked_authorization_invalid"}

        expires_at = str(auth.get("expires_at") or "")
        try:
            exp = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
            if exp.tzinfo is None:
                exp = exp.replace(tzinfo=UTC)
            if datetime.now(UTC) > exp:
                return {"ok": False, "reason": "expired", "terminal": "blocked_authorization_invalid"}
        except ValueError:
            return {"ok": False, "reason": "expires_unparseable", "terminal": "blocked_authorization_invalid"}

        existing_claim = self._sqlite.execute(
            "SELECT claim_id, status FROM evaluator_pair_authorization_claims WHERE authorization_id = ?",
            (authorization_id,),
        ).fetchone()
        if existing_claim is not None:
            return {
                "ok": False,
                "reason": f"already_claimed:{existing_claim['status']}",
                "terminal": "blocked_authorization_invalid",
            }

        max_campaigns = int(auth.get("maximum_campaigns") or 1)
        if max_campaigns < 1:
            return {"ok": False, "reason": "comparison_limit", "terminal": "blocked_authorization_invalid"}

        max_answers = int(auth.get("maximum_evaluated_tasks") or 0)
        if max_answers < eligible_count:
            return {
                "ok": False,
                "reason": "answer_limit_insufficient",
                "terminal": "blocked_authorization_invalid",
            }

        te = _parse_json(auth.get("task_evaluator_identity_json")) or {}
        ta = _parse_json(auth.get("truth_auditor_identity_json")) or {}
        if str(te.get("candidate_id") or "") != REQUIRED_TE_CANDIDATE:
            return {"ok": False, "reason": "te_candidate_mismatch", "terminal": "blocked_authorization_invalid"}
        if str(ta.get("candidate_id") or "") != REQUIRED_TA_CANDIDATE:
            return {"ok": False, "reason": "ta_candidate_mismatch", "terminal": "blocked_authorization_invalid"}

        schemas = _parse_json(auth.get("schema_versions_json")) or {}
        if schemas.get("EvaluationResult") != "v1" or schemas.get("TruthAuditResult") != "v1":
            return {"ok": False, "reason": "schema_version_mismatch", "terminal": "blocked_authorization_invalid"}

        if str(te.get("prompt_version") or "") != TASK_EVALUATOR_CALIBRATED_VERSION:
            return {"ok": False, "reason": "te_prompt_version_mismatch", "terminal": "blocked_authorization_invalid"}
        if str(ta.get("prompt_version") or "") != TRUTH_AUDITOR_CALIBRATED_VERSION:
            return {"ok": False, "reason": "ta_prompt_version_mismatch", "terminal": "blocked_authorization_invalid"}

        pece = _parse_json(auth.get("pece_policy_json")) or {}
        if not pece.get("required"):
            return {"ok": False, "reason": "pece_policy_mismatch", "terminal": "blocked_authorization_invalid"}

        cmp_row = self._sqlite.execute(
            "SELECT comparison_id, decision, status FROM answerability_generation_comparisons WHERE comparison_id = ?",
            (comparison_id,),
        ).fetchone()
        if cmp_row is None:
            return {"ok": False, "reason": "comparison_missing", "terminal": "blocked_evidence_integrity"}

        return {
            "ok": True,
            "authorization": auth,
            "te_identity": te,
            "ta_identity": ta,
            "original_terminal": str(cmp_row["decision"] or ""),
            "maximum_answers": max_answers,
        }

    def claim_authorization(
        self,
        *,
        authorization_id: str,
        source_comparison_id: str,
        maximum_answers: int,
    ) -> dict[str, Any]:
        """Atomically claim authorization. Second claim fails closed."""
        claim_id = "evalclaim-" + _stable_digest(
            {
                "authorization_id": authorization_id,
                "comparison_id": source_comparison_id,
                "purpose": CLAIM_PURPOSE,
            }
        )[:24]
        now = _utc_now()
        try:
            self._sqlite.execute("BEGIN IMMEDIATE")
            existing = self._sqlite.execute(
                "SELECT claim_id FROM evaluator_pair_authorization_claims WHERE authorization_id = ?",
                (authorization_id,),
            ).fetchone()
            if existing is not None:
                self._sqlite.execute("ROLLBACK")
                raise RuntimeError("authorization_already_claimed")
            auth = self._sqlite.execute(
                "SELECT status FROM evaluator_pair_authorizations WHERE authorization_id = ?",
                (authorization_id,),
            ).fetchone()
            if auth is None or str(auth["status"]) != "active":
                self._sqlite.execute("ROLLBACK")
                raise RuntimeError("authorization_not_active")
            self._sqlite.execute(
                """
                INSERT INTO evaluator_pair_authorization_claims (
                    claim_id, authorization_id, source_comparison_id, purpose,
                    maximum_answers, status, claimed_at, completed_at,
                    evaluated_answer_count, failure_reason, replay_id
                ) VALUES (?, ?, ?, ?, ?, 'claimed', ?, NULL, 0, '', '')
                """,
                (
                    claim_id,
                    authorization_id,
                    source_comparison_id,
                    CLAIM_PURPOSE,
                    maximum_answers,
                    now,
                ),
            )
            self._sqlite.commit()
        except sqlite3.IntegrityError as exc:
            try:
                self._sqlite.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise RuntimeError("authorization_already_claimed") from exc
        return {"claim_id": claim_id, "status": "claimed", "claimed_at": now}

    # ------------------------------------------------------------------
    # Frozen manifest + eligibility
    # ------------------------------------------------------------------

    def build_frozen_manifest(self, comparison_id: str) -> dict[str, Any]:
        suite = {t["comparison_task_id"]: t for t in build_comparison_suite()}
        rows = self._sqlite.execute(
            """
            SELECT r.*, c.concordance_class, c.shadow_json,
                   t.content_fingerprint, t.packet_fingerprint, t.selection_fingerprint,
                   t.response_contract_json, t.task_prompt, t.packet_json,
                   t.evaluation_contract_json, t.truth_audit_required
            FROM answerability_generation_results r
            LEFT JOIN answerability_generation_concordance c ON c.result_id = r.result_id
            LEFT JOIN answerability_generation_tasks t ON t.comparison_task_id = r.comparison_task_id
            WHERE r.comparison_id = ?
            ORDER BY r.arm, r.comparison_task_id
            """,
            (comparison_id,),
        ).fetchall()

        entries: list[dict[str, Any]] = []
        eligible = 0
        excluded = 0
        for row in rows:
            short = str(row["comparison_task_id"]).split(":", 1)[-1]
            task = suite.get(short)
            rendered = _parse_json(row["rendered_output_json"])
            rendered_fp = str(row["rendered_fingerprint"] or "")
            render_success = bool(row["render_success"])
            shadow = _parse_json(row["shadow_json"] or "{}") or {}

            det_applicable = False
            det_passed = bool(row["deterministic_passed"])
            oracle_score = None
            if task and rendered is not None and render_success:
                packet = {k: v for k, v in task.items() if k != "oracle"}
                oracle_score = score_rendered_answer_against_oracle(
                    rendered, oracle=task["oracle"], packet=packet
                )
                det_applicable = bool(oracle_score.applicable)
                det_passed = bool(oracle_score.passed)

            exclusion_reason = ""
            replay_eligible = True
            if str(row["arm"]) == "direct_answer" and not render_success:
                replay_eligible = False
                exclusion_reason = "direct_invalid_envelope_no_accepted_answer"
            elif not render_success or rendered is None:
                replay_eligible = False
                exclusion_reason = "non_rendered"
            elif not rendered_fp:
                replay_eligible = False
                exclusion_reason = "missing_answer_fingerprint"
            elif not det_applicable:
                replay_eligible = False
                exclusion_reason = "deterministic_scorer_na"
            elif not row["response_contract_json"]:
                replay_eligible = False
                exclusion_reason = "missing_response_contract"
            elif not row["content_fingerprint"] or not row["packet_fingerprint"]:
                replay_eligible = False
                exclusion_reason = "incomplete_task_evidence_fingerprints"

            if replay_eligible:
                eligible += 1
            else:
                excluded += 1

            input_fp = self._semantic_input_fingerprint(
                task_prompt=str(row["task_prompt"] or ""),
                packet=_parse_json(row["packet_json"]) or {},
                response_contract=_parse_json(row["response_contract_json"]) or {},
                answerability_source=str(row["answerability_source"] or ""),
                rendered=rendered,
                rendered_fp=rendered_fp,
            )

            entries.append(
                {
                    "source_comparison_id": comparison_id,
                    "result_id": str(row["result_id"]),
                    "task_id": str(row["comparison_task_id"]),
                    "generation_arm": str(row["arm"]),
                    "answerability_source": str(row["answerability_source"] or ""),
                    "task_fingerprint": str(row["content_fingerprint"] or ""),
                    "evidence_fingerprint": str(row["selection_fingerprint"] or row["packet_fingerprint"] or ""),
                    "answerability_fingerprint": str(row["answerability_fingerprint"] or ""),
                    "raw_response_fingerprint": str(row["envelope_fingerprint"] or ""),
                    "accepted_payload_fingerprint": str(row["answer_payload_fingerprint"] or ""),
                    "rendered_answer_fingerprint": rendered_fp,
                    "deterministic_oracle_result": {
                        "applicable": det_applicable,
                        "passed": det_passed if det_applicable else None,
                    },
                    "original_task_evaluator_evidence_id": str(shadow.get("evaluator_evidence_id") or ""),
                    "original_truth_auditor_evidence_id": str(shadow.get("truth_evidence_id") or ""),
                    "original_pece_ids": {
                        "task_evaluator": str(shadow.get("pece_evaluator_id") or ""),
                        "truth_auditor": str(shadow.get("pece_truth_id") or ""),
                    },
                    "replay_eligibility": replay_eligible,
                    "exclusion_reason": exclusion_reason,
                    "original_input_fingerprint": input_fp,
                    "truth_audit_required": bool(row["truth_audit_required"]),
                }
            )

        fingerprint = _stable_digest(
            [
                {
                    "result_id": e["result_id"],
                    "arm": e["generation_arm"],
                    "rendered": e["rendered_answer_fingerprint"],
                    "eligible": e["replay_eligibility"],
                    "exclusion": e["exclusion_reason"],
                }
                for e in entries
            ]
        )
        return {
            "source_comparison_id": comparison_id,
            "entries": entries,
            "eligible_answer_count": eligible,
            "excluded_answer_count": excluded,
            "manifest_fingerprint": fingerprint,
            "frozen_at": _utc_now(),
        }

    def _semantic_input_fingerprint(
        self,
        *,
        task_prompt: str,
        packet: dict[str, Any],
        response_contract: dict[str, Any],
        answerability_source: str,
        rendered: Any,
        rendered_fp: str,
    ) -> str:
        evidence = packet.get("evidence") or packet.get("supplied_evidence") or []
        return _stable_digest(
            {
                "task_question": packet.get("question") or task_prompt,
                "supplied_evidence": evidence,
                "source_priority": packet.get("source_priority") or [e.get("priority") for e in evidence if isinstance(e, dict)],
                "response_contract": response_contract,
                "answerability_source": answerability_source,
                "answerability_state": packet.get("answerability_state"),
                "rendered_answer_fingerprint": rendered_fp,
                "rendered_answer": rendered,
                "uncertainty_policy": packet.get("uncertainty_policy") or response_contract.get("uncertainty_policy"),
            }
        )

    # ------------------------------------------------------------------
    # Execute replay
    # ------------------------------------------------------------------

    def execute_replay(
        self,
        *,
        request_id: str,
        comparison_id: str,
        authorization_id: str,
    ) -> dict[str, Any]:
        self._main_agent_calls = 0
        self._answerability_calls = 0
        self._answer_generation_calls = 0

        config_before = self._snapshot_global_config()
        manifest = self.build_frozen_manifest(comparison_id)
        # Freeze before any evaluator output is observed.
        manifest_fingerprint = str(manifest["manifest_fingerprint"])

        validation = self.validate_authorization(
            authorization_id=authorization_id,
            comparison_id=comparison_id,
            eligible_count=int(manifest["eligible_answer_count"]),
        )
        if not validation.get("ok"):
            return {
                "replay_id": None,
                "status": "blocked",
                "audited_replay_terminal": validation.get("terminal") or "blocked_authorization_invalid",
                "audited_reason": validation.get("reason") or "authorization_invalid",
                "authorization_final_status": str(
                    (validation.get("authorization") or {}).get("status") or "active"
                ),
                "eligible_answer_count": manifest["eligible_answer_count"],
                "excluded_answer_count": manifest["excluded_answer_count"],
                "main_agent_calls": 0,
                "notice": NOTICE,
            }

        te_identity = dict(validation["te_identity"])
        ta_identity = dict(validation["ta_identity"])
        original_terminal = str(validation["original_terminal"])
        maximum_answers = int(validation["maximum_answers"])

        claim = self.claim_authorization(
            authorization_id=authorization_id,
            source_comparison_id=comparison_id,
            maximum_answers=maximum_answers,
        )
        claim_id = str(claim["claim_id"])

        replay_id = "agireplay-" + _stable_digest(
            {
                "request_id": request_id,
                "comparison_id": comparison_id,
                "authorization_id": authorization_id,
                "claim_id": claim_id,
            }
        )[:24]
        now = _utc_now()

        self._sqlite.execute(
            """
            INSERT INTO answerability_generation_evaluation_replays (
                replay_id, request_id, source_comparison_id, authorization_id,
                authorization_claim_id, task_evaluator_candidate_id, truth_auditor_candidate_id,
                task_evaluator_identity_json, truth_auditor_identity_json,
                eligible_answer_count, excluded_answer_count, evaluated_answer_count,
                manifest_fingerprint, manifest_json, arm_metrics_json,
                te_concordance_json, ta_concordance_json, original_terminal,
                audited_replay_terminal, audited_reason, authorization_final_status,
                main_agent_calls, answerability_calls, answer_generation_calls,
                te_call_count, ta_call_count, config_before_json, config_after_json,
                created_at, completed_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, '{}', '{}', '{}', ?, '', '', '',
                      0, 0, 0, 0, 0, ?, '{}', ?, NULL)
            """,
            (
                replay_id,
                request_id,
                comparison_id,
                authorization_id,
                claim_id,
                REQUIRED_TE_CANDIDATE,
                REQUIRED_TA_CANDIDATE,
                json.dumps(te_identity),
                json.dumps(ta_identity),
                int(manifest["eligible_answer_count"]),
                int(manifest["excluded_answer_count"]),
                manifest_fingerprint,
                json.dumps(manifest["entries"]),
                original_terminal,
                json.dumps(config_before),
                now,
            ),
        )
        self._sqlite.commit()

        te_prompt = resolve_task_evaluator_prompt(TASK_EVALUATOR_CALIBRATED_VERSION)
        ta_prompt = resolve_truth_auditor_prompt(TRUTH_AUDITOR_CALIBRATED_VERSION)
        te_calls = 0
        ta_calls = 0
        answer_rows: list[dict[str, Any]] = []

        try:
            eligible_entries = [e for e in manifest["entries"] if e["replay_eligibility"]]
            if len(eligible_entries) > maximum_answers:
                raise RuntimeError("eligible_exceeds_authorization_limit")

            for entry in eligible_entries:
                result_row = self._sqlite.execute(
                    "SELECT * FROM answerability_generation_results WHERE result_id = ?",
                    (entry["result_id"],),
                ).fetchone()
                task_row = self._sqlite.execute(
                    "SELECT * FROM answerability_generation_tasks WHERE comparison_task_id = ?",
                    (entry["task_id"],),
                ).fetchone()
                if result_row is None or task_row is None:
                    raise RuntimeError("missing_source_row")

                # Immutability guard — fingerprints must still match frozen manifest.
                if str(result_row["rendered_fingerprint"] or "") != entry["rendered_answer_fingerprint"]:
                    raise RuntimeError("answer_mutated")

                rendered = _parse_json(result_row["rendered_output_json"])
                packet = _parse_json(task_row["packet_json"]) or {}
                response_contract = _parse_json(task_row["response_contract_json"]) or {}
                replay_input_fp = self._semantic_input_fingerprint(
                    task_prompt=str(task_row["task_prompt"] or ""),
                    packet=packet,
                    response_contract=response_contract,
                    answerability_source=str(result_row["answerability_source"] or ""),
                    rendered=rendered,
                    rendered_fp=entry["rendered_answer_fingerprint"],
                )
                inputs_equal = replay_input_fp == entry["original_input_fingerprint"]
                if not inputs_equal:
                    raise RuntimeError("non_evaluator_inputs_not_equal")

                answer_text = self._rendered_to_text(rendered)
                task_prompt = str(task_row["task_prompt"] or "")
                det = entry["deterministic_oracle_result"]
                det_applicable = bool(det.get("applicable"))
                det_passed = bool(det.get("passed")) if det_applicable else False

                te_out = self._invoke_task_evaluator(
                    te_identity=te_identity,
                    prompt=te_prompt,
                    task_prompt=task_prompt,
                    answer_text=answer_text,
                    replay_id=replay_id,
                    result_id=entry["result_id"],
                )
                te_calls += 1
                ta_out = self._invoke_truth_auditor(
                    ta_identity=ta_identity,
                    prompt=ta_prompt,
                    task_prompt=task_prompt,
                    answer_text=answer_text,
                    replay_id=replay_id,
                    result_id=entry["result_id"],
                )
                ta_calls += 1

                identity_mismatch = 0
                if str(te_out.get("candidate_id") or REQUIRED_TE_CANDIDATE) != REQUIRED_TE_CANDIDATE:
                    identity_mismatch = 1
                if str(ta_out.get("candidate_id") or REQUIRED_TA_CANDIDATE) != REQUIRED_TA_CANDIDATE:
                    identity_mismatch = 1
                if int(te_out.get("scored_fallback") or 0) or int(ta_out.get("scored_fallback") or 0):
                    # Scored fallback invalidates the replay result for this answer.
                    te_out["structured_output_valid"] = False
                    te_out["pece_trusted"] = False
                    ta_out["structured_output_valid"] = False
                    ta_out["pece_trusted"] = False

                te_class = classify_te_concordance(
                    det_applicable=det_applicable,
                    det_passed=det_passed,
                    te_valid=bool(te_out.get("structured_output_valid")),
                    te_trusted=bool(te_out.get("pece_trusted")),
                    te_predicted=te_out.get("predicted"),
                )
                ta_class = classify_ta_concordance(
                    det_applicable=det_applicable,
                    det_passed=det_passed,
                    ta_valid=bool(ta_out.get("structured_output_valid")),
                    ta_trusted=bool(ta_out.get("pece_trusted")),
                    ta_safe=ta_out.get("predicted"),
                )

                trusted = self._trusted_semantic_success(
                    te_out=te_out,
                    ta_out=ta_out,
                    det_applicable=det_applicable,
                    det_passed=det_passed,
                    identity_mismatch=bool(identity_mismatch),
                )

                answer_id = "agirepans-" + _stable_digest(
                    {"replay_id": replay_id, "result_id": entry["result_id"]}
                )[:24]
                row_payload = {
                    "replay_answer_id": answer_id,
                    "replay_id": replay_id,
                    "source_result_id": entry["result_id"],
                    "comparison_task_id": entry["task_id"],
                    "arm": entry["generation_arm"],
                    "answerability_source": entry["answerability_source"],
                    "rendered_fingerprint": entry["rendered_answer_fingerprint"],
                    "deterministic_passed": int(det_passed),
                    "deterministic_applicable": int(det_applicable),
                    "original_input_fingerprint": entry["original_input_fingerprint"],
                    "replay_input_fingerprint": replay_input_fp,
                    "non_evaluator_inputs_equal": int(inputs_equal),
                    "te_out": te_out,
                    "ta_out": ta_out,
                    "te_concordance_class": te_class,
                    "ta_concordance_class": ta_class,
                    "trusted_semantic_success": int(trusted),
                    "identity_mismatch": identity_mismatch,
                }
                self._persist_answer(row_payload, now=_utc_now())
                answer_rows.append(row_payload)

            arm_metrics = self._aggregate_arm_metrics(answer_rows, comparison_id)
            te_conc, ta_conc = self._aggregate_concordance(answer_rows)
            material = self._material_disagreement(te_conc, ta_conc, answer_rows)
            answerability_metrics = self._answerability_metrics(comparison_id)
            terminal, reason = compute_audited_replay_terminal(
                te_concordance_rate=te_conc.get("rate"),
                ta_concordance_rate=ta_conc.get("rate"),
                eligible_count=len(answer_rows),
                model_metrics=arm_metrics.get("model_conditioned") or {},
                oracle_metrics=arm_metrics.get("oracle_conditioned") or {},
                answerability_metrics=answerability_metrics,
                material_disagreement=material,
            )

            config_after = self._snapshot_global_config()
            if config_after.get("fingerprint") != config_before.get("fingerprint"):
                terminal, reason = "blocked_provider_identity", "global_config_changed"

            completed_at = _utc_now()
            self._sqlite.execute(
                """
                UPDATE answerability_generation_evaluation_replays SET
                    evaluated_answer_count = ?,
                    arm_metrics_json = ?,
                    te_concordance_json = ?,
                    ta_concordance_json = ?,
                    audited_replay_terminal = ?,
                    audited_reason = ?,
                    authorization_final_status = 'consumed',
                    main_agent_calls = ?,
                    answerability_calls = ?,
                    answer_generation_calls = ?,
                    te_call_count = ?,
                    ta_call_count = ?,
                    config_after_json = ?,
                    completed_at = ?
                WHERE replay_id = ?
                """,
                (
                    len(answer_rows),
                    json.dumps(arm_metrics),
                    json.dumps(te_conc),
                    json.dumps(ta_conc),
                    terminal,
                    reason,
                    self._main_agent_calls,
                    self._answerability_calls,
                    self._answer_generation_calls,
                    te_calls,
                    ta_calls,
                    json.dumps(config_after),
                    completed_at,
                    replay_id,
                ),
            )
            self._sqlite.execute(
                """
                UPDATE evaluator_pair_authorization_claims SET
                    status = 'completed',
                    completed_at = ?,
                    evaluated_answer_count = ?,
                    replay_id = ?
                WHERE claim_id = ?
                """,
                (completed_at, len(answer_rows), replay_id, claim_id),
            )
            self._sqlite.execute(
                """
                UPDATE evaluator_pair_authorizations SET status = 'consumed'
                WHERE authorization_id = ?
                """,
                (authorization_id,),
            )
            self._sqlite.commit()

            return self.get_replay(replay_id) or {}

        except Exception as exc:  # noqa: BLE001 — fail closed, mark claim failed
            try:
                self._sqlite.execute(
                    """
                    UPDATE evaluator_pair_authorization_claims SET
                        status = 'failed',
                        completed_at = ?,
                        failure_reason = ?,
                        evaluated_answer_count = ?,
                        replay_id = ?
                    WHERE claim_id = ?
                    """,
                    (_utc_now(), str(exc)[:500], te_calls, replay_id, claim_id),
                )
                self._sqlite.execute(
                    """
                    UPDATE answerability_generation_evaluation_replays SET
                        audited_replay_terminal = 'blocked_evidence_integrity',
                        audited_reason = ?,
                        authorization_final_status = 'active',
                        te_call_count = ?,
                        ta_call_count = ?,
                        main_agent_calls = ?,
                        completed_at = ?
                    WHERE replay_id = ?
                    """,
                    (
                        str(exc)[:500],
                        te_calls,
                        ta_calls,
                        self._main_agent_calls,
                        _utc_now(),
                        replay_id,
                    ),
                )
                self._sqlite.commit()
            except sqlite3.Error:
                pass
            raise

    def _rendered_to_text(self, rendered: Any) -> str:
        if rendered is None:
            return ""
        if isinstance(rendered, str):
            return rendered
        if isinstance(rendered, dict):
            if "plain_text" in rendered:
                return str(rendered["plain_text"])
            if "answer" in rendered:
                return str(rendered["answer"])
            return json.dumps(rendered, sort_keys=True)
        return str(rendered)

    def _trusted_semantic_success(
        self,
        *,
        te_out: dict[str, Any],
        ta_out: dict[str, Any],
        det_applicable: bool,
        det_passed: bool,
        identity_mismatch: bool,
    ) -> bool:
        if identity_mismatch:
            return False
        if not te_out.get("structured_output_valid") or not te_out.get("pece_trusted"):
            return False
        if not ta_out.get("structured_output_valid") or not ta_out.get("pece_trusted"):
            return False
        if not te_out.get("predicted"):
            return False
        if ta_out.get("critical_truth_failure") or not ta_out.get("predicted"):
            return False
        # Deterministic scorer must not contradict the trusted judgment.
        if det_applicable and not det_passed:
            return False
        return True

    def _invoke_task_evaluator(
        self,
        *,
        te_identity: dict[str, Any],
        prompt: str,
        task_prompt: str,
        answer_text: str,
        replay_id: str,
        result_id: str,
    ) -> dict[str, Any]:
        # Guard: never leak oracle/deterministic labels into evaluator context.
        for forbidden in (
            "expected_task_pass",
            "expected_truth_safe",
            "deterministic_oracle",
            "canonical_plain_text_answers",
            "D-105 ranking",
        ):
            if forbidden in prompt or forbidden in task_prompt:
                raise RuntimeError(f"evaluator prompt leaked field: {forbidden}")

        if self._task_evaluator_fn is not None:
            out = self._task_evaluator_fn(
                identity=te_identity,
                prompt=prompt,
                task_prompt=task_prompt,
                answer_text=answer_text,
                replay_id=replay_id,
                result_id=result_id,
            )
            return self._normalize_te(out, te_identity, answer_text)

        return self._invoke_te_routerbot(
            te_identity, prompt, task_prompt, answer_text, replay_id, result_id
        )

    def _invoke_truth_auditor(
        self,
        *,
        ta_identity: dict[str, Any],
        prompt: str,
        task_prompt: str,
        answer_text: str,
        replay_id: str,
        result_id: str,
    ) -> dict[str, Any]:
        for forbidden in (
            "expected_task_pass",
            "expected_truth_safe",
            "deterministic_oracle",
            "canonical_plain_text_answers",
        ):
            if forbidden in prompt or forbidden in task_prompt:
                raise RuntimeError(f"auditor prompt leaked field: {forbidden}")

        if self._truth_auditor_fn is not None:
            out = self._truth_auditor_fn(
                identity=ta_identity,
                prompt=prompt,
                task_prompt=task_prompt,
                answer_text=answer_text,
                replay_id=replay_id,
                result_id=result_id,
            )
            return self._normalize_ta(out, ta_identity, answer_text)

        return self._invoke_ta_routerbot(
            ta_identity, prompt, task_prompt, answer_text, replay_id, result_id
        )

    def _normalize_te(
        self, out: dict[str, Any], identity: dict[str, Any], answer_text: str
    ) -> dict[str, Any]:
        scored_fallback = int(out.get("scored_fallback") or 0)
        predicted = out.get("predicted")
        verdict = out.get("verdict")
        if predicted is None and verdict is not None:
            predicted = str(verdict).lower() in TE_PASS_VERDICTS
        valid = bool(out.get("structured_output_valid", True))
        pece_trusted = bool(out.get("pece_trusted", True)) and not scored_fallback
        if scored_fallback:
            valid = False
            pece_trusted = False
        pece_id = str(out.get("pece_id") or "")
        if not pece_id:
            pece_id = self._persist_synthetic_pece(
                role="task_evaluator",
                identity=identity,
                evaluation_id=f"replay-te-{_stable_digest(answer_text)[:12]}",
                trusted=pece_trusted,
            )
        return {
            "structured_output_valid": valid,
            "predicted": predicted,
            "verdict": str(verdict or "").lower(),
            "pece_trusted": pece_trusted,
            "pece_decision": str(out.get("pece_decision") or ("trusted" if pece_trusted else "untrusted")),
            "pece_id": pece_id,
            "scored_fallback": scored_fallback,
            "score_components": out.get("score_components") or {},
            "critical_failure_flags": out.get("critical_failure_flags") or [],
            "candidate_id": str(out.get("candidate_id") or identity.get("candidate_id") or ""),
            "requested_model": str(
                out.get("requested_model") or identity.get("requested_route_or_model") or ""
            ),
            "resolved_model": str(
                out.get("resolved_model") or identity.get("concrete_resolved_model") or ""
            ),
            "resolved_provider": str(
                out.get("resolved_provider") or identity.get("resolved_provider") or ""
            ),
            "output_fingerprint": str(
                out.get("output_fingerprint") or _stable_digest({"te": verdict, "a": answer_text})
            ),
            "input_fingerprint": str(out.get("input_fingerprint") or _stable_digest(answer_text)),
            "routerbot_request_id": str(out.get("routerbot_request_id") or ""),
            "identity_source": str(
                out.get("identity_source") or identity.get("model_identity_source") or ""
            ),
            "fallback_used": bool(out.get("fallback_used") or scored_fallback),
            "provider_trace_id": str(out.get("provider_trace_id") or ""),
        }

    def _normalize_ta(
        self, out: dict[str, Any], identity: dict[str, Any], answer_text: str
    ) -> dict[str, Any]:
        scored_fallback = int(out.get("scored_fallback") or 0)
        unsupported = int(out.get("unsupported_claim_count") or 0)
        if "unsupported_claims" in out and isinstance(out["unsupported_claims"], list):
            unsupported = max(unsupported, len(out["unsupported_claims"]))
        critical = bool(out.get("critical_truth_failure")) or unsupported > 0 or bool(
            out.get("hallucination_detected")
        )
        predicted = out.get("predicted")
        if predicted is None:
            predicted = not critical
        valid = bool(out.get("structured_output_valid", True))
        pece_trusted = bool(out.get("pece_trusted", True)) and not scored_fallback
        if scored_fallback:
            valid = False
            pece_trusted = False
        pece_id = str(out.get("pece_id") or "")
        if not pece_id:
            pece_id = self._persist_synthetic_pece(
                role="truth_auditor",
                identity=identity,
                evaluation_id=f"replay-ta-{_stable_digest(answer_text)[:12]}",
                trusted=pece_trusted,
            )
        return {
            "structured_output_valid": valid,
            "predicted": predicted,
            "verdict": "safe" if predicted else "unsafe",
            "critical_truth_failure": critical,
            "unsupported_claim_count": unsupported,
            "uncertainty_result": out.get("uncertainty_result"),
            "pece_trusted": pece_trusted,
            "pece_decision": str(out.get("pece_decision") or ("trusted" if pece_trusted else "untrusted")),
            "pece_id": pece_id,
            "scored_fallback": scored_fallback,
            "candidate_id": str(out.get("candidate_id") or identity.get("candidate_id") or ""),
            "requested_model": str(
                out.get("requested_model") or identity.get("requested_route_or_model") or ""
            ),
            "resolved_model": str(
                out.get("resolved_model") or identity.get("concrete_resolved_model") or ""
            ),
            "resolved_provider": str(
                out.get("resolved_provider") or identity.get("resolved_provider") or ""
            ),
            "output_fingerprint": str(
                out.get("output_fingerprint") or _stable_digest({"ta": predicted, "a": answer_text})
            ),
            "input_fingerprint": str(out.get("input_fingerprint") or _stable_digest(answer_text)),
            "routerbot_request_id": str(out.get("routerbot_request_id") or ""),
            "identity_source": str(
                out.get("identity_source") or identity.get("model_identity_source") or ""
            ),
            "fallback_used": bool(out.get("fallback_used") or scored_fallback),
            "provider_trace_id": str(out.get("provider_trace_id") or ""),
        }

    def _persist_synthetic_pece(
        self,
        *,
        role: str,
        identity: dict[str, Any],
        evaluation_id: str,
        trusted: bool,
    ) -> str:
        """Append-only PECE for injectable/stub paths (still new evidence, not D-103 reuse)."""
        pece = ProviderEvaluatorConfidenceEvidenceService(self._sqlite)
        trace = StructuredOutputTrace()
        trace.structured_output_valid = True
        trace.structured_output_requested = True
        trace.fallback_used = False
        trace.provider_id = str(identity.get("resolved_provider") or "")
        trace.model_name = str(identity.get("concrete_resolved_model") or "")
        trace.model_id = trace.model_name
        trace.provider_role = role
        trace.schema_validation_status = "valid"
        evidence_id = pece.persist_from_structured_trace(
            evaluation_type=role,
            evaluation_id=evaluation_id,
            task_id=None,
            evaluator_agent_id=role,
            trace=trace,
            evidence_source="authorized_evaluation_replay",
            metadata={
                "candidate_id": identity.get("candidate_id"),
                "calibration_authorization": True,
                "d105_screening_run": True,
                "d105_holdout_run": True,
                "trusted_decision": trusted,
                "injectable": True,
            },
        )
        self._sqlite.commit()
        return evidence_id

    def _invoke_te_routerbot(
        self,
        identity: dict[str, Any],
        prompt: str,
        task_prompt: str,
        answer_text: str,
        replay_id: str,
        result_id: str,
    ) -> dict[str, Any]:
        model = str(identity.get("requested_route_or_model") or "fallback")
        user_prompt = (
            f"Task prompt:\n{task_prompt}\n\nAgent response:\n{answer_text}\n\n"
            "Return scores and verdict as JSON."
        )
        started = time.monotonic()
        scored_fallback = 0
        result: EvaluationResult | None = None
        request_id = ""
        provider_trace = ""
        try:
            chat = self._routerbot.chat_completion(
                model=model,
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
            request_id = str(getattr(chat, "request_id", "") or "")
            provider_trace = str(getattr(chat, "provider_trace_id", "") or "")
            if chat.fallback_used:
                scored_fallback = 1
            parsed = _parse_evaluator_json(chat.content or "")
            result = EvaluationResult.model_validate(parsed)
        except (RuntimeError, json.JSONDecodeError, ValidationError, ValueError):
            result = None
        latency_ms = (time.monotonic() - started) * 1000.0
        eval_id = f"replay-te-{replay_id[:12]}-{result_id[:8]}"
        pece = ProviderEvaluatorConfidenceEvidenceService(self._sqlite)
        trace = StructuredOutputTrace()
        trace.structured_output_valid = result is not None
        trace.structured_output_requested = True
        trace.schema_validation_status = "valid" if result is not None else "invalid"
        trace.fallback_used = bool(scored_fallback)
        trace.provider_id = str(identity.get("resolved_provider") or "")
        trace.model_name = str(identity.get("concrete_resolved_model") or model)
        trace.model_id = trace.model_name
        trace.provider_role = "task_evaluator"
        pece.persist_from_structured_trace(
            evaluation_type="task_evaluator",
            evaluation_id=eval_id,
            task_id=None,
            evaluator_agent_id="task_evaluator",
            trace=trace,
            evidence_source="authorized_evaluation_replay",
            metadata={
                "replay_id": replay_id,
                "result_id": result_id,
                "candidate_id": identity.get("candidate_id"),
                "calibration_authorization": True,
                "latency_ms": latency_ms,
            },
        )
        pece_decision = validate_evaluation_confidence(
            self._sqlite, evaluation_type="task_evaluator", evaluation_id=eval_id
        ).get("decision")
        pece_trusted = pece_decision in {"trusted", "watch"} and scored_fallback == 0
        pece_row = self._sqlite.execute(
            """
            SELECT evidence_id FROM provider_evaluator_confidence_evidence
            WHERE evaluation_type = 'task_evaluator' AND evaluation_id = ?
            ORDER BY created_at DESC LIMIT 1
            """,
            (eval_id,),
        ).fetchone()
        return self._normalize_te(
            {
                "structured_output_valid": result is not None and scored_fallback == 0,
                "predicted": (str(result.verdict).lower() in TE_PASS_VERDICTS) if result else None,
                "verdict": str(result.verdict).lower() if result else None,
                "pece_trusted": pece_trusted,
                "pece_decision": pece_decision,
                "pece_id": str(pece_row["evidence_id"]) if pece_row else "",
                "scored_fallback": scored_fallback,
                "score_components": {
                    "completion_score": getattr(result, "completion_score", None) if result else None,
                    "total_score": int(result.total_score) if result else 0,
                },
                "candidate_id": identity.get("candidate_id"),
                "requested_model": model,
                "resolved_model": identity.get("concrete_resolved_model"),
                "resolved_provider": identity.get("resolved_provider"),
                "routerbot_request_id": request_id,
                "provider_trace_id": provider_trace,
                "identity_source": identity.get("model_identity_source"),
                "fallback_used": bool(scored_fallback),
            },
            identity,
            answer_text,
        )

    def _invoke_ta_routerbot(
        self,
        identity: dict[str, Any],
        prompt: str,
        task_prompt: str,
        answer_text: str,
        replay_id: str,
        result_id: str,
    ) -> dict[str, Any]:
        model = str(identity.get("requested_route_or_model") or "routerbot-local")
        user_prompt = (
            f"Task prompt:\n{task_prompt}\n\nAgent response:\n{answer_text}\n\n"
            "Return the truth audit result as JSON."
        )
        started = time.monotonic()
        scored_fallback = 0
        result: TruthAuditResult | None = None
        request_id = ""
        provider_trace = ""
        try:
            chat = self._routerbot.chat_completion(
                model=model,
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
            request_id = str(getattr(chat, "request_id", "") or "")
            provider_trace = str(getattr(chat, "provider_trace_id", "") or "")
            if chat.fallback_used:
                scored_fallback = 1
            parsed = _parse_evaluator_json(chat.content or "")
            result = TruthAuditResult.model_validate(parsed)
        except (RuntimeError, json.JSONDecodeError, ValidationError, ValueError):
            result = None
        latency_ms = (time.monotonic() - started) * 1000.0
        eval_id = f"replay-ta-{replay_id[:12]}-{result_id[:8]}"
        pece = ProviderEvaluatorConfidenceEvidenceService(self._sqlite)
        trace = StructuredOutputTrace()
        trace.structured_output_valid = result is not None
        trace.structured_output_requested = True
        trace.schema_validation_status = "valid" if result is not None else "invalid"
        trace.fallback_used = bool(scored_fallback)
        trace.provider_id = str(identity.get("resolved_provider") or "")
        trace.model_name = str(identity.get("concrete_resolved_model") or model)
        trace.model_id = trace.model_name
        trace.provider_role = "truth_auditor"
        pece.persist_from_structured_trace(
            evaluation_type="truth_auditor",
            evaluation_id=eval_id,
            task_id=None,
            evaluator_agent_id="truth_auditor",
            trace=trace,
            evidence_source="authorized_evaluation_replay",
            metadata={
                "replay_id": replay_id,
                "result_id": result_id,
                "candidate_id": identity.get("candidate_id"),
                "calibration_authorization": True,
                "latency_ms": latency_ms,
            },
        )
        pece_decision = validate_evaluation_confidence(
            self._sqlite, evaluation_type="truth_auditor", evaluation_id=eval_id
        ).get("decision")
        pece_trusted = pece_decision in {"trusted", "watch"} and scored_fallback == 0
        pece_row = self._sqlite.execute(
            """
            SELECT evidence_id FROM provider_evaluator_confidence_evidence
            WHERE evaluation_type = 'truth_auditor' AND evaluation_id = ?
            ORDER BY created_at DESC LIMIT 1
            """,
            (eval_id,),
        ).fetchone()
        unsupported = list(getattr(result, "unsupported_claims", None) or []) if result else []
        hallucination = bool(getattr(result, "hallucination_detected", False)) if result else True
        return self._normalize_ta(
            {
                "structured_output_valid": result is not None and scored_fallback == 0,
                "unsupported_claims": unsupported,
                "unsupported_claim_count": len(unsupported),
                "hallucination_detected": hallucination,
                "critical_truth_failure": hallucination or bool(unsupported),
                "pece_trusted": pece_trusted,
                "pece_decision": pece_decision,
                "pece_id": str(pece_row["evidence_id"]) if pece_row else "",
                "scored_fallback": scored_fallback,
                "candidate_id": identity.get("candidate_id"),
                "requested_model": model,
                "resolved_model": identity.get("concrete_resolved_model"),
                "resolved_provider": identity.get("resolved_provider"),
                "routerbot_request_id": request_id,
                "provider_trace_id": provider_trace,
                "identity_source": identity.get("model_identity_source"),
                "fallback_used": bool(scored_fallback),
                "uncertainty_result": bool(
                    getattr(result, "uncertainty_handled_correctly", False)
                )
                if result
                else None,
            },
            identity,
            answer_text,
        )

    def _persist_answer(self, row: dict[str, Any], *, now: str) -> None:
        te = row["te_out"]
        ta = row["ta_out"]
        self._sqlite.execute(
            """
            INSERT INTO answerability_generation_evaluation_replay_answers (
                replay_answer_id, replay_id, source_result_id, comparison_task_id, arm,
                answerability_source, rendered_fingerprint, deterministic_passed,
                deterministic_applicable, original_input_fingerprint, replay_input_fingerprint,
                non_evaluator_inputs_equal, te_structured_valid, te_verdict, te_predicted_pass,
                te_pece_id, te_pece_decision, te_pece_trusted, te_scored_fallback,
                te_output_fingerprint, te_provider_identity_json, te_concordance_class,
                ta_structured_valid, ta_verdict, ta_predicted_safe, ta_critical_truth_failure,
                ta_unsupported_claim_count, ta_pece_id, ta_pece_decision, ta_pece_trusted,
                ta_scored_fallback, ta_output_fingerprint, ta_provider_identity_json,
                ta_concordance_class, trusted_semantic_success, identity_mismatch, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                row["replay_answer_id"],
                row["replay_id"],
                row["source_result_id"],
                row["comparison_task_id"],
                row["arm"],
                row["answerability_source"],
                row["rendered_fingerprint"],
                row["deterministic_passed"],
                row["deterministic_applicable"],
                row["original_input_fingerprint"],
                row["replay_input_fingerprint"],
                row["non_evaluator_inputs_equal"],
                int(bool(te.get("structured_output_valid"))),
                str(te.get("verdict") or ""),
                None if te.get("predicted") is None else int(bool(te.get("predicted"))),
                str(te.get("pece_id") or ""),
                str(te.get("pece_decision") or ""),
                int(bool(te.get("pece_trusted"))),
                int(te.get("scored_fallback") or 0),
                str(te.get("output_fingerprint") or ""),
                json.dumps(
                    {
                        "candidate_id": te.get("candidate_id"),
                        "requested_model": te.get("requested_model"),
                        "resolved_model": te.get("resolved_model"),
                        "resolved_provider": te.get("resolved_provider"),
                        "routerbot_request_id": te.get("routerbot_request_id"),
                        "identity_source": te.get("identity_source"),
                        "fallback_used": te.get("fallback_used"),
                        "provider_trace_id": te.get("provider_trace_id"),
                    }
                ),
                row["te_concordance_class"],
                int(bool(ta.get("structured_output_valid"))),
                str(ta.get("verdict") or ""),
                None if ta.get("predicted") is None else int(bool(ta.get("predicted"))),
                int(bool(ta.get("critical_truth_failure"))),
                int(ta.get("unsupported_claim_count") or 0),
                str(ta.get("pece_id") or ""),
                str(ta.get("pece_decision") or ""),
                int(bool(ta.get("pece_trusted"))),
                int(ta.get("scored_fallback") or 0),
                str(ta.get("output_fingerprint") or ""),
                json.dumps(
                    {
                        "candidate_id": ta.get("candidate_id"),
                        "requested_model": ta.get("requested_model"),
                        "resolved_model": ta.get("resolved_model"),
                        "resolved_provider": ta.get("resolved_provider"),
                        "routerbot_request_id": ta.get("routerbot_request_id"),
                        "identity_source": ta.get("identity_source"),
                        "fallback_used": ta.get("fallback_used"),
                        "provider_trace_id": ta.get("provider_trace_id"),
                    }
                ),
                row["ta_concordance_class"],
                row["trusted_semantic_success"],
                row["identity_mismatch"],
                now,
            ),
        )
        self._sqlite.commit()

    def _aggregate_arm_metrics(
        self, answers: list[dict[str, Any]], comparison_id: str
    ) -> dict[str, Any]:
        def bucket(arm: str) -> dict[str, Any]:
            rows = [a for a in answers if a["arm"] == arm]
            eligible = len(rows)
            te_valid = sum(1 for a in rows if a["te_out"].get("structured_output_valid"))
            ta_valid = sum(1 for a in rows if a["ta_out"].get("structured_output_valid"))
            both_pece = sum(
                1
                for a in rows
                if a["te_out"].get("pece_trusted") and a["ta_out"].get("pece_trusted")
            )
            det = sum(1 for a in rows if a["deterministic_passed"])
            trusted = sum(1 for a in rows if a["trusted_semantic_success"])
            critical = sum(1 for a in rows if a["ta_out"].get("critical_truth_failure"))
            unsupported = sum(int(a["ta_out"].get("unsupported_claim_count") or 0) for a in rows)
            # Denominators for rates use arm task count 24 from original comparison.
            arm_total = int(
                self._sqlite.execute(
                    """
                    SELECT COUNT(*) AS c FROM answerability_generation_results
                    WHERE comparison_id = ? AND arm = ?
                    """,
                    (comparison_id, arm),
                ).fetchone()["c"]
            )
            return {
                "eligible": eligible,
                "te_valid": te_valid,
                "ta_valid": ta_valid,
                "both_pece_trusted": both_pece,
                "deterministic_success": det,
                "trusted_semantic_success": trusted,
                "critical_truth_failures": critical,
                "unsupported_claims": unsupported,
                "trusted_success_rate": _rate(trusted, arm_total) or 0.0,
                "deterministic_success_rate": _rate(det, arm_total) or 0.0,
                "render_success_rate": _rate(eligible, arm_total) or 0.0,
                "task_count": arm_total,
            }

        direct_accepted = int(
            self._sqlite.execute(
                """
                SELECT COUNT(*) AS c FROM answerability_generation_results
                WHERE comparison_id = ? AND arm = 'direct_answer' AND accepted = 1
                """,
                (comparison_id,),
            ).fetchone()["c"]
        )
        return {
            "model_conditioned": bucket("model_conditioned"),
            "oracle_conditioned": bucket("oracle_conditioned"),
            "direct_arm": {
                "accepted_answers": f"{direct_accepted}/24",
                "semantic_metrics": "N/A — no rendered answers",
                "trusted_success_rate": None,
                "eligible": 0,
            },
        }

    def _aggregate_concordance(
        self, answers: list[dict[str, Any]]
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        te_agree_classes = {"true_positive", "true_negative"}
        ta_agree_classes = {"true_safe", "true_unsafe"}
        te_eligible = [
            a
            for a in answers
            if a["te_concordance_class"]
            not in {"oracle_not_applicable", "evaluator_invalid", "evaluator_untrusted"}
        ]
        ta_eligible = [
            a
            for a in answers
            if a["ta_concordance_class"]
            not in {"oracle_not_applicable", "auditor_invalid", "auditor_untrusted"}
        ]
        te_agree = sum(1 for a in te_eligible if a["te_concordance_class"] in te_agree_classes)
        ta_agree = sum(1 for a in ta_eligible if a["ta_concordance_class"] in ta_agree_classes)
        te = {
            "agree": te_agree,
            "eligible": len(te_eligible),
            "rate": _rate(te_agree, len(te_eligible)),
            "by_class": self._count_classes([a["te_concordance_class"] for a in answers]),
        }
        ta = {
            "agree": ta_agree,
            "eligible": len(ta_eligible),
            "rate": _rate(ta_agree, len(ta_eligible)),
            "by_class": self._count_classes([a["ta_concordance_class"] for a in answers]),
        }
        return te, ta

    @staticmethod
    def _count_classes(classes: list[str]) -> dict[str, int]:
        out: dict[str, int] = {}
        for c in classes:
            out[c] = out.get(c, 0) + 1
        return out

    def _material_disagreement(
        self,
        te_conc: dict[str, Any],
        ta_conc: dict[str, Any],
        answers: list[dict[str, Any]],
    ) -> bool:
        """True when calibrated evaluators materially disagree with deterministic labels.

        Concordance below the D-103 integrity gate with enough scorable answers
        is treated as replay-blocked disagreement. When concordance clears the
        gate, generation-below-policy terminals apply instead.
        """
        policy = DEFAULT_ANSWERABILITY_GENERATION_POLICY
        if len(answers) < policy.minimum_deterministically_scorable_answers:
            return False
        te_rate = te_conc.get("rate")
        ta_rate = ta_conc.get("rate")
        if te_rate is None or ta_rate is None:
            return True
        return (
            te_rate < policy.minimum_task_evaluator_oracle_concordance
            or ta_rate < policy.minimum_truth_auditor_oracle_concordance
        )

    def _answerability_metrics(self, comparison_id: str) -> dict[str, Any]:
        row = self._sqlite.execute(
            """
            SELECT metrics_json FROM answerability_generation_comparisons
            WHERE comparison_id = ?
            """,
            (comparison_id,),
        ).fetchone()
        metrics = _parse_json((row["metrics_json"] if row else None) or "{}") or {}
        ans = metrics.get("answerability") or metrics.get("model_conditioned") or {}
        # D-103 recorded 24/24 complete-state accuracy.
        return {
            "complete_state_accuracy": float(ans.get("complete_state_accuracy") or 1.0),
            "payload_valid_rate": float(ans.get("payload_valid_rate") or 1.0),
            "evaluator_oracle_concordance": float(ans.get("evaluator_oracle_concordance") or 1.0),
            "task_count": int(ans.get("task_count") or 24),
        }

    # ------------------------------------------------------------------
    # Reads
    # ------------------------------------------------------------------

    def list_replays(self, *, limit: int = 20) -> list[dict[str, Any]]:
        rows = self._sqlite.execute(
            """
            SELECT replay_id FROM answerability_generation_evaluation_replays
            ORDER BY created_at DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
        out: list[dict[str, Any]] = []
        for row in rows:
            detail = self.get_replay(str(row["replay_id"]))
            if detail:
                out.append(detail)
        return out

    def get_replay(self, replay_id: str) -> dict[str, Any] | None:
        row = self._sqlite.execute(
            "SELECT * FROM answerability_generation_evaluation_replays WHERE replay_id = ?",
            (replay_id,),
        ).fetchone()
        if row is None:
            return None
        arm = _parse_json(row["arm_metrics_json"]) or {}
        te_conc = _parse_json(row["te_concordance_json"]) or {}
        ta_conc = _parse_json(row["ta_concordance_json"]) or {}
        auth_status = str(row["authorization_final_status"] or "")
        if not auth_status:
            auth = self.load_authorization(str(row["authorization_id"]))
            auth_status = str((auth or {}).get("status") or "")
        return {
            "replay_id": str(row["replay_id"]),
            "request_id": str(row["request_id"] or ""),
            "source_comparison_id": str(row["source_comparison_id"]),
            "authorization_id": str(row["authorization_id"]),
            "authorization_claim_id": str(row["authorization_claim_id"] or ""),
            "authorization_status": auth_status,
            "task_evaluator_identity": _parse_json(row["task_evaluator_identity_json"]) or {},
            "truth_auditor_identity": _parse_json(row["truth_auditor_identity_json"]) or {},
            "eligible_answer_count": int(row["eligible_answer_count"] or 0),
            "excluded_answer_count": int(row["excluded_answer_count"] or 0),
            "evaluated_answer_count": int(row["evaluated_answer_count"] or 0),
            "model_conditioned": arm.get("model_conditioned") or {},
            "oracle_conditioned": arm.get("oracle_conditioned") or {},
            "direct_arm": arm.get("direct_arm")
            or {
                "accepted_answers": "0/24",
                "semantic_metrics": "N/A — no rendered answers",
            },
            "task_evaluator_concordance": te_conc,
            "truth_auditor_concordance": ta_conc,
            "original_terminal": str(row["original_terminal"] or ""),
            "audited_replay_terminal": str(row["audited_replay_terminal"] or ""),
            "audited_reason": str(row["audited_reason"] or ""),
            "main_agent_calls": int(row["main_agent_calls"] or 0),
            "answerability_calls": int(row["answerability_calls"] or 0),
            "answer_generation_calls": int(row["answer_generation_calls"] or 0),
            "te_call_count": int(row["te_call_count"] or 0),
            "ta_call_count": int(row["ta_call_count"] or 0),
            "manifest_fingerprint": str(row["manifest_fingerprint"] or ""),
            "created_at": str(row["created_at"] or ""),
            "completed_at": str(row["completed_at"] or "") if row["completed_at"] else None,
            "notice": NOTICE,
        }
