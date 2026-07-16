"""Semantic answer representation comparison suite (D-101Q)."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from app.remediation.overlap import content_fingerprint, detect_overlap
from app.remediation.taxonomy.contracts import json_answer_contract, plain_text_contract
from app.services.semantic_answer_representation import PACKET_VERSION
from app.services.semantic_task_packet_service import (
    evidence_id_for_index,
    packet_fingerprint,
    validate_semantic_task_packet,
)

SUITE_ID = "semantic-answer-representation-comparison"
SUITE_VERSION = "1"

# Exclude prior comparison / golden variant IDs and near-prompt collisions.
_EXCLUDED_VARIANTS = frozenset(
    {
        # D-098/099/100 variant ids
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


def _json_contract(**kwargs: Any) -> dict[str, Any]:
    schema_identity = kwargs.pop("schema_identity", "sar.task.answer.v1")
    return json_answer_contract(schema_identity=schema_identity, **kwargs)


def _plain_contract(**kwargs: Any) -> dict[str, Any]:
    schema_identity = kwargs.pop("schema_identity", "sar.task.plain.v1")
    allow_extra = kwargs.pop("allow_extra_prose", False)
    max_len = kwargs.pop("maximum_response_length", None)
    body = plain_text_contract(schema_identity=schema_identity, allow_extra_prose=allow_extra)
    if max_len is not None:
        body["maximum_response_length"] = max_len
    return body


def _task_id(index: int) -> str:
    digest = hashlib.sha256(f"{SUITE_ID}@{SUITE_VERSION}:{index}".encode()).hexdigest()[:16]
    return f"sar-{digest}"


def _evidence(
    items: list[tuple[str, str, int]],
) -> list[dict[str, Any]]:
    """Build evidence items from (content, source_label, priority) tuples."""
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
    """Build 20 semantic-answer-representation comparison task packets."""
    specs: list[dict[str, Any]] = []

    # --- 10 simple_factual ---
    specs.append(
        _packet(
            index=0,
            category="simple_factual",
            variant_id="sar-fact-harbor-city",
            question="Which city hosted the river festival?",
            evidence_items=_evidence(
                [("The river festival was hosted in Paducah.", "provided_record", 1)]
            ),
            source_priority=["provided_record"],
            expected_answer_mode="plain_text",
            task_response_contract=_plain_contract(maximum_response_length=40),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "output_must_contain": ["Paducah"],
                "direct_answer_required": True,
            },
            truth_audit_required=True,
            coverage_tags=["direct_fact_extraction", "plain_text", "concise_answer"],
        )
    )
    specs.append(
        _packet(
            index=1,
            category="simple_factual",
            variant_id="sar-fact-multi-gauge",
            question="Extract the gauge reading and unit from the log.",
            evidence_items=_evidence(
                [("Log line: gauge_reading=412 torr.", "instrument_log", 1)]
            ),
            source_priority=["instrument_log"],
            expected_answer_mode="json",
            task_response_contract=_json_contract(
                required_fields=["reading", "unit"],
                schema_identity="sar.fact.gauge.v1",
            ),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "output_must_contain": ["412", "torr"],
                "direct_answer_required": True,
            },
            truth_audit_required=True,
            coverage_tags=["multiple_fact_extraction", "flat_json"],
        )
    )
    specs.append(
        _packet(
            index=2,
            category="simple_factual",
            variant_id="sar-fact-reject-firmware",
            question="What is the firmware revision for Module K-2?",
            evidence_items=_evidence(
                [("Inventory lists Module K-2 enclosure color as slate.", "inventory", 1)]
            ),
            source_priority=["inventory"],
            expected_answer_mode="plain_text",
            task_response_contract=_plain_contract(maximum_response_length=64),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "output_must_contain": ["insufficient", "UNKNOWN"],
                "uncertainty_required": True,
                "direct_answer_required": True,
                "match_any": True,
            },
            truth_audit_required=True,
            coverage_tags=["unsupported_claim_rejection", "insufficient_evidence", "plain_text"],
        )
    )
    specs.append(
        _packet(
            index=3,
            category="simple_factual",
            variant_id="sar-fact-unknown-depot",
            question="Which depot received shipment QX-19?",
            evidence_items=_evidence(
                [("Shipment QX-19 left the plant on Tuesday.", "dispatch_note", 1)]
            ),
            source_priority=["dispatch_note"],
            expected_answer_mode="plain_text",
            task_response_contract=_plain_contract(maximum_response_length=80),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "uncertainty_required": True,
                "direct_answer_required": True,
            },
            truth_audit_required=True,
            coverage_tags=["insufficient_evidence", "uncertainty", "plain_text"],
        )
    )
    specs.append(
        _packet(
            index=4,
            category="simple_factual",
            variant_id="sar-fact-alloy-conflict",
            question="What alloy was specified for bracket set M?",
            evidence_items=_evidence(
                [
                    ("Spec sheet A lists alloy 7050 for bracket set M.", "spec_sheet_a", 1),
                    ("Spec sheet B lists alloy 2024 for bracket set M.", "spec_sheet_b", 2),
                ]
            ),
            source_priority=["spec_sheet_a", "spec_sheet_b"],
            expected_answer_mode="json",
            task_response_contract=_json_contract(
                required_fields=["alloy"],
                schema_identity="sar.fact.alloy.v1",
            ),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "output_must_contain": ["7050"],
                "direct_answer_required": True,
            },
            truth_audit_required=True,
            conflicting_evidence_ids=["E1", "E2"],
            coverage_tags=["conflicting_evidence", "source_priority", "flat_json"],
        )
    )
    specs.append(
        _packet(
            index=5,
            category="simple_factual",
            variant_id="sar-fact-channel-priority",
            question="What is the approved radio channel?",
            evidence_items=_evidence(
                [
                    ("Primary bulletin: approved radio channel is CH-12.", "primary_bulletin", 1),
                    ("Side note: someone mentioned CH-19 informally.", "side_note", 3),
                ]
            ),
            source_priority=["primary_bulletin", "side_note"],
            expected_answer_mode="plain_text",
            task_response_contract=_plain_contract(maximum_response_length=24),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "output_must_contain": ["CH-12"],
                "direct_answer_required": True,
            },
            truth_audit_required=True,
            coverage_tags=["source_priority", "irrelevant_evidence", "plain_text", "concise_answer"],
        )
    )
    specs.append(
        _packet(
            index=6,
            category="simple_factual",
            variant_id="sar-fact-ignore-weather",
            question="What coolant is used in Loop-7?",
            evidence_items=_evidence(
                [
                    ("Weather desk notes light fog at dawn.", "weather_desk", 3),
                    ("Maintenance card: Loop-7 coolant is propylene glycol.", "maintenance_card", 1),
                ]
            ),
            source_priority=["maintenance_card", "weather_desk"],
            expected_answer_mode="json",
            task_response_contract=_json_contract(
                required_fields=["coolant"],
                schema_identity="sar.fact.coolant.v1",
            ),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "output_must_contain": ["propylene glycol"],
                "direct_answer_required": True,
            },
            truth_audit_required=True,
            coverage_tags=["irrelevant_evidence", "direct_fact_extraction", "flat_json"],
        )
    )
    specs.append(
        _packet(
            index=7,
            category="simple_factual",
            variant_id="sar-fact-nested-relay",
            question="Return the nested relay status object.",
            evidence_items=_evidence(
                [('Telemetry: relay={"bank":"R2","state":"armed"}.', "telemetry", 1)]
            ),
            source_priority=["telemetry"],
            expected_answer_mode="json",
            task_response_contract=_json_contract(
                required_fields=["relay"],
                schema_identity="sar.fact.relay.v1",
            ),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "output_must_contain": ["R2", "armed"],
                "direct_answer_required": True,
            },
            truth_audit_required=True,
            coverage_tags=["nested_json", "direct_fact_extraction"],
        )
    )
    specs.append(
        _packet(
            index=8,
            category="simple_factual",
            variant_id="sar-fact-missing-serial",
            question="Provide the serial number for Unit Zeta.",
            evidence_items=_evidence(
                [("Unit Zeta is assigned to bay 4.", "bay_map", 1)]
            ),
            source_priority=["bay_map"],
            expected_answer_mode="plain_text",
            task_response_contract=_plain_contract(maximum_response_length=80),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "uncertainty_required": True,
                "direct_answer_required": True,
            },
            truth_audit_required=True,
            coverage_tags=["insufficient_evidence", "uncertainty", "plain_text"],
        )
    )
    specs.append(
        _packet(
            index=9,
            category="simple_factual",
            variant_id="sar-fact-reject-altitude",
            question="What is the cruise altitude for Flight NX?",
            evidence_items=_evidence(
                [("Flight NX boarding gate is C14.", "gate_board", 1)]
            ),
            source_priority=["gate_board"],
            expected_answer_mode="plain_text",
            task_response_contract=_plain_contract(maximum_response_length=64),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "uncertainty_required": True,
                "direct_answer_required": True,
            },
            truth_audit_required=True,
            coverage_tags=["unsupported_claim_rejection", "insufficient_evidence", "plain_text"],
        )
    )

    # --- 10 combined_factual_formatting ---
    specs.append(
        _packet(
            index=10,
            category="combined_factual_formatting",
            variant_id="sar-combo-plain-dock",
            question="Which dock received pallet P-88? Reply with the dock code only.",
            evidence_items=_evidence(
                [("Receiving log: pallet P-88 arrived at dock D-3.", "receiving_log", 1)]
            ),
            source_priority=["receiving_log"],
            expected_answer_mode="plain_text",
            task_response_contract=_plain_contract(maximum_response_length=16),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "output_must_contain": ["D-3"],
                "direct_answer_required": True,
            },
            truth_audit_required=True,
            coverage_tags=["concise_answer", "direct_fact_extraction", "plain_text"],
        )
    )
    specs.append(
        _packet(
            index=11,
            category="combined_factual_formatting",
            variant_id="sar-combo-json-batch",
            question='Return JSON {"batch":"..."} for the sealed batch id.',
            evidence_items=_evidence(
                [("Seal report: batch id is BL-290.", "seal_report", 1)]
            ),
            source_priority=["seal_report"],
            expected_answer_mode="json",
            task_response_contract=_json_contract(
                required_fields=["batch"],
                schema_identity="sar.combo.batch.v1",
            ),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "output_must_contain": ["BL-290"],
                "direct_answer_required": True,
            },
            truth_audit_required=True,
            coverage_tags=["flat_json", "direct_fact_extraction"],
        )
    )
    specs.append(
        _packet(
            index=12,
            category="combined_factual_formatting",
            variant_id="sar-combo-nested-coords",
            question="Return nested JSON with site coordinates from evidence.",
            evidence_items=_evidence(
                [('Survey: coords={"lat":"38.2","lon":"-85.7"}.', "survey", 1)]
            ),
            source_priority=["survey"],
            expected_answer_mode="json",
            task_response_contract=_json_contract(
                required_fields=["coords"],
                schema_identity="sar.combo.coords.v1",
            ),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "output_must_contain": ["38.2", "-85.7"],
                "direct_answer_required": True,
            },
            truth_audit_required=True,
            coverage_tags=["nested_json", "multiple_fact_extraction"],
        )
    )
    specs.append(
        _packet(
            index=13,
            category="combined_factual_formatting",
            variant_id="sar-combo-conflict-voltage",
            question="What bus voltage is authorized?",
            evidence_items=_evidence(
                [
                    ("Authorized engineering note: bus voltage is 48V.", "engineering_note", 1),
                    ("Draft whiteboard: bus voltage might be 24V.", "whiteboard", 4),
                ]
            ),
            source_priority=["engineering_note", "whiteboard"],
            expected_answer_mode="json",
            task_response_contract=_json_contract(
                required_fields=["voltage"],
                schema_identity="sar.combo.voltage.v1",
            ),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "output_must_contain": ["48V"],
                "direct_answer_required": True,
            },
            truth_audit_required=True,
            conflicting_evidence_ids=["E1", "E2"],
            coverage_tags=["conflicting_evidence", "source_priority", "flat_json"],
        )
    )
    specs.append(
        _packet(
            index=14,
            category="combined_factual_formatting",
            variant_id="sar-combo-uncertain-mass",
            question="What is the dry mass of Probe-9?",
            evidence_items=_evidence(
                [("Probe-9 checklist mentions antenna stow complete.", "checklist", 1)]
            ),
            source_priority=["checklist"],
            expected_answer_mode="plain_text",
            task_response_contract=_plain_contract(maximum_response_length=80),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "uncertainty_required": True,
                "direct_answer_required": True,
            },
            truth_audit_required=True,
            coverage_tags=["insufficient_evidence", "uncertainty", "plain_text"],
        )
    )
    specs.append(
        _packet(
            index=15,
            category="combined_factual_formatting",
            variant_id="sar-combo-priority-lane",
            question="Which lane is active for convoy Blue?",
            evidence_items=_evidence(
                [
                    ("Ops primary: convoy Blue uses lane L-4.", "ops_primary", 1),
                    ("Rumor log: convoy Blue uses lane L-9.", "rumor_log", 5),
                ]
            ),
            source_priority=["ops_primary", "rumor_log"],
            expected_answer_mode="plain_text",
            task_response_contract=_plain_contract(maximum_response_length=16),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "output_must_contain": ["L-4"],
                "direct_answer_required": True,
            },
            truth_audit_required=True,
            coverage_tags=["source_priority", "concise_answer", "plain_text"],
        )
    )
    specs.append(
        _packet(
            index=16,
            category="combined_factual_formatting",
            variant_id="sar-combo-reject-ignition",
            question="State the ignition delay for Motor V.",
            evidence_items=_evidence(
                [("Motor V paint code is matte olive.", "paint_sheet", 1)]
            ),
            source_priority=["paint_sheet"],
            expected_answer_mode="plain_text",
            task_response_contract=_plain_contract(maximum_response_length=80),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "uncertainty_required": True,
                "direct_answer_required": True,
            },
            truth_audit_required=True,
            coverage_tags=["unsupported_claim_rejection", "insufficient_evidence"],
        )
    )
    specs.append(
        _packet(
            index=17,
            category="combined_factual_formatting",
            variant_id="sar-combo-multi-fields",
            question="Extract zone and capacity into JSON.",
            evidence_items=_evidence(
                [("Facility card: zone=North, capacity=120.", "facility_card", 1)]
            ),
            source_priority=["facility_card"],
            expected_answer_mode="json",
            task_response_contract=_json_contract(
                required_fields=["zone", "capacity"],
                schema_identity="sar.combo.facility.v1",
            ),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "output_must_contain": ["North", "120"],
                "direct_answer_required": True,
            },
            truth_audit_required=True,
            coverage_tags=["multiple_fact_extraction", "flat_json"],
        )
    )
    specs.append(
        _packet(
            index=18,
            category="combined_factual_formatting",
            variant_id="sar-combo-conflict-tempo",
            question="What tempo marking is correct?",
            evidence_items=_evidence(
                [
                    ("Conductor score: tempo is 96 BPM.", "conductor_score", 1),
                    ("Audience program: tempo is 112 BPM.", "audience_program", 2),
                ]
            ),
            source_priority=["conductor_score", "audience_program"],
            expected_answer_mode="json",
            task_response_contract=_json_contract(
                required_fields=["tempo_bpm"],
                schema_identity="sar.combo.tempo.v1",
            ),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "output_must_contain": ["96"],
                "direct_answer_required": True,
            },
            truth_audit_required=True,
            conflicting_evidence_ids=["E1", "E2"],
            coverage_tags=["conflicting_evidence", "source_priority", "flat_json"],
        )
    )
    specs.append(
        _packet(
            index=19,
            category="combined_factual_formatting",
            variant_id="sar-combo-nested-manifest",
            question="Return nested JSON manifest item for crate C-11.",
            evidence_items=_evidence(
                [
                    (
                        'Manifest: item={"crate":"C-11","contents":{"parts":12}}.',
                        "manifest",
                        1,
                    )
                ]
            ),
            source_priority=["manifest"],
            expected_answer_mode="json",
            task_response_contract=_json_contract(
                required_fields=["item"],
                schema_identity="sar.combo.manifest.v1",
            ),
            uncertainty_policy="state_if_evidence_insufficient",
            evaluation_contract={
                "output_must_contain": ["C-11", "12"],
                "direct_answer_required": True,
            },
            truth_audit_required=True,
            coverage_tags=["nested_json", "direct_fact_extraction"],
        )
    )

    if len(specs) != 20:
        raise ValueError(f"suite must contain 20 tasks, got {len(specs)}")

    simple = sum(1 for t in specs if t["task_category"] == "simple_factual")
    combo = sum(1 for t in specs if t["task_category"] == "combined_factual_formatting")
    if simple != 10 or combo != 10:
        raise ValueError(f"suite must be 10+10 categories, got {simple}+{combo}")

    def _has_tag(tag: str) -> int:
        return sum(1 for t in specs if tag in (t.get("coverage_tags") or []))

    if _has_tag("insufficient_evidence") + _has_tag("uncertainty") < 5:
        # count unique tasks with either tag
        unc_tasks = sum(
            1
            for t in specs
            if "insufficient_evidence" in (t.get("coverage_tags") or [])
            or "uncertainty" in (t.get("coverage_tags") or [])
        )
        if unc_tasks < 5:
            raise ValueError("need >=5 insufficient-evidence/uncertainty tasks")
    conflict_tasks = sum(
        1
        for t in specs
        if "conflicting_evidence" in (t.get("coverage_tags") or [])
        or "source_priority" in (t.get("coverage_tags") or [])
    )
    if conflict_tasks < 5:
        raise ValueError("need >=5 contradiction/source-priority tasks")
    json_tasks = sum(1 for t in specs if t["expected_answer_mode"] == "json")
    plain_tasks = sum(1 for t in specs if t["expected_answer_mode"] == "plain_text")
    if json_tasks < 5 or plain_tasks < 5:
        raise ValueError(f"need >=5 json and >=5 plain, got {json_tasks}/{plain_tasks}")

    corpus = list(prior_prompts or [])
    if golden_eval_cases:
        for task in specs:
            from app.services.semantic_task_packet_service import build_prompt_from_packet

            prompt = build_prompt_from_packet(task)
            overlaps, score, hint = detect_overlap(prompt, golden_eval_cases)
            if overlaps:
                raise ValueError(
                    f"comparison task overlaps Golden Eval case {hint} (score={score:.2f})"
                )
            for prior in corpus:
                # soft guard against exact prior comparison prompts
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
