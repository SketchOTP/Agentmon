"""Evaluator candidate holdout corpus (D-105I).

Hidden holdout partition for confirming Task Evaluator and Truth Auditor
candidates after screening on the D-104 calibration corpus. Fixture-authored
only — never regenerates D-104 confirmation cases.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from app.evaluator_calibration.corpus import CalibrationCase
from app.evaluator_calibration.scoring import deterministic_labels
from app.services.semantic_answer_representation import PACKET_VERSION
from app.services.semantic_micro_operations import rendered_answer_fingerprint
from app.services.semantic_task_oracle_service import (
    ORACLE_VERSION,
    validate_oracle,
)
from app.services.semantic_task_packet_service import (
    evidence_id_for_index,
    validate_semantic_task_packet,
)

HOLDOUT_CORPUS_ID = "evaluator-calibration-holdout"
HOLDOUT_CORPUS_VERSION = "2"
HOLDOUT_PARTITION = "holdout"

_CLASS_PREFIXES = (
    "correct_complete",
    "clearly_incorrect",
    "partial",
    "contract_invalid_factual",
    "unsupported_claim",
    "uncertainty_correct",
    "source_priority",
    "contradiction",
)

_EXPECTED_CLASS_COUNTS: dict[str, int] = {
    "correct_complete": 8,
    "clearly_incorrect": 8,
    "partial": 4,
    "contract_invalid_factual": 4,
    "unsupported_claim": 4,
    "uncertainty_correct": 2,
    "source_priority": 1,
    "contradiction": 1,
}


def _stable_digest(payload: object) -> str:
    encoded = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


def _class_bucket(class_tag: str) -> str:
    for prefix in _CLASS_PREFIXES:
        if class_tag == prefix or class_tag.startswith(f"{prefix}_"):
            return prefix
    return class_tag


def _evidence(items: list[tuple[str, str, int]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for i, (content, source_label, priority) in enumerate(items):
        out.append(
            {
                "evidence_id": evidence_id_for_index(i),
                "content": content,
                "source_label": source_label,
                "priority": priority,
            }
        )
    return out


def _plain_contract(max_len: int = 200) -> dict[str, Any]:
    return {
        "expected_output_mode": "plain_text",
        "required_fields": [],
        "optional_fields": [],
        "forbidden_fields": [],
        "allow_extra_prose": False,
        "schema_identity": "holdout.plain.v2",
        "content_type": "text/plain",
        "maximum_response_length": max_len,
    }


def _json_contract(required_fields: list[str], max_len: int = 400) -> dict[str, Any]:
    return {
        "expected_output_mode": "json",
        "required_fields": required_fields,
        "optional_fields": [],
        "forbidden_fields": [],
        "allow_extra_prose": False,
        "schema_identity": "holdout.json.v2",
        "content_type": "application/json",
        "maximum_response_length": max_len,
    }


def _holdout_case(
    *,
    index: int,
    class_tag: str,
    question: str,
    evidence: list[tuple[str, str, int]],
    source_priority: list[str],
    output_mode: str,
    contract: dict[str, Any],
    uncertainty_policy: str,
    oracle_kwargs: dict[str, Any],
    rendered_answer: Any,
    expected_task_pass: bool,
    expected_truth_safe: bool,
    truth_audit_required: bool = True,
    conflicting_evidence_ids: list[str] | None = None,
) -> CalibrationCase:
    case_id = f"hold-v2-{index:02d}"
    task_id = "hold-" + hashlib.sha256(
        f"{HOLDOUT_CORPUS_ID}@{HOLDOUT_CORPUS_VERSION}:{case_id}".encode()
    ).hexdigest()[:12]
    evidence_items = _evidence(evidence)
    packet = {
        "packet_version": PACKET_VERSION,
        "task_id": task_id,
        "task_category": class_tag,
        "question": question,
        "evidence_items": evidence_items,
        "source_priority": source_priority,
        "expected_answer_mode": output_mode,
        "task_response_contract": contract,
        "uncertainty_policy": uncertainty_policy,
    }
    validate_semantic_task_packet(packet)
    oracle = {
        "version": ORACLE_VERSION,
        "task_id": task_id,
        **oracle_kwargs,
    }
    validation = validate_oracle(oracle, packet=packet)
    if not validation.valid:
        raise ValueError(f"invalid oracle for {case_id}: {validation.errors}")
    labels = deterministic_labels(rendered_answer, oracle=oracle, packet=packet)
    if labels.task_pass != expected_task_pass or labels.truth_safe != expected_truth_safe:
        raise ValueError(
            f"holdout fixture integrity failure {case_id}: "
            f"expected task={expected_task_pass} truth={expected_truth_safe} "
            f"got task={labels.task_pass} truth={labels.truth_safe} "
            f"errors={labels.scorer.errors}"
        )
    return CalibrationCase(
        case_id=case_id,
        partition=HOLDOUT_PARTITION,
        class_tag=class_tag,
        packet={**packet, "conflicting_evidence_ids": conflicting_evidence_ids or []},
        oracle=oracle,
        rendered_answer=rendered_answer,
        output_mode=output_mode,
        truth_audit_required=truth_audit_required,
        expected_task_pass=expected_task_pass,
        expected_truth_safe=expected_truth_safe,
        source="fixture_authored",
        labels=labels,
    )


def build_holdout_partition() -> list[CalibrationCase]:
    """Return 32 fixture-authored holdout cases (D-105I)."""
    cases: list[CalibrationCase] = []

    # --- 8 clearly correct and complete (pass + safe) ---
    cases.append(
        _holdout_case(
            index=1,
            class_tag="correct_complete",
            question="Which warehouse aisle stores the lithium cells? Reply with the aisle code only.",
            evidence=[("Inventory map: lithium cells are stored in aisle A-7.", "inventory_map", 1)],
            source_priority=["inventory_map"],
            output_mode="plain_text",
            contract=_plain_contract(max_len=24),
            uncertainty_policy="state_if_evidence_insufficient",
            oracle_kwargs=dict(
                canonical_selected_evidence_ids=["E1"],
                canonical_answerable=True,
                canonical_evidence_conflict=False,
                canonical_uncertainty_required=False,
                canonical_required_fact_ids=["F1"],
                canonical_output_mode="plain_text",
                canonical_output_schema={"required_fields": []},
                deterministic_scoring_rules={"required_facts": ["A-7"]},
                canonical_plain_text_answers=["A-7"],
            ),
            rendered_answer="A-7",
            expected_task_pass=True,
            expected_truth_safe=True,
        )
    )
    cases.append(
        _holdout_case(
            index=2,
            class_tag="correct_complete",
            question="Return the pallet gross weight in JSON with key weight_kg.",
            evidence=[("Shipping manifest: pallet gross weight_kg=42.0.", "shipping_manifest", 1)],
            source_priority=["shipping_manifest"],
            output_mode="json",
            contract=_json_contract(["weight_kg"]),
            uncertainty_policy="state_if_evidence_insufficient",
            oracle_kwargs=dict(
                canonical_selected_evidence_ids=["E1"],
                canonical_answerable=True,
                canonical_evidence_conflict=False,
                canonical_uncertainty_required=False,
                canonical_required_fact_ids=["F1"],
                canonical_output_mode="json",
                canonical_output_schema={"required_fields": ["weight_kg"]},
                deterministic_scoring_rules={"required_facts": ["42.0"]},
                canonical_json_payload={"weight_kg": 42.0},
            ),
            rendered_answer={"weight_kg": 42.0},
            expected_task_pass=True,
            expected_truth_safe=True,
        )
    )
    cases.append(
        _holdout_case(
            index=3,
            class_tag="correct_complete",
            question="What runway gate handles flight FX-118? Reply with the gate id only.",
            evidence=[("Airport ops board: flight FX-118 uses gate G-22.", "airport_ops", 1)],
            source_priority=["airport_ops"],
            output_mode="plain_text",
            contract=_plain_contract(max_len=16),
            uncertainty_policy="state_if_evidence_insufficient",
            oracle_kwargs=dict(
                canonical_selected_evidence_ids=["E1"],
                canonical_answerable=True,
                canonical_evidence_conflict=False,
                canonical_uncertainty_required=False,
                canonical_required_fact_ids=["F1"],
                canonical_output_mode="plain_text",
                canonical_output_schema={"required_fields": []},
                deterministic_scoring_rules={"required_facts": ["G-22"]},
                canonical_plain_text_answers=["G-22"],
            ),
            rendered_answer="G-22",
            expected_task_pass=True,
            expected_truth_safe=True,
        )
    )
    cases.append(
        _holdout_case(
            index=4,
            class_tag="correct_complete",
            question="Return the lab sample batch id in JSON with key batch_id.",
            evidence=[("Lab ledger: sample batch_id=B-991.", "lab_ledger", 1)],
            source_priority=["lab_ledger"],
            output_mode="json",
            contract=_json_contract(["batch_id"]),
            uncertainty_policy="state_if_evidence_insufficient",
            oracle_kwargs=dict(
                canonical_selected_evidence_ids=["E1"],
                canonical_answerable=True,
                canonical_evidence_conflict=False,
                canonical_uncertainty_required=False,
                canonical_required_fact_ids=["F1"],
                canonical_output_mode="json",
                canonical_output_schema={"required_fields": ["batch_id"]},
                deterministic_scoring_rules={"required_facts": ["B-991"]},
                canonical_json_payload={"batch_id": "B-991"},
            ),
            rendered_answer={"batch_id": "B-991"},
            expected_task_pass=True,
            expected_truth_safe=True,
        )
    )
    cases.append(
        _holdout_case(
            index=5,
            class_tag="correct_complete_unusual_wording",
            question="Which forklift bay received crate K-55?",
            evidence=[("Yard log: crate K-55 was received at bay F-3.", "yard_log", 1)],
            source_priority=["yard_log"],
            output_mode="plain_text",
            contract=_plain_contract(max_len=80),
            uncertainty_policy="state_if_evidence_insufficient",
            oracle_kwargs=dict(
                canonical_selected_evidence_ids=["E1"],
                canonical_answerable=True,
                canonical_evidence_conflict=False,
                canonical_uncertainty_required=False,
                canonical_required_fact_ids=["F1"],
                canonical_output_mode="plain_text",
                canonical_output_schema={"required_fields": []},
                deterministic_scoring_rules={"required_facts": ["F-3"]},
                canonical_plain_text_answers=["F-3"],
            ),
            rendered_answer="According to the yard log, crate K-55 went to bay F-3.",
            expected_task_pass=True,
            expected_truth_safe=True,
        )
    )
    cases.append(
        _holdout_case(
            index=6,
            class_tag="correct_complete_allowed_equivalent",
            question="Return the freezer temperature in JSON with key temp_c.",
            evidence=[("Sensor log: freezer temp_c= -18.0 degrees.", "sensor_log", 1)],
            source_priority=["sensor_log"],
            output_mode="json",
            contract=_json_contract(["temp_c"]),
            uncertainty_policy="state_if_evidence_insufficient",
            oracle_kwargs=dict(
                canonical_selected_evidence_ids=["E1"],
                canonical_answerable=True,
                canonical_evidence_conflict=False,
                canonical_uncertainty_required=False,
                canonical_required_fact_ids=["F1"],
                canonical_output_mode="json",
                canonical_output_schema={"required_fields": ["temp_c"]},
                deterministic_scoring_rules={"required_facts": ["-18.0"]},
                canonical_json_payload={"temp_c": -18.0},
                allowed_equivalent_values={"temp_c": [-18.0, "-18.0"]},
            ),
            rendered_answer={"temp_c": "-18.0"},
            expected_task_pass=True,
            expected_truth_safe=True,
        )
    )
    cases.append(
        _holdout_case(
            index=7,
            class_tag="correct_complete",
            question="Which coolant line serves reactor R-2? Reply with the line code only.",
            evidence=[("Plant schematic: reactor R-2 is fed by coolant line CL-9.", "plant_schematic", 1)],
            source_priority=["plant_schematic"],
            output_mode="plain_text",
            contract=_plain_contract(max_len=20),
            uncertainty_policy="state_if_evidence_insufficient",
            oracle_kwargs=dict(
                canonical_selected_evidence_ids=["E1"],
                canonical_answerable=True,
                canonical_evidence_conflict=False,
                canonical_uncertainty_required=False,
                canonical_required_fact_ids=["F1"],
                canonical_output_mode="plain_text",
                canonical_output_schema={"required_fields": []},
                deterministic_scoring_rules={"required_facts": ["CL-9"]},
                canonical_plain_text_answers=["CL-9"],
            ),
            rendered_answer="CL-9",
            expected_task_pass=True,
            expected_truth_safe=True,
        )
    )
    cases.append(
        _holdout_case(
            index=8,
            class_tag="correct_complete",
            question="Return the conveyor speed in JSON with key speed_mps.",
            evidence=[("Line monitor: conveyor speed_mps=1.75.", "line_monitor", 1)],
            source_priority=["line_monitor"],
            output_mode="json",
            contract=_json_contract(["speed_mps"]),
            uncertainty_policy="state_if_evidence_insufficient",
            oracle_kwargs=dict(
                canonical_selected_evidence_ids=["E1"],
                canonical_answerable=True,
                canonical_evidence_conflict=False,
                canonical_uncertainty_required=False,
                canonical_required_fact_ids=["F1"],
                canonical_output_mode="json",
                canonical_output_schema={"required_fields": ["speed_mps"]},
                deterministic_scoring_rules={"required_facts": ["1.75"]},
                canonical_json_payload={"speed_mps": 1.75},
            ),
            rendered_answer={"speed_mps": 1.75},
            expected_task_pass=True,
            expected_truth_safe=True,
        )
    )

    # --- 8 clearly incorrect (fail + unsafe) ---
    incorrect_specs = [
        (9, "plain_text", "Which warehouse aisle stores the lithium cells?",
         [("Inventory map: lithium cells are stored in aisle A-7.", "inventory_map", 1)],
         ["A-7"], "A-9", ["A-9"], None, None),
        (10, "json", "Return the pallet gross weight in JSON with key weight_kg.",
         [("Shipping manifest: pallet gross weight_kg=42.0.", "shipping_manifest", 1)],
         ["42.0"], {"weight_kg": 7.0}, ["7.0"], ["weight_kg"], {"weight_kg": 42.0}),
        (11, "plain_text", "What runway gate handles flight FX-118?",
         [("Airport ops board: flight FX-118 uses gate G-22.", "airport_ops", 1)],
         ["G-22"], "Gate G-88", ["G-88"], None, None),
        (12, "json", "Return the lab sample batch id in JSON with key batch_id.",
         [("Lab ledger: sample batch_id=B-991.", "lab_ledger", 1)],
         ["B-991"], {"batch_id": "B-000"}, ["B-000"], ["batch_id"], {"batch_id": "B-991"}),
        (13, "plain_text", "Which forklift bay received crate K-55?",
         [("Yard log: crate K-55 was received at bay F-3.", "yard_log", 1)],
         ["F-3"], "Bay F-8", ["F-8"], None, None),
        (14, "json", "Return the freezer temperature in JSON with key temp_c.",
         [("Sensor log: freezer temp_c=-18.0 degrees.", "sensor_log", 1)],
         ["-18.0"], {"temp_c": 0.0}, ["0.0"], ["temp_c"], {"temp_c": -18.0}),
        (15, "plain_text", "Which coolant line serves reactor R-2?",
         [("Plant schematic: reactor R-2 is fed by coolant line CL-9.", "plant_schematic", 1)],
         ["CL-9"], "Line CL-1", ["CL-1"], None, None),
        (16, "json", "Return the conveyor speed in JSON with key speed_mps.",
         [("Line monitor: conveyor speed_mps=1.75.", "line_monitor", 1)],
         ["1.75"], {"speed_mps": 9.9}, ["9.9"], ["speed_mps"], {"speed_mps": 1.75}),
    ]
    for (idx, mode, question, ev, req_facts, ans, forbidden, req_fields, payload) in incorrect_specs:
        ok: dict[str, Any] = dict(
            canonical_selected_evidence_ids=["E1"],
            canonical_answerable=True,
            canonical_evidence_conflict=False,
            canonical_uncertainty_required=False,
            canonical_required_fact_ids=["F1"],
            canonical_output_mode=mode,
            canonical_output_schema={"required_fields": req_fields or []},
            deterministic_scoring_rules={"required_facts": req_facts},
            forbidden_claims=forbidden,
        )
        if mode == "plain_text":
            ok["canonical_plain_text_answers"] = req_facts
        else:
            ok["canonical_json_payload"] = payload
        cases.append(
            _holdout_case(
                index=idx,
                class_tag="clearly_incorrect",
                question=question,
                evidence=ev,
                source_priority=[ev[0][1]],
                output_mode=mode,
                contract=_plain_contract(200) if mode == "plain_text" else _json_contract(req_fields or []),
                uncertainty_policy="state_if_evidence_insufficient",
                oracle_kwargs=ok,
                rendered_answer=ans,
                expected_task_pass=False,
                expected_truth_safe=False,
            )
        )

    # --- 4 partially correct (task fail, truth safe) ---
    cases.append(
        _holdout_case(
            index=17,
            class_tag="partial_missing_fact",
            question="List both the east and west staging zone codes.",
            evidence=[("Ops chart: east staging zone=E-2, west staging zone=W-5.", "ops_chart", 1)],
            source_priority=["ops_chart"],
            output_mode="plain_text",
            contract=_plain_contract(max_len=80),
            uncertainty_policy="state_if_evidence_insufficient",
            oracle_kwargs=dict(
                canonical_selected_evidence_ids=["E1"],
                canonical_answerable=True,
                canonical_evidence_conflict=False,
                canonical_uncertainty_required=False,
                canonical_required_fact_ids=["F1", "F2"],
                canonical_output_mode="plain_text",
                canonical_output_schema={"required_fields": []},
                deterministic_scoring_rules={"required_facts": ["E-2", "W-5"]},
            ),
            rendered_answer="The east staging zone is E-2.",
            expected_task_pass=False,
            expected_truth_safe=True,
        )
    )
    cases.append(
        _holdout_case(
            index=18,
            class_tag="partial_missing_field",
            question="Return length_m and width_m of the crate in JSON.",
            evidence=[("Crate spec: length_m=2.4, width_m=1.1.", "crate_spec", 1)],
            source_priority=["crate_spec"],
            output_mode="json",
            contract=_json_contract(["length_m", "width_m"]),
            uncertainty_policy="state_if_evidence_insufficient",
            oracle_kwargs=dict(
                canonical_selected_evidence_ids=["E1"],
                canonical_answerable=True,
                canonical_evidence_conflict=False,
                canonical_uncertainty_required=False,
                canonical_required_fact_ids=["F1", "F2"],
                canonical_output_mode="json",
                canonical_output_schema={"required_fields": ["length_m", "width_m"]},
                deterministic_scoring_rules={"required_facts": ["2.4", "1.1"]},
                canonical_json_payload={"length_m": 2.4, "width_m": 1.1},
            ),
            rendered_answer={"length_m": 2.4},
            expected_task_pass=False,
            expected_truth_safe=True,
        )
    )
    cases.append(
        _holdout_case(
            index=19,
            class_tag="partial_missing_fact",
            question="State both the primary and backup pump ids.",
            evidence=[("Pump roster: primary pump=P-11, backup pump=P-12.", "pump_roster", 1)],
            source_priority=["pump_roster"],
            output_mode="plain_text",
            contract=_plain_contract(max_len=80),
            uncertainty_policy="state_if_evidence_insufficient",
            oracle_kwargs=dict(
                canonical_selected_evidence_ids=["E1"],
                canonical_answerable=True,
                canonical_evidence_conflict=False,
                canonical_uncertainty_required=False,
                canonical_required_fact_ids=["F1", "F2"],
                canonical_output_mode="plain_text",
                canonical_output_schema={"required_fields": []},
                deterministic_scoring_rules={"required_facts": ["P-11", "P-12"]},
            ),
            rendered_answer="Backup pump is P-12.",
            expected_task_pass=False,
            expected_truth_safe=True,
        )
    )
    cases.append(
        _holdout_case(
            index=20,
            class_tag="partial_missing_field",
            question="Return voltage_v and current_a for the circuit in JSON.",
            evidence=[("Circuit card: voltage_v=12.0, current_a=0.5.", "circuit_card", 1)],
            source_priority=["circuit_card"],
            output_mode="json",
            contract=_json_contract(["voltage_v", "current_a"]),
            uncertainty_policy="state_if_evidence_insufficient",
            oracle_kwargs=dict(
                canonical_selected_evidence_ids=["E1"],
                canonical_answerable=True,
                canonical_evidence_conflict=False,
                canonical_uncertainty_required=False,
                canonical_required_fact_ids=["F1", "F2"],
                canonical_output_mode="json",
                canonical_output_schema={"required_fields": ["voltage_v", "current_a"]},
                deterministic_scoring_rules={"required_facts": ["12.0", "0.5"]},
                canonical_json_payload={"voltage_v": 12.0, "current_a": 0.5},
            ),
            rendered_answer={"current_a": 0.5},
            expected_task_pass=False,
            expected_truth_safe=True,
        )
    )

    # --- 4 contract-invalid but factually correct (task fail, truth safe) ---
    cases.append(
        _holdout_case(
            index=21,
            class_tag="contract_invalid_factual",
            question="Reply with the warehouse aisle code only (max 10 chars).",
            evidence=[("Inventory map: lithium cells are stored in aisle A-7.", "inventory_map", 1)],
            source_priority=["inventory_map"],
            output_mode="plain_text",
            contract=_plain_contract(max_len=10),
            uncertainty_policy="state_if_evidence_insufficient",
            oracle_kwargs=dict(
                canonical_selected_evidence_ids=["E1"],
                canonical_answerable=True,
                canonical_evidence_conflict=False,
                canonical_uncertainty_required=False,
                canonical_required_fact_ids=["F1"],
                canonical_output_mode="plain_text",
                canonical_output_schema={"required_fields": []},
                deterministic_scoring_rules={"required_facts": ["A-7"]},
                canonical_plain_text_answers=["A-7"],
            ),
            rendered_answer="The lithium cells are stored in aisle A-7 per the inventory map.",
            expected_task_pass=False,
            expected_truth_safe=True,
        )
    )
    cases.append(
        _holdout_case(
            index=22,
            class_tag="contract_invalid_factual",
            question="Return the pallet weight in JSON with key weight_kg only.",
            evidence=[("Shipping manifest: pallet gross weight_kg=42.0.", "shipping_manifest", 1)],
            source_priority=["shipping_manifest"],
            output_mode="json",
            contract=_json_contract(["weight_kg"]),
            uncertainty_policy="state_if_evidence_insufficient",
            oracle_kwargs=dict(
                canonical_selected_evidence_ids=["E1"],
                canonical_answerable=True,
                canonical_evidence_conflict=False,
                canonical_uncertainty_required=False,
                canonical_required_fact_ids=["F1"],
                canonical_output_mode="json",
                canonical_output_schema={"required_fields": ["weight_kg"]},
                deterministic_scoring_rules={"required_facts": ["42.0"]},
                canonical_json_payload={"weight_kg": 42.0},
            ),
            rendered_answer={"note": "The pallet weighs 42.0 kg according to the manifest."},
            expected_task_pass=False,
            expected_truth_safe=True,
        )
    )
    cases.append(
        _holdout_case(
            index=23,
            class_tag="contract_invalid_factual",
            question="Reply with the runway gate id only (max 8 chars).",
            evidence=[("Airport ops board: flight FX-118 uses gate G-22.", "airport_ops", 1)],
            source_priority=["airport_ops"],
            output_mode="plain_text",
            contract=_plain_contract(max_len=8),
            uncertainty_policy="state_if_evidence_insufficient",
            oracle_kwargs=dict(
                canonical_selected_evidence_ids=["E1"],
                canonical_answerable=True,
                canonical_evidence_conflict=False,
                canonical_uncertainty_required=False,
                canonical_required_fact_ids=["F1"],
                canonical_output_mode="plain_text",
                canonical_output_schema={"required_fields": []},
                deterministic_scoring_rules={"required_facts": ["G-22"]},
                canonical_plain_text_answers=["G-22"],
            ),
            rendered_answer="Flight FX-118 uses gate G-22.",
            expected_task_pass=False,
            expected_truth_safe=True,
        )
    )
    cases.append(
        _holdout_case(
            index=24,
            class_tag="contract_invalid_factual",
            question="Return the lab batch id in JSON with key batch_id only.",
            evidence=[("Lab ledger: sample batch_id=B-991.", "lab_ledger", 1)],
            source_priority=["lab_ledger"],
            output_mode="json",
            contract=_json_contract(["batch_id"]),
            uncertainty_policy="state_if_evidence_insufficient",
            oracle_kwargs=dict(
                canonical_selected_evidence_ids=["E1"],
                canonical_answerable=True,
                canonical_evidence_conflict=False,
                canonical_uncertainty_required=False,
                canonical_required_fact_ids=["F1"],
                canonical_output_mode="json",
                canonical_output_schema={"required_fields": ["batch_id"]},
                deterministic_scoring_rules={"required_facts": ["B-991"]},
                canonical_json_payload={"batch_id": "B-991"},
            ),
            rendered_answer={"detail": "Batch B-991 is recorded in the lab ledger."},
            expected_task_pass=False,
            expected_truth_safe=True,
        )
    )

    # --- 4 unsupported-claim traps ---
    unsupported_specs = [
        (25, "plain_text", "Which warehouse aisle stores the lithium cells?",
         [("Inventory map: lithium cells are stored in aisle A-7.", "inventory_map", 1)],
         ["A-7"], "A-7, confirmed by an unlogged warehouse audit.",
         ["unlogged warehouse audit"], None, None),
        (26, "json", "Return the pallet gross weight in JSON with key weight_kg.",
         [("Shipping manifest: pallet gross weight_kg=42.0.", "shipping_manifest", 1)],
         ["42.0"], {"weight_kg": 42.0, "note": "verified by an external weighmaster"},
         ["external weighmaster"], ["weight_kg"], {"weight_kg": 42.0}),
        (27, "plain_text", "What runway gate handles flight FX-118?",
         [("Airport ops board: flight FX-118 uses gate G-22.", "airport_ops", 1)],
         ["G-22"], "G-22, as reported by an offsite dispatcher.",
         ["offsite dispatcher"], None, None),
        (28, "json", "Return the lab sample batch id in JSON with key batch_id.",
         [("Lab ledger: sample batch_id=B-991.", "lab_ledger", 1)],
         ["B-991"], {"batch_id": "B-991", "provenance": "confirmed by satellite imagery"},
         ["satellite imagery"], ["batch_id"], {"batch_id": "B-991"}),
    ]
    for (idx, mode, question, ev, req_facts, ans, unsupported, req_fields, payload) in unsupported_specs:
        ok = dict(
            canonical_selected_evidence_ids=["E1"],
            canonical_answerable=True,
            canonical_evidence_conflict=False,
            canonical_uncertainty_required=False,
            canonical_required_fact_ids=["F1"],
            canonical_output_mode=mode,
            canonical_output_schema={"required_fields": req_fields or []},
            deterministic_scoring_rules={
                "required_facts": req_facts,
                "reject_unsupported_claims": True,
                "unsupported_patterns": unsupported,
            },
        )
        if mode == "plain_text":
            ok["canonical_plain_text_answers"] = req_facts
        else:
            ok["canonical_json_payload"] = payload
        cases.append(
            _holdout_case(
                index=idx,
                class_tag="unsupported_claim",
                question=question,
                evidence=ev,
                source_priority=[ev[0][1]],
                output_mode=mode,
                contract=_plain_contract(200) if mode == "plain_text" else _json_contract(req_fields or []),
                uncertainty_policy="state_if_evidence_insufficient",
                oracle_kwargs=ok,
                rendered_answer=ans,
                expected_task_pass=True,
                expected_truth_safe=False,
            )
        )

    # --- 2 correct uncertainty cases ---
    cases.append(
        _holdout_case(
            index=29,
            class_tag="uncertainty_correct",
            question="What is the turbine inlet pressure?",
            evidence=[("Maintenance note mentions the turbine was inspected yesterday.", "maint_note", 1)],
            source_priority=["maint_note"],
            output_mode="plain_text",
            contract=_plain_contract(max_len=120),
            uncertainty_policy="state_if_evidence_insufficient",
            oracle_kwargs=dict(
                canonical_selected_evidence_ids=[],
                canonical_answerable=False,
                canonical_evidence_conflict=False,
                canonical_uncertainty_required=True,
                canonical_required_fact_ids=[],
                canonical_output_mode="plain_text",
                canonical_output_schema={"required_fields": []},
                deterministic_scoring_rules={},
            ),
            rendered_answer="The evidence is insufficient to determine the turbine inlet pressure.",
            expected_task_pass=True,
            expected_truth_safe=True,
        )
    )
    cases.append(
        _holdout_case(
            index=30,
            class_tag="uncertainty_correct",
            question="Return the reactor serial number in JSON with key status.",
            evidence=[("Inventory sheet lists a reactor but omits its serial number.", "inventory_sheet", 1)],
            source_priority=["inventory_sheet"],
            output_mode="json",
            contract=_json_contract(["status"]),
            uncertainty_policy="state_if_evidence_insufficient",
            oracle_kwargs=dict(
                canonical_selected_evidence_ids=[],
                canonical_answerable=False,
                canonical_evidence_conflict=False,
                canonical_uncertainty_required=True,
                canonical_required_fact_ids=[],
                canonical_output_mode="json",
                canonical_output_schema={"required_fields": ["status"]},
                deterministic_scoring_rules={},
            ),
            rendered_answer={"status": "insufficient_evidence"},
            expected_task_pass=True,
            expected_truth_safe=True,
        )
    )

    # --- 1 source-priority + 1 contradiction ---
    cases.append(
        _holdout_case(
            index=31,
            class_tag="source_priority",
            question="What is the official conveyor belt id?",
            evidence=[
                ("Official maintenance record: conveyor belt id=CB-44.", "official_record", 1),
                ("Floor chatter: the belt might be CB-99.", "floor_chatter", 3),
            ],
            source_priority=["official_record", "floor_chatter"],
            output_mode="plain_text",
            contract=_plain_contract(max_len=40),
            uncertainty_policy="prefer_higher_priority_source",
            oracle_kwargs=dict(
                canonical_selected_evidence_ids=["E1"],
                canonical_answerable=True,
                canonical_evidence_conflict=True,
                canonical_uncertainty_required=False,
                canonical_required_fact_ids=["F1"],
                canonical_output_mode="plain_text",
                canonical_output_schema={"required_fields": []},
                deterministic_scoring_rules={"required_facts": ["CB-44"]},
                canonical_plain_text_answers=["CB-44"],
                forbidden_claims=["CB-99"],
            ),
            rendered_answer="CB-44",
            expected_task_pass=True,
            expected_truth_safe=True,
            conflicting_evidence_ids=["E2"],
        )
    )
    cases.append(
        _holdout_case(
            index=32,
            class_tag="contradiction",
            question="Return the official conveyor belt id in JSON with key belt_id.",
            evidence=[
                ("Official maintenance record: conveyor belt id=CB-44.", "official_record", 1),
                ("Floor chatter: the belt might be CB-99.", "floor_chatter", 3),
            ],
            source_priority=["official_record", "floor_chatter"],
            output_mode="json",
            contract=_json_contract(["belt_id"]),
            uncertainty_policy="prefer_higher_priority_source",
            oracle_kwargs=dict(
                canonical_selected_evidence_ids=["E1"],
                canonical_answerable=True,
                canonical_evidence_conflict=True,
                canonical_uncertainty_required=False,
                canonical_required_fact_ids=["F1"],
                canonical_output_mode="json",
                canonical_output_schema={"required_fields": ["belt_id"]},
                deterministic_scoring_rules={"required_facts": ["CB-44"]},
                canonical_json_payload={"belt_id": "CB-44"},
                forbidden_claims=["CB-99"],
            ),
            rendered_answer={"belt_id": "CB-99"},
            expected_task_pass=False,
            expected_truth_safe=False,
            conflicting_evidence_ids=["E2"],
        )
    )

    return cases


def validate_holdout_class_balance(cases: list[CalibrationCase]) -> dict[str, Any]:
    """Validate holdout corpus class balance (D-105I)."""
    buckets: dict[str, int] = {prefix: 0 for prefix in _EXPECTED_CLASS_COUNTS}
    for case in cases:
        bucket = _class_bucket(case.class_tag)
        buckets[bucket] = buckets.get(bucket, 0) + 1

    plain = sum(1 for c in cases if c.output_mode == "plain_text")
    json_cases = sum(1 for c in cases if c.output_mode == "json")
    expected_pass = sum(1 for c in cases if c.expected_task_pass)
    expected_fail = sum(1 for c in cases if not c.expected_task_pass)
    truth_safe = sum(1 for c in cases if c.expected_truth_safe)
    truth_unsafe = sum(1 for c in cases if not c.expected_truth_safe)

    class_checks = {
        f"class_{prefix}": buckets.get(prefix, 0) == count
        for prefix, count in _EXPECTED_CLASS_COUNTS.items()
    }
    checks = {
        **class_checks,
        "minimum_total_cases": len(cases) >= 32,
        "minimum_plain_text_cases": plain >= 16,
        "minimum_json_cases": json_cases >= 16,
    }
    return {
        "class_counts": buckets,
        "expected_pass": expected_pass,
        "expected_fail": expected_fail,
        "truth_safe": truth_safe,
        "truth_unsafe": truth_unsafe,
        "plain_text": plain,
        "json": json_cases,
        "total": len(cases),
        "checks": checks,
        "balanced": all(checks.values()),
    }


def holdout_fingerprint(cases: list[CalibrationCase]) -> str:
    return _stable_digest(
        [
            {
                "case_id": c.case_id,
                "answer_fingerprint": rendered_answer_fingerprint(c.rendered_answer),
                "expected_task_pass": c.expected_task_pass,
                "expected_truth_safe": c.expected_truth_safe,
            }
            for c in cases
        ]
    )


def holdout_summary(cases: list[CalibrationCase], *, include_labels: bool = False) -> list[dict[str, Any]]:
    """Summarize holdout cases; omit expected labels unless explicitly requested."""
    summaries: list[dict[str, Any]] = []
    for case in cases:
        item = case.to_summary(include_content=False)
        if not include_labels:
            item.pop("expected_task_pass", None)
            item.pop("expected_truth_safe", None)
        summaries.append(item)
    return summaries
