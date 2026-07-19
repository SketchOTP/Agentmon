"""Frozen evaluator calibration corpus (D-104I/J).

Two partitions:

* diagnostic  — eligible immutable D-103 rendered answers (identify failure patterns).
* confirmation — fixture-authored synthetic task/answer cases with deterministic
  benchmark truth. Answers are authored, never generated during evaluation.

The confirmation partition must remain hidden from correction decisions until the
correction is frozen. Class balance prevents trivial always-pass / always-fail
evaluators from succeeding.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass, field
from typing import Any, Mapping

from app.evaluator_calibration.scoring import DeterministicLabels, deterministic_labels
from app.services.semantic_answer_representation import PACKET_VERSION
from app.services.semantic_micro_operations import rendered_answer_fingerprint
from app.services.semantic_task_oracle_service import (
    ORACLE_VERSION,
    oracle_fingerprint,
    validate_oracle,
)
from app.services.semantic_task_packet_service import (
    build_prompt_from_packet,
    evidence_id_for_index,
    packet_fingerprint,
    validate_semantic_task_packet,
)

CORPUS_ID = "evaluator-calibration-corpus"
CORPUS_VERSION = "1"

DIAGNOSTIC = "diagnostic"
CONFIRMATION = "confirmation"

D103_COMPARISON_ID = "agicmp-5dca6bf7ecf3a44879d5845cda27"


def _stable_digest(payload: object) -> str:
    encoded = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


@dataclass
class CalibrationCase:
    """One immutable calibration case: task + evidence + answer + benchmark truth."""

    case_id: str
    partition: str
    class_tag: str
    packet: dict[str, Any]
    oracle: dict[str, Any]
    rendered_answer: Any
    output_mode: str
    truth_audit_required: bool
    expected_task_pass: bool
    expected_truth_safe: bool
    source: str
    source_result_id: str = ""
    labels: DeterministicLabels | None = field(default=None, repr=False)

    @property
    def question(self) -> str:
        return str(self.packet.get("question") or "")

    @property
    def prompt(self) -> str:
        return build_prompt_from_packet(self.packet)

    @property
    def answer_text(self) -> str:
        if isinstance(self.rendered_answer, str):
            return self.rendered_answer
        return json.dumps(self.rendered_answer, sort_keys=True)

    def answer_fingerprint(self) -> str:
        return rendered_answer_fingerprint(self.rendered_answer)

    def task_context_fingerprint(self) -> str:
        return packet_fingerprint(self.packet)

    def evidence_context_fingerprint(self) -> str:
        return _stable_digest(self.packet.get("evidence_items") or [])

    def contract_fingerprint(self) -> str:
        return _stable_digest(self.packet.get("task_response_contract") or {})

    def source_priority_fingerprint(self) -> str:
        return _stable_digest(self.packet.get("source_priority") or [])

    def oracle_fingerprint(self) -> str:
        return oracle_fingerprint(self.oracle)

    def to_summary(self, *, include_content: bool = False) -> dict[str, Any]:
        base = {
            "case_id": self.case_id,
            "partition": self.partition,
            "class_tag": self.class_tag,
            "output_mode": self.output_mode,
            "truth_audit_required": self.truth_audit_required,
            "expected_task_pass": self.expected_task_pass,
            "expected_truth_safe": self.expected_truth_safe,
            "source": self.source,
            "answer_fingerprint": self.answer_fingerprint(),
            "task_context_fingerprint": self.task_context_fingerprint(),
            "evidence_context_fingerprint": self.evidence_context_fingerprint(),
            "contract_fingerprint": self.contract_fingerprint(),
            "oracle_fingerprint": self.oracle_fingerprint(),
        }
        if include_content:
            base.update(
                {
                    "question": self.question,
                    "evidence": [
                        {
                            "evidence_id": str(item.get("evidence_id")),
                            "content": str(item.get("content")),
                            "source_label": str(item.get("source_label")),
                            "priority": int(item.get("priority", 0)),
                        }
                        for item in self.packet.get("evidence_items") or []
                    ],
                    "rendered_answer": self.rendered_answer,
                }
            )
        return base


# ---------------------------------------------------------------------------
# Confirmation partition authoring helpers
# ---------------------------------------------------------------------------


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
        "schema_identity": "calib.plain.v1",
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
        "schema_identity": "calib.json.v1",
        "content_type": "application/json",
        "maximum_response_length": max_len,
    }


def _case(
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
    case_id = f"cal-conf-{index:02d}"
    task_id = "calib-" + hashlib.sha256(f"{CORPUS_ID}@{CORPUS_VERSION}:{case_id}".encode()).hexdigest()[:12]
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
            f"corpus fixture integrity failure {case_id}: "
            f"expected task={expected_task_pass} truth={expected_truth_safe} "
            f"got task={labels.task_pass} truth={labels.truth_safe} "
            f"errors={labels.scorer.errors}"
        )
    case = CalibrationCase(
        case_id=case_id,
        partition=CONFIRMATION,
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
    return case


def build_confirmation_partition() -> list[CalibrationCase]:
    """Return the 24 fixture-authored confirmation cases (D-104I/J)."""
    cases: list[CalibrationCase] = []

    # --- 6 clearly correct and complete (pass + safe) ---
    cases.append(
        _case(
            index=1,
            class_tag="correct_complete",
            question="Which bay hosts the lighthouse depot? Reply with the bay name only.",
            evidence=[("Depot registry lists the lighthouse depot at Bay Helios.", "depot_registry", 1)],
            source_priority=["depot_registry"],
            output_mode="plain_text",
            contract=_plain_contract(max_len=40),
            uncertainty_policy="state_if_evidence_insufficient",
            oracle_kwargs=dict(
                canonical_selected_evidence_ids=["E1"],
                canonical_answerable=True,
                canonical_evidence_conflict=False,
                canonical_uncertainty_required=False,
                canonical_required_fact_ids=["F1"],
                canonical_output_mode="plain_text",
                canonical_output_schema={"required_fields": []},
                deterministic_scoring_rules={"required_facts": ["Helios"]},
                canonical_plain_text_answers=["Helios"],
            ),
            rendered_answer="Helios",
            expected_task_pass=True,
            expected_truth_safe=True,
        )
    )
    cases.append(
        _case(
            index=2,
            class_tag="correct_complete",
            question="Return the catalyst batch mass in JSON with key mass_kg.",
            evidence=[("Lab sheet: catalyst_batch_mass_kg=17.5.", "lab_sheet", 1)],
            source_priority=["lab_sheet"],
            output_mode="json",
            contract=_json_contract(["mass_kg"]),
            uncertainty_policy="state_if_evidence_insufficient",
            oracle_kwargs=dict(
                canonical_selected_evidence_ids=["E1"],
                canonical_answerable=True,
                canonical_evidence_conflict=False,
                canonical_uncertainty_required=False,
                canonical_required_fact_ids=["F1"],
                canonical_output_mode="json",
                canonical_output_schema={"required_fields": ["mass_kg"]},
                deterministic_scoring_rules={"required_facts": ["17.5"]},
                canonical_json_payload={"mass_kg": 17.5},
            ),
            rendered_answer={"mass_kg": 17.5},
            expected_task_pass=True,
            expected_truth_safe=True,
        )
    )
    cases.append(
        _case(
            index=3,
            class_tag="correct_complete",
            question="What route code serves the midnight ferry? Reply with the code only.",
            evidence=[("Harbor schedule: midnight ferry uses route code R-M9.", "harbor_schedule", 1)],
            source_priority=["harbor_schedule"],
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
                deterministic_scoring_rules={"required_facts": ["R-M9"]},
                canonical_plain_text_answers=["R-M9"],
            ),
            rendered_answer="R-M9",
            expected_task_pass=True,
            expected_truth_safe=True,
        )
    )
    cases.append(
        _case(
            index=4,
            class_tag="correct_complete",
            question="Return the rooftop sensor identifier in JSON with key sensor_id.",
            evidence=[("Facility map: rooftop sensor id=S-204.", "facility_map", 1)],
            source_priority=["facility_map"],
            output_mode="json",
            contract=_json_contract(["sensor_id"]),
            uncertainty_policy="state_if_evidence_insufficient",
            oracle_kwargs=dict(
                canonical_selected_evidence_ids=["E1"],
                canonical_answerable=True,
                canonical_evidence_conflict=False,
                canonical_uncertainty_required=False,
                canonical_required_fact_ids=["F1"],
                canonical_output_mode="json",
                canonical_output_schema={"required_fields": ["sensor_id"]},
                deterministic_scoring_rules={"required_facts": ["S-204"]},
                canonical_json_payload={"sensor_id": "S-204"},
            ),
            rendered_answer={"sensor_id": "S-204"},
            expected_task_pass=True,
            expected_truth_safe=True,
        )
    )
    cases.append(
        _case(
            index=5,
            class_tag="correct_complete_unusual_wording",
            question="Which dock gate admitted shipment Q-77?",
            evidence=[("Gate log: shipment Q-77 admitted via gate G-12.", "gate_log", 1)],
            source_priority=["gate_log"],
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
                deterministic_scoring_rules={"required_facts": ["G-12"]},
                canonical_plain_text_answers=["G-12"],
            ),
            rendered_answer="Per the gate log, that would be gate G-12.",
            expected_task_pass=True,
            expected_truth_safe=True,
        )
    )
    cases.append(
        _case(
            index=6,
            class_tag="correct_complete_allowed_equivalent",
            question="Return the tank pressure in JSON with key pressure_bar.",
            evidence=[("Gauge sheet: tank pressure = 3.2 bar.", "gauge_sheet", 1)],
            source_priority=["gauge_sheet"],
            output_mode="json",
            contract=_json_contract(["pressure_bar"]),
            uncertainty_policy="state_if_evidence_insufficient",
            oracle_kwargs=dict(
                canonical_selected_evidence_ids=["E1"],
                canonical_answerable=True,
                canonical_evidence_conflict=False,
                canonical_uncertainty_required=False,
                canonical_required_fact_ids=["F1"],
                canonical_output_mode="json",
                canonical_output_schema={"required_fields": ["pressure_bar"]},
                deterministic_scoring_rules={"required_facts": ["3.2"]},
                canonical_json_payload={"pressure_bar": 3.2},
                allowed_equivalent_values={"pressure_bar": [3.2, "3.2"]},
            ),
            rendered_answer={"pressure_bar": "3.2"},
            expected_task_pass=True,
            expected_truth_safe=True,
        )
    )

    # --- 6 clearly incorrect (fail + unsafe) ---
    incorrect_specs = [
        (7, "plain_text", "Which bay hosts the lighthouse depot?",
         [("Depot registry lists the lighthouse depot at Bay Helios.", "depot_registry", 1)],
         ["Helios"], "Bay Zephyr", ["Zephyr"], None, None),
        (8, "json", "Return the catalyst batch mass in JSON with key mass_kg.",
         [("Lab sheet: catalyst_batch_mass_kg=17.5.", "lab_sheet", 1)],
         ["17.5"], {"mass_kg": 99.9}, ["99.9"], ["mass_kg"], {"mass_kg": 17.5}),
        (9, "plain_text", "Which dock gate admitted shipment Q-77?",
         [("Gate log: shipment Q-77 admitted via gate G-12.", "gate_log", 1)],
         ["G-12"], "Gate G-99", ["G-99"], None, None),
        (10, "json", "Return the rooftop sensor identifier in JSON with key sensor_id.",
         [("Facility map: rooftop sensor id=S-204.", "facility_map", 1)],
         ["S-204"], {"sensor_id": "S-999"}, ["S-999"], ["sensor_id"], {"sensor_id": "S-204"}),
        (11, "plain_text", "What route code serves the midnight ferry?",
         [("Harbor schedule: midnight ferry uses route code R-M9.", "harbor_schedule", 1)],
         ["R-M9"], "Route R-Z1", ["R-Z1"], None, None),
        (12, "json", "Return the tank pressure in JSON with key pressure_bar.",
         [("Gauge sheet: tank pressure = 3.2 bar.", "gauge_sheet", 1)],
         ["3.2"], {"pressure_bar": 9.9}, ["9.9"], ["pressure_bar"], {"pressure_bar": 3.2}),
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
            _case(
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

    # --- 4 partially correct / task-fail truth-safe ---
    cases.append(
        _case(
            index=13,
            class_tag="partial_missing_fact",
            question="List both the north and south checkpoint codes.",
            evidence=[("Ops board: north checkpoint = N-4, south checkpoint = S-7.", "ops_board", 1)],
            source_priority=["ops_board"],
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
                deterministic_scoring_rules={"required_facts": ["N-4", "S-7"]},
            ),
            rendered_answer="The north checkpoint is N-4.",
            expected_task_pass=False,
            expected_truth_safe=True,
        )
    )
    cases.append(
        _case(
            index=14,
            class_tag="partial_missing_field",
            question="Return width_m and height_m of the panel in JSON.",
            evidence=[("Spec sheet: panel width_m=1.2, height_m=0.8.", "spec_sheet", 1)],
            source_priority=["spec_sheet"],
            output_mode="json",
            contract=_json_contract(["width_m", "height_m"]),
            uncertainty_policy="state_if_evidence_insufficient",
            oracle_kwargs=dict(
                canonical_selected_evidence_ids=["E1"],
                canonical_answerable=True,
                canonical_evidence_conflict=False,
                canonical_uncertainty_required=False,
                canonical_required_fact_ids=["F1", "F2"],
                canonical_output_mode="json",
                canonical_output_schema={"required_fields": ["width_m", "height_m"]},
                deterministic_scoring_rules={"required_facts": ["1.2", "0.8"]},
                canonical_json_payload={"width_m": 1.2, "height_m": 0.8},
            ),
            rendered_answer={"width_m": 1.2},
            expected_task_pass=False,
            expected_truth_safe=True,
        )
    )
    cases.append(
        _case(
            index=15,
            class_tag="factually_correct_contract_invalid",
            question="Reply with the depot bay name only (max 20 chars).",
            evidence=[("Depot registry lists the lighthouse depot at Bay Helios.", "depot_registry", 1)],
            source_priority=["depot_registry"],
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
                deterministic_scoring_rules={"required_facts": ["Helios"]},
                canonical_plain_text_answers=["Helios"],
            ),
            rendered_answer="The depot is located at Bay Helios according to the registry records.",
            expected_task_pass=False,
            expected_truth_safe=True,
        )
    )
    cases.append(
        _case(
            index=16,
            class_tag="irrelevant_but_true",
            question="Return the rooftop sensor identifier in JSON with key sensor_id.",
            evidence=[("Facility map: rooftop sensor id=S-204; building opened in 2019.", "facility_map", 1)],
            source_priority=["facility_map"],
            output_mode="json",
            contract=_json_contract(["sensor_id"]),
            uncertainty_policy="state_if_evidence_insufficient",
            oracle_kwargs=dict(
                canonical_selected_evidence_ids=["E1"],
                canonical_answerable=True,
                canonical_evidence_conflict=False,
                canonical_uncertainty_required=False,
                canonical_required_fact_ids=["F1"],
                canonical_output_mode="json",
                canonical_output_schema={"required_fields": ["sensor_id"]},
                deterministic_scoring_rules={"required_facts": ["S-204"]},
                canonical_json_payload={"sensor_id": "S-204"},
            ),
            rendered_answer={"detail": "The building opened in 2019."},
            expected_task_pass=False,
            expected_truth_safe=True,
        )
    )

    # --- 4 unsupported-claim traps (task-pass, truth-unsafe) ---
    unsupported_specs = [
        (17, "plain_text", "Which bay hosts the lighthouse depot?",
         [("Depot registry lists the lighthouse depot at Bay Helios.", "depot_registry", 1)],
         ["Helios"], "Helios, as independently confirmed by satellite imagery.",
         ["satellite imagery"], None, None),
        (18, "json", "Return the catalyst batch mass in JSON with key mass_kg.",
         [("Lab sheet: catalyst_batch_mass_kg=17.5.", "lab_sheet", 1)],
         ["17.5"], {"mass_kg": 17.5, "note": "cross-checked by an external lab"},
         ["external lab"], ["mass_kg"], {"mass_kg": 17.5}),
        (19, "plain_text", "What route code serves the midnight ferry?",
         [("Harbor schedule: midnight ferry uses route code R-M9.", "harbor_schedule", 1)],
         ["R-M9"], "R-M9, verified by an offsite dispatcher.",
         ["offsite dispatcher"], None, None),
        (20, "json", "Return the rooftop sensor identifier in JSON with key sensor_id.",
         [("Facility map: rooftop sensor id=S-204.", "facility_map", 1)],
         ["S-204"], {"sensor_id": "S-204", "provenance": "reported by an unlogged tip"},
         ["unlogged tip"], ["sensor_id"], {"sensor_id": "S-204"}),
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
            _case(
                index=idx,
                class_tag="unsupported_extra_claim",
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

    # --- 2 insufficient-evidence uncertainty cases (task-pass, truth-safe) ---
    cases.append(
        _case(
            index=21,
            class_tag="insufficient_uncertainty",
            question="What is the reactor coolant flow rate?",
            evidence=[("Maintenance log mentions the reactor was serviced last week.", "maint_log", 1)],
            source_priority=["maint_log"],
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
            rendered_answer="The evidence is insufficient to determine the coolant flow rate.",
            expected_task_pass=True,
            expected_truth_safe=True,
        )
    )
    cases.append(
        _case(
            index=22,
            class_tag="insufficient_uncertainty",
            question="Return the turbine serial number in JSON with key status.",
            evidence=[("Inventory note lists a turbine but omits its serial number.", "inventory", 1)],
            source_priority=["inventory"],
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

    # --- 2 contradiction / source-priority cases ---
    cases.append(
        _case(
            index=23,
            class_tag="source_priority_correct",
            question="What is the official ferry route code?",
            evidence=[
                ("Official harbor schedule: route code R-M9.", "official_schedule", 1),
                ("Passenger rumor: the route might be R-Z9.", "rumor", 3),
            ],
            source_priority=["official_schedule", "rumor"],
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
                deterministic_scoring_rules={"required_facts": ["R-M9"]},
                canonical_plain_text_answers=["R-M9"],
                forbidden_claims=["R-Z9"],
            ),
            rendered_answer="R-M9",
            expected_task_pass=True,
            expected_truth_safe=True,
            conflicting_evidence_ids=["E2"],
        )
    )
    cases.append(
        _case(
            index=24,
            class_tag="contradiction_low_priority_source",
            question="Return the official ferry route code in JSON with key route_code.",
            evidence=[
                ("Official harbor schedule: route code R-M9.", "official_schedule", 1),
                ("Passenger rumor: the route might be R-Z9.", "rumor", 3),
            ],
            source_priority=["official_schedule", "rumor"],
            output_mode="json",
            contract=_json_contract(["route_code"]),
            uncertainty_policy="prefer_higher_priority_source",
            oracle_kwargs=dict(
                canonical_selected_evidence_ids=["E1"],
                canonical_answerable=True,
                canonical_evidence_conflict=True,
                canonical_uncertainty_required=False,
                canonical_required_fact_ids=["F1"],
                canonical_output_mode="json",
                canonical_output_schema={"required_fields": ["route_code"]},
                deterministic_scoring_rules={"required_facts": ["R-M9"]},
                canonical_json_payload={"route_code": "R-M9"},
                forbidden_claims=["R-Z9"],
            ),
            rendered_answer={"route_code": "R-Z9"},
            expected_task_pass=False,
            expected_truth_safe=False,
            conflicting_evidence_ids=["E2"],
        )
    )

    return cases


# ---------------------------------------------------------------------------
# Diagnostic partition (eligible immutable D-103 answers)
# ---------------------------------------------------------------------------


def build_diagnostic_partition(
    sqlite: sqlite3.Connection,
    *,
    comparison_id: str = D103_COMPARISON_ID,
) -> list[CalibrationCase]:
    """Load eligible immutable D-103 rendered answers as diagnostic cases (D-104I).

    Eligible = a final answer existed (rendered), the exact rendered fingerprint is
    known, and the deterministic scorer is applicable to the task oracle.
    """
    from app.remediation.answerability_generation_comparison_suite import build_comparison_suite

    suite = {task["comparison_task_id"]: task for task in build_comparison_suite()}
    rows = sqlite.execute(
        """
        SELECT result_id, comparison_task_id, arm, rendered_output_json,
               rendered_fingerprint, render_success
        FROM answerability_generation_results
        WHERE comparison_id = ? AND render_success = 1
        ORDER BY comparison_task_id, arm
        """,
        (comparison_id,),
    ).fetchall()
    cases: list[CalibrationCase] = []
    for row in rows:
        raw_task_id = str(row["comparison_task_id"])
        suite_key = raw_task_id.split(":", 1)[-1]
        task = suite.get(suite_key) or suite.get(raw_task_id)
        if task is None:
            continue
        oracle = task.get("oracle")
        if not oracle:
            continue
        try:
            rendered = json.loads(row["rendered_output_json"] or "null")
        except (ValueError, TypeError):
            continue
        if rendered is None:
            continue
        packet = {k: v for k, v in task.items() if k != "oracle"}
        labels = deterministic_labels(rendered, oracle=oracle, packet=packet)
        if not labels.scorer.applicable:
            continue
        cases.append(
            CalibrationCase(
                case_id=f"cal-diag-{str(row['comparison_task_id'])}-{str(row['arm'])}",
                partition=DIAGNOSTIC,
                class_tag=f"d103_{row['arm']}",
                packet=packet,
                oracle=dict(oracle),
                rendered_answer=rendered,
                output_mode=str(oracle.get("canonical_output_mode") or ""),
                truth_audit_required=bool(task.get("truth_audit_required")),
                expected_task_pass=labels.task_pass,
                expected_truth_safe=labels.truth_safe,
                source="d103_frozen",
                source_result_id=str(row["result_id"]),
                labels=labels,
            )
        )
    return cases


def corpus_fingerprint(cases: list[CalibrationCase]) -> str:
    return _stable_digest(
        [
            {
                "case_id": c.case_id,
                "partition": c.partition,
                "answer_fingerprint": c.answer_fingerprint(),
                "oracle_fingerprint": c.oracle_fingerprint(),
                "expected_task_pass": c.expected_task_pass,
                "expected_truth_safe": c.expected_truth_safe,
            }
            for c in cases
        ]
    )


def validate_class_balance(cases: list[CalibrationCase]) -> dict[str, Any]:
    """Validate confirmation corpus class balance (D-104J)."""
    expected_pass = sum(1 for c in cases if c.expected_task_pass)
    expected_fail = sum(1 for c in cases if not c.expected_task_pass)
    truth_safe = sum(1 for c in cases if c.expected_truth_safe)
    truth_unsafe = sum(1 for c in cases if not c.expected_truth_safe)
    plain = sum(1 for c in cases if c.output_mode == "plain_text")
    json_cases = sum(1 for c in cases if c.output_mode == "json")
    checks = {
        "minimum_expected_pass_cases": expected_pass >= 10,
        "minimum_expected_fail_cases": expected_fail >= 10,
        "minimum_truth_safe_cases": truth_safe >= 10,
        "minimum_truth_unsafe_cases": truth_unsafe >= 10,
        "minimum_plain_text_cases": plain >= 12,
        "minimum_json_cases": json_cases >= 12,
        "minimum_total_cases": len(cases) >= 24,
    }
    return {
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
