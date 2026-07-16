"""Deterministic SemanticAnswerPayload@1 renderer (D-102L)."""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from typing import Any, Mapping

from app.services.semantic_micro_operations import (
    MICRO_RENDERER_VERSION,
    answer_payload_fingerprint,
    rendered_answer_fingerprint,
)


@dataclass
class MicroRenderResult:
    success: bool
    rendered_answer: Any | None
    errors: list[str] = field(default_factory=list)
    fingerprints: dict[str, str] = field(default_factory=dict)
    mutation_metrics: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "success": self.success,
            "rendered_answer": self.rendered_answer,
            "errors": list(self.errors),
            "fingerprints": dict(self.fingerprints),
            "mutation_metrics": dict(self.mutation_metrics),
            "renderer_version": MICRO_RENDERER_VERSION,
        }


def _zero_mutations() -> dict[str, int]:
    return {
        "runtime_invented_claim_count": 0,
        "runtime_added_payload_field_count": 0,
        "runtime_removed_payload_field_count": 0,
        "runtime_changed_payload_value_count": 0,
        "runtime_added_uncertainty_count": 0,
        "runtime_added_citation_count": 0,
    }


def render_semantic_answer_payload(
    payload: Mapping[str, Any],
    *,
    packet: Mapping[str, Any] | None = None,
) -> MicroRenderResult:
    """Render SemanticAnswerPayload@1 exactly; no uncertainty, citations, or mutations."""
    _ = packet  # reserved for future contracted citation metadata only
    mutations = _zero_mutations()
    errors: list[str] = []

    if not isinstance(payload, Mapping):
        return MicroRenderResult(success=False, rendered_answer=None, errors=["payload_missing"])

    mode = payload.get("mode")
    plain = payload.get("plain_text")
    json_payload = payload.get("json")

    before_fp = answer_payload_fingerprint(payload)
    rendered: Any | None = None

    if mode == "plain_text":
        if not isinstance(plain, str) or plain == "":
            errors.append("plain_text_missing")
        elif json_payload is not None:
            errors.append("json_must_be_null_for_plain_text")
        else:
            rendered = plain
    elif mode == "json":
        if json_payload is None:
            errors.append("json_missing")
        elif plain is not None:
            errors.append("plain_text_must_be_null_for_json")
        else:
            rendered = copy.deepcopy(json_payload)
    else:
        errors.append("invalid_payload_mode")

    after_payload = {
        "version": payload.get("version"),
        "mode": mode,
        "plain_text": plain,
        "json": copy.deepcopy(json_payload) if json_payload is not None else None,
    }
    after_fp = answer_payload_fingerprint(after_payload)
    if after_fp != before_fp:
        mutations["runtime_changed_payload_value_count"] = 1
        errors.append("payload_mutated_during_render")

    if rendered is not None and not errors:
        if mode == "plain_text" and rendered != plain:
            mutations["runtime_changed_payload_value_count"] = 1
            errors.append("rendered_plain_text_mismatch")
        if mode == "json":
            if json.dumps(rendered, sort_keys=True, default=str) != json.dumps(
                json_payload, sort_keys=True, default=str
            ):
                mutations["runtime_changed_payload_value_count"] = 1
                errors.append("rendered_json_mismatch")

    fps = {
        "semantic_answer_payload": before_fp,
        "rendered_answer": rendered_answer_fingerprint(rendered) if rendered is not None else "",
    }

    return MicroRenderResult(
        success=len(errors) == 0 and rendered is not None,
        rendered_answer=rendered if not errors else None,
        errors=errors,
        fingerprints=fps,
        mutation_metrics=mutations,
    )


def renderer_version() -> str:
    return MICRO_RENDERER_VERSION
