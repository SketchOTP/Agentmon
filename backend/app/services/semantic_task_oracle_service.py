"""Deterministic benchmark oracle for answerability-generation isolation (D-103C)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, Mapping

ORACLE_VERSION = "1"
ORACLE_ID = "SemanticTaskOracle@1"

REQUIRED_ORACLE_FIELDS = (
    "version",
    "task_id",
    "canonical_selected_evidence_ids",
    "canonical_answerable",
    "canonical_evidence_conflict",
    "canonical_uncertainty_required",
    "canonical_required_fact_ids",
    "canonical_output_mode",
    "canonical_output_schema",
    "deterministic_scoring_rules",
)

OPTIONAL_ORACLE_FIELDS = frozenset(
    {
        "canonical_plain_text_answers",
        "canonical_json_payload",
        "allowed_equivalent_values",
        "forbidden_claims",
    }
)

FORBIDDEN_ORACLE_CONTEXT_FIELDS = frozenset(
    {
        "canonical_plain_text_answers",
        "canonical_json_payload",
        "canonical_required_fact_ids",
        "allowed_equivalent_values",
        "forbidden_claims",
        "deterministic_scoring_rules",
        "canonical_output_schema",
    }
)

ALLOWED_ANSWERABILITY_CONTEXT_FIELDS = frozenset(
    {"answerable", "evidence_conflict", "uncertainty_required"}
)


@dataclass
class OracleValidationResult:
    valid: bool
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {"valid": self.valid, "errors": list(self.errors)}


def _stable_digest(payload: object) -> str:
    encoded = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


def oracle_fingerprint(oracle: Mapping[str, Any]) -> str:
    """Stable fingerprint for a validated oracle fixture."""
    canonical = {
        "version": str(oracle.get("version") or ""),
        "task_id": str(oracle.get("task_id") or ""),
        "canonical_selected_evidence_ids": list(oracle.get("canonical_selected_evidence_ids") or []),
        "canonical_answerable": bool(oracle.get("canonical_answerable")),
        "canonical_evidence_conflict": bool(oracle.get("canonical_evidence_conflict")),
        "canonical_uncertainty_required": bool(oracle.get("canonical_uncertainty_required")),
        "canonical_required_fact_ids": list(oracle.get("canonical_required_fact_ids") or []),
        "canonical_output_mode": str(oracle.get("canonical_output_mode") or ""),
        "canonical_output_schema": oracle.get("canonical_output_schema") or {},
        "deterministic_scoring_rules": oracle.get("deterministic_scoring_rules") or {},
    }
    return _stable_digest(canonical)


def selection_fingerprint(
    *,
    task_id: str,
    selected_evidence_ids: list[str],
    evidence_items: list[Mapping[str, Any]],
) -> str:
    """Fingerprint for fixture-authoritative frozen evidence selection."""
    selected_set = set(selected_evidence_ids)
    selected_content = [
        {
            "evidence_id": str(item["evidence_id"]),
            "content": str(item["content"]),
            "source_label": str(item["source_label"]),
            "priority": int(item["priority"]),
        }
        for item in evidence_items
        if str(item.get("evidence_id")) in selected_set
    ]
    return _stable_digest(
        {
            "task_id": task_id,
            "selection_version": ORACLE_ID,
            "selected_evidence_ids": sorted(selected_evidence_ids),
            "selected_content": selected_content,
        }
    )


def ensure_evidence_ids_exist_in_packet(
    oracle: Mapping[str, Any],
    packet: Mapping[str, Any],
) -> list[str]:
    """Return errors when canonical selection references unknown evidence IDs."""
    errors: list[str] = []
    packet_ids = {str(item["evidence_id"]) for item in packet.get("evidence_items") or []}
    for eid in oracle.get("canonical_selected_evidence_ids") or []:
        if str(eid) not in packet_ids:
            errors.append(f"unknown_evidence_id:{eid}")
    return errors


def ensure_answerability_state_consistent(oracle: Mapping[str, Any]) -> list[str]:
    """Validate canonical answerability booleans are internally consistent."""
    errors: list[str] = []
    answerable = bool(oracle.get("canonical_answerable"))
    conflict = bool(oracle.get("canonical_evidence_conflict"))
    uncertainty = bool(oracle.get("canonical_uncertainty_required"))

    if answerable and conflict and uncertainty:
        errors.append("answerable_with_conflict_and_uncertainty")
    if answerable and uncertainty:
        errors.append("answerable_with_uncertainty_required")
    if not answerable and not conflict and not uncertainty:
        errors.append("all_booleans_false")
    if answerable and not conflict:
        if uncertainty:
            errors.append("answerable_should_not_require_uncertainty")
    if conflict and answerable and uncertainty:
        errors.append("conflict_answerable_uncertainty_invalid")
    return errors


def validate_oracle(
    oracle: Mapping[str, Any] | None,
    *,
    packet: Mapping[str, Any] | None = None,
) -> OracleValidationResult:
    """Validate SemanticTaskOracle@1 fixture metadata."""
    if oracle is None or not isinstance(oracle, Mapping):
        return OracleValidationResult(valid=False, errors=["oracle_missing"])

    errors: list[str] = []
    if str(oracle.get("version") or "") != ORACLE_VERSION:
        errors.append("invalid_version")

    for field_name in REQUIRED_ORACLE_FIELDS:
        if field_name not in oracle:
            errors.append(f"missing_field:{field_name}")

    unknown = set(oracle.keys()) - set(REQUIRED_ORACLE_FIELDS) - OPTIONAL_ORACLE_FIELDS
    if unknown:
        errors.append(f"unknown_fields:{sorted(unknown)}")

    mode = str(oracle.get("canonical_output_mode") or "")
    if mode not in {"plain_text", "json"}:
        errors.append("invalid_output_mode")

    selected = oracle.get("canonical_selected_evidence_ids")
    if not isinstance(selected, list):
        errors.append("invalid_selected_evidence_ids")
    else:
        answerable = bool(oracle.get("canonical_answerable"))
        conflict = bool(oracle.get("canonical_evidence_conflict"))
        # Empty selection is allowed for insufficient/unanswerable fixtures.
        if not selected and (answerable or conflict):
            errors.append("empty_selected_evidence_ids")
        if packet is not None:
            packet_evidence = packet.get("evidence_items") or []
            if packet_evidence and not selected and (answerable or conflict):
                errors.append("empty_selected_evidence_ids")
            # empty packet evidence may have empty selection

    errors.extend(ensure_answerability_state_consistent(oracle))

    if packet is not None:
        if str(oracle.get("task_id") or "") != str(packet.get("task_id") or ""):
            errors.append("task_id_mismatch")
        errors.extend(ensure_evidence_ids_exist_in_packet(oracle, packet))

    return OracleValidationResult(valid=not errors, errors=errors)


def oracle_answerability_booleans(oracle: Mapping[str, Any]) -> dict[str, bool]:
    """Return only the three booleans permitted in Arm C generation context."""
    return {
        "answerable": bool(oracle.get("canonical_answerable")),
        "evidence_conflict": bool(oracle.get("canonical_evidence_conflict")),
        "uncertainty_required": bool(oracle.get("canonical_uncertainty_required")),
    }


def model_answerability_booleans(decision: Mapping[str, Any]) -> dict[str, bool]:
    """Return only validated model answerability booleans for Arm B."""
    return {
        "answerable": bool(decision.get("answerable")),
        "evidence_conflict": bool(decision.get("evidence_conflict")),
        "uncertainty_required": bool(decision.get("uncertainty_required")),
    }


def compare_decision_to_oracle(
    decision: Mapping[str, Any],
    oracle: Mapping[str, Any],
) -> dict[str, Any]:
    """Deterministic oracle comparison for answerability probe."""
    oracle_bools = oracle_answerability_booleans(oracle)
    model_bools = model_answerability_booleans(decision)
    match = model_bools == oracle_bools
    return {
        "model_answerable": model_bools["answerable"],
        "model_evidence_conflict": model_bools["evidence_conflict"],
        "model_uncertainty_required": model_bools["uncertainty_required"],
        "oracle_answerable": oracle_bools["answerable"],
        "oracle_evidence_conflict": oracle_bools["evidence_conflict"],
        "oracle_uncertainty_required": oracle_bools["uncertainty_required"],
        "deterministic_match": match,
        "complete_state_correct": match,
    }


def build_frozen_selection_packet(
    packet: Mapping[str, Any],
    oracle: Mapping[str, Any],
) -> dict[str, Any]:
    """Return packet copy with only canonical selected evidence items.

    Strips oracle and other benchmark-only keys so they cannot enter generation context.
    """
    selected_ids = {str(x) for x in oracle.get("canonical_selected_evidence_ids") or []}
    frozen_items = [
        dict(item)
        for item in packet.get("evidence_items") or []
        if str(item.get("evidence_id")) in selected_ids
    ]
    # Only copy fields safe for Main Agent / prompt construction.
    safe_keys = (
        "packet_version",
        "task_id",
        "task_category",
        "question",
        "source_priority",
        "expected_answer_mode",
        "task_response_contract",
        "uncertainty_policy",
        "comparison_task_id",
        "task_index",
        "taxonomy_category",
        "variant_id",
        "truth_audit_required",
        "conflicting_evidence_ids",
        "evidence_grounded",
        "coverage_tags",
        "suite_id",
        "suite_version",
        "render_citations",
        "content_fingerprint",
        "packet_fingerprint",
    )
    frozen: dict[str, Any] = {k: packet[k] for k in safe_keys if k in packet}
    frozen["evidence_items"] = frozen_items
    frozen["frozen_selection_source"] = "fixture_authoritative"
    frozen["frozen_selection_version"] = ORACLE_ID
    frozen["frozen_selection_fingerprint"] = selection_fingerprint(
        task_id=str(packet.get("task_id") or ""),
        selected_evidence_ids=sorted(selected_ids),
        evidence_items=frozen_items,
    )
    return frozen


def oracle_json_schema() -> dict[str, Any]:
    """Public schema for GET /answerability-generation-oracle-schema."""
    return {
        "type": "object",
        "additionalProperties": False,
        "required": list(REQUIRED_ORACLE_FIELDS),
        "properties": {
            "version": {"const": ORACLE_VERSION},
            "task_id": {"type": "string"},
            "canonical_selected_evidence_ids": {
                "type": "array",
                "items": {"type": "string"},
            },
            "canonical_answerable": {"type": "boolean"},
            "canonical_evidence_conflict": {"type": "boolean"},
            "canonical_uncertainty_required": {"type": "boolean"},
            "canonical_required_fact_ids": {
                "type": "array",
                "items": {"type": "string"},
            },
            "canonical_output_mode": {"enum": ["plain_text", "json"]},
            "canonical_output_schema": {"type": "object"},
            "deterministic_scoring_rules": {"type": "object"},
            "canonical_plain_text_answers": {
                "type": "array",
                "items": {"type": "string"},
            },
            "canonical_json_payload": {"type": "object"},
            "allowed_equivalent_values": {"type": "object"},
            "forbidden_claims": {"type": "array", "items": {"type": "string"}},
        },
    }
