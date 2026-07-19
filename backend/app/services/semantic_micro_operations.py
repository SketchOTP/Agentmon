"""Semantic micro-operation contracts (D-102C–J)."""

from __future__ import annotations

import hashlib
import json
from typing import Any, Mapping

EVIDENCE_SELECTION_VERSION = "1"
EVIDENCE_SELECTION_ID = "EvidenceSelection@1"

ANSWERABILITY_VERSION = "1"
ANSWERABILITY_ID = "AnswerabilityDecision@1"

ANSWER_PAYLOAD_VERSION = "1"
ANSWER_PAYLOAD_ID = "SemanticAnswerPayload@1"

MICRO_RENDERER_VERSION = "semantic-micro-answer-renderer-v1"
WORKFLOW_VERSION = "semantic-micro-operation-workflow@1"

ALLOWED_PAYLOAD_MODES = frozenset({"plain_text", "json"})

STAGE_STATUSES = frozenset(
    {
        "pending",
        "executed",
        "valid",
        "invalid",
        "trusted_pass",
        "trusted_fail",
        "untrusted",
        "blocked",
        "not_reached",
    }
)

FORBIDDEN_MICRO_OPERATION_FIELDS = frozenset(
    {
        "reasoning",
        "analysis",
        "thoughts",
        "chain_of_thought",
        "deliberation",
        "scratchpad",
        "internal_notes",
        "confidence_score",
        "self_score",
        "passed",
        "verdict",
        "rubric",
        "evaluator_result",
        "truth_audit",
        "xp",
        "reward",
        "answer",
        "answer_text",
        "explanation",
        "justification",
    }
)

REQUIRED_EVIDENCE_SELECTION_FIELDS = (
    "version",
    "selected_evidence_ids",
    "insufficient_evidence",
)

REQUIRED_ANSWERABILITY_FIELDS = (
    "version",
    "answerable",
    "evidence_conflict",
    "uncertainty_required",
)

REQUIRED_ANSWER_PAYLOAD_FIELDS = (
    "version",
    "mode",
    "plain_text",
    "json",
)

DERIVED_ANSWERABILITY_STATES = frozenset(
    {
        "answerable",
        "insufficient_evidence",
        "conflicting_evidence",
    }
)


def derive_answerability_state(decision: Mapping[str, Any]) -> str:
    """Derive typed answerability state from validated boolean decision fields."""
    answerable = bool(decision.get("answerable"))
    evidence_conflict = bool(decision.get("evidence_conflict"))
    if answerable:
        return "answerable"
    if evidence_conflict:
        return "conflicting_evidence"
    return "insufficient_evidence"


def evidence_selection_json_schema() -> dict[str, Any]:
    return {
        "$id": EVIDENCE_SELECTION_ID,
        "type": "object",
        "additionalProperties": False,
        "required": list(REQUIRED_EVIDENCE_SELECTION_FIELDS),
        "properties": {
            "version": {"type": "string", "const": EVIDENCE_SELECTION_VERSION},
            "selected_evidence_ids": {
                "type": "array",
                "items": {"type": "string", "minLength": 1},
            },
            "insufficient_evidence": {"type": "boolean"},
        },
    }


def answerability_decision_json_schema() -> dict[str, Any]:
    return {
        "$id": ANSWERABILITY_ID,
        "type": "object",
        "additionalProperties": False,
        "required": list(REQUIRED_ANSWERABILITY_FIELDS),
        "properties": {
            "version": {"type": "string", "const": ANSWERABILITY_VERSION},
            "answerable": {"type": "boolean"},
            "evidence_conflict": {"type": "boolean"},
            "uncertainty_required": {"type": "boolean"},
        },
    }


def semantic_answer_payload_json_schema() -> dict[str, Any]:
    return {
        "$id": ANSWER_PAYLOAD_ID,
        "type": "object",
        "additionalProperties": False,
        "required": list(REQUIRED_ANSWER_PAYLOAD_FIELDS),
        "properties": {
            "version": {"type": "string", "const": ANSWER_PAYLOAD_VERSION},
            "mode": {"type": "string", "enum": sorted(ALLOWED_PAYLOAD_MODES)},
            "plain_text": {"type": ["string", "null"]},
            "json": {"type": ["object", "array", "null"]},
        },
    }


def _fingerprint(payload: Mapping[str, Any]) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(encoded.encode()).hexdigest()


def evidence_selection_fingerprint(selection: Mapping[str, Any]) -> str:
    return _fingerprint(selection)


def answerability_decision_fingerprint(decision: Mapping[str, Any]) -> str:
    return _fingerprint(decision)


def answer_payload_fingerprint(payload: Mapping[str, Any]) -> str:
    return _fingerprint(payload)


def rendered_answer_fingerprint(rendered: Any) -> str:
    if isinstance(rendered, str):
        payload = rendered
    else:
        payload = json.dumps(rendered, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(payload.encode()).hexdigest()
