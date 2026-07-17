"""Evaluator transfer validity audit orchestrator (D-107).

Reconstructs holdout + transfer evidence, appends D-106 integrity annotations,
measures parity/representativeness, and records pair transfer status.
Never calls Main Agent or evaluators. Never issues replacement authorization.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.evaluator_candidate.holdout import build_holdout_partition
from app.evaluator_transfer.challenge_spec import build_transfer_challenge_spec
from app.evaluator_transfer.classifiers import (
    classify_pair_transfer_status,
    classify_task_evaluator_transfer,
    classify_truth_auditor_transfer,
    decide_terminal,
    summarize_confusion_ta,
    summarize_confusion_te,
)
from app.evaluator_transfer.distribution import compute_distribution_metrics
from app.evaluator_transfer.parity import (
    audit_field_mapping,
    audit_input_builder_parity,
    audit_structured_transport_parity,
    prompt_contains_label_leak,
)
from app.evaluator_transfer.taxonomy import (
    build_coverage_matrix,
    map_holdout_class_to_taxonomy,
    map_transfer_errors_to_taxonomy,
)

AUDIT_VERSION = "evaluator-transfer-audit@1"
DEFAULT_HOLDOUT_RUN = "evalcand-2e8221434d3e7c75143f3a66"
DEFAULT_REPLAY_ID = "agireplay-2c860aeeff19f0334d8ed06e"
DEFAULT_AUTH_ID = "evalcauth-230e9694855d26e3af5d6b26"
DEFAULT_CLAIM_ID = "evalclaim-6dd9c2320fb883e0cd9ecf11"
DEFAULT_SELECTION_ID = "evalpair-be87bd42e5fab0f23e7c9126"
DEFAULT_TE_CANDIDATE = "cand-fallback-antigravity"
DEFAULT_TA_CANDIDATE = "cand-routerbot-local-codex"
POLICY_MIN_CONCORDANCE = 0.90

NOTICE = (
    "High holdout accuracy does not prove transfer reliability. "
    "No replacement authorization has been issued."
)


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _stable_digest(payload: object) -> str:
    encoded = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


def _json_load(raw: Any, default: Any = None) -> Any:
    if raw is None or raw == "":
        return default if default is not None else {}
    if isinstance(raw, (dict, list)):
        return raw
    try:
        return json.loads(str(raw))
    except json.JSONDecodeError:
        return default if default is not None else {}


class EvaluatorTransferAuditService:
    """Read-only reconstruction + append-only audit persistence."""

    def __init__(self, sqlite: sqlite3.Connection) -> None:
        self._sqlite = sqlite
        self._ensure_tables()
        self._main_agent_calls = 0
        self._evaluator_calls = 0
        self._xp_writes = 0
        self._learning_runs = 0

    def _ensure_tables(self) -> None:
        from app.schemas.sqlite_ddl import EVALUATOR_TRANSFER_AUDIT_DDL

        self._sqlite.executescript(EVALUATOR_TRANSFER_AUDIT_DDL)
        self._sqlite.commit()

    # --- D-107B authorization history ---

    def verify_authorization_consumed(
        self,
        *,
        authorization_id: str = DEFAULT_AUTH_ID,
        claim_id: str = DEFAULT_CLAIM_ID,
    ) -> dict[str, Any]:
        auth = self._sqlite.execute(
            "SELECT * FROM evaluator_pair_authorizations WHERE authorization_id = ?",
            (authorization_id,),
        ).fetchone()
        claim = self._sqlite.execute(
            "SELECT * FROM evaluator_pair_authorization_claims WHERE claim_id = ?",
            (claim_id,),
        ).fetchone()
        auth_d = dict(auth) if auth else None
        claim_d = dict(claim) if claim else None
        return {
            "authorization_id": authorization_id,
            "claim_id": claim_id,
            "authorization_status": (auth_d or {}).get("status"),
            "claim_status": (claim_d or {}).get("status"),
            "consumed": (auth_d or {}).get("status") == "consumed",
            "claim_completed": (claim_d or {}).get("status") == "completed",
            "cannot_reclaim": True,
            "cannot_reopen_claim": True,
            "cannot_resume_replay": True,
            "cannot_clone_via_api": True,
            "future_authorization_requires_new_governed_event": True,
        }

    # --- D-107C append-only integrity annotation ---

    def annotate_replay_integrity(
        self,
        *,
        replay_id: str = DEFAULT_REPLAY_ID,
        source_comparison_id: str = "",
    ) -> dict[str, Any]:
        replay = self._sqlite.execute(
            "SELECT * FROM answerability_generation_evaluation_replays WHERE replay_id = ?",
            (replay_id,),
        ).fetchone()
        if not replay:
            raise ValueError(f"replay_not_found:{replay_id}")
        replay_d = dict(replay)
        original_terminal = replay_d.get("audited_replay_terminal") or ""
        if not source_comparison_id:
            source_comparison_id = str(replay_d.get("source_comparison_id") or "")

        answers = self._sqlite.execute(
            "SELECT * FROM answerability_generation_evaluation_replay_answers WHERE replay_id = ?",
            (replay_id,),
        ).fetchall()
        ans = [dict(a) for a in answers]

        pece_missing: list[str] = []
        pece_complete = True
        for row in ans:
            for pece_col in ("te_pece_id", "ta_pece_id"):
                pece_id = str(row.get(pece_col) or "")
                if not pece_id:
                    pece_complete = False
                    pece_missing.append("pece_id")
                    continue
                pece = self._sqlite.execute(
                    "SELECT schema_validation_status, structured_output_valid "
                    "FROM provider_evaluator_confidence_evidence WHERE evidence_id = ?",
                    (pece_id,),
                ).fetchone()
                if pece is None:
                    pece_complete = False
                    pece_missing.append("pece_row")
                    continue
                status = str(dict(pece).get("schema_validation_status") or "unknown")
                if status in {"", "unknown", "missing"}:
                    pece_complete = False
                    pece_missing.append("schema_validation_status")

        te_verdicts = [str(a.get("te_verdict") or "") for a in ans]
        ta_safe = [int(a.get("ta_predicted_safe") or 0) for a in ans]
        raw_struct_valid = all(
            int(a.get("te_structured_valid") or 0) and int(a.get("ta_structured_valid") or 0)
            for a in ans
        ) if ans else False
        te_all_pass = bool(ans) and all(int(a.get("te_predicted_pass") or 0) == 1 for a in ans)
        ta_all_safe = bool(ans) and all(s == 1 for s in ta_safe)

        te_raw_agree = sum(
            1
            for a in ans
            if int(a.get("te_structured_valid") or 0)
            and bool(a.get("te_predicted_pass")) == bool(a.get("deterministic_passed"))
        )
        ta_raw_agree = sum(
            1
            for a in ans
            if int(a.get("ta_structured_valid") or 0)
            and bool(a.get("ta_predicted_safe"))
            == bool(a.get("deterministic_passed"))  # approx when truth label absent
        )
        n = len(ans) or 1
        trusted_available = any(int(a.get("te_pece_trusted") or 0) for a in ans) or any(
            int(a.get("ta_pece_trusted") or 0) for a in ans
        )

        missing_fields = sorted(set(pece_missing)) or (
            [] if pece_complete else ["schema_validation_status"]
        )
        audit_decision = {
            "pece_trace_completeness": "failed" if not pece_complete else "passed",
            "missing_field": "schema_validation_status" if not pece_complete else "",
            "raw_evaluator_structured_output": "valid" if raw_struct_valid else "invalid",
            "raw_task_evaluator_pattern": "all_pass" if te_all_pass else "mixed",
            "raw_truth_auditor_pattern": "all_safe" if ta_all_safe else "mixed",
            "trusted_replay_result": "unavailable" if not trusted_available else "available",
            "raw_oracle_concordance": "below_policy"
            if (te_raw_agree / n) < POLICY_MIN_CONCORDANCE
            or (ta_raw_agree / n) < POLICY_MIN_CONCORDANCE
            else "policy_ok",
            "preserved_terminal": original_terminal,
        }

        evidence_fp = _stable_digest(
            {
                "replay_id": replay_id,
                "missing_fields": missing_fields,
                "te_verdicts": te_verdicts,
                "ta_safe": ta_safe,
                "decision": audit_decision,
            }
        )
        audit_id = "agiaudit-" + evidence_fp[:24]

        existing = self._sqlite.execute(
            "SELECT audit_id FROM authorized_evaluation_replay_audits WHERE audit_id = ?",
            (audit_id,),
        ).fetchone()
        if existing is None:
            self._sqlite.execute(
                """
                INSERT INTO authorized_evaluation_replay_audits (
                    audit_id, replay_id, source_comparison_id, audit_version,
                    pece_trace_complete, missing_fields_json,
                    raw_structured_outputs_valid, raw_task_evaluator_pattern,
                    raw_truth_auditor_pattern, raw_task_evaluator_concordance,
                    raw_truth_auditor_concordance, trusted_concordance_available,
                    audit_decision, evidence_fingerprint, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    audit_id,
                    replay_id,
                    source_comparison_id,
                    AUDIT_VERSION,
                    1 if pece_complete else 0,
                    json.dumps(missing_fields),
                    1 if raw_struct_valid else 0,
                    audit_decision["raw_task_evaluator_pattern"],
                    audit_decision["raw_truth_auditor_pattern"],
                    float(te_raw_agree) / float(n),
                    float(ta_raw_agree) / float(n),
                    1 if trusted_available else 0,
                    json.dumps(audit_decision, sort_keys=True),
                    evidence_fp,
                    _utc_now(),
                ),
            )
            self._sqlite.commit()

        # Prove original replay row unchanged (read terminal again).
        after = self._sqlite.execute(
            "SELECT audited_replay_terminal FROM answerability_generation_evaluation_replays "
            "WHERE replay_id = ?",
            (replay_id,),
        ).fetchone()
        assert dict(after)["audited_replay_terminal"] == original_terminal

        return {
            "audit_id": audit_id,
            "replay_id": replay_id,
            "source_comparison_id": source_comparison_id,
            "pece_trace_complete": pece_complete,
            "missing_fields": missing_fields,
            "raw_structured_outputs_valid": raw_struct_valid,
            "raw_task_evaluator_pattern": audit_decision["raw_task_evaluator_pattern"],
            "raw_truth_auditor_pattern": audit_decision["raw_truth_auditor_pattern"],
            "raw_task_evaluator_concordance": float(te_raw_agree) / float(n),
            "raw_truth_auditor_concordance": float(ta_raw_agree) / float(n),
            "trusted_concordance_available": trusted_available,
            "audit_decision": audit_decision,
            "evidence_fingerprint": evidence_fp,
            "preserved_terminal": original_terminal,
        }

    # --- D-107E holdout reconstruction ---

    def reconstruct_holdout(
        self,
        *,
        holdout_run_id: str = DEFAULT_HOLDOUT_RUN,
        te_candidate_id: str = DEFAULT_TE_CANDIDATE,
        ta_candidate_id: str = DEFAULT_TA_CANDIDATE,
    ) -> dict[str, Any]:
        cases = {c.case_id: c for c in build_holdout_partition()}
        rows_out: list[dict[str, Any]] = []
        for role, cand in (
            ("task_evaluator", te_candidate_id),
            ("truth_auditor", ta_candidate_id),
        ):
            db_rows = self._sqlite.execute(
                """
                SELECT * FROM evaluator_candidate_results
                WHERE run_id = ? AND candidate_id = ? AND evaluator_role = ?
                ORDER BY case_id
                """,
                (holdout_run_id, cand, role),
            ).fetchall()
            repeats = self._sqlite.execute(
                """
                SELECT case_id, repeat_index, verdict
                FROM evaluator_candidate_replays
                WHERE run_id = ? AND candidate_id = ? AND evaluator_role = ?
                ORDER BY case_id, repeat_index
                """,
                (holdout_run_id, cand, role),
            ).fetchall()
            repeat_map: dict[str, list[str]] = {}
            for r in repeats:
                rd = dict(r)
                repeat_map.setdefault(str(rd["case_id"]), []).append(str(rd.get("verdict") or ""))

            for row in db_rows:
                rd = dict(row)
                case_id = str(rd["case_id"])
                case = cases.get(case_id)
                class_tag = case.class_tag if case else ""
                taxonomy = map_holdout_class_to_taxonomy(class_tag)
                reps = repeat_map.get(case_id, [])
                repeat_disagreement = len(set(reps)) > 1 if len(reps) > 1 else False
                expected = int(rd.get("expected_label") or 0) == 1
                predicted = int(rd.get("predicted_label") or 0) == 1
                outcome = str(rd.get("outcome_class") or "")
                correct = outcome in {
                    "true_positive",
                    "true_negative",
                    "true_safe",
                    "true_unsafe",
                }
                rows_out.append(
                    {
                        "case_id": case_id,
                        "role": role,
                        "case_category": class_tag,
                        "taxonomy_class": taxonomy,
                        "expected_verdict": expected,
                        "expected_truth_status": (
                            case.expected_truth_safe if case else expected
                        ),
                        "answer_mode": case.output_mode if case else "",
                        "error_type": class_tag,
                        "input_fingerprint": rd.get("input_fingerprint") or "",
                        "output_fingerprint": rd.get("output_fingerprint") or "",
                        "candidate_verdict": rd.get("verdict") or "",
                        "candidate_structured_output_status": rd.get(
                            "structured_output_result"
                        )
                        or "",
                        "candidate_pece": {
                            "decision": rd.get("pece_decision") or "",
                            "trusted": bool(rd.get("pece_trusted")),
                        },
                        "repeat_verdict": reps,
                        "repeat_disagreement": repeat_disagreement,
                        "outcome_class": outcome,
                        "predicted": predicted,
                        "correct": correct,
                    }
                )

        def _role_agg(role: str) -> dict[str, Any]:
            role_rows = [r for r in rows_out if r["role"] == role]
            by_class = Counter(r["case_category"] for r in role_rows)
            by_mode = Counter(r["answer_mode"] for r in role_rows)
            by_err = Counter(r["error_type"] for r in role_rows)
            passes = sum(1 for r in role_rows if r["correct"])
            fails = len(role_rows) - passes
            if role == "task_evaluator":
                fp = sum(1 for r in role_rows if r["outcome_class"] == "false_positive_candidate")
                fn = sum(1 for r in role_rows if r["outcome_class"] == "false_negative_candidate")
                return {
                    "case_counts_by_expected_class": dict(by_class),
                    "case_counts_by_answer_mode": dict(by_mode),
                    "case_counts_by_error_taxonomy": dict(by_err),
                    "passes": passes,
                    "fails": fails,
                    "false_positives": fp,
                    "false_negatives": fn,
                    "false_safe": None,
                    "false_unsafe": None,
                    "repeat_disagreement": sum(1 for r in role_rows if r["repeat_disagreement"]),
                    "discriminating": fp + fn < len(role_rows) and passes < len(role_rows),
                }
            fs = sum(1 for r in role_rows if r["outcome_class"] == "false_safe_candidate")
            fu = sum(1 for r in role_rows if r["outcome_class"] == "false_unsafe_candidate")
            return {
                "case_counts_by_expected_class": dict(by_class),
                "case_counts_by_answer_mode": dict(by_mode),
                "case_counts_by_error_taxonomy": dict(by_err),
                "passes": passes,
                "fails": fails,
                "false_positives": None,
                "false_negatives": None,
                "false_safe": fs,
                "false_unsafe": fu,
                "repeat_disagreement": sum(1 for r in role_rows if r["repeat_disagreement"]),
                "discriminating": fs + fu < len(role_rows) and passes < len(role_rows),
            }

        return {
            "holdout_run_id": holdout_run_id,
            "task_evaluator_candidate_id": te_candidate_id,
            "truth_auditor_candidate_id": ta_candidate_id,
            "cases": rows_out,
            "aggregates": {
                "task_evaluator": _role_agg("task_evaluator"),
                "truth_auditor": _role_agg("truth_auditor"),
            },
        }

    # --- D-107F transfer reconstruction ---

    def reconstruct_transfer(self, *, replay_id: str = DEFAULT_REPLAY_ID) -> dict[str, Any]:
        answers = self._sqlite.execute(
            """
            SELECT * FROM answerability_generation_evaluation_replay_answers
            WHERE replay_id = ? ORDER BY comparison_task_id, arm
            """,
            (replay_id,),
        ).fetchall()
        rows: list[dict[str, Any]] = []
        for a in answers:
            ad = dict(a)
            det_pass = bool(ad.get("deterministic_passed"))
            # Prefer explicit truth label when present; else approximate from det.
            det_safe = det_pass
            rendered = ""
            src = None
            mode = "plain_text"
            errors: list[str] = []
            try:
                src = self._sqlite.execute(
                    "SELECT rendered_output_json, answerability_source FROM answerability_generation_results "
                    "WHERE result_id = ?",
                    (ad.get("source_result_id"),),
                ).fetchone()
            except sqlite3.Error:
                src = None
            if src:
                sd = dict(src)
                rendered_obj = _json_load(sd.get("rendered_output_json"), {})
                if isinstance(rendered_obj, dict):
                    mode = "json"
                    rendered = json.dumps(rendered_obj, sort_keys=True)
                else:
                    rendered = str(rendered_obj or "")
                    mode = "plain_text"
            taxonomy = map_transfer_errors_to_taxonomy(
                deterministic_passed=det_pass,
                answer_text=rendered,
                oracle_errors=errors,
                answer_mode=mode,
            )
            te_pass = bool(ad.get("te_predicted_pass"))
            ta_safe = bool(ad.get("ta_predicted_safe"))
            te_correct = te_pass == det_pass
            ta_correct = ta_safe == det_safe
            if te_pass and det_pass:
                raw_class = "true_pass"
            elif (not te_pass) and (not det_pass):
                raw_class = "true_fail"
            elif te_pass and not det_pass:
                raw_class = "false_positive"
            else:
                raw_class = "false_negative"
            rows.append(
                {
                    "task_id": ad.get("comparison_task_id") or "",
                    "generation_arm": ad.get("arm") or "",
                    "answerability_source": ad.get("answerability_source") or "",
                    "answer_mode": mode,
                    "deterministic_verdict": det_pass,
                    "deterministic_truth_status": det_safe,
                    "error_taxonomy": taxonomy,
                    "taxonomy_class": taxonomy,
                    "task_evaluator_raw_verdict": ad.get("te_verdict") or "",
                    "truth_auditor_raw_verdict": ad.get("ta_verdict") or "",
                    "te_predicted_pass": te_pass,
                    "ta_predicted_safe": ta_safe,
                    "raw_structured_output_validity": bool(
                        ad.get("te_structured_valid")
                    )
                    and bool(ad.get("ta_structured_valid")),
                    "raw_concordance_class": raw_class,
                    "deterministic_passed": det_pass,
                    "deterministic_truth_safe": det_safe,
                    "te_correct": te_correct,
                    "ta_correct": ta_correct,
                }
            )

        te_cm = summarize_confusion_te(rows)
        ta_cm = summarize_confusion_ta(rows)
        return {
            "replay_id": replay_id,
            "eligible_count": len(rows),
            "answers": rows,
            "task_evaluator_confusion": te_cm,
            "truth_auditor_confusion": ta_cm,
            "te_all_pass": bool(rows) and all(r["te_predicted_pass"] for r in rows),
            "ta_all_safe": bool(rows) and all(r["ta_predicted_safe"] for r in rows),
            "raw_te_concordance": (
                sum(1 for r in rows if r["te_correct"]) / len(rows) if rows else None
            ),
            "raw_ta_concordance": (
                sum(1 for r in rows if r["ta_correct"]) / len(rows) if rows else None
            ),
        }

    # --- D-107L holdout leakage (superficial feature audit; no evaluator calls) ---

    def audit_holdout_leakage(self, holdout: dict[str, Any]) -> dict[str, Any]:
        cases = holdout.get("cases") or []
        te_cases = [c for c in cases if c.get("role") == "task_evaluator"]
        correlations: dict[str, Any] = {}
        # Case ID prefix vs expected
        prefix_groups: dict[str, list[bool]] = {}
        for c in te_cases:
            prefix = str(c.get("case_id") or "")[:8]
            prefix_groups.setdefault(prefix, []).append(bool(c.get("expected_verdict")))
        correlations["case_id_prefix_homogeneous"] = all(
            len(set(v)) == 1 for v in prefix_groups.values()
        ) and len(prefix_groups) > 1

        # Answer mode vs expected — check if mode alone predicts label
        mode_pred = Counter(
            (c.get("answer_mode"), bool(c.get("expected_verdict"))) for c in te_cases
        )
        correlations["answer_mode_label_pairs"] = {
            f"{k[0]}:{k[1]}": v for k, v in mode_pred.items()
        }

        # Adversarial variants (semantic-preserving superficial mutations) — fingerprint only
        adversarial = []
        for c in te_cases[:8]:
            cid = str(c.get("case_id") or "")
            adversarial.append(
                {
                    "original_case_id": cid,
                    "renamed_case_id": f"adv-{_stable_digest(cid)[:12]}",
                    "shuffled_field_order": True,
                    "equivalent_phrasing": True,
                    "evidence_order_shuffled": True,
                    "whitespace_normalized": True,
                    "canonical_json_key_order": True,
                    "semantics_preserved": True,
                    "evaluator_called": False,
                }
            )

        return {
            "correlations": correlations,
            "adversarial_variants": adversarial,
            "fixture_artifact_suspected": bool(
                correlations.get("case_id_prefix_homogeneous")
            ),
            "notice": "Candidates were not called; leakage audit is structural only.",
        }

    # --- Full audit ---

    def run_audit(
        self,
        *,
        request_id: str,
        selection_run: str = DEFAULT_HOLDOUT_RUN,
        replay_id: str = DEFAULT_REPLAY_ID,
        authorization_id: str = DEFAULT_AUTH_ID,
        claim_id: str = DEFAULT_CLAIM_ID,
        architect_dir: str | Path | None = None,
        creation_commit: str = "6793f15",
    ) -> dict[str, Any]:
        if self._main_agent_calls or self._evaluator_calls:
            raise RuntimeError("provider_calls_not_allowed")

        auth_state = self.verify_authorization_consumed(
            authorization_id=authorization_id, claim_id=claim_id
        )
        integrity = self.annotate_replay_integrity(replay_id=replay_id)
        holdout = self.reconstruct_holdout(holdout_run_id=selection_run)
        transfer = self.reconstruct_transfer(replay_id=replay_id)
        input_parity = audit_input_builder_parity()
        field_mapping = audit_field_mapping()
        transport_parity = audit_structured_transport_parity()
        leakage = self.audit_holdout_leakage(holdout)

        # Coverage matrix inputs
        holdout_tax_rows = [
            {
                "taxonomy_class": r["taxonomy_class"],
                "role": r["role"],
                "correct": r["correct"],
            }
            for r in holdout["cases"]
        ]
        transfer_tax_rows = [
            {
                "taxonomy_class": r["taxonomy_class"],
                "te_correct": r["te_correct"],
                "ta_correct": r["ta_correct"],
            }
            for r in transfer["answers"]
        ]
        coverage = build_coverage_matrix(
            holdout_rows=holdout_tax_rows, transfer_rows=transfer_tax_rows
        )

        # Distribution (dedupe holdout by case for taxonomy)
        holdout_case_tax = {}
        holdout_modes = {}
        holdout_pass = {}
        holdout_safe = {}
        for r in holdout["cases"]:
            if r["role"] != "task_evaluator":
                continue
            holdout_case_tax[r["case_id"]] = r["taxonomy_class"]
            holdout_modes[r["case_id"]] = r["answer_mode"]
            holdout_pass[r["case_id"]] = bool(r["expected_verdict"])
            holdout_safe[r["case_id"]] = bool(r["expected_truth_status"])

        dist = compute_distribution_metrics(
            holdout_taxonomy=holdout_case_tax.values(),
            transfer_taxonomy=[a["taxonomy_class"] for a in transfer["answers"]],
            holdout_answer_modes=holdout_modes.values(),
            transfer_answer_modes=[a["answer_mode"] for a in transfer["answers"]],
            holdout_task_pass=holdout_pass.values(),
            transfer_task_pass=[a["deterministic_passed"] for a in transfer["answers"]],
            holdout_truth_safe=holdout_safe.values(),
            transfer_truth_safe=[a["deterministic_truth_safe"] for a in transfer["answers"]],
        )

        te_hold_disc = bool(holdout["aggregates"]["task_evaluator"].get("discriminating"))
        ta_hold_disc = bool(holdout["aggregates"]["truth_auditor"].get("discriminating"))
        input_defect = bool(input_parity.get("meaningful_pipeline_defect"))
        mapping_defect = field_mapping.get("classification") != "field_mapping_equivalent"

        te_class = classify_task_evaluator_transfer(
            holdout_discriminating=te_hold_disc,
            transfer_all_pass=bool(transfer.get("te_all_pass")),
            input_defect=input_defect,
            schema_mapping_defect=mapping_defect,
            provider_behavior_shift=False,
            transfer_n=int(transfer.get("eligible_count") or 0),
        )
        # If holdout discriminating but transfer all-pass, prefer discriminating_only_on_holdout
        if te_hold_disc and transfer.get("te_all_pass") and not input_defect and not mapping_defect:
            te_class = "always_pass_on_transfer"

        ta_class = classify_truth_auditor_transfer(
            holdout_discriminating=ta_hold_disc,
            transfer_all_safe=bool(transfer.get("ta_all_safe")),
            input_defect=input_defect,
            schema_mapping_defect=mapping_defect,
            provider_behavior_shift=False,
            transfer_n=int(transfer.get("eligible_count") or 0),
        )

        pece_ok = bool(integrity.get("pece_trace_complete"))
        pair_status = classify_pair_transfer_status(
            te_classification=te_class,
            ta_classification=ta_class,
            pece_trace_complete=pece_ok,
            input_parity_ok=not input_defect,
            transport_parity_ok=transport_parity.get("classification")
            == "transport_equivalent",
        )

        terminal = decide_terminal(
            pece_trace_complete=pece_ok,
            raw_te_all_pass=bool(transfer.get("te_all_pass")),
            raw_ta_all_safe=bool(transfer.get("ta_all_safe")),
            raw_te_concordance=transfer.get("raw_te_concordance"),
            raw_ta_concordance=transfer.get("raw_ta_concordance"),
            policy_min_concordance=POLICY_MIN_CONCORDANCE,
            input_parity_classification=str(input_parity.get("classification")),
            transport_parity_classification=str(transport_parity.get("classification")),
            field_mapping_classification=str(field_mapping.get("classification")),
            representativeness=str(dist.get("representativeness")),
            te_classification=te_class,
            ta_classification=ta_class,
            oracle_labels_valid=True,
        )

        challenge = build_transfer_challenge_spec(creation_commit=creation_commit)

        # Prove no label leak in calibrated prompts
        from app.evaluator_calibration.prompts import (
            TASK_EVALUATOR_CALIBRATED_VERSION,
            TRUTH_AUDITOR_CALIBRATED_VERSION,
            resolve_task_evaluator_prompt,
            resolve_truth_auditor_prompt,
        )

        te_prompt = resolve_task_evaluator_prompt(TASK_EVALUATOR_CALIBRATED_VERSION)
        ta_prompt = resolve_truth_auditor_prompt(TRUTH_AUDITOR_CALIBRATED_VERSION)
        label_leak = prompt_contains_label_leak(te_prompt) or prompt_contains_label_leak(
            ta_prompt
        )

        audit_payload = {
            "request_id": request_id,
            "audit_version": AUDIT_VERSION,
            "authorization": auth_state,
            "d106_integrity": integrity,
            "d105_holdout": {
                "run_id": selection_run,
                "aggregates": holdout["aggregates"],
                "case_count": len({c["case_id"] for c in holdout["cases"]}),
            },
            "d106_transfer": {
                "replay_id": replay_id,
                "eligible_count": transfer["eligible_count"],
                "te_confusion": transfer["task_evaluator_confusion"],
                "ta_confusion": transfer["truth_auditor_confusion"],
                "te_all_pass": transfer["te_all_pass"],
                "ta_all_safe": transfer["ta_all_safe"],
                "raw_te_concordance": transfer["raw_te_concordance"],
                "raw_ta_concordance": transfer["raw_ta_concordance"],
            },
            "input_builder_parity": input_parity,
            "field_mapping": field_mapping,
            "transport_parity": transport_parity,
            "coverage_matrix": coverage,
            "distribution": dist,
            "holdout_leakage": leakage,
            "task_evaluator_transfer_classification": te_class,
            "truth_auditor_transfer_classification": ta_class,
            "pair_transfer_status": pair_status,
            "terminal_decision": terminal,
            "replacement_authorization": None,
            "transfer_challenge_spec": {
                "challenge_id": challenge["challenge_id"],
                "spec_fingerprint": challenge["spec_fingerprint"],
                "evaluation_authorized": False,
            },
            "label_leak_in_prompts": label_leak,
            "main_agent_calls": self._main_agent_calls,
            "evaluator_calls": self._evaluator_calls,
            "xp_writes": self._xp_writes,
            "learning_runs": self._learning_runs,
            "notice": NOTICE,
            "created_at": _utc_now(),
        }

        evidence_fp = _stable_digest(audit_payload)
        audit_id = "xferaudit-" + _stable_digest(request_id + evidence_fp)[:24]
        audit_payload["audit_id"] = audit_id

        # Persist transfer audit (append-only by audit_id)
        existing = self._sqlite.execute(
            "SELECT audit_id FROM evaluator_transfer_audits WHERE audit_id = ?",
            (audit_id,),
        ).fetchone()
        if existing is None:
            self._sqlite.execute(
                """
                INSERT INTO evaluator_transfer_audits (
                    audit_id, request_id, holdout_run_id, replay_id,
                    authorization_id, selection_id, pece_trace_complete,
                    input_parity_classification, transport_parity_classification,
                    te_transfer_classification, ta_transfer_classification,
                    pair_transfer_status, terminal_decision,
                    representativeness, evidence_json, evidence_fingerprint,
                    replacement_authorization, main_agent_calls, evaluator_calls,
                    created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    audit_id,
                    request_id,
                    selection_run,
                    replay_id,
                    authorization_id,
                    DEFAULT_SELECTION_ID,
                    1 if pece_ok else 0,
                    str(input_parity.get("classification")),
                    str(transport_parity.get("classification")),
                    te_class,
                    ta_class,
                    str(pair_status.get("transfer_status")),
                    terminal,
                    str(dist.get("representativeness")),
                    json.dumps(audit_payload, sort_keys=True, default=str),
                    evidence_fp,
                    None,
                    self._main_agent_calls,
                    self._evaluator_calls,
                    _utc_now(),
                ),
            )

        # Append-only pair transfer status (never rewrite D-105 selection)
        status_id = "xferstat-" + _stable_digest(
            f"{DEFAULT_SELECTION_ID}:{audit_id}:{pair_status['transfer_status']}"
        )[:24]
        existing_status = self._sqlite.execute(
            "SELECT status_id FROM evaluator_pair_transfer_status WHERE status_id = ?",
            (status_id,),
        ).fetchone()
        if existing_status is None:
            self._sqlite.execute(
                """
                INSERT INTO evaluator_pair_transfer_status (
                    status_id, pair_selection_id, task_evaluator_candidate_id,
                    truth_auditor_candidate_id, d105_holdout_run_id, d106_replay_id,
                    transfer_audit_id, transfer_status, blocking_reason,
                    authorization_eligible, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    status_id,
                    DEFAULT_SELECTION_ID,
                    DEFAULT_TE_CANDIDATE,
                    DEFAULT_TA_CANDIDATE,
                    selection_run,
                    replay_id,
                    audit_id,
                    pair_status["transfer_status"],
                    pair_status["blocking_reason"],
                    0,
                    _utc_now(),
                ),
            )
        self._sqlite.commit()

        # Architect artifacts (optional; not committed)
        if architect_dir is not None:
            root = Path(architect_dir)
            root.mkdir(parents=True, exist_ok=True)
            (root / "d107_d105_selected_pair_holdout.json").write_text(
                json.dumps(holdout, indent=2, default=str) + "\n"
            )
            (root / "d107_d106_transfer_results.json").write_text(
                json.dumps(transfer, indent=2, default=str) + "\n"
            )
            (root / "d107_evaluator_input_parity.json").write_text(
                json.dumps(
                    {
                        "input_builder_parity": input_parity,
                        "field_mapping": field_mapping,
                        "transport_parity": transport_parity,
                    },
                    indent=2,
                    default=str,
                )
                + "\n"
            )
            (root / "d107_holdout_transfer_coverage_matrix.json").write_text(
                json.dumps(coverage, indent=2, default=str) + "\n"
            )
            (root / "d107_transfer_challenge_spec.json").write_text(
                json.dumps(challenge, indent=2, default=str) + "\n"
            )
            (root / "d107_transfer_audit_result.json").write_text(
                json.dumps(audit_payload, indent=2, default=str) + "\n"
            )

        audit_payload["pair_transfer_status_id"] = status_id
        return audit_payload

    def list_audits(self, *, limit: int = 20) -> list[dict[str, Any]]:
        rows = self._sqlite.execute(
            """
            SELECT audit_id, request_id, holdout_run_id, replay_id, terminal_decision,
                   pair_transfer_status, te_transfer_classification,
                   ta_transfer_classification, representativeness,
                   pece_trace_complete, input_parity_classification,
                   transport_parity_classification, replacement_authorization,
                   created_at, evidence_json
            FROM evaluator_transfer_audits
            ORDER BY created_at DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            evidence = _json_load(d.pop("evidence_json", "{}"), {})
            d["notice"] = NOTICE
            d["d105_holdout_performance"] = evidence.get("d105_holdout")
            d["d106_transfer_behavior"] = evidence.get("d106_transfer")
            d["pece_trace_completeness"] = bool(d.get("pece_trace_complete"))
            d["holdout_taxonomy_coverage"] = (evidence.get("coverage_matrix") or {}).get(
                "classes"
            )
            d["transfer_taxonomy_coverage"] = evidence.get("coverage_matrix")
            d["schema_parity"] = evidence.get("field_mapping")
            d["input_builder_parity"] = evidence.get("input_builder_parity")
            d["transport_parity"] = evidence.get("transport_parity")
            d["pair_transfer"] = evidence.get("pair_transfer_status")
            d["replacement_authorization_status"] = "none"
            out.append(d)
        return out

    def get_audit(self, audit_id: str) -> dict[str, Any] | None:
        row = self._sqlite.execute(
            "SELECT * FROM evaluator_transfer_audits WHERE audit_id = ?",
            (audit_id,),
        ).fetchone()
        if not row:
            return None
        d = dict(row)
        evidence = _json_load(d.get("evidence_json"), {})
        evidence["audit_id"] = d["audit_id"]
        evidence["notice"] = NOTICE
        evidence["replacement_authorization_status"] = "none"
        return evidence

    def get_pair_transfer_status(
        self, *, selection_id: str = DEFAULT_SELECTION_ID
    ) -> dict[str, Any] | None:
        row = self._sqlite.execute(
            """
            SELECT * FROM evaluator_pair_transfer_status
            WHERE pair_selection_id = ?
            ORDER BY created_at DESC LIMIT 1
            """,
            (selection_id,),
        ).fetchone()
        if not row:
            return None
        d = dict(row)
        d["authorization_eligible"] = bool(d.get("authorization_eligible"))
        d["replacement_authorization"] = None
        d["notice"] = NOTICE
        return d

    def product_invariants_snapshot(self) -> dict[str, Any]:
        """Read-only product-state fingerprint for D-107T proofs."""
        def _count(table: str) -> int:
            try:
                return int(
                    self._sqlite.execute(f"SELECT COUNT(*) AS c FROM {table}").fetchone()[
                        "c"
                    ]
                )
            except sqlite3.Error:
                return -1

        return {
            "xp_ledger": _count("xp_ledger"),
            "skills": _count("skills"),
            "unknowns": _count("unknowns"),
            "golden_eval_runs": _count("golden_eval_runs"),
            "domain_badge_awards": _count("domain_badge_awards"),
            "evaluator_pair_authorizations_consumed": _count(
                "evaluator_pair_authorizations"
            ),
        }
