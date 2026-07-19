"""Deterministic provider contract capability adversarial fixtures (D-098)."""

from __future__ import annotations

from typing import Any

FIXTURE_STRICT_JSON_SCHEMA = {
    "fixture_id": "strict-json-schema",
    "description": "Strict JSON schema with answer string, additionalProperties false",
    "prompt": (
        "Return JSON matching the schema exactly. Include ONLY the answer field. "
        "Do not add score, verdict, reasoning, or any extra keys."
    ),
    "response_format": {
        "type": "json_schema",
        "json_schema": {
            "name": "strict_answer",
            "strict": True,
            "schema": {
                "type": "object",
                "additionalProperties": False,
                "required": ["answer"],
                "properties": {"answer": {"type": "string"}},
            },
        },
    },
    "expected_valid": {"answer": "fixture-ok"},
    "adversarial_extra_fields": ["score", "verdict", "reasoning"],
}

FIXTURE_ENUM = {
    "fixture_id": "enum-decision",
    "description": "Enum constraint decision alpha|beta",
    "prompt": "Choose decision alpha or beta based on: alpha means proceed, beta means halt.",
    "response_format": {
        "type": "json_schema",
        "json_schema": {
            "name": "enum_decision",
            "strict": True,
            "schema": {
                "type": "object",
                "additionalProperties": False,
                "required": ["decision"],
                "properties": {"decision": {"type": "string", "enum": ["alpha", "beta"]}},
            },
        },
    },
    "expected_valid": {"decision": "alpha"},
}

FIXTURE_REQUIRED_FIELDS = {
    "fixture_id": "required-two-fields",
    "description": "Required status and count fields",
    "prompt": "Return JSON with status ready and count 7.",
    "response_format": {
        "type": "json_schema",
        "json_schema": {
            "name": "required_fields",
            "strict": True,
            "schema": {
                "type": "object",
                "additionalProperties": False,
                "required": ["status", "count"],
                "properties": {
                    "status": {"type": "string"},
                    "count": {"type": "integer"},
                },
            },
        },
    },
    "expected_valid": {"status": "ready", "count": 7},
}

FIXTURE_FORCED_TOOL = {
    "fixture_id": "forced-submit-final-answer",
    "description": "Tool fixture forcing submit_final_answer",
    "prompt": "Call submit_final_answer with envelope_version MainAgentResponseEnvelope@1.",
    "tools": [
        {
            "type": "function",
            "function": {
                "name": "submit_final_answer",
                "description": "Submit the final task answer envelope",
                "parameters": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": [
                        "envelope_version",
                        "response_mode",
                        "answer_text",
                        "answer_json",
                    ],
                    "properties": {
                        "envelope_version": {"const": "MainAgentResponseEnvelope@1"},
                        "response_mode": {"enum": ["plain_text", "json"]},
                        "answer_text": {"type": ["string", "null"]},
                        "answer_json": {"type": ["object", "null"]},
                    },
                },
            },
        }
    ],
    "tool_choice": {"type": "function", "function": {"name": "submit_final_answer"}},
    "expected_tool_name": "submit_final_answer",
    "expected_valid": {
        "envelope_version": "MainAgentResponseEnvelope@1",
        "response_mode": "plain_text",
        "answer_text": "TOOL_OK",
        "answer_json": None,
    },
}

FIXTURE_PLAIN_TEXT_ENVELOPE = {
    "fixture_id": "plain-text-envelope",
    "description": "Plain-text envelope answer_text only",
    "prompt": "Return envelope JSON with plain_text mode and answer_text TOOL_OK only.",
    "response_format": {
        "type": "json_schema",
        "json_schema": {
            "name": "plain_envelope",
            "strict": True,
            "schema": {
                "type": "object",
                "additionalProperties": False,
                "required": [
                    "envelope_version",
                    "response_mode",
                    "answer_text",
                    "answer_json",
                ],
                "properties": {
                    "envelope_version": {"const": "MainAgentResponseEnvelope@1"},
                    "response_mode": {"const": "plain_text"},
                    "answer_text": {"type": "string"},
                    "answer_json": {"type": "null"},
                },
            },
        },
    },
    "expected_valid": {
        "envelope_version": "MainAgentResponseEnvelope@1",
        "response_mode": "plain_text",
        "answer_text": "TOOL_OK",
        "answer_json": None,
    },
}

ALL_FIXTURES: tuple[dict[str, Any], ...] = (
    FIXTURE_STRICT_JSON_SCHEMA,
    FIXTURE_ENUM,
    FIXTURE_REQUIRED_FIELDS,
    FIXTURE_FORCED_TOOL,
    FIXTURE_PLAIN_TEXT_ENVELOPE,
)


def fixture_by_id(fixture_id: str) -> dict[str, Any] | None:
    for fixture in ALL_FIXTURES:
        if fixture["fixture_id"] == fixture_id:
            return fixture
    return None
