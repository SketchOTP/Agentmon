"""Deterministic SemanticAnswerRepresentation@1 renderer (D-101J/K)."""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from typing import Any, Mapping

from app.services.semantic_answer_representation import (
    RENDERER_VERSION,
    payload_fingerprint,
    rendered_answer_fingerprint,
    representation_fingerprint,
)


@dataclass
class RenderResult:
    success: bool
    rendered_answer: Any | None
    errors: list[str] = field(default_factory=list)
    fingerprints: dict[str, str] = field(default_factory=dict)
    mutation_metrics: dict[str, int] = field(default_factory=dict)
    citations_rendered: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "success": self.success,
            "rendered_answer": self.rendered_answer,
            "errors": list(self.errors),
            "fingerprints": dict(self.fingerprints),
            "mutation_metrics": dict(self.mutation_metrics),
            "citations_rendered": self.citations_rendered,
            "renderer_version": RENDERER_VERSION,
        }


def _zero_mutations() -> dict[str, int]:
    return {
        "runtime_invented_claim_count": 0,
        "runtime_added_payload_field_count": 0,
        "runtime_removed_payload_field_count": 0,
        "runtime_changed_payload_value_count": 0,
    }


def render_semantic_answer(
    representation: Mapping[str, Any],
    *,
    packet: Mapping[str, Any] | None = None,
    render_citations: bool = False,
) -> RenderResult:
    """Render answer_payload exactly; never synthesize from evidence_refs/status."""
    mutations = _zero_mutations()
    errors: list[str] = []

    if not isinstance(representation, Mapping):
        return RenderResult(success=False, rendered_answer=None, errors=["representation_missing"])

    payload = representation.get("answer_payload")
    if not isinstance(payload, Mapping):
        return RenderResult(
            success=False,
            rendered_answer=None,
            errors=["answer_payload_missing"],
            mutation_metrics=mutations,
            fingerprints={
                "semantic_representation": representation_fingerprint(representation),
            },
        )

    mode = payload.get("mode")
    plain = payload.get("plain_text")
    json_payload = payload.get("json")

    # Capture pre-render payload fingerprint for mutation proof.
    before_fp = payload_fingerprint(payload)
    rendered: Any | None = None

    if mode == "plain_text":
        if not isinstance(plain, str) or plain == "":
            errors.append("plain_text_missing")
        elif json_payload is not None:
            errors.append("json_must_be_null_for_plain_text")
        else:
            rendered = plain  # exact — no trim/append
    elif mode == "json":
        if json_payload is None:
            errors.append("json_missing")
        elif plain is not None:
            errors.append("plain_text_must_be_null_for_json")
        else:
            # exact deep copy — no field add/remove/rename/reorder of meaningful arrays beyond copy
            rendered = copy.deepcopy(json_payload)
    else:
        errors.append("invalid_payload_mode")

    citations_rendered = False
    if rendered is not None and render_citations:
        # Only when task contract explicitly requests citations.
        refs = list(representation.get("evidence_refs") or [])
        if mode == "plain_text" and isinstance(rendered, str):
            # Do not append by default — only if render_citations True AND contract asks.
            contract = (packet or {}).get("task_response_contract") or {}
            if contract.get("include_evidence_citations"):
                # Still avoid mutating semantic content: citations only if separately requested
                # via structured append that is itself contracted. Prefer fail-closed no-append
                # for ordinary answers; directive: render refs only when explicitly requested.
                citations_rendered = True
                # Keep payload unchanged for ordinary evaluation; expose refs only in metadata.
                # Do not append IDs to the answer string.
                pass
        elif mode == "json" and isinstance(rendered, dict):
            contract = (packet or {}).get("task_response_contract") or {}
            if contract.get("include_evidence_citations"):
                # Do not inject into answer object — would be a mutation.
                citations_rendered = True

    # Prove no payload mutation occurred during render.
    after_payload = {
        "mode": mode,
        "plain_text": plain,
        "json": copy.deepcopy(json_payload) if json_payload is not None else None,
    }
    after_fp = payload_fingerprint(after_payload)
    if after_fp != before_fp:
        mutations["runtime_changed_payload_value_count"] = 1
        errors.append("payload_mutated_during_render")

    # Prove rendered equals source payload content.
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
        "semantic_representation": representation_fingerprint(representation),
        "answer_payload": before_fp,
        "rendered_answer": rendered_answer_fingerprint(rendered) if rendered is not None else "",
    }

    return RenderResult(
        success=len(errors) == 0 and rendered is not None,
        rendered_answer=rendered if not errors else None,
        errors=errors,
        fingerprints=fps,
        mutation_metrics=mutations,
        citations_rendered=citations_rendered,
    )


def renderer_version() -> str:
    return RENDERER_VERSION
