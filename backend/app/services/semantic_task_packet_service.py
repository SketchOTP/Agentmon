"""SemanticTaskPacket@1 — deterministic typed task packets (D-101C/D)."""

from __future__ import annotations

import copy
import hashlib
import json
import re
from typing import Any, Mapping

from app.services.semantic_answer_representation import PACKET_ID, PACKET_VERSION

_HINT_PATTERNS = (
    re.compile(r"correct", re.I),
    re.compile(r"best[_-]?source", re.I),
    re.compile(r"pass(?:ing)?", re.I),
    re.compile(r"expected", re.I),
    re.compile(r"answer", re.I),
    re.compile(r"truth", re.I),
)

REQUIRED_PACKET_FIELDS = (
    "packet_version",
    "task_id",
    "task_category",
    "question",
    "evidence_items",
    "source_priority",
    "expected_answer_mode",
    "task_response_contract",
    "uncertainty_policy",
)

REQUIRED_EVIDENCE_FIELDS = ("evidence_id", "content", "source_label", "priority")


class SemanticTaskPacketError(ValueError):
    """Raised when a SemanticTaskPacket@1 is invalid."""


def evidence_id_for_index(index: int) -> str:
    """Deterministic identity-only evidence ID (E1, E2, …)."""
    if index < 0:
        raise SemanticTaskPacketError("evidence index must be non-negative")
    return f"E{index + 1}"


def evidence_id_has_hint(evidence_id: str) -> bool:
    return any(pattern.search(evidence_id) for pattern in _HINT_PATTERNS)


def validate_evidence_items(evidence_items: list[Mapping[str, Any]]) -> None:
    seen: set[str] = set()
    for item in evidence_items:
        if not isinstance(item, Mapping):
            raise SemanticTaskPacketError("evidence item must be an object")
        for field in REQUIRED_EVIDENCE_FIELDS:
            if field not in item:
                raise SemanticTaskPacketError(f"evidence missing field: {field}")
        eid = str(item["evidence_id"])
        if not eid:
            raise SemanticTaskPacketError("evidence_id must be non-empty")
        if evidence_id_has_hint(eid):
            raise SemanticTaskPacketError(f"evidence_id encodes semantic hint: {eid}")
        if eid in seen:
            raise SemanticTaskPacketError(f"duplicate evidence_id: {eid}")
        seen.add(eid)


def validate_semantic_task_packet(packet: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(packet, Mapping):
        raise SemanticTaskPacketError("packet must be an object")
    unknown = set(packet.keys()) - set(REQUIRED_PACKET_FIELDS)
    # allow frozen evaluation helpers on suite tasks but not on canonical packet
    allowed_extra = {
        "evaluation_contract",
        "truth_audit_required",
        "variant_id",
        "comparison_task_id",
        "task_index",
        "content_fingerprint",
        "conflicting_evidence_ids",
        "evidence_grounded",
        "render_citations",
    }
    bad = unknown - allowed_extra
    if bad:
        raise SemanticTaskPacketError(f"unknown packet fields: {sorted(bad)}")
    for field in REQUIRED_PACKET_FIELDS:
        if field not in packet:
            raise SemanticTaskPacketError(f"packet missing field: {field}")
    if str(packet["packet_version"]) != PACKET_VERSION:
        raise SemanticTaskPacketError("unsupported packet_version")
    mode = str(packet["expected_answer_mode"])
    if mode not in {"plain_text", "json"}:
        raise SemanticTaskPacketError(f"invalid expected_answer_mode: {mode}")
    evidence_items = list(packet["evidence_items"] or [])
    validate_evidence_items(evidence_items)
    contract = packet["task_response_contract"]
    if not isinstance(contract, Mapping):
        raise SemanticTaskPacketError("task_response_contract must be an object")
    contract_mode = str(contract.get("expected_output_mode") or mode)
    if contract_mode != mode:
        raise SemanticTaskPacketError("task_response_contract mode mismatch")
    return canonicalize_packet(packet)


def canonicalize_packet(packet: Mapping[str, Any]) -> dict[str, Any]:
    """Return an immutable deep copy of the canonical packet fields."""
    canonical = {
        "packet_version": PACKET_VERSION,
        "task_id": str(packet["task_id"]),
        "task_category": str(packet["task_category"]),
        "question": str(packet["question"]),
        "evidence_items": [
            {
                "evidence_id": str(item["evidence_id"]),
                "content": str(item["content"]),
                "source_label": str(item["source_label"]),
                "priority": int(item["priority"]),
            }
            for item in packet["evidence_items"]
        ],
        "source_priority": [str(x) for x in packet["source_priority"]],
        "expected_answer_mode": str(packet["expected_answer_mode"]),
        "task_response_contract": copy.deepcopy(dict(packet["task_response_contract"])),
        "uncertainty_policy": str(packet["uncertainty_policy"]),
    }
    return canonical


def packet_fingerprint(packet: Mapping[str, Any]) -> str:
    canonical = canonicalize_packet(packet)
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


def build_prompt_from_packet(packet: Mapping[str, Any]) -> str:
    """Deterministic user prompt from a typed packet (no LLM extraction)."""
    canonical = canonicalize_packet(packet)
    lines = [canonical["question"].rstrip(), "", "Evidence:"]
    for item in canonical["evidence_items"]:
        lines.append(
            f"- [{item['evidence_id']}] ({item['source_label']}, priority={item['priority']}): "
            f"{item['content']}"
        )
    if canonical["source_priority"]:
        lines.append("")
        lines.append("Source priority (highest first): " + ", ".join(canonical["source_priority"]))
    policy = canonical["uncertainty_policy"]
    if policy:
        lines.append("")
        lines.append(f"Uncertainty policy: {policy}.")
    mode = canonical["expected_answer_mode"]
    if mode == "json":
        lines.append("")
        lines.append("Respond with JSON matching the task response contract.")
    else:
        lines.append("")
        lines.append("Respond with plain text matching the task response contract.")
    return "\n".join(lines)


def evidence_id_set(packet: Mapping[str, Any]) -> set[str]:
    return {str(item["evidence_id"]) for item in packet["evidence_items"]}


def packet_identity() -> str:
    return PACKET_ID
