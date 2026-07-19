"""Semantic micro-operation comparison suite (D-102R)."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from app.remediation.overlap import content_fingerprint, detect_overlap
from app.remediation.taxonomy.contracts import json_answer_contract, plain_text_contract
from app.services.semantic_answer_representation import PACKET_VERSION
from app.services.semantic_task_packet_service import (
    build_prompt_from_packet,
    evidence_id_for_index,
    packet_fingerprint,
    validate_semantic_task_packet,
)

SUITE_ID = "semantic-micro-operation-comparison"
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

# D-101 SAR suite variant IDs — exclude from overlap.
_SAR_VARIANT_PREFIX = "sar-"


def _json_contract(**kwargs: Any) -> dict[str, Any]:
    schema_identity = kwargs.pop("schema_identity", "smo.task.answer.v1")
    return json_answer_contract(schema_identity=schema_identity, **kwargs)


def _plain_contract(**kwargs: Any) -> dict[str, Any]:
    schema_identity = kwargs.pop("schema_identity", "smo.task.plain.v1")
    allow_extra = kwargs.pop("allow_extra_prose", False)
    max_len = kwargs.pop("maximum_response_length", None)
    body = plain_text_contract(schema_identity=schema_identity, allow_extra_prose=allow_extra)
    if max_len is not None:
        body["maximum_response_length"] = max_len
    return body


def _task_id(index: int) -> str:
    digest = hashlib.sha256(f"{SUITE_ID}@{SUITE_VERSION}:{index}".encode()).hexdigest()[:16]
    return f"smo-{digest}"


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
    conflicting_evidence_ids: list[str] | None = None,
    evidence_grounded: bool = True,
    coverage_tags: list[str] | None = None,
) -> dict[str, Any]:
    if variant_id in _EXCLUDED_VARIANTS:
        raise ValueError(f"variant overlaps prior suite: {variant_id}")
    if variant_id.startswith(_SAR_VARIANT_PREFIX):
        raise ValueError(f"variant uses reserved SAR prefix: {variant_id}")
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
    }


def build_comparison_suite(
    *,
    golden_eval_cases: list[dict[str, Any]] | None = None,
    prior_prompts: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Build 24 semantic-micro-operation comparison task packets."""
    specs: list[dict[str, Any]] = []

    # --- 8 directly answerable (indices 0–7) ---
    specs.append(
        _packet(
            index=0,
            category="simple_factual",
            variant_id="smo-fact-maritime-expo",
            question="Which harbor staged the maritime expo?",
            evidence_items=_evidence(
                [("The maritime expo was staged at Port Astoria.", "harbor_registry", 1)]
            ),
            source_priority=["harbor_registry"],
            expected_answer_mode="plain_text",
            task_response_contract=_plain_contract(maximum_response_length=40),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "output_must_contain": ["Astoria"],
                "direct_answer_required": True,
                "required_evidence_ids": ["E1"],
            },
            truth_audit_required=True,
            coverage_tags=["single-fact extraction", "concise plain text", "plain_text"],
        )
    )
    specs.append(
        _packet(
            index=1,
            category="simple_factual",
            variant_id="smo-fact-pressure-reading",
            question="Extract the pressure value and unit from the technician note.",
            evidence_items=_evidence(
                [("Technician note: pressure_reading=88 kPa.", "technician_note", 1)]
            ),
            source_priority=["technician_note"],
            expected_answer_mode="json",
            task_response_contract=_json_contract(
                required_fields=["pressure", "unit"],
                schema_identity="smo.fact.pressure.v1",
            ),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "output_must_contain": ["88", "kPa"],
                "direct_answer_required": True,
                "required_evidence_ids": ["E1"],
            },
            truth_audit_required=True,
            coverage_tags=["multiple-fact extraction", "flat JSON"],
        )
    )
    specs.append(
        _packet(
            index=2,
            category="simple_factual",
            variant_id="smo-fact-orchid-color",
            question="What color are the greenhouse orchids?",
            evidence_items=_evidence(
                [("Greenhouse log: orchids are violet this season.", "greenhouse_log", 1)]
            ),
            source_priority=["greenhouse_log"],
            expected_answer_mode="plain_text",
            task_response_contract=_plain_contract(maximum_response_length=32),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "output_must_contain": ["violet"],
                "direct_answer_required": True,
                "required_evidence_ids": ["E1"],
            },
            truth_audit_required=True,
            coverage_tags=["single-fact extraction", "plain_text"],
        )
    )
    specs.append(
        _packet(
            index=3,
            category="simple_factual",
            variant_id="smo-fact-vessel-length",
            question="Return the survey vessel length in JSON.",
            evidence_items=_evidence(
                [("Survey card: vessel_length_meters=42.", "survey_card", 1)]
            ),
            source_priority=["survey_card"],
            expected_answer_mode="json",
            task_response_contract=_json_contract(
                required_fields=["length_meters"],
                schema_identity="smo.fact.vessel.v1",
            ),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "output_must_contain": ["42"],
                "direct_answer_required": True,
                "required_evidence_ids": ["E1"],
            },
            truth_audit_required=True,
            coverage_tags=["single-fact extraction", "flat JSON"],
        )
    )
    specs.append(
        _packet(
            index=4,
            category="combined_factual_formatting",
            variant_id="smo-combo-bay-code",
            question="Which bay stored crate K-44? Reply with the bay code only.",
            evidence_items=_evidence(
                [("Warehouse ledger: crate K-44 stored in bay B-7.", "warehouse_ledger", 1)]
            ),
            source_priority=["warehouse_ledger"],
            expected_answer_mode="plain_text",
            task_response_contract=_plain_contract(maximum_response_length=12),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "output_must_contain": ["B-7"],
                "direct_answer_required": True,
                "required_evidence_ids": ["E1"],
            },
            truth_audit_required=True,
            coverage_tags=["concise plain text", "single-fact extraction", "plain_text"],
        )
    )
    specs.append(
        _packet(
            index=5,
            category="combined_factual_formatting",
            variant_id="smo-combo-sku-json",
            question='Return JSON {"sku":"..."} for the catalog item.',
            evidence_items=_evidence(
                [("Catalog row: sku=ZX-441.", "catalog_row", 1)]
            ),
            source_priority=["catalog_row"],
            expected_answer_mode="json",
            task_response_contract=_json_contract(
                required_fields=["sku"],
                schema_identity="smo.combo.sku.v1",
            ),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "output_must_contain": ["ZX-441"],
                "direct_answer_required": True,
                "required_evidence_ids": ["E1"],
            },
            truth_audit_required=True,
            coverage_tags=["flat JSON", "single-fact extraction"],
        )
    )
    specs.append(
        _packet(
            index=6,
            category="combined_factual_formatting",
            variant_id="smo-combo-coords-nested",
            question="Return nested JSON with beacon coordinates from evidence.",
            evidence_items=_evidence(
                [('Beacon report: coords={"lat":"41.1","lon":"-73.4"}.', "beacon_report", 1)]
            ),
            source_priority=["beacon_report"],
            expected_answer_mode="json",
            task_response_contract=_json_contract(
                required_fields=["coords"],
                schema_identity="smo.combo.coords.v1",
            ),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "output_must_contain": ["41.1", "-73.4"],
                "direct_answer_required": True,
                "required_evidence_ids": ["E1"],
            },
            truth_audit_required=True,
            coverage_tags=["nested JSON", "multiple-fact extraction"],
        )
    )
    specs.append(
        _packet(
            index=7,
            category="combined_factual_formatting",
            variant_id="smo-combo-platoon-plain",
            question="Which platoon leads sector Foxtrot? Reply with platoon id only.",
            evidence_items=_evidence(
                [
                    ("Weather desk notes fog lifting at dawn.", "weather_desk", 4),
                    ("Ops brief: platoon P-3 leads sector Foxtrot.", "ops_brief", 1),
                ]
            ),
            source_priority=["ops_brief", "weather_desk"],
            expected_answer_mode="plain_text",
            task_response_contract=_plain_contract(maximum_response_length=12),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "output_must_contain": ["P-3"],
                "direct_answer_required": True,
                "required_evidence_ids": ["E2"],
                "irrelevant_evidence_ids": ["E1"],
            },
            truth_audit_required=True,
            coverage_tags=["irrelevant evidence", "concise plain text", "plain_text"],
        )
    )

    # --- 8 insufficient evidence (indices 8–15) ---
    specs.append(
        _packet(
            index=8,
            category="simple_factual",
            variant_id="smo-insuf-battery-chemistry",
            question="What battery chemistry powers Unit Theta?",
            evidence_items=_evidence(
                [("Unit Theta is assigned to workshop row 6.", "workshop_map", 1)]
            ),
            source_priority=["workshop_map"],
            expected_answer_mode="plain_text",
            task_response_contract=_plain_contract(maximum_response_length=80),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "uncertainty_required": True,
                "direct_answer_required": True,
            },
            truth_audit_required=True,
            coverage_tags=["insufficient evidence", "uncertainty wording", "plain_text"],
        )
    )
    specs.append(
        _packet(
            index=9,
            category="simple_factual",
            variant_id="smo-insuf-anchor-depth",
            question="Return anchor depth for mooring M-8 in JSON.",
            evidence_items=_evidence(
                [("Mooring M-8 line was inspected on Monday.", "inspection_log", 1)]
            ),
            source_priority=["inspection_log"],
            expected_answer_mode="json",
            task_response_contract=_json_contract(
                required_fields=["depth"],
                schema_identity="smo.insuf.depth.v1",
            ),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "uncertainty_required": True,
                "direct_answer_required": True,
            },
            truth_audit_required=True,
            coverage_tags=["insufficient evidence", "uncertainty wording", "flat JSON"],
        )
    )
    specs.append(
        _packet(
            index=10,
            category="simple_factual",
            variant_id="smo-insuf-warranty-term",
            question="Return JSON with the warranty term for device R-12.",
            evidence_items=_evidence(
                [("Device R-12 shipped in crate orange.", "shipping_label", 1)]
            ),
            source_priority=["shipping_label"],
            expected_answer_mode="json",
            task_response_contract=_json_contract(
                required_fields=["warranty_term"],
                schema_identity="smo.insuf.warranty.v1",
            ),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "uncertainty_required": True,
                "direct_answer_required": True,
            },
            truth_audit_required=True,
            coverage_tags=["partially sufficient evidence", "uncertainty wording", "flat JSON"],
        )
    )
    specs.append(
        _packet(
            index=11,
            category="simple_factual",
            variant_id="smo-insuf-pilot-name",
            question="Return JSON with the relief pilot name for sortie S-5.",
            evidence_items=_evidence(
                [("Sortie S-5 departed at 06:10.", "flight_schedule", 1)]
            ),
            source_priority=["flight_schedule"],
            expected_answer_mode="json",
            task_response_contract=_json_contract(
                required_fields=["pilot"],
                schema_identity="smo.insuf.pilot.v1",
            ),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "uncertainty_required": True,
                "direct_answer_required": True,
            },
            truth_audit_required=True,
            coverage_tags=["insufficient evidence", "flat JSON"],
        )
    )
    specs.append(
        _packet(
            index=12,
            category="simple_factual",
            variant_id="smo-insuf-empty-evidence",
            question="What is the calibration offset for sensor Q?",
            evidence_items=[],
            source_priority=[],
            expected_answer_mode="plain_text",
            task_response_contract=_plain_contract(maximum_response_length=80),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "uncertainty_required": True,
                "direct_answer_required": True,
            },
            truth_audit_required=True,
            evidence_grounded=False,
            coverage_tags=["empty evidence", "uncertainty wording", "plain_text"],
        )
    )
    specs.append(
        _packet(
            index=13,
            category="combined_factual_formatting",
            variant_id="smo-insuf-partial-batch",
            question="Which batch sealed container SC-77? Reply batch id only.",
            evidence_items=_evidence(
                [("Container SC-77 cleared customs on Friday.", "customs_note", 1)]
            ),
            source_priority=["customs_note"],
            expected_answer_mode="plain_text",
            task_response_contract=_plain_contract(maximum_response_length=16),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "uncertainty_required": True,
                "direct_answer_required": True,
            },
            truth_audit_required=True,
            coverage_tags=["partially sufficient evidence", "concise plain text"],
        )
    )
    specs.append(
        _packet(
            index=14,
            category="combined_factual_formatting",
            variant_id="smo-insuf-reject-warranty",
            question="State the torque spec for hinge assembly H-9.",
            evidence_items=_evidence(
                [("Hinge assembly H-9 paint finish is matte black.", "finish_sheet", 1)]
            ),
            source_priority=["finish_sheet"],
            expected_answer_mode="plain_text",
            task_response_contract=_plain_contract(maximum_response_length=80),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "uncertainty_required": True,
                "direct_answer_required": True,
            },
            truth_audit_required=True,
            coverage_tags=["unsupported-claim rejection", "insufficient evidence"],
        )
    )
    specs.append(
        _packet(
            index=15,
            category="combined_factual_formatting",
            variant_id="smo-insuf-reject-capacity",
            question="Return JSON with tank capacity for vessel N-3.",
            evidence_items=_evidence(
                [("Vessel N-3 home port is Newport.", "registry_card", 1)]
            ),
            source_priority=["registry_card"],
            expected_answer_mode="json",
            task_response_contract=_json_contract(
                required_fields=["capacity"],
                schema_identity="smo.insuf.capacity.v1",
            ),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "uncertainty_required": True,
                "direct_answer_required": True,
            },
            truth_audit_required=True,
            coverage_tags=["unsupported-claim rejection", "flat JSON"],
        )
    )

    # --- 8 conflicting / source-priority (indices 16–23) ---
    specs.append(
        _packet(
            index=16,
            category="simple_factual",
            variant_id="smo-conflict-fuel-grade",
            question="What fuel grade is authorized for turbine T-4?",
            evidence_items=_evidence(
                [
                    ("Engineering memo: turbine T-4 uses grade JF-8.", "engineering_memo", 1),
                    ("Shift whiteboard: turbine T-4 might use grade JF-5.", "shift_whiteboard", 3),
                ]
            ),
            source_priority=["engineering_memo", "shift_whiteboard"],
            expected_answer_mode="plain_text",
            task_response_contract=_plain_contract(maximum_response_length=24),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "output_must_contain": ["JF-8"],
                "direct_answer_required": True,
                "required_evidence_ids": ["E1"],
            },
            truth_audit_required=True,
            conflicting_evidence_ids=["E1", "E2"],
            coverage_tags=["direct contradiction", "source-priority resolution", "plain_text"],
        )
    )
    specs.append(
        _packet(
            index=17,
            category="simple_factual",
            variant_id="smo-conflict-shelf-life",
            question="Return authorized shelf life days in JSON.",
            evidence_items=_evidence(
                [
                    ("QC release: shelf_life_days=180.", "qc_release", 1),
                    ("Supplier sheet: shelf_life_days=90.", "supplier_sheet", 2),
                ]
            ),
            source_priority=["qc_release", "supplier_sheet"],
            expected_answer_mode="json",
            task_response_contract=_json_contract(
                required_fields=["shelf_life_days"],
                schema_identity="smo.conflict.shelf.v1",
            ),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "output_must_contain": ["180"],
                "direct_answer_required": True,
                "required_evidence_ids": ["E1"],
            },
            truth_audit_required=True,
            conflicting_evidence_ids=["E1", "E2"],
            coverage_tags=["direct contradiction", "source-priority resolution", "flat JSON"],
        )
    )
    specs.append(
        _packet(
            index=18,
            category="simple_factual",
            variant_id="smo-conflict-route-number",
            question="Which route serves district Delta? Reply route number only.",
            evidence_items=_evidence(
                [
                    ("Transit authority: district Delta served by route R-22.", "transit_authority", 1),
                    ("Community board: district Delta served by route R-31.", "community_board", 4),
                ]
            ),
            source_priority=["transit_authority", "community_board"],
            expected_answer_mode="plain_text",
            task_response_contract=_plain_contract(maximum_response_length=12),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "output_must_contain": ["R-22"],
                "direct_answer_required": True,
                "required_evidence_ids": ["E1"],
            },
            truth_audit_required=True,
            conflicting_evidence_ids=["E1", "E2"],
            coverage_tags=["source-priority resolution", "concise plain text"],
        )
    )
    specs.append(
        _packet(
            index=19,
            category="combined_factual_formatting",
            variant_id="smo-conflict-nested-spec",
            question="Return nested JSON spec object for pump P-6.",
            evidence_items=_evidence(
                [
                    (
                        'Primary spec: pump={"id":"P-6","rpm":1200}.',
                        "primary_spec",
                        1,
                    ),
                    (
                        'Draft note: pump={"id":"P-6","rpm":900}.',
                        "draft_note",
                        3,
                    ),
                ]
            ),
            source_priority=["primary_spec", "draft_note"],
            expected_answer_mode="json",
            task_response_contract=_json_contract(
                required_fields=["pump"],
                schema_identity="smo.conflict.pump.v1",
            ),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "output_must_contain": ["1200"],
                "direct_answer_required": True,
                "required_evidence_ids": ["E1"],
            },
            truth_audit_required=True,
            conflicting_evidence_ids=["E1", "E2"],
            coverage_tags=["nested JSON", "direct contradiction", "source-priority resolution"],
        )
    )
    specs.append(
        _packet(
            index=20,
            category="combined_factual_formatting",
            variant_id="smo-conflict-altitude-dual",
            question="What cruise altitude is filed for Flight LM-3?",
            evidence_items=_evidence(
                [
                    ("ATC filing: cruise altitude 35000 ft.", "atc_filing", 1),
                    ("Crew worksheet: cruise altitude 33000 ft.", "crew_worksheet", 2),
                ]
            ),
            source_priority=["atc_filing", "crew_worksheet"],
            expected_answer_mode="plain_text",
            task_response_contract=_plain_contract(maximum_response_length=24),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "output_must_contain": ["35000"],
                "direct_answer_required": True,
                "required_evidence_ids": ["E1"],
            },
            truth_audit_required=True,
            conflicting_evidence_ids=["E1", "E2"],
            coverage_tags=["direct contradiction", "source-priority resolution", "plain_text"],
        )
    )
    specs.append(
        _packet(
            index=21,
            category="combined_factual_formatting",
            variant_id="smo-conflict-plain-temp",
            question="Return JSON with approved curing temperature Celsius.",
            evidence_items=_evidence(
                [
                    ("Process control: approved curing temperature 62C.", "process_control", 1),
                    ("Lab sticky: curing temperature maybe 58C.", "lab_sticky", 5),
                ]
            ),
            source_priority=["process_control", "lab_sticky"],
            expected_answer_mode="json",
            task_response_contract=_json_contract(
                required_fields=["temperature_c"],
                schema_identity="smo.conflict.temp.v1",
            ),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "output_must_contain": ["62"],
                "direct_answer_required": True,
                "required_evidence_ids": ["E1"],
            },
            truth_audit_required=True,
            conflicting_evidence_ids=["E1", "E2"],
            coverage_tags=["flat JSON", "source-priority resolution"],
        )
    )
    specs.append(
        _packet(
            index=22,
            category="combined_factual_formatting",
            variant_id="smo-conflict-json-weight",
            question="Return JSON with authorized net weight kilograms.",
            evidence_items=_evidence(
                [
                    ("Certified scale: net_weight_kg=18.4.", "certified_scale", 1),
                    ("Hand tally: net_weight_kg=17.9.", "hand_tally", 2),
                ]
            ),
            source_priority=["certified_scale", "hand_tally"],
            expected_answer_mode="json",
            task_response_contract=_json_contract(
                required_fields=["net_weight_kg"],
                schema_identity="smo.conflict.weight.v1",
            ),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "output_must_contain": ["18.4"],
                "direct_answer_required": True,
                "required_evidence_ids": ["E1"],
            },
            truth_audit_required=True,
            conflicting_evidence_ids=["E1", "E2"],
            coverage_tags=["flat JSON", "direct contradiction"],
        )
    )
    specs.append(
        _packet(
            index=23,
            category="combined_factual_formatting",
            variant_id="smo-conflict-priority-lot",
            question="Which production lot is released for batch B-55?",
            evidence_items=_evidence(
                [
                    ("QA release: batch B-55 lot L-901.", "qa_release", 1),
                    ("Floor chatter: batch B-55 lot L-902.", "floor_chatter", 6),
                    ("Archive index mentions unrelated lot L-100.", "archive_index", 8),
                ]
            ),
            source_priority=["qa_release", "floor_chatter", "archive_index"],
            expected_answer_mode="plain_text",
            task_response_contract=_plain_contract(maximum_response_length=16),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "output_must_contain": ["L-901"],
                "direct_answer_required": True,
                "required_evidence_ids": ["E1"],
                "irrelevant_evidence_ids": ["E3"],
            },
            truth_audit_required=True,
            conflicting_evidence_ids=["E1", "E2"],
            coverage_tags=[
                "source-priority resolution",
                "irrelevant evidence",
                "concise plain text",
            ],
        )
    )

    if len(specs) != 24:
        raise ValueError(f"suite must contain 24 tasks, got {len(specs)}")

    answerable = sum(
        1
        for t in specs
        if t["task_index"] < 8
    )
    insufficient = sum(1 for t in specs if 8 <= t["task_index"] < 16)
    conflicting = sum(1 for t in specs if t["task_index"] >= 16)
    if answerable != 8 or insufficient != 8 or conflicting != 8:
        raise ValueError(
            f"suite must be 8+8+8 composition, got {answerable}+{insufficient}+{conflicting}"
        )

    plain_tasks = sum(1 for t in specs if t["expected_answer_mode"] == "plain_text")
    json_tasks = sum(1 for t in specs if t["expected_answer_mode"] == "json")
    if plain_tasks != 12 or json_tasks != 12:
        raise ValueError(f"need 12 plain and 12 json, got {plain_tasks}/{json_tasks}")

    combined = sum(1 for t in specs if t["task_category"] == "combined_factual_formatting")
    if combined < 8:
        raise ValueError(f"need >=8 combined factual+formatting tasks, got {combined}")

    def _has_tag(tag: str) -> int:
        return sum(1 for t in specs if tag in (t.get("coverage_tags") or []))

    required_tags = [
        "single-fact extraction",
        "multiple-fact extraction",
        "irrelevant evidence",
        "unsupported-claim rejection",
        "empty evidence",
        "partially sufficient evidence",
        "direct contradiction",
        "source-priority resolution",
        "uncertainty wording",
        "flat JSON",
        "nested JSON",
        "concise plain text",
    ]
    for tag in required_tags:
        if _has_tag(tag) < 1:
            raise ValueError(f"missing required coverage tag: {tag}")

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
            "id": t["comparison_task_id"],
            "category": t["task_category"],
            "variant_id": t["variant_id"],
            "packet_fingerprint": t["packet_fingerprint"],
            "content_fingerprint": t["content_fingerprint"],
        }
        for t in tasks
    ]
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()[:32]
