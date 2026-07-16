"""Deterministic exact transport adapter — wrap bare valid payloads only (D-099)."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from app.services.main_agent_response_contract_service import (
    ResponseContractValidationError,
    compile_main_agent_response_contract,
)
from app.services.main_agent_response_envelope import (
    ENVELOPE_VERSION,
    MainAgentResponseEnvelope,
    envelope_fingerprint,
    parse_and_validate_envelope,
    validate_envelope,
)
from app.services.main_agent_response_projection_service import (
    _validate_task_payload,
    project_from_envelope,
    raw_response_fingerprint,
)
from app.services.remediation_behavior_metrics_service import (
    _parse_json_object,
    detect_evaluator_shape,
)

ADAPTER_VERSION = "exact-transport-adapter-v1"

ALLOWED_SCOPES = frozenset(
    {
        "shadow_contract_enforcement_comparison",
        "bounded_remediation_validation",
        "transport_adaptation_comparison",
        "semantic_answer_representation_comparison",
    }
)

_RAW_CLASSIFICATIONS = frozenset(
    {
        "valid_envelope",
        "valid_bare_plain_text_payload",
        "valid_bare_json_payload",
        "markdown_fenced_valid_json",
        "leading_or_trailing_prose",
        "evaluator_shaped_json",
        "wrong_mode_payload",
        "malformed_json",
        "missing_required_semantic_field",
        "unexpected_semantic_field",
        "multiple_candidate_payloads",
        "empty_response",
        "provider_protocol_artifact",
        "factually_invalid_payload",
        "transport_failure",
    }
)

_ADAPTATION_DECISIONS = frozenset(
    {
        "not_needed",
        "adapted_exact_plain_text",
        "adapted_exact_json",
        "rejected_markdown_fence",
        "rejected_extra_prose",
        "rejected_evaluator_shape",
        "rejected_wrong_mode",
        "rejected_malformed_json",
        "rejected_missing_semantic_field",
        "rejected_unexpected_semantic_field",
        "rejected_multiple_payloads",
        "rejected_empty",
        "rejected_protocol_artifact",
        "rejected_ambiguous",
    }
)

_ENVELOPE_FIELD_MARKERS = frozenset(
    {"envelope_version", "response_mode", "answer_text", "answer_json"}
)

_FENCE_RE = re.compile(r"^\s*```(?:json)?\s*\n", re.IGNORECASE)
_YAML_START_RE = re.compile(r"^\s*---\s*$", re.MULTILINE)
_PY_DICT_RE = re.compile(r"^\s*\{[^}]*'[^}]*\}\s*$")


def _stable_digest(payload: object) -> str:
    encoded = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


def task_schema_fingerprint(response_contract: dict[str, Any]) -> str:
    compiled = compile_main_agent_response_contract(response_contract)
    return compiled.fingerprint


def normalize_newlines(text: str) -> str:
    """Protocol-defined newline normalization — CRLF/CR to LF only."""
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _has_markdown_fence(raw: str) -> bool:
    return bool(_FENCE_RE.match(raw))


def _partial_envelope_present(obj: dict[str, Any]) -> bool:
    present = set(obj) & _ENVELOPE_FIELD_MARKERS
    return bool(present) and present != _ENVELOPE_FIELD_MARKERS


def _looks_like_yaml(raw: str) -> bool:
    stripped = raw.strip()
    if _YAML_START_RE.search(stripped):
        return True
    if stripped.startswith("{") or stripped.startswith("["):
        return False
    # Single-line LABEL: value patterns are plain text answers, not YAML documents.
    if "\n" not in stripped:
        return False
    return bool(re.search(r"^[A-Za-z_][A-Za-z0-9_]*\s*:\s*", stripped, re.MULTILINE))


def _looks_like_python_dict(raw: str) -> bool:
    stripped = raw.strip()
    return bool(_PY_DICT_RE.match(stripped)) or ("'" in stripped and stripped.startswith("{"))


def _multiple_json_values(raw: str) -> bool:
    stripped = raw.strip()
    if not stripped.startswith("{") and not stripped.startswith("["):
        return False
    try:
        _, end = json.JSONDecoder().raw_decode(stripped)
    except json.JSONDecodeError:
        return False
    remainder = stripped[end:].strip()
    if not remainder:
        return False
    try:
        json.JSONDecoder().raw_decode(remainder)
        return True
    except json.JSONDecodeError:
        return False


def _validate_plain_text_payload(text: str, contract: Any) -> str | None:
    normalized = normalize_newlines(text)
    if not normalized:
        return "empty plain text"
    if len(normalized) > contract.maximum_response_length:
        return "answer_text exceeds maximum_response_length"
    min_len = getattr(contract, "minimum_response_length", None)
    if min_len is not None and len(normalized) < min_len:
        return "answer_text below minimum_response_length"
    if not contract.allow_extra_prose and "\n\n" in normalized:
        return "extra prose not allowed"
    return None


def classify_raw_response(
    raw: str,
    *,
    response_contract: dict[str, Any],
    tool_calls: list[dict[str, Any]] | None = None,
    provider_metadata: dict[str, Any] | None = None,
) -> str:
    """Classify raw provider output without mutating it."""
    if tool_calls:
        return "provider_protocol_artifact"
    if provider_metadata and provider_metadata.get("protocol_artifact"):
        return "provider_protocol_artifact"

    if not raw or not raw.strip():
        return "empty_response"

    stripped = raw.strip()
    try:
        parse_and_validate_envelope(raw)
        return "valid_envelope"
    except Exception:
        pass

    compiled = compile_main_agent_response_contract(response_contract)
    mode = compiled.contract.expected_output_mode

    if _has_markdown_fence(raw):
        return "markdown_fenced_valid_json"

    if _looks_like_yaml(raw):
        return "wrong_mode_payload"

    if _looks_like_python_dict(raw):
        return "malformed_json"

    if mode == "plain_text":
        if stripped.startswith("{") or stripped.startswith("["):
            return "wrong_mode_payload"
        if detect_evaluator_shape(raw, response_contract):
            return "evaluator_shaped_json"
        err = _validate_plain_text_payload(raw, compiled.contract)
        if err:
            if "empty" in err:
                return "empty_response"
            return "factually_invalid_payload"
        return "valid_bare_plain_text_payload"

    if mode != "json":
        return "wrong_mode_payload"

    stripped = raw.strip()
    if stripped.startswith("["):
        return "wrong_mode_payload"
    if not stripped.startswith("{"):
        if "{" in stripped:
            return "leading_or_trailing_prose"
        return "wrong_mode_payload"

    if _multiple_json_values(raw):
        return "multiple_candidate_payloads"

    obj, trailing, _extra = _parse_json_object(raw)
    if obj is None:
        return "malformed_json"
    if trailing:
        return "leading_or_trailing_prose"
    if not isinstance(obj, dict):
        return "wrong_mode_payload"
    if _partial_envelope_present(obj):
        return "malformed_json"
    if detect_evaluator_shape(raw, response_contract):
        return "evaluator_shaped_json"

    err = _validate_task_payload(obj, compiled.contract)
    if err:
        if "missing required" in err:
            return "missing_required_semantic_field"
        if "unexpected fields" in err or "forbidden" in err:
            return "unexpected_semantic_field"
        return "factually_invalid_payload"
    return "valid_bare_json_payload"


@dataclass(frozen=True)
class TransportAdaptationResult:
    decision: str
    classification: str
    adapted_envelope: dict[str, Any] | None
    raw_fingerprint: str
    adapted_envelope_fingerprint: str
    task_payload_valid: bool
    validation_evidence: dict[str, Any]
    fields_added: int = 0
    fields_removed: int = 0
    values_changed: int = 0


def deterministic_adaptation_id(
    *,
    provider_trace_id: str,
    raw_fingerprint: str,
    schema_fingerprint: str,
    adapter_version: str = ADAPTER_VERSION,
) -> str:
    digest = _stable_digest(
        {
            "provider_trace_id": provider_trace_id,
            "raw_fingerprint": raw_fingerprint,
            "schema_fingerprint": schema_fingerprint,
            "adapter_version": adapter_version,
        }
    )
    return "tadapt-" + digest[:28]


def attempt_exact_transport_adaptation(
    raw: str,
    *,
    response_contract: dict[str, Any],
    expected_output_mode: str | None = None,
    tool_calls: list[dict[str, Any]] | None = None,
    provider_metadata: dict[str, Any] | None = None,
    scope: str = "transport_adaptation_comparison",
) -> TransportAdaptationResult:
    """Adapt only when the complete raw response is the complete task payload."""
    if scope not in ALLOWED_SCOPES:
        return TransportAdaptationResult(
            decision="rejected_ambiguous",
            classification="transport_failure",
            adapted_envelope=None,
            raw_fingerprint=raw_response_fingerprint(raw),
            adapted_envelope_fingerprint="",
            task_payload_valid=False,
            validation_evidence={"reason": "scope_not_allowed", "scope": scope},
        )

    raw_fp = raw_response_fingerprint(raw)
    schema_fp = task_schema_fingerprint(response_contract)

    # D-099K: native envelope validation first.
    try:
        envelope = parse_and_validate_envelope(raw)
        env_dict = {
            "envelope_version": envelope.envelope_version,
            "response_mode": envelope.response_mode,
            "answer_text": envelope.answer_text,
            "answer_json": envelope.answer_json,
        }
        return TransportAdaptationResult(
            decision="not_needed",
            classification="valid_envelope",
            adapted_envelope=env_dict,
            raw_fingerprint=raw_fp,
            adapted_envelope_fingerprint=envelope_fingerprint(envelope),
            task_payload_valid=True,
            validation_evidence={"native_envelope_valid": True},
        )
    except Exception:
        pass

    classification = classify_raw_response(
        raw,
        response_contract=response_contract,
        tool_calls=tool_calls,
        provider_metadata=provider_metadata,
    )

    compiled = compile_main_agent_response_contract(response_contract)
    mode = expected_output_mode or compiled.contract.expected_output_mode

    if classification == "empty_response":
        return _reject("rejected_empty", classification, raw_fp, schema_fp)
    if classification == "markdown_fenced_valid_json":
        return _reject("rejected_markdown_fence", classification, raw_fp, schema_fp)
    if classification in {"leading_or_trailing_prose"}:
        return _reject("rejected_extra_prose", classification, raw_fp, schema_fp)
    if classification == "evaluator_shaped_json":
        return _reject("rejected_evaluator_shape", classification, raw_fp, schema_fp)
    if classification == "wrong_mode_payload":
        return _reject("rejected_wrong_mode", classification, raw_fp, schema_fp)
    if classification == "malformed_json":
        return _reject("rejected_malformed_json", classification, raw_fp, schema_fp)
    if classification == "missing_required_semantic_field":
        return _reject("rejected_missing_semantic_field", classification, raw_fp, schema_fp)
    if classification == "unexpected_semantic_field":
        return _reject("rejected_unexpected_semantic_field", classification, raw_fp, schema_fp)
    if classification == "multiple_candidate_payloads":
        return _reject("rejected_multiple_payloads", classification, raw_fp, schema_fp)
    if classification == "provider_protocol_artifact":
        return _reject("rejected_protocol_artifact", classification, raw_fp, schema_fp)
    if classification not in {"valid_bare_plain_text_payload", "valid_bare_json_payload"}:
        return _reject("rejected_ambiguous", classification, raw_fp, schema_fp)

    if classification == "valid_bare_plain_text_payload":
        if mode != "plain_text":
            return _reject("rejected_wrong_mode", classification, raw_fp, schema_fp)
        if tool_calls:
            return _reject("rejected_protocol_artifact", classification, raw_fp, schema_fp)
        text = normalize_newlines(raw)
        err = _validate_plain_text_payload(text, compiled.contract)
        if err:
            return _reject("rejected_ambiguous", classification, raw_fp, schema_fp, extra={"plain_err": err})
        env_dict = {
            "envelope_version": ENVELOPE_VERSION,
            "response_mode": "plain_text",
            "answer_text": text,
            "answer_json": None,
        }
        envelope = validate_envelope(env_dict)
        projection = project_from_envelope(
            envelope,
            response_contract=response_contract,
            raw_fingerprint=raw_fp,
        )
        return TransportAdaptationResult(
            decision="adapted_exact_plain_text",
            classification=classification,
            adapted_envelope=env_dict,
            raw_fingerprint=raw_fp,
            adapted_envelope_fingerprint=envelope_fingerprint(envelope),
            task_payload_valid=projection.outcome.value == "accepted",
            validation_evidence={
                "projection_outcome": projection.outcome.value,
                "failure_reason": projection.failure_reason,
            },
        )

    if mode != "json":
        return _reject("rejected_wrong_mode", classification, raw_fp, schema_fp)

    obj, trailing, _ = _parse_json_object(raw)
    if obj is None or trailing:
        return _reject("rejected_malformed_json", classification, raw_fp, schema_fp)
    err = _validate_task_payload(obj, compiled.contract)
    if err:
        if "missing" in err:
            return _reject("rejected_missing_semantic_field", classification, raw_fp, schema_fp)
        if "unexpected" in err or "forbidden" in err:
            return _reject("rejected_unexpected_semantic_field", classification, raw_fp, schema_fp)
        return _reject("rejected_ambiguous", classification, raw_fp, schema_fp, extra={"payload_err": err})

    env_dict = {
        "envelope_version": ENVELOPE_VERSION,
        "response_mode": "json",
        "answer_text": None,
        "answer_json": dict(obj),
    }
    envelope = validate_envelope(env_dict)
    projection = project_from_envelope(
        envelope,
        response_contract=response_contract,
        raw_fingerprint=raw_fp,
    )
    return TransportAdaptationResult(
        decision="adapted_exact_json",
        classification=classification,
        adapted_envelope=env_dict,
        raw_fingerprint=raw_fp,
        adapted_envelope_fingerprint=envelope_fingerprint(envelope),
        task_payload_valid=projection.outcome.value == "accepted",
        validation_evidence={
            "projection_outcome": projection.outcome.value,
            "failure_reason": projection.failure_reason,
        },
    )


def _reject(
    decision: str,
    classification: str,
    raw_fp: str,
    schema_fp: str,
    *,
    extra: dict[str, Any] | None = None,
) -> TransportAdaptationResult:
    evidence: dict[str, Any] = {"schema_fingerprint": schema_fp}
    if extra:
        evidence.update(extra)
    return TransportAdaptationResult(
        decision=decision,
        classification=classification,
        adapted_envelope=None,
        raw_fingerprint=raw_fp,
        adapted_envelope_fingerprint="",
        task_payload_valid=False,
        validation_evidence=evidence,
    )


def persist_transport_adaptation(
    sqlite: sqlite3.Connection,
    *,
    adaptation_id: str,
    provider_trace_id: str,
    task_id: str,
    battle_id: str | None,
    raw_fingerprint: str,
    expected_output_mode: str,
    task_schema_fingerprint: str,
    classification: str,
    decision: str,
    adapted_envelope_fingerprint: str,
    task_payload_valid: bool,
    adapter_version: str = ADAPTER_VERSION,
) -> str:
    """Append-only transport evidence — idempotent on adaptation_id."""
    now = datetime.now(UTC).isoformat()
    sqlite.execute(
        """
        INSERT OR IGNORE INTO main_agent_transport_adaptations (
            adaptation_id, provider_trace_id, task_id, battle_id,
            raw_response_fingerprint, expected_output_mode, task_schema_fingerprint,
            classification, decision, adapted_envelope_fingerprint, task_payload_valid,
            created_at, adapter_version
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            adaptation_id,
            provider_trace_id,
            task_id,
            battle_id or "",
            raw_fingerprint,
            expected_output_mode,
            task_schema_fingerprint,
            classification,
            decision,
            adapted_envelope_fingerprint,
            int(task_payload_valid),
            now,
            adapter_version,
        ),
    )
    sqlite.commit()
    return adaptation_id


def list_transport_adaptations(
    sqlite: sqlite3.Connection,
    *,
    limit: int = 100,
    task_id: str | None = None,
) -> list[dict[str, Any]]:
    if task_id:
        rows = sqlite.execute(
            """
            SELECT * FROM main_agent_transport_adaptations
            WHERE task_id = ? ORDER BY created_at DESC LIMIT ?
            """,
            (task_id, limit),
        ).fetchall()
    else:
        rows = sqlite.execute(
            """
            SELECT * FROM main_agent_transport_adaptations
            ORDER BY created_at DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]
