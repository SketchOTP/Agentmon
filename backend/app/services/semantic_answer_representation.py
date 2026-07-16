"""SemanticAnswerRepresentation@1 — typed answer-state contract (D-101)."""

from __future__ import annotations

import hashlib
import json
from typing import Any, Mapping

REPRESENTATION_VERSION = "1"
REPRESENTATION_ID = "SemanticAnswerRepresentation@1"
RENDERER_VERSION = "semantic-answer-renderer-v1"
PACKET_VERSION = "1"
PACKET_ID = "SemanticTaskPacket@1"

ALLOWED_ANSWER_INTENTS = frozenset(
    {
        "direct_answer",
        "extract_fact",
        "reject_unsupported_claim",
        "state_uncertainty",
        "resolve_contradiction",
        "follow_source_priority",
        "structured_response",
    }
)

ALLOWED_ANSWER_STATUSES = frozenset(
    {
        "answerable",
        "insufficient_evidence",
        "conflicting_evidence",
        "blocked_by_task_contract",
    }
)

ALLOWED_UNCERTAINTY_STATUSES = frozenset(
    {
        "none",
        "required_and_stated",
        "required_but_unresolved",
        "not_applicable",
    }
)

ALLOWED_PAYLOAD_MODES = frozenset({"plain_text", "json"})

FORBIDDEN_REPRESENTATION_FIELDS = frozenset(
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
    }
)

REQUIRED_REPRESENTATION_FIELDS = (
    "representation_version",
    "answer_intent",
    "answer_status",
    "evidence_refs",
    "uncertainty_status",
    "answer_payload",
)


def representation_json_schema() -> dict[str, Any]:
    """JSON Schema for SemanticAnswerRepresentation@1 (additionalProperties=false)."""
    return {
        "$id": REPRESENTATION_ID,
        "type": "object",
        "additionalProperties": False,
        "required": list(REQUIRED_REPRESENTATION_FIELDS),
        "properties": {
            "representation_version": {"type": "string", "const": REPRESENTATION_VERSION},
            "answer_intent": {
                "type": "string",
                "enum": sorted(ALLOWED_ANSWER_INTENTS),
            },
            "answer_status": {
                "type": "string",
                "enum": sorted(ALLOWED_ANSWER_STATUSES),
            },
            "evidence_refs": {
                "type": "array",
                "items": {"type": "string", "minLength": 1},
            },
            "uncertainty_status": {
                "type": "string",
                "enum": sorted(ALLOWED_UNCERTAINTY_STATUSES),
            },
            "answer_payload": {
                "type": "object",
                "additionalProperties": False,
                "required": ["mode", "plain_text", "json"],
                "properties": {
                    "mode": {"type": "string", "enum": sorted(ALLOWED_PAYLOAD_MODES)},
                    "plain_text": {"type": ["string", "null"]},
                    "json": {"type": ["object", "array", "null"]},
                },
            },
        },
    }


def representation_fingerprint(representation: Mapping[str, Any]) -> str:
    encoded = json.dumps(representation, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(encoded.encode()).hexdigest()


def payload_fingerprint(answer_payload: Mapping[str, Any]) -> str:
    encoded = json.dumps(answer_payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(encoded.encode()).hexdigest()


def rendered_answer_fingerprint(rendered: Any) -> str:
    if isinstance(rendered, str):
        payload = rendered
    else:
        payload = json.dumps(rendered, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(payload.encode()).hexdigest()
