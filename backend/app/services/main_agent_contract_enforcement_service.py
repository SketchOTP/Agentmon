"""Deterministic enforcement mode selection for provider-native contracts (D-098)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

ENFORCEMENT_MODES = (
    "native_json_schema",
    "forced_tool_call",
    "native_json_object_validate",
    "prompt_validate",
    "unsupported",
)

_CAPABILITY_TO_MODE = {
    "json_schema_strict": "native_json_schema",
    "json_schema": "native_json_schema",
    "forced_tool_choice": "forced_tool_call",
    "tool_calling": "forced_tool_call",
    "json_object": "native_json_object_validate",
}


@dataclass(frozen=True)
class EnforcementSelection:
    mode: str
    schema_fingerprint: str
    fallback_modes_allowed: tuple[str, ...]
    selection_reason: str
    capability_evidence_id: str


def _capability_proven(cap: dict[str, Any]) -> bool:
    """Only behaviorally proven enforcement counts — HTTP accept ≠ enforcement."""
    return str(cap.get("status") or "") == "supported"


def _capability_partial(cap: dict[str, Any]) -> bool:
    return str(cap.get("status") or "") in {"supported", "partially_supported"}


def select_enforcement_mode(
    *,
    capabilities: list[dict[str, Any]],
    schema_fingerprint: str,
    contract_critical: bool = True,
) -> EnforcementSelection:
    """Select enforcement mode by deterministic priority — not prior task success."""
    by_probe = {str(c.get("probe_name") or ""): c for c in capabilities}
    evidence_id = ""
    if capabilities:
        evidence_id = str(capabilities[0].get("capability_id") or capabilities[0].get("evidence_id") or "")

    if _capability_proven(by_probe.get("json_schema_strict", {})):
        cap = by_probe["json_schema_strict"]
        return EnforcementSelection(
            mode="native_json_schema",
            schema_fingerprint=schema_fingerprint,
            fallback_modes_allowed=("forced_tool_call", "native_json_object_validate"),
            selection_reason=f"json_schema_strict status={cap.get('status')}",
            capability_evidence_id=str(cap.get("capability_id") or evidence_id),
        )

    if _capability_proven(by_probe.get("json_schema", {})):
        cap = by_probe["json_schema"]
        return EnforcementSelection(
            mode="native_json_schema",
            schema_fingerprint=schema_fingerprint,
            fallback_modes_allowed=("forced_tool_call", "native_json_object_validate"),
            selection_reason=f"json_schema status={cap.get('status')}",
            capability_evidence_id=str(cap.get("capability_id") or evidence_id),
        )

    if _capability_proven(by_probe.get("forced_tool_choice", {})):
        cap = by_probe["forced_tool_choice"]
        return EnforcementSelection(
            mode="forced_tool_call",
            schema_fingerprint=schema_fingerprint,
            fallback_modes_allowed=("native_json_object_validate",),
            selection_reason=f"forced_tool_choice status={cap.get('status')}",
            capability_evidence_id=str(cap.get("capability_id") or evidence_id),
        )

    if _capability_proven(by_probe.get("tool_calling", {})):
        cap = by_probe["tool_calling"]
        return EnforcementSelection(
            mode="forced_tool_call",
            schema_fingerprint=schema_fingerprint,
            fallback_modes_allowed=("native_json_object_validate",),
            selection_reason=f"tool_calling status={cap.get('status')}",
            capability_evidence_id=str(cap.get("capability_id") or evidence_id),
        )

    if _capability_partial(by_probe.get("json_object", {})):
        cap = by_probe["json_object"]
        return EnforcementSelection(
            mode="native_json_object_validate",
            schema_fingerprint=schema_fingerprint,
            fallback_modes_allowed=(),
            selection_reason=f"json_object status={cap.get('status')}",
            capability_evidence_id=str(cap.get("capability_id") or evidence_id),
        )

    if not contract_critical:
        return EnforcementSelection(
            mode="prompt_validate",
            schema_fingerprint=schema_fingerprint,
            fallback_modes_allowed=(),
            selection_reason="no native capability; non-contract-critical allows prompt_validate control",
            capability_evidence_id=evidence_id,
        )

    return EnforcementSelection(
        mode="unsupported",
        schema_fingerprint=schema_fingerprint,
        fallback_modes_allowed=(),
        selection_reason="no supported native enforcement; contract-critical fails closed",
        capability_evidence_id=evidence_id,
    )
