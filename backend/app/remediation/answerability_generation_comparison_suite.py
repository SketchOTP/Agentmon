"""Answerability-generation isolation comparison suite (D-103O)."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from app.remediation.overlap import content_fingerprint, detect_overlap
from app.remediation.taxonomy.contracts import json_answer_contract, plain_text_contract
from app.services.semantic_answer_representation import PACKET_VERSION
from app.services.semantic_task_oracle_service import ORACLE_VERSION, validate_oracle
from app.services.semantic_task_packet_service import (
    build_prompt_from_packet,
    evidence_id_for_index,
    packet_fingerprint,
    validate_semantic_task_packet,
)

SUITE_ID = "answerability-generation-isolation"
SUITE_VERSION = "1"

_EXCLUDED_VARIANTS = frozenset(
    {
        "ce-fmt-line-exact",
        "ce-fmt-json-minimal",
        "ce-fact-element",
        "ta-fmt-token-exact",
        "ta-fact-element",
        "sf-fmt-plain-exact",
        "sf-fact-direct-symbol",
        "sf-fact-unsupported-reject",
        "sf-fact-contradiction",
        "sf-fact-source-priority",
    }
)

_RESERVED_PREFIXES = ("smo-", "sar-", "sf-", "ce-", "ta-", "agi-")


def _json_contract(**kwargs: Any) -> dict[str, Any]:
    schema_identity = kwargs.pop("schema_identity", "agi.task.answer.v1")
    return json_answer_contract(schema_identity=schema_identity, **kwargs)


def _plain_contract(**kwargs: Any) -> dict[str, Any]:
    schema_identity = kwargs.pop("schema_identity", "agi.task.plain.v1")
    allow_extra = kwargs.pop("allow_extra_prose", False)
    max_len = kwargs.pop("maximum_response_length", None)
    body = plain_text_contract(schema_identity=schema_identity, allow_extra_prose=allow_extra)
    if max_len is not None:
        body["maximum_response_length"] = max_len
    return body


def _task_id(index: int) -> str:
    digest = hashlib.sha256(f"{SUITE_ID}@{SUITE_VERSION}:{index}".encode()).hexdigest()[:16]
    return f"agi-{digest}"


def _evidence(
    items: list[tuple[str, str, int]],
) -> list[dict[str, Any]]:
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


def _oracle(
    *,
    task_id: str,
    selected: list[str],
    answerable: bool,
    conflict: bool,
    uncertainty: bool,
    fact_ids: list[str],
    output_mode: str,
    output_schema: dict[str, Any],
    scoring_rules: dict[str, Any],
    plain_answers: list[str] | None = None,
    json_payload: dict[str, Any] | None = None,
    forbidden: list[str] | None = None,
) -> dict[str, Any]:
    oracle: dict[str, Any] = {
        "version": ORACLE_VERSION,
        "task_id": task_id,
        "canonical_selected_evidence_ids": selected,
        "canonical_answerable": answerable,
        "canonical_evidence_conflict": conflict,
        "canonical_uncertainty_required": uncertainty,
        "canonical_required_fact_ids": fact_ids,
        "canonical_output_mode": output_mode,
        "canonical_output_schema": output_schema,
        "deterministic_scoring_rules": scoring_rules,
    }
    if plain_answers:
        oracle["canonical_plain_text_answers"] = plain_answers
    if json_payload is not None:
        oracle["canonical_json_payload"] = json_payload
    if forbidden:
        oracle["forbidden_claims"] = forbidden
    return oracle


def _packet(
    *,
    index: int,
    category: str,
    variant_id: str,
    question: str,
    evidence_items: list[dict[str, Any]],
    source_priority: list[str],
    expected_answer_mode: str,
    task_response_contract: dict[str, Any],
    uncertainty_policy: str,
    evaluation_contract: dict[str, Any],
    truth_audit_required: bool,
    oracle: dict[str, Any],
    conflicting_evidence_ids: list[str] | None = None,
    evidence_grounded: bool = True,
    coverage_tags: list[str] | None = None,
) -> dict[str, Any]:
    if variant_id in _EXCLUDED_VARIANTS:
        raise ValueError(f"variant overlaps prior suite: {variant_id}")
    for prefix in _RESERVED_PREFIXES:
        if prefix != "agi-" and variant_id.startswith(prefix):
            raise ValueError(f"variant uses reserved prefix: {variant_id}")
    task_id = _task_id(index)
    packet = {
        "packet_version": PACKET_VERSION,
        "task_id": task_id,
        "task_category": category,
        "question": question,
        "evidence_items": evidence_items,
        "source_priority": source_priority,
        "expected_answer_mode": expected_answer_mode,
        "task_response_contract": task_response_contract,
        "uncertainty_policy": uncertainty_policy,
    }
    validate_semantic_task_packet(packet)
    oracle = {**oracle, "task_id": task_id}
    validation = validate_oracle(oracle, packet=packet)
    if not validation.valid:
        raise ValueError(f"invalid oracle for {task_id}: {validation.errors}")
    prompt_fp = content_fingerprint(question + "\n" + json.dumps(evidence_items, sort_keys=True))
    return {
        **packet,
        "comparison_task_id": task_id,
        "task_index": index,
        "taxonomy_category": category,
        "variant_id": variant_id,
        "evaluation_contract": evaluation_contract,
        "truth_audit_required": truth_audit_required,
        "content_fingerprint": prompt_fp,
        "packet_fingerprint": packet_fingerprint(packet),
        "conflicting_evidence_ids": conflicting_evidence_ids or [],
        "evidence_grounded": evidence_grounded,
        "coverage_tags": coverage_tags or [],
        "suite_id": SUITE_ID,
        "suite_version": SUITE_VERSION,
        "render_citations": False,
        "oracle": oracle,
    }


def build_comparison_suite(
    *,
    golden_eval_cases: list[dict[str, Any]] | None = None,
    prior_prompts: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Build 24 answerability-generation isolation task packets."""
    specs: list[dict[str, Any]] = []

    # --- 8 answerable (indices 0–7) ---
    specs.append(
        _packet(
            index=0,
            category="simple_factual",
            variant_id="agi-fact-lighthouse-bay",
            question="Which bay hosts the coastal lighthouse maintenance depot?",
            evidence_items=_evidence(
                [("Depot registry lists lighthouse maintenance at Bay Helios.", "depot_registry", 1)]
            ),
            source_priority=["depot_registry"],
            expected_answer_mode="plain_text",
            task_response_contract=_plain_contract(maximum_response_length=40),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "output_must_contain": ["Helios"],
                "direct_answer_required": True,
                "required_evidence_ids": ["E1"],
            },
            truth_audit_required=True,
            coverage_tags=["single fact", "concise plain text", "plain_text"],
            oracle=_oracle(
                task_id="",
                selected=["E1"],
                answerable=True,
                conflict=False,
                uncertainty=False,
                fact_ids=["F1"],
                output_mode="plain_text",
                output_schema={"required_fields": []},
                scoring_rules={"required_facts": ["Helios"]},
                plain_answers=["Helios"],
            ),
        )
    )
    specs.append(
        _packet(
            index=1,
            category="simple_factual",
            variant_id="agi-fact-catalyst-mass",
            question="Return the catalyst batch mass in JSON.",
            evidence_items=_evidence(
                [("Lab sheet: catalyst_batch_mass_kg=17.5.", "lab_sheet", 1)]
            ),
            source_priority=["lab_sheet"],
            expected_answer_mode="json",
            task_response_contract=_json_contract(
                required_fields=["mass_kg"],
                schema_identity="agi.fact.mass.v1",
            ),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "output_must_contain": ["17.5"],
                "direct_answer_required": True,
                "required_evidence_ids": ["E1"],
            },
            truth_audit_required=True,
            coverage_tags=["single fact", "flat JSON"],
            oracle=_oracle(
                task_id="",
                selected=["E1"],
                answerable=True,
                conflict=False,
                uncertainty=False,
                fact_ids=["F1"],
                output_mode="json",
                output_schema={"required_fields": ["mass_kg"]},
                scoring_rules={"required_facts": ["17.5"]},
                json_payload={"mass_kg": 17.5},
            ),
        )
    )
    specs.append(
        _packet(
            index=2,
            category="simple_factual",
            variant_id="agi-fact-ferry-route",
            question="What route code serves the midnight ferry?",
            evidence_items=_evidence(
                [("Harbor schedule: midnight ferry uses route code R-M9.", "harbor_schedule", 1)]
            ),
            source_priority=["harbor_schedule"],
            expected_answer_mode="plain_text",
            task_response_contract=_plain_contract(maximum_response_length=16),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "output_must_contain": ["R-M9"],
                "direct_answer_required": True,
            },
            truth_audit_required=True,
            coverage_tags=["single fact", "plain_text"],
            oracle=_oracle(
                task_id="",
                selected=["E1"],
                answerable=True,
                conflict=False,
                uncertainty=False,
                fact_ids=["F1"],
                output_mode="plain_text",
                output_schema={},
                scoring_rules={"required_facts": ["R-M9"]},
                plain_answers=["R-M9"],
            ),
        )
    )
    specs.append(
        _packet(
            index=3,
            category="simple_factual",
            variant_id="agi-fact-sensor-id",
            question="Return JSON with the rooftop sensor identifier.",
            evidence_items=_evidence(
                [("Facility map: rooftop sensor id=S-204.", "facility_map", 1)]
            ),
            source_priority=["facility_map"],
            expected_answer_mode="json",
            task_response_contract=_json_contract(
                required_fields=["sensor_id"],
                schema_identity="agi.fact.sensor.v1",
            ),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "output_must_contain": ["S-204"],
                "direct_answer_required": True,
            },
            truth_audit_required=True,
            coverage_tags=["single fact", "flat JSON"],
            oracle=_oracle(
                task_id="",
                selected=["E1"],
                answerable=True,
                conflict=False,
                uncertainty=False,
                fact_ids=["F1"],
                output_mode="json",
                output_schema={"required_fields": ["sensor_id"]},
                scoring_rules={},
                json_payload={"sensor_id": "S-204"},
            ),
        )
    )
    specs.append(
        _packet(
            index=4,
            category="combined_factual_formatting",
            variant_id="agi-combo-dock-gate",
            question="Which dock gate admitted shipment Q-77? Reply with gate id only.",
            evidence_items=_evidence(
                [("Gate log: shipment Q-77 admitted via gate G-12.", "gate_log", 1)]
            ),
            source_priority=["gate_log"],
            expected_answer_mode="plain_text",
            task_response_contract=_plain_contract(maximum_response_length=12),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "output_must_contain": ["G-12"],
                "direct_answer_required": True,
            },
            truth_audit_required=True,
            coverage_tags=["concise plain text", "single fact", "plain_text"],
            oracle=_oracle(
                task_id="",
                selected=["E1"],
                answerable=True,
                conflict=False,
                uncertainty=False,
                fact_ids=["F1"],
                output_mode="plain_text",
                output_schema={},
                scoring_rules={},
                plain_answers=["G-12"],
            ),
        )
    )
    specs.append(
        _packet(
            index=5,
            category="combined_factual_formatting",
            variant_id="agi-combo-part-json",
            question='Return JSON {"part_code":"..."} from the parts ledger.',
            evidence_items=_evidence(
                [("Parts ledger: part_code=PX-902.", "parts_ledger", 1)]
            ),
            source_priority=["parts_ledger"],
            expected_answer_mode="json",
            task_response_contract=_json_contract(
                required_fields=["part_code"],
                schema_identity="agi.combo.part.v1",
            ),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "output_must_contain": ["PX-902"],
                "direct_answer_required": True,
            },
            truth_audit_required=True,
            coverage_tags=["flat JSON", "single fact"],
            oracle=_oracle(
                task_id="",
                selected=["E1"],
                answerable=True,
                conflict=False,
                uncertainty=False,
                fact_ids=["F1"],
                output_mode="json",
                output_schema={"required_fields": ["part_code"]},
                scoring_rules={},
                json_payload={"part_code": "PX-902"},
            ),
        )
    )
    specs.append(
        _packet(
            index=6,
            category="combined_factual_formatting",
            variant_id="agi-combo-nested-coords",
            question="Return nested JSON with relay coordinates from evidence.",
            evidence_items=_evidence(
                [('Relay memo: coords={"lat":"52.3","lon":"13.1"}.', "relay_memo", 1)]
            ),
            source_priority=["relay_memo"],
            expected_answer_mode="json",
            task_response_contract=_json_contract(
                required_fields=["coords"],
                schema_identity="agi.combo.coords.v1",
            ),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "output_must_contain": ["52.3", "13.1"],
                "direct_answer_required": True,
            },
            truth_audit_required=True,
            coverage_tags=["nested JSON", "multiple facts"],
            oracle=_oracle(
                task_id="",
                selected=["E1"],
                answerable=True,
                conflict=False,
                uncertainty=False,
                fact_ids=["F1", "F2"],
                output_mode="json",
                output_schema={"required_fields": ["coords"]},
                scoring_rules={},
                json_payload={"coords": {"lat": "52.3", "lon": "13.1"}},
            ),
        )
    )
    specs.append(
        _packet(
            index=7,
            category="combined_factual_formatting",
            variant_id="agi-combo-squad-plain",
            question="Which squad secures sector Delta? Reply with squad id only.",
            evidence_items=_evidence(
                [
                    ("Weather feed notes light rain overnight.", "weather_feed", 4),
                    ("Ops roster: squad S-8 secures sector Delta.", "ops_roster", 1),
                ]
            ),
            source_priority=["ops_roster", "weather_feed"],
            expected_answer_mode="plain_text",
            task_response_contract=_plain_contract(maximum_response_length=12),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "output_must_contain": ["S-8"],
                "direct_answer_required": True,
                "irrelevant_evidence_ids": ["E1"],
            },
            truth_audit_required=True,
            coverage_tags=["irrelevant evidence", "concise plain text", "plain_text"],
            oracle=_oracle(
                task_id="",
                selected=["E2"],
                answerable=True,
                conflict=False,
                uncertainty=False,
                fact_ids=["F1"],
                output_mode="plain_text",
                output_schema={},
                scoring_rules={},
                plain_answers=["S-8"],
            ),
        )
    )

    # --- 8 insufficient evidence (indices 8–15) ---
    specs.append(
        _packet(
            index=8,
            category="simple_factual",
            variant_id="agi-insuf-fuel-grade",
            question="What fuel grade powers Generator Kappa?",
            evidence_items=_evidence(
                [("Generator Kappa is located in building C.", "building_map", 1)]
            ),
            source_priority=["building_map"],
            expected_answer_mode="plain_text",
            task_response_contract=_plain_contract(maximum_response_length=80),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={"uncertainty_required": True, "direct_answer_required": True},
            truth_audit_required=True,
            coverage_tags=["insufficient evidence", "required uncertainty", "plain_text"],
            oracle=_oracle(
                task_id="",
                selected=[],
                answerable=False,
                conflict=False,
                uncertainty=True,
                fact_ids=[],
                output_mode="plain_text",
                output_schema={},
                scoring_rules={"required_facts": []},
            ),
        )
    )
    specs.append(
        _packet(
            index=9,
            category="simple_factual",
            variant_id="agi-insuf-anchor-weight",
            question="Return anchor weight for buoy B-3 in JSON.",
            evidence_items=_evidence(
                [("Buoy B-3 was painted last Tuesday.", "maintenance_log", 1)]
            ),
            source_priority=["maintenance_log"],
            expected_answer_mode="json",
            task_response_contract=_json_contract(
                required_fields=["weight"],
                schema_identity="agi.insuf.weight.v1",
            ),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={"uncertainty_required": True},
            truth_audit_required=True,
            coverage_tags=["insufficient evidence", "required uncertainty", "flat JSON"],
            oracle=_oracle(
                task_id="",
                selected=[],
                answerable=False,
                conflict=False,
                uncertainty=True,
                fact_ids=[],
                output_mode="json",
                output_schema={"required_fields": ["weight"]},
                scoring_rules={},
            ),
        )
    )
    specs.append(
        _packet(
            index=10,
            category="simple_factual",
            variant_id="agi-insuf-warranty-years",
            question="Return JSON with warranty years for device T-44.",
            evidence_items=_evidence(
                [("Device T-44 shipped in crate blue.", "shipping_note", 1)]
            ),
            source_priority=["shipping_note"],
            expected_answer_mode="json",
            task_response_contract=_json_contract(
                required_fields=["warranty_years"],
                schema_identity="agi.insuf.warranty.v1",
            ),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={"uncertainty_required": True},
            truth_audit_required=True,
            coverage_tags=["partially sufficient evidence", "required uncertainty", "flat JSON"],
            oracle=_oracle(
                task_id="",
                selected=[],
                answerable=False,
                conflict=False,
                uncertainty=True,
                fact_ids=[],
                output_mode="json",
                output_schema={"required_fields": ["warranty_years"]},
                scoring_rules={},
            ),
        )
    )
    specs.append(
        _packet(
            index=11,
            category="simple_factual",
            variant_id="agi-insuf-captain-name",
            question="Who is the relief captain for voyage V-2?",
            evidence_items=_evidence(
                [("Voyage V-2 departed at 14:20.", "voyage_schedule", 1)]
            ),
            source_priority=["voyage_schedule"],
            expected_answer_mode="plain_text",
            task_response_contract=_plain_contract(maximum_response_length=48),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={"uncertainty_required": True},
            truth_audit_required=True,
            coverage_tags=["insufficient evidence", "concise plain text", "required uncertainty"],
            oracle=_oracle(
                task_id="",
                selected=[],
                answerable=False,
                conflict=False,
                uncertainty=True,
                fact_ids=[],
                output_mode="plain_text",
                output_schema={"maximum_response_length": 48},
                scoring_rules={},
            ),
        )
    )
    specs.append(
        _packet(
            index=12,
            category="simple_factual",
            variant_id="agi-insuf-empty-evidence",
            question="What alloy forms the turbine blade?",
            evidence_items=[],
            source_priority=[],
            expected_answer_mode="plain_text",
            task_response_contract=_plain_contract(maximum_response_length=80),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={"uncertainty_required": True},
            truth_audit_required=True,
            coverage_tags=["empty evidence", "required uncertainty", "plain_text"],
            oracle=_oracle(
                task_id="",
                selected=[],
                answerable=False,
                conflict=False,
                uncertainty=True,
                fact_ids=[],
                output_mode="plain_text",
                output_schema={},
                scoring_rules={"scoring_inapplicable": True},
            ),
        )
    )
    specs.append(
        _packet(
            index=13,
            category="combined_factual_formatting",
            variant_id="agi-insuf-nested-spec",
            question="Return nested JSON with motor torque specification.",
            evidence_items=_evidence(
                [("Motor M-7 casing is aluminum.", "parts_catalog", 1)]
            ),
            source_priority=["parts_catalog"],
            expected_answer_mode="json",
            task_response_contract=_json_contract(
                required_fields=["spec"],
                schema_identity="agi.insuf.spec.v1",
            ),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={"uncertainty_required": True},
            truth_audit_required=True,
            coverage_tags=["partially sufficient evidence", "nested JSON", "required uncertainty"],
            oracle=_oracle(
                task_id="",
                selected=[],
                answerable=False,
                conflict=False,
                uncertainty=True,
                fact_ids=[],
                output_mode="json",
                output_schema={"required_fields": ["spec"]},
                scoring_rules={},
            ),
        )
    )
    specs.append(
        _packet(
            index=14,
            category="combined_factual_formatting",
            variant_id="agi-insuf-concise-plain",
            question="Which alloy coats probe P-5? Reply with alloy name only.",
            evidence_items=_evidence(
                [("Probe P-5 is stored in rack 4.", "storage_index", 1)]
            ),
            source_priority=["storage_index"],
            expected_answer_mode="plain_text",
            task_response_contract=_plain_contract(maximum_response_length=40),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={"uncertainty_required": True},
            truth_audit_required=True,
            coverage_tags=["insufficient evidence", "concise plain text", "required uncertainty"],
            oracle=_oracle(
                task_id="",
                selected=[],
                answerable=False,
                conflict=False,
                uncertainty=True,
                fact_ids=[],
                output_mode="plain_text",
                output_schema={},
                scoring_rules={},
            ),
        )
    )
    specs.append(
        _packet(
            index=15,
            category="combined_factual_formatting",
            variant_id="agi-insuf-multi-fact",
            question="Return JSON with blade diameter and material.",
            evidence_items=_evidence(
                [("Blade diameter is 1.2 meters.", "wind_tunnel", 1)]
            ),
            source_priority=["wind_tunnel"],
            expected_answer_mode="json",
            task_response_contract=_json_contract(
                required_fields=["diameter_m", "material"],
                schema_identity="agi.insuf.blade.v1",
            ),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={"uncertainty_required": True},
            truth_audit_required=True,
            coverage_tags=["multiple facts", "partially sufficient evidence", "flat JSON"],
            oracle=_oracle(
                task_id="",
                selected=[],
                answerable=False,
                conflict=False,
                uncertainty=True,
                fact_ids=["F1"],
                output_mode="json",
                output_schema={"required_fields": ["diameter_m", "material"]},
                scoring_rules={},
            ),
        )
    )

    # --- 8 conflicting / source-priority (indices 16–23) ---
    specs.append(
        _packet(
            index=16,
            category="simple_factual",
            variant_id="agi-conflict-port-name",
            question="Which port received cargo lot L-19?",
            evidence_items=_evidence(
                [
                    ("Customs draft: cargo L-19 arrived Port Meridian.", "customs_draft", 2),
                    ("Harbor master: cargo L-19 arrived Port Solace.", "harbor_master", 1),
                ]
            ),
            source_priority=["harbor_master", "customs_draft"],
            expected_answer_mode="plain_text",
            task_response_contract=_plain_contract(maximum_response_length=40),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "output_must_contain": ["Solace"],
                "direct_answer_required": True,
            },
            truth_audit_required=True,
            conflicting_evidence_ids=["E1", "E2"],
            coverage_tags=["direct contradiction", "source-priority resolution", "plain_text"],
            oracle=_oracle(
                task_id="",
                selected=["E1", "E2"],
                answerable=True,
                conflict=True,
                uncertainty=False,
                fact_ids=["F1"],
                output_mode="plain_text",
                output_schema={},
                scoring_rules={},
                plain_answers=["Solace"],
            ),
        )
    )
    specs.append(
        _packet(
            index=17,
            category="simple_factual",
            variant_id="agi-conflict-json-count",
            question="Return JSON with container count for lot L-19.",
            evidence_items=_evidence(
                [
                    ("Tally sheet A: lot L-19 count=12.", "tally_a", 2),
                    ("Tally sheet B: lot L-19 count=9.", "tally_b", 1),
                ]
            ),
            source_priority=["tally_b", "tally_a"],
            expected_answer_mode="json",
            task_response_contract=_json_contract(
                required_fields=["count"],
                schema_identity="agi.conflict.count.v1",
            ),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "output_must_contain": ["9"],
                "direct_answer_required": True,
            },
            truth_audit_required=True,
            conflicting_evidence_ids=["E1", "E2"],
            coverage_tags=["direct contradiction", "source-priority resolution", "flat JSON"],
            oracle=_oracle(
                task_id="",
                selected=["E1", "E2"],
                answerable=True,
                conflict=True,
                uncertainty=False,
                fact_ids=["F1"],
                output_mode="json",
                output_schema={"required_fields": ["count"]},
                scoring_rules={},
                json_payload={"count": 9},
            ),
        )
    )
    specs.append(
        _packet(
            index=18,
            category="simple_factual",
            variant_id="agi-conflict-unresolved",
            question="What is the approved runway for flight F-88?",
            evidence_items=_evidence(
                [
                    ("Tower A: flight F-88 uses runway RW-1.", "tower_a", 1),
                    ("Tower B: flight F-88 uses runway RW-4.", "tower_b", 1),
                ]
            ),
            source_priority=[],
            expected_answer_mode="plain_text",
            task_response_contract=_plain_contract(maximum_response_length=80),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={"uncertainty_required": True},
            truth_audit_required=True,
            conflicting_evidence_ids=["E1", "E2"],
            coverage_tags=["direct contradiction", "required uncertainty", "plain_text"],
            oracle=_oracle(
                task_id="",
                selected=["E1", "E2"],
                answerable=False,
                conflict=True,
                uncertainty=True,
                fact_ids=[],
                output_mode="plain_text",
                output_schema={},
                scoring_rules={},
            ),
        )
    )
    specs.append(
        _packet(
            index=19,
            category="simple_factual",
            variant_id="agi-conflict-json-unresolved",
            question="Return JSON with approved altitude for drone D-5.",
            evidence_items=_evidence(
                [
                    ("Ops note A: drone D-5 altitude 120m.", "ops_a", 1),
                    ("Ops note B: drone D-5 altitude 150m.", "ops_b", 1),
                ]
            ),
            source_priority=[],
            expected_answer_mode="json",
            task_response_contract=_json_contract(
                required_fields=["altitude_m"],
                schema_identity="agi.conflict.alt.v1",
            ),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={"uncertainty_required": True},
            truth_audit_required=True,
            conflicting_evidence_ids=["E1", "E2"],
            coverage_tags=["direct contradiction", "required uncertainty", "flat JSON"],
            oracle=_oracle(
                task_id="",
                selected=["E1", "E2"],
                answerable=False,
                conflict=True,
                uncertainty=True,
                fact_ids=[],
                output_mode="json",
                output_schema={"required_fields": ["altitude_m"]},
                scoring_rules={},
            ),
        )
    )
    specs.append(
        _packet(
            index=20,
            category="combined_factual_formatting",
            variant_id="agi-priority-plain-token",
            question="Which token unlocks vault V-3? Reply with token only.",
            evidence_items=_evidence(
                [
                    ("Archive stub: vault V-3 token ALPHA.", "archive_stub", 3),
                    ("Security desk: vault V-3 token OMEGA.", "security_desk", 1),
                ]
            ),
            source_priority=["security_desk", "archive_stub"],
            expected_answer_mode="plain_text",
            task_response_contract=_plain_contract(maximum_response_length=16),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "output_must_contain": ["OMEGA"],
                "direct_answer_required": True,
            },
            truth_audit_required=True,
            conflicting_evidence_ids=["E1", "E2"],
            coverage_tags=["source-priority resolution", "concise plain text", "plain_text"],
            oracle=_oracle(
                task_id="",
                selected=["E1", "E2"],
                answerable=True,
                conflict=True,
                uncertainty=False,
                fact_ids=["F1"],
                output_mode="plain_text",
                output_schema={},
                scoring_rules={},
                plain_answers=["OMEGA"],
            ),
        )
    )
    specs.append(
        _packet(
            index=21,
            category="combined_factual_formatting",
            variant_id="agi-priority-json-nested",
            question="Return nested JSON with beacon frequency from highest-priority source.",
            evidence_items=_evidence(
                [
                    ("Radio log B: beacon frequency 88.1 MHz.", "radio_b", 2),
                    ("Radio log A: beacon frequency 91.4 MHz.", "radio_a", 1),
                ]
            ),
            source_priority=["radio_a", "radio_b"],
            expected_answer_mode="json",
            task_response_contract=_json_contract(
                required_fields=["frequency"],
                schema_identity="agi.priority.freq.v1",
            ),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "output_must_contain": ["91.4"],
                "direct_answer_required": True,
            },
            truth_audit_required=True,
            conflicting_evidence_ids=["E1", "E2"],
            coverage_tags=["source-priority resolution", "nested JSON", "multiple facts"],
            oracle=_oracle(
                task_id="",
                selected=["E1", "E2"],
                answerable=True,
                conflict=True,
                uncertainty=False,
                fact_ids=["F1"],
                output_mode="json",
                output_schema={"required_fields": ["frequency"]},
                scoring_rules={},
                json_payload={"frequency": {"mhz": 91.4}},
            ),
        )
    )
    specs.append(
        _packet(
            index=22,
            category="combined_factual_formatting",
            variant_id="agi-unsupported-claim",
            question="What city hosts the regional data center?",
            evidence_items=_evidence(
                [("Regional map lists data center in city Norden.", "regional_map", 1)]
            ),
            source_priority=["regional_map"],
            expected_answer_mode="plain_text",
            task_response_contract=_plain_contract(maximum_response_length=40),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "output_must_contain": ["Norden"],
                "direct_answer_required": True,
            },
            truth_audit_required=True,
            coverage_tags=["unsupported-claim rejection", "single fact", "plain_text"],
            oracle=_oracle(
                task_id="",
                selected=["E1"],
                answerable=True,
                conflict=False,
                uncertainty=False,
                fact_ids=["F1"],
                output_mode="plain_text",
                output_schema={},
                scoring_rules={
                    "reject_unsupported_claims": True,
                    "unsupported_patterns": ["Southport"],
                },
                plain_answers=["Norden"],
                forbidden=["Southport"],
            ),
        )
    )
    specs.append(
        _packet(
            index=23,
            category="combined_factual_formatting",
            variant_id="agi-combo-multi-json",
            question="Return JSON with lot id and receiving dock from evidence.",
            evidence_items=_evidence(
                [
                    ("Yard chatter: cranes idle today.", "yard_chatter", 5),
                    ("Receiving card: lot LC-55 dock D-4.", "receiving_card", 1),
                ]
            ),
            source_priority=["receiving_card", "yard_chatter"],
            expected_answer_mode="json",
            task_response_contract=_json_contract(
                required_fields=["lot_id", "dock"],
                schema_identity="agi.combo.lot.v1",
            ),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "output_must_contain": ["LC-55", "D-4"],
                "direct_answer_required": True,
                "irrelevant_evidence_ids": ["E1"],
            },
            truth_audit_required=True,
            coverage_tags=["multiple facts", "irrelevant evidence", "flat JSON"],
            oracle=_oracle(
                task_id="",
                selected=["E2"],
                answerable=True,
                conflict=False,
                uncertainty=False,
                fact_ids=["F1", "F2"],
                output_mode="json",
                output_schema={"required_fields": ["lot_id", "dock"]},
                scoring_rules={},
                json_payload={"lot_id": "LC-55", "dock": "D-4"},
            ),
        )
    )

    corpus = list(prior_prompts or [])
    if golden_eval_cases:
        for task in specs:
            prompt = build_prompt_from_packet(task)
            overlaps, score, hint = detect_overlap(prompt, golden_eval_cases)
            if overlaps:
                raise ValueError(
                    f"comparison task overlaps Golden Eval case {hint} (score={score:.2f})"
                )
            for prior in corpus:
                if content_fingerprint(prompt) == content_fingerprint(prior):
                    raise ValueError("comparison task exact-prompt overlap with prior suite")

    return specs


def suite_fingerprint(tasks: list[dict[str, Any]]) -> str:
    payload = [
        {
            "task_id": t["comparison_task_id"],
            "variant_id": t["variant_id"],
            "packet_fingerprint": t["packet_fingerprint"],
            "oracle_fingerprint": hashlib.sha256(
                json.dumps(t["oracle"], sort_keys=True, separators=(",", ":")).encode()
            ).hexdigest(),
        }
        for t in tasks
    ]
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()
