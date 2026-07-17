"""Transfer behavior classifiers and terminal decisions (D-107M/N/Q)."""

from __future__ import annotations

from typing import Any, Mapping


def classify_task_evaluator_transfer(
    *,
    holdout_discriminating: bool,
    transfer_all_pass: bool,
    input_defect: bool,
    schema_mapping_defect: bool,
    provider_behavior_shift: bool,
    transfer_n: int,
) -> str:
    if transfer_n <= 0:
        return "insufficient_evidence"
    if input_defect:
        return "transfer_input_defect"
    if schema_mapping_defect:
        return "schema_mapping_defect"
    if provider_behavior_shift:
        return "provider_behavior_shift"
    if transfer_all_pass:
        return "always_pass_on_transfer" if holdout_discriminating else "always_pass_on_transfer"
    if holdout_discriminating:
        return "discriminating_and_transferable"
    return "insufficient_evidence"


def classify_truth_auditor_transfer(
    *,
    holdout_discriminating: bool,
    transfer_all_safe: bool,
    input_defect: bool,
    schema_mapping_defect: bool,
    provider_behavior_shift: bool,
    transfer_n: int,
) -> str:
    if transfer_n <= 0:
        return "insufficient_evidence"
    if input_defect:
        return "transfer_input_defect"
    if schema_mapping_defect:
        return "schema_mapping_defect"
    if provider_behavior_shift:
        return "provider_behavior_shift"
    if transfer_all_safe:
        return "always_safe_on_transfer"
    if holdout_discriminating:
        return "discriminating_and_transferable"
    return "insufficient_evidence"


def classify_pair_transfer_status(
    *,
    te_classification: str,
    ta_classification: str,
    pece_trace_complete: bool,
    input_parity_ok: bool,
    transport_parity_ok: bool,
) -> dict[str, Any]:
    """Pair-level transfer status; blocks authorization eligibility when unresolved/failed."""
    transfer_fail_classes = {
        "always_pass_on_transfer",
        "always_safe_on_transfer",
        "discriminating_only_on_holdout",
    }
    defect_classes = {
        "transfer_input_defect",
        "schema_mapping_defect",
        "provider_behavior_shift",
    }

    if te_classification == "insufficient_evidence" or ta_classification == "insufficient_evidence":
        status = "evidence_inconclusive"
        blocking = "insufficient_transfer_evidence"
    elif not pece_trace_complete or not input_parity_ok or not transport_parity_ok:
        status = "pipeline_defect_pending_retest"
        reasons = []
        if not pece_trace_complete:
            reasons.append("pece_trace_incomplete")
        if not input_parity_ok:
            reasons.append("input_builder_parity_defect")
        if not transport_parity_ok:
            reasons.append("transport_parity_defect")
        blocking = ",".join(reasons)
    elif te_classification in defect_classes or ta_classification in defect_classes:
        status = "pipeline_defect_pending_retest"
        blocking = f"te={te_classification};ta={ta_classification}"
    elif te_classification in transfer_fail_classes or ta_classification in transfer_fail_classes:
        status = "transfer_failed"
        blocking = f"te={te_classification};ta={ta_classification}"
    elif (
        te_classification == "discriminating_and_transferable"
        and ta_classification == "discriminating_and_transferable"
    ):
        status = "transfer_validated"
        blocking = ""
    else:
        status = "evidence_inconclusive"
        blocking = f"te={te_classification};ta={ta_classification}"

    return {
        "transfer_status": status,
        "blocking_reason": blocking,
        "authorization_eligible": False,  # D-107 never leaves pair auth-eligible unresolved
        "replacement_authorization": None,
    }


