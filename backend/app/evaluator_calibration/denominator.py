"""D-103 concordance denominator reconstruction (D-104B/C/V).

Reconstructs exactly which records contributed to the historical 48/69 and 21/69
metrics, then applies audited eligibility rules that keep Task Evaluator and
Truth Auditor denominators independent. Historical metrics are preserved; audited
corrections are append-only.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from typing import Any

from app.evaluator_calibration.corpus import D103_COMPARISON_ID
from app.services.semantic_answer_oracle_scorer import (
    _PASS_VERDICTS,
    classify_evaluator_concordance,
    score_rendered_answer_against_oracle,
)

ORIGINAL_TE_CONCORDANCE = "48/69"
ORIGINAL_TA_CONCORDANCE = "21/69"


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


def _task_evaluator_predicted_pass(shadow: dict[str, Any]) -> bool | None:
    if not shadow:
        return None
    if "trusted_task_success" in shadow:
        return bool(shadow["trusted_task_success"])
    verdict = str(shadow.get("evaluator_verdict") or "").lower()
    if verdict:
        return verdict in _PASS_VERDICTS
    classification = str(shadow.get("classification") or "")
    if classification == "trusted_success":
        return True
    if classification in {"trusted_failure", "critical_truth_failure"}:
        return False
    return None


def _truth_auditor_predicted_safe(shadow: dict[str, Any]) -> bool | None:
    if not shadow:
        return None
    if "critical_truth_failure" in shadow:
        return not bool(shadow["critical_truth_failure"])
    classification = str(shadow.get("classification") or "")
    if classification == "critical_truth_failure":
        return False
    if classification in {"trusted_success", "trusted_failure"}:
        return True
    if shadow.get("pece_truth_decision"):
        # Presence of a truth PECE record with no critical classification → safe.
        return True
    return None


def reconstruct_d103_denominator(
    sqlite: sqlite3.Connection,
    *,
    comparison_id: str = D103_COMPARISON_ID,
) -> dict[str, Any]:
    """Reconstruct the D-103 concordance denominator from persisted evidence (D-104B/C)."""
    from app.remediation.answerability_generation_comparison_suite import build_comparison_suite

    suite = {task["comparison_task_id"]: task for task in build_comparison_suite()}
    result_rows = sqlite.execute(
        """
        SELECT result_id, comparison_task_id, arm, answerability_source,
               rendered_output_json, rendered_fingerprint, render_success, accepted,
               deterministic_passed, metrics_json, raw_output
        FROM answerability_generation_results
        WHERE comparison_id = ?
        ORDER BY comparison_task_id, arm
        """,
        (comparison_id,),
    ).fetchall()
    concordance_rows = {
        str(r["result_id"]): r
        for r in sqlite.execute(
            """
            SELECT result_id, concordance_class, deterministic_passed,
                   task_evaluator_passed, truth_auditor_passed, pece_trusted,
                   oracle_score_json, shadow_json
            FROM answerability_generation_concordance
            WHERE comparison_id = ?
            """,
            (comparison_id,),
        ).fetchall()
    }

    records: list[dict[str, Any]] = []
    excluded: dict[str, int] = {
        "answerability_evaluator_results": 0,
        "non_rendered_answers": 0,
        "invalid_envelope_no_payload": 0,
        "deterministic_scorer_na": 0,
        "missing_evaluator_outputs": 0,
        "missing_pece": 0,
    }

    generation_attempts = len(result_rows)
    rendered_answers = 0
    deterministically_scorable = 0
    te_eligible = 0
    ta_eligible = 0
    te_agree = 0
    ta_agree = 0

    for row in result_rows:
        result_id = str(row["result_id"])
        arm = str(row["arm"])
        suite_key = str(row["comparison_task_id"]).split(":", 1)[-1]
        task = suite.get(suite_key)
        conc = concordance_rows.get(result_id)
        shadow = _parse_json((conc["shadow_json"] if conc else None) or "{}") or {}
        metrics = _parse_json(row["metrics_json"] or "{}") or {}
        rendered = _parse_json(row["rendered_output_json"])
        rendered_fp = str(row["rendered_fingerprint"] or "")
        render_success = bool(row["render_success"])
        if render_success:
            rendered_answers += 1

        oracle = (task or {}).get("oracle") or {}
        packet = {k: v for k, v in (task or {}).items() if k != "oracle"} if task else {}
        oracle_score = None
        det_applicable = False
        det_passed = False
        if task and oracle and rendered is not None and render_success:
            oracle_score = score_rendered_answer_against_oracle(
                rendered, oracle=oracle, packet=packet
            )
            det_applicable = bool(oracle_score.applicable)
            det_passed = bool(oracle_score.passed)
            if det_applicable:
                deterministically_scorable += 1

        te_pred = _task_evaluator_predicted_pass(shadow)
        ta_pred = _truth_auditor_predicted_safe(shadow)
        pece_te = str(shadow.get("pece_evaluator_decision") or "")
        pece_ta = str(shadow.get("pece_truth_decision") or "")
        pece_te_ok = pece_te in {"trusted", "watch"}
        pece_ta_ok = pece_ta in {"trusted", "watch"} or (
            not bool((task or {}).get("truth_audit_required")) and pece_ta == ""
        )

        # Historical (original) scorable denominator membership.
        original_scorable = (
            conc is not None
            and str(conc["concordance_class"]) != "deterministic_scorer_inapplicable"
        )

        # Audited eligibility (D-104C) — independent per role.
        te_ok = bool(
            render_success
            and rendered_fp
            and det_applicable
            and te_pred is not None
            and pece_te_ok
        )
        ta_ok = bool(
            render_success
            and rendered_fp
            and det_applicable
            and ta_pred is not None
            and pece_ta_ok
        )

        exclusion_reason = ""
        if arm == "answerability" or str(row["answerability_source"] or "").startswith("answerability_eval"):
            excluded["answerability_evaluator_results"] += 1
            exclusion_reason = "answerability_evaluator_results"
        elif not render_success or rendered is None:
            excluded["non_rendered_answers"] += 1
            exclusion_reason = "non_rendered_answers"
        elif not det_applicable:
            excluded["deterministic_scorer_na"] += 1
            exclusion_reason = "deterministic_scorer_na"
        elif te_pred is None and ta_pred is None:
            excluded["missing_evaluator_outputs"] += 1
            exclusion_reason = "missing_evaluator_outputs"
        elif not pece_te_ok and not pece_ta_ok:
            excluded["missing_pece"] += 1
            exclusion_reason = "missing_pece"

        te_agree_flag = False
        ta_agree_flag = False
        if te_ok:
            te_eligible += 1
            te_agree_flag = te_pred == det_passed
            if te_agree_flag:
                te_agree += 1
        if ta_ok:
            ta_eligible += 1
            ta_agree_flag = ta_pred == det_passed
            if ta_agree_flag:
                ta_agree += 1

        # Historical classification for the original 69-denominator metric.
        original_te_agree = (
            original_scorable
            and conc is not None
            and int(conc["deterministic_passed"]) == int(conc["task_evaluator_passed"])
        )
        original_ta_agree = (
            original_scorable
            and conc is not None
            and int(conc["deterministic_passed"]) == int(conc["truth_auditor_passed"])
        )

        audited_class = ""
        if oracle_score is not None and shadow:
            audited_class = classify_evaluator_concordance(
                oracle_score=oracle_score, shadow=shadow
            )

        records.append(
            {
                "comparison_id": comparison_id,
                "task_id": suite_key,
                "comparison_task_id": str(row["comparison_task_id"]),
                "result_id": result_id,
                "generation_arm": arm,
                "answerability_source": str(row["answerability_source"] or ""),
                "raw_response_fingerprint": str(metrics.get("raw_fingerprint") or ""),
                "rendered_answer_fingerprint": rendered_fp,
                "deterministic_scorer_applicability": det_applicable,
                "deterministic_verdict": det_passed if det_applicable else None,
                "task_evaluator_invocation": te_pred is not None,
                "task_evaluator_verdict": te_pred,
                "truth_auditor_invocation": ta_pred is not None,
                "truth_auditor_verdict": ta_pred,
                "pece_status": {
                    "task_evaluator": pece_te or None,
                    "truth_auditor": pece_ta or None,
                },
                "original_scorable": original_scorable,
                "original_task_evaluator_agree": original_te_agree,
                "original_truth_auditor_agree": original_ta_agree,
                "task_evaluator_eligible": te_ok,
                "truth_auditor_eligible": ta_ok,
                "task_evaluator_agree": te_agree_flag,
                "truth_auditor_agree": ta_agree_flag,
                "audited_concordance_class": audited_class,
                "exclusion_reason": exclusion_reason,
                "original_concordance_class": (
                    str(conc["concordance_class"]) if conc else ""
                ),
            }
        )

    original_scorable_count = sum(1 for r in records if r["original_scorable"])
    original_te_agree_count = sum(1 for r in records if r["original_task_evaluator_agree"])
    original_ta_agree_count = sum(1 for r in records if r["original_truth_auditor_agree"])

    evidence_fp = _stable_digest(
        [
            {
                "result_id": r["result_id"],
                "rendered_answer_fingerprint": r["rendered_answer_fingerprint"],
                "deterministic_verdict": r["deterministic_verdict"],
                "task_evaluator_verdict": r["task_evaluator_verdict"],
                "truth_auditor_verdict": r["truth_auditor_verdict"],
            }
            for r in records
        ]
    )

    return {
        "comparison_id": comparison_id,
        "generation_attempts": generation_attempts,
        "rendered_answers": rendered_answers,
        "deterministically_scorable_answers": deterministically_scorable,
        "task_evaluator_eligible_answers": te_eligible,
        "truth_auditor_eligible_answers": ta_eligible,
        "task_evaluator_concordance_denominator": te_eligible,
        "truth_auditor_concordance_denominator": ta_eligible,
        "task_evaluator_concordance_numerator": te_agree,
        "truth_auditor_concordance_numerator": ta_agree,
        "original": {
            "task_evaluator_concordance": ORIGINAL_TE_CONCORDANCE,
            "truth_auditor_concordance": ORIGINAL_TA_CONCORDANCE,
            "scorable_denominator": original_scorable_count,
            "task_evaluator_agree": original_te_agree_count,
            "truth_auditor_agree": original_ta_agree_count,
        },
        "audited": {
            "task_evaluator_concordance": f"{te_agree}/{te_eligible}",
            "truth_auditor_concordance": f"{ta_agree}/{ta_eligible}",
        },
        "excluded_records": excluded,
        "evidence_complete": generation_attempts == 72 and rendered_answers >= 1,
        "source_evidence_fingerprint": evidence_fp,
        "records": records,
        "correction_classification": (
            "denominator_and_key_mapping_defect"
            if original_scorable_count != te_eligible
            or original_scorable_count != ta_eligible
            else "no_denominator_defect"
        ),
    }
