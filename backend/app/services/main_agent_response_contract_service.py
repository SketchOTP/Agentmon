"""Task-authoritative Main Agent response contract compiler (D-096E)."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

_SECTION_HEADER = "RESPONSE CONTRACT"

_TASK_AUTHORITATIVE_FIELDS = frozenset(
    {
        "expected_output_mode",
        "required_fields",
        "optional_fields",
        "forbidden_fields",
        "allow_extra_prose",
        "schema_identity",
        "content_type",
        "maximum_response_length",
        "minimum_response_length",
    }
)

_FORBIDDEN_INPUT_KEYS = frozenset(
    {
        "evaluator_schema",
        "evaluator_rubric",
        "truth_auditor_schema",
        "hidden_expected_answer",
        "golden_eval_answer",
        "evaluator_examples",
    }
)

_ALLOWED_OUTPUT_MODES = frozenset({"plain_text", "json", "markdown", "yaml", "csv"})
_MAX_FIELD_LIST = 32
_MAX_FIELD_NAME_LEN = 128
_MIN_RESPONSE_LENGTH = 1
_MAX_RESPONSE_LENGTH = 32_000
_FIELD_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class ResponseContractValidationError(ValueError):
    """Raised when a response contract is missing, ambiguous, or non-authoritative."""


@dataclass(frozen=True)
class MainAgentResponseContract:
    expected_output_mode: str
    required_fields: tuple[str, ...] = ()
    optional_fields: tuple[str, ...] = ()
    forbidden_fields: tuple[str, ...] = ()
    allow_extra_prose: bool = True
    schema_identity: str = ""
    content_type: str = "text/plain"
    maximum_response_length: int = 4000


@dataclass(frozen=True)
class CompiledMainAgentResponseContract:
    contract: MainAgentResponseContract
    rendered: str
    fingerprint: str


def _stable_digest(payload: object) -> str:
    encoded = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


def _normalize_field_list(raw: Any, *, label: str) -> tuple[str, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list):
        raise ResponseContractValidationError(f"{label} must be a list")
    if len(raw) > _MAX_FIELD_LIST:
        raise ResponseContractValidationError(f"{label} exceeds maximum field count")
    normalized: list[str] = []
    for item in raw:
        if not isinstance(item, str) or not item.strip():
            raise ResponseContractValidationError(f"{label} entries must be non-empty strings")
        name = item.strip()
        if len(name) > _MAX_FIELD_NAME_LEN:
            raise ResponseContractValidationError(f"{label} entry too long")
        if not _FIELD_NAME_RE.match(name):
            raise ResponseContractValidationError(f"invalid {label} field name: {name}")
        normalized.append(name)
    return tuple(sorted(set(normalized)))


def _render_contract(contract: MainAgentResponseContract) -> str:
    lines = [
        _SECTION_HEADER,
        "",
        f"Output mode: {contract.expected_output_mode.upper()}",
    ]
    if contract.schema_identity:
        lines.append(f"Schema identity: {contract.schema_identity}")
    if contract.content_type:
        lines.append(f"Content type: {contract.content_type}")
    lines.append(f"Maximum response length: {contract.maximum_response_length}")
    if contract.required_fields:
        lines.extend(["", "Required fields:"])
        lines.extend(f"- {field}" for field in contract.required_fields)
    if contract.optional_fields:
        lines.extend(["", "Optional fields:"])
        lines.extend(f"- {field}" for field in contract.optional_fields)
    if contract.forbidden_fields:
        lines.extend(["", "Do not include:"])
        lines.extend(f"- {field}" for field in contract.forbidden_fields)
    if not contract.allow_extra_prose:
        lines.extend(
            [
                "",
                "Do not include explanatory prose outside the required response structure.",
            ]
        )
    return "\n".join(lines)


def compile_main_agent_response_contract(
    raw: Mapping[str, Any],
) -> CompiledMainAgentResponseContract:
    if not raw:
        raise ResponseContractValidationError("response contract is missing")

    forbidden_keys = set(raw) & _FORBIDDEN_INPUT_KEYS
    if forbidden_keys:
        raise ResponseContractValidationError(
            f"forbidden response-contract inputs: {sorted(forbidden_keys)}"
        )

    unknown = set(raw) - _TASK_AUTHORITATIVE_FIELDS
    if unknown:
        raise ResponseContractValidationError(
            f"unsupported response-contract fields: {sorted(unknown)}"
        )

    mode = str(raw.get("expected_output_mode") or "").strip().lower()
    if mode not in _ALLOWED_OUTPUT_MODES:
        raise ResponseContractValidationError(f"unsupported output mode: {mode!r}")

    required_fields = _normalize_field_list(raw.get("required_fields"), label="required_fields")
    optional_fields = _normalize_field_list(raw.get("optional_fields"), label="optional_fields")
    forbidden_fields = _normalize_field_list(
        raw.get("forbidden_fields"), label="forbidden_fields"
    )

    overlap = set(required_fields) & set(optional_fields)
    if overlap:
        raise ResponseContractValidationError(
            f"ambiguous response contract: fields in both required and optional: {sorted(overlap)}"
        )

    allow_extra_prose = raw.get("allow_extra_prose", True)
    if not isinstance(allow_extra_prose, bool):
        raise ResponseContractValidationError("allow_extra_prose must be boolean")

    schema_identity = str(raw.get("schema_identity") or "").strip()
    content_type = str(raw.get("content_type") or "text/plain").strip()
    maximum_response_length = raw.get("maximum_response_length", 4000)
    if not isinstance(maximum_response_length, int):
        raise ResponseContractValidationError("maximum_response_length must be an integer")
    if not (_MIN_RESPONSE_LENGTH <= maximum_response_length <= _MAX_RESPONSE_LENGTH):
        raise ResponseContractValidationError("maximum_response_length out of bounds")

    if mode == "json" and not required_fields and not optional_fields:
        raise ResponseContractValidationError(
            "ambiguous response contract: json mode requires at least one field"
        )

    contract = MainAgentResponseContract(
        expected_output_mode=mode,
        required_fields=required_fields,
        optional_fields=optional_fields,
        forbidden_fields=forbidden_fields,
        allow_extra_prose=allow_extra_prose,
        schema_identity=schema_identity,
        content_type=content_type,
        maximum_response_length=maximum_response_length,
    )
    rendered = _render_contract(contract)
    fingerprint = _stable_digest(
        {
            "expected_output_mode": contract.expected_output_mode,
            "required_fields": list(contract.required_fields),
            "optional_fields": list(contract.optional_fields),
            "forbidden_fields": list(contract.forbidden_fields),
            "allow_extra_prose": contract.allow_extra_prose,
            "schema_identity": contract.schema_identity,
            "content_type": contract.content_type,
            "maximum_response_length": contract.maximum_response_length,
        }
    )[:32]
    return CompiledMainAgentResponseContract(
        contract=contract,
        rendered=rendered,
        fingerprint=fingerprint,
    )


@dataclass(frozen=True)
class CompiledProviderNativeEnvelopeSchema:
    envelope_schema: dict[str, Any]
    task_payload_schema: dict[str, Any] | None
    response_mode: str
    fingerprint: str


def _task_field_string_schema(
    *,
    min_length: int | None = None,
    max_length: int | None = None,
) -> dict[str, Any]:
    schema: dict[str, Any] = {"type": "string"}
    if min_length is not None:
        schema["minLength"] = min_length
    if max_length is not None:
        schema["maxLength"] = max_length
    return schema


def compile_provider_native_envelope_schema(
    raw_contract: Mapping[str, Any],
) -> CompiledProviderNativeEnvelopeSchema:
    """Compile provider-native envelope JSON Schema from task response contract."""
    compiled = compile_main_agent_response_contract(raw_contract)
    contract = compiled.contract
    mode = contract.expected_output_mode
    if mode not in {"plain_text", "json"}:
        raise ResponseContractValidationError(
            f"provider-native envelope requires plain_text or json mode, got {mode!r}"
        )

    min_len: int | None = None
    max_len: int | None = contract.maximum_response_length
    raw_min = raw_contract.get("minimum_response_length")
    if isinstance(raw_min, int):
        min_len = raw_min

    envelope_props: dict[str, Any] = {
        "envelope_version": {"const": "MainAgentResponseEnvelope@1"},
        "response_mode": {"enum": [mode]},
    }
    task_payload_schema: dict[str, Any] | None = None

    if mode == "plain_text":
        text_schema = _task_field_string_schema(min_length=min_len, max_length=max_len)
        envelope_props["answer_text"] = text_schema
        envelope_props["answer_json"] = {"type": "null"}
        required = ["envelope_version", "response_mode", "answer_text", "answer_json"]
    else:
        task_props: dict[str, Any] = {}
        for field in contract.required_fields:
            task_props[field] = _task_field_string_schema(min_length=min_len, max_length=max_len)
        for field in contract.optional_fields:
            if field not in task_props:
                task_props[field] = _task_field_string_schema(
                    min_length=min_len, max_length=max_len
                )
        for field in contract.forbidden_fields:
            task_props[field] = {"not": {}}

        task_payload_schema = {
            "type": "object",
            "additionalProperties": False,
            "properties": task_props,
        }
        if contract.required_fields:
            task_payload_schema["required"] = list(contract.required_fields)

        envelope_props["answer_text"] = {"type": "null"}
        envelope_props["answer_json"] = task_payload_schema
        required = ["envelope_version", "response_mode", "answer_text", "answer_json"]

    envelope_schema: dict[str, Any] = {
        "type": "object",
        "additionalProperties": False,
        "required": required,
        "properties": envelope_props,
    }

    fingerprint = _stable_digest(
        {
            "envelope_schema": envelope_schema,
            "task_payload_schema": task_payload_schema,
            "response_mode": mode,
            "contract_fingerprint": compiled.fingerprint,
        }
    )[:32]

    return CompiledProviderNativeEnvelopeSchema(
        envelope_schema=envelope_schema,
        task_payload_schema=task_payload_schema,
        response_mode=mode,
        fingerprint=fingerprint,
    )