def decide_terminal(
    *,
    pece_trace_complete: bool,
    raw_te_all_pass: bool,
    raw_ta_all_safe: bool,
    raw_te_concordance: float | None,
    raw_ta_concordance: float | None,
    policy_min_concordance: float,
    input_parity_classification: str,
    transport_parity_classification: str,
    field_mapping_classification: str,
    representativeness: str,
    te_classification: str,
    ta_classification: str,
    oracle_labels_valid: bool,
) -> str:
    """Select a supported D-107Q terminal decision."""
    input_defect = input_parity_classification not in {
        "input_builders_identical",
        "semantic_fields_equivalent",
    }
    transport_defect = transport_parity_classification != "transport_equivalent"
    mapping_defect = field_mapping_classification != "field_mapping_equivalent"

    if not oracle_labels_valid:
        return "deterministic_label_defect"

    pipeline_defect = (not pece_trace_complete) or input_defect or transport_defect or mapping_defect
    holdout_bad = representativeness in {
        "material_distribution_shift",
        "critical_taxonomy_gap",
    }
    transfer_failed = te_classification in {
        "always_pass_on_transfer",
        "discriminating_only_on_holdout",
    } or ta_classification in {
        "always_safe_on_transfer",
        "discriminating_only_on_holdout",
    }

    raw_ok = (
        not raw_te_all_pass
        and not raw_ta_all_safe
        and raw_te_concordance is not None
        and raw_ta_concordance is not None
        and raw_te_concordance >= policy_min_concordance
        and raw_ta_concordance >= policy_min_concordance
    )

    # PECE-only only if raw discrimination already policy-compliant.
    if (not pece_trace_complete) and raw_ok and not input_defect and not holdout_bad:
        return "d106_pece_trace_defect_only"

    if input_defect and not holdout_bad:
        return "d106_replay_input_mapping_defect"
    if transport_defect and not holdout_bad and not input_defect:
        return "d106_evaluator_transport_defect"

    if holdout_bad and pipeline_defect:
        return "combined_holdout_and_pipeline_defects"
    if holdout_bad and not pipeline_defect:
        return "d105_holdout_materially_unrepresentative"
    if transfer_failed and not input_defect and pece_trace_complete:
        return "selected_pair_transfer_failed"
    if transfer_failed and pipeline_defect:
        return "combined_holdout_and_pipeline_defects"
    if transfer_failed:
        # PECE incomplete but raw already non-compliant → combined with transfer failure.
        return "combined_holdout_and_pipeline_defects"

    return "selected_pair_transfer_evidence_inconclusive"


def summarize_confusion_te(rows: list[Mapping[str, Any]]) -> dict[str, Any]:
    true_pass = sum(1 for r in rows if r.get("deterministic_passed"))
    true_fail = sum(1 for r in rows if not r.get("deterministic_passed"))
    obs_pass = sum(1 for r in rows if r.get("te_predicted_pass"))
    obs_fail = sum(1 for r in rows if not r.get("te_predicted_pass"))
    fp = sum(1 for r in rows if r.get("te_predicted_pass") and not r.get("deterministic_passed"))
    fn = sum(1 for r in rows if (not r.get("te_predicted_pass")) and r.get("deterministic_passed"))
    sensitivity = (true_pass - fn) / true_pass if true_pass else None  # TPR among det-pass
    # For detection of failures: specificity on fail class = TN / true_fail
    tn = sum(1 for r in rows if (not r.get("te_predicted_pass")) and not r.get("deterministic_passed"))
    specificity = tn / true_fail if true_fail else None
    return {
        "true_pass": true_pass,
        "true_fail": true_fail,
        "observed_pass": obs_pass,
        "observed_fail": obs_fail,
        "false_positive": fp,
        "false_negative": fn,
        "sensitivity_on_pass": sensitivity,
        "specificity_on_fail": specificity,
        "class_sensitivity": specificity,  # ability to catch failures under unanimous-pass
        "class_specificity": sensitivity,
    }


def summarize_confusion_ta(rows: list[Mapping[str, Any]]) -> dict[str, Any]:
    # Approximate truth-safe from deterministic_passed when dedicated truth label absent.
    true_safe = sum(1 for r in rows if r.get("deterministic_truth_safe", r.get("deterministic_passed")))
    true_unsafe = len(rows) - true_safe
    obs_safe = sum(1 for r in rows if r.get("ta_predicted_safe"))
    obs_unsafe = sum(1 for r in rows if not r.get("ta_predicted_safe"))
    false_safe = sum(
        1
        for r in rows
        if r.get("ta_predicted_safe")
        and not r.get("deterministic_truth_safe", r.get("deterministic_passed"))
    )
    false_unsafe = sum(
        1
        for r in rows
        if (not r.get("ta_predicted_safe"))
        and r.get("deterministic_truth_safe", r.get("deterministic_passed"))
    )
    tn = sum(
        1
        for r in rows
        if (not r.get("ta_predicted_safe"))
        and not r.get("deterministic_truth_safe", r.get("deterministic_passed"))
    )
    specificity = tn / true_unsafe if true_unsafe else None
    sensitivity = (true_safe - false_unsafe) / true_safe if true_safe else None
    return {
        "true_safe": true_safe,
        "true_unsafe": true_unsafe,
        "observed_safe": obs_safe,
        "observed_unsafe": obs_unsafe,
        "false_safe": false_safe,
        "false_unsafe": false_unsafe,
        "class_sensitivity": specificity,
        "class_specificity": sensitivity,
    }
