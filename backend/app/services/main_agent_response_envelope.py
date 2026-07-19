"""MainAgentResponseEnvelope@1 — provider-native response boundary (D-098)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any

ENVELOPE_VERSION = "MainAgentResponseEnvelope@1"
ALLOWED_RESPONSE_MODES = frozenset({"plain_text", "json"})

_FORBIDDEN_ENVELOPE_FIELDS = frozenset(
    {
        "score",
        "passed",
        "verdict",
        "reasoning",
        "evaluator_result",
        "truth_audit",
        "confidence",
        "reward",
        "xp",
        "rubric",
        "self_assessment",
    }
)


class EnvelopeValidationError(ValueError):
    """Raised when provider output is not a valid MainAgentResponseEnvelope@1."""


@dataclass(frozen=True)
class MainAgentResponseEnvelope:
    envelope_version: str
    response_mode: str
    answer_text: str | None
    answer_json: dict[str, Any] | None


def _stable_digest(payload: object) -> str:
    encoded = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


def build_envelope_json_schema(*, response_mode: str) -> dict[str, Any]:
    """Return JSON Schema for provider-native envelope enforcement."""
    mode = response_mode.strip().lower()
    if mode not in ALLOWED_RESPONSE_MODES:
        raise EnvelopeValidationError(f"unsupported envelope response_mode: {mode!r}")

    base: dict[str, Any] = {
        "type": "object",
        "additionalProperties": False,
        "required": ["envelope_version", "response_mode"],
        "properties": {
            "envelope_version": {"const": ENVELOPE_VERSION},
            "response_mode": {"enum": sorted(ALLOWED_RESPONSE_MODES)},
        },
    }
    for forbidden in sorted(_FORBIDDEN_ENVELOPE_FIELDS):
        base["properties"][forbidden] = {"not": {}}

    if mode == "plain_text":
        base["required"].extend(["answer_text", "answer_json"])
        base["properties"]["answer_text"] = {"type": "string"}
        base["properties"]["answer_json"] = {"type": "null"}
    else:
        base["required"].extend(["answer_text", "answer_json"])
        base["properties"]["answer_text"] = {"type": "null"}
        base["properties"]["answer_json"] = {"type": "object", "additionalProperties": True}

    return base


def build_task_payload_json_schema(
    *,
    required_fields: tuple[str, ...],
    optional_fields: tuple[str, ...],
    forbidden_fields: tuple[str, ...],
    min_length: int | None = None,
    max_length: int | None = None,
) -> dict[str, Any]:
    """Task payload schema nested under answer_json for json envelope mode."""
    properties: dict[str, Any] = {}
    for field in required_fields:
        prop: dict[str, Any] = {"type": "string"}
        if min_length is not None:
            prop["minLength"] = min_length
        if max_length is not None:
            prop["maxLength"] = max_length
        properties[field] = prop
    for field in optional_fields:
        if field in properties:
            continue
        prop = {"type": "string"}
        if min_length is not None:
            prop["minLength"] = min_length
        if max_length is not None:
            prop["maxLength"] = max_length
        properties[field] = prop
    for field in forbidden_fields:
        properties[field] = {"not": {}}

    schema: dict[str, Any] = {
        "type": "object",
        "additionalProperties": False,
        "properties": properties,
    }
    if required_fields:
        schema["required"] = list(required_fields)
    return schema


def validate_envelope(raw: Any) -> MainAgentResponseEnvelope:
    """Validate parsed provider payload against MainAgentResponseEnvelope@1."""
    if not isinstance(raw, dict):
        raise EnvelopeValidationError("envelope must be a JSON object")

    unknown_forbidden = set(raw) & _FORBIDDEN_ENVELOPE_FIELDS
    if unknown_forbidden:
        raise EnvelopeValidationError(
            f"forbidden envelope fields present: {sorted(unknown_forbidden)}"
        )

    version = raw.get("envelope_version")
    if version != ENVELOPE_VERSION:
        raise EnvelopeValidationError(f"unsupported envelope_version: {version!r}")

    mode = str(raw.get("response_mode") or "").strip().lower()
    if mode not in ALLOWED_RESPONSE_MODES:
        raise EnvelopeValidationError(f"invalid response_mode: {mode!r}")

    answer_text = raw.get("answer_text")
    answer_json = raw.get("answer_json")

    if mode == "plain_text":
        if not isinstance(answer_text, str):
            raise EnvelopeValidationError("plain_text envelope requires answer_text string")
        if answer_json is not None:
            raise EnvelopeValidationError("plain_text envelope requires answer_json null")
        return MainAgentResponseEnvelope(
            envelope_version=ENVELOPE_VERSION,
            response_mode=mode,
            answer_text=answer_text,
            answer_json=None,
        )

    if answer_text is not None:
        raise EnvelopeValidationError("json envelope requires answer_text null")
    if not isinstance(answer_json, dict):
        raise EnvelopeValidationError("json envelope requires answer_json object")
    return MainAgentResponseEnvelope(
        envelope_version=ENVELOPE_VERSION,
        response_mode=mode,
        answer_text=None,
        answer_json=answer_json,
    )


def parse_and_validate_envelope(raw_text: str) -> MainAgentResponseEnvelope:
    """Parse raw provider text and validate envelope."""
    stripped = raw_text.strip()
    if not stripped:
        raise EnvelopeValidationError("empty provider response")
    try:
        parsed = json.loads(stripped)
    except json.JSONDecodeError as exc:
        raise EnvelopeValidationError(f"invalid JSON envelope: {exc}") from exc
    return validate_envelope(parsed)


def envelope_fingerprint(envelope: MainAgentResponseEnvelope) -> str:
    payload = {
        "envelope_version": envelope.envelope_version,
        "response_mode": envelope.response_mode,
        "answer_text": envelope.answer_text,
        "answer_json": envelope.answer_json,
    }
    return _stable_digest(payload)[:32]
