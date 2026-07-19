"""Read-only semantic framing audit for Main Agent context (D-100C)."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from app.services.golden_eval_execution_service import MAIN_SYSTEM
from app.services.main_agent_semantic_framing_service import (
    profile_fingerprint,
    resolve_profile,
)

_SELF_EVAL_MARKERS = (
    r"\bscore\b",
    r"\bgrade\b",
    r"\bverdict\b",
    r"\brubric\b",
    r"\bpass(?:ed)?\b",
    r"\bfail(?:ed)?\b",
    r"\bxp\b",
    r"self[- ]?evaluat",
    r"evaluate your (?:own )?answer",
)
_RUNTIME_COMMENTARY_MARKERS = (
    r"\bbattle\b",
    r"\bcampaign\b",
    r"\blearning cycle\b",
    r"\bprovider test",
    r"\bruntime state\b",
    r"\breflection\b",
)
_EVALUATOR_BOUNDARY_MARKERS = (
    r"\bevaluator\b",
    r"\btruth audit\b",
    r"\bjudgment\b",
    r"\bself[- ]?improv",
)
_DIRECT_ANSWER_MARKERS = (
    r"task executor",
    r"complete the user",
    r"direct response production",
    r"answer the question directly",
)

_AUDIT_CLASSIFICATIONS = frozenset(
    {
        "isolated_direct_task_role",
        "missing_direct_answer_stance",
        "ambiguous_executor_evaluator_boundary",
        "self_evaluation_language_present",
        "runtime_commentary_language_present",
        "category_role_missing",
        "task_role_conflict",
        "lesson_role_conflict",
        "move_role_conflict",
        "limited",
    }
)


def _stable_digest(payload: object) -> str:
    encoded = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


def _content_fingerprint(content: str) -> str:
    return _stable_digest({"content": content})[:32]


def _marker_hits(text: str, patterns: Sequence[str]) -> int:
    lowered = text.lower()
    return sum(1 for pattern in patterns if re.search(pattern, lowered))


@dataclass(frozen=True)
class FramingAuditInput:
    profile_id: str
    learned_constraints: Sequence[str] = ()
    selected_moves: Sequence[str] = ()
    response_contract_present: bool = False
    taxonomy_category: str = ""


@dataclass(frozen=True)
class SemanticFramingAudit:
    framing_fingerprint: str
    components: tuple[dict[str, Any], ...]
    self_evaluation_risk: str
    task_role_clarity: str
    classifications: tuple[str, ...]
    decision: str

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "framing_fingerprint": self.framing_fingerprint,
            "components": list(self.components),
            "self_evaluation_risk": self.self_evaluation_risk,
            "task_role_clarity": self.task_role_clarity,
            "classifications": list(self.classifications),
            "decision": self.decision,
        }


def _risk_level(hits: int) -> str:
    if hits >= 3:
        return "high"
    if hits >= 1:
        return "medium"
    return "low"


def _clarity_level(direct_hits: int, boundary_hits: int) -> str:
    if direct_hits >= 1 and boundary_hits == 0:
        return "clear"
    if direct_hits >= 1 and boundary_hits >= 1:
        return "mixed"
    if boundary_hits >= 2:
        return "ambiguous"
    return "unclear"


def audit_semantic_framing(
    *,
    profile_id: str = "generic-agentmon@1",
    learned_constraints: Sequence[str] = (),
    selected_moves: Sequence[str] = (),
    response_contract_present: bool = False,
    taxonomy_category: str = "",
    base_governance: str = MAIN_SYSTEM,
) -> SemanticFramingAudit:
    """Inspect safe metadata only — no full hidden prompts in output."""
    profile = resolve_profile(profile_id)
    components: list[dict[str, Any]] = [
        {
            "component": "agent_identity",
            "present": bool(base_governance.strip()),
            "fingerprint": _content_fingerprint(base_governance),
        },
        {
            "component": "task_execution_stance",
            "present": bool(profile.instruction.strip()),
            "fingerprint": profile_fingerprint(profile_id),
        },
        {
            "component": "response_contract",
            "present": response_contract_present,
        },
        {
            "component": "learned_constraints",
            "present": bool(learned_constraints),
            "fingerprint": _content_fingerprint("\n".join(learned_constraints))
            if learned_constraints
            else "",
        },
        {
            "component": "selected_moves",
            "present": bool(selected_moves),
            "fingerprint": _content_fingerprint("\n".join(selected_moves)) if selected_moves else "",
        },
    ]

    combined_safe = "\n".join(
        [
            base_governance,
            profile.instruction,
            "\n".join(learned_constraints),
            "\n".join(selected_moves),
        ]
    )

    self_eval_hits = _marker_hits(combined_safe, _SELF_EVAL_MARKERS)
    runtime_hits = _marker_hits(combined_safe, _RUNTIME_COMMENTARY_MARKERS)
    boundary_hits = _marker_hits(combined_safe, _EVALUATOR_BOUNDARY_MARKERS)
    direct_hits = _marker_hits(combined_safe, _DIRECT_ANSWER_MARKERS)

    classifications: list[str] = []
    if not profile.instruction.strip():
        classifications.append("missing_direct_answer_stance")
    elif direct_hits >= 1 and boundary_hits == 0:
        classifications.append("isolated_direct_task_role")

    if boundary_hits >= 2 or (boundary_hits >= 1 and direct_hits == 0):
        classifications.append("ambiguous_executor_evaluator_boundary")

    if self_eval_hits >= 2:
        classifications.append("self_evaluation_language_present")

    if runtime_hits >= 1:
        classifications.append("runtime_commentary_language_present")

    category = taxonomy_category.strip().lower()
    if category and profile.profile_id.endswith("specialist@1"):
        if category not in profile.allowed_categories:
            classifications.append("category_role_missing")

    for lesson in learned_constraints:
        if _marker_hits(lesson, _EVALUATOR_BOUNDARY_MARKERS) >= 2:
            classifications.append("lesson_role_conflict")
            break

    for move in selected_moves:
        if _marker_hits(move, _EVALUATOR_BOUNDARY_MARKERS) >= 1:
            classifications.append("move_role_conflict")
            break

    if profile.instruction.strip() and boundary_hits >= 3:
        classifications.append("task_role_conflict")

    if not classifications:
        classifications.append("limited")

    priority = (
        "task_role_conflict",
        "lesson_role_conflict",
        "move_role_conflict",
        "ambiguous_executor_evaluator_boundary",
        "self_evaluation_language_present",
        "runtime_commentary_language_present",
        "missing_direct_answer_stance",
        "category_role_missing",
        "isolated_direct_task_role",
        "limited",
    )
    ordered = tuple(dict.fromkeys(c for c in classifications if c in _AUDIT_CLASSIFICATIONS))
    decision = next((item for item in priority if item in ordered), ordered[-1] if ordered else "limited")

    framing_fingerprint = _stable_digest(
        {
            "profile_id": profile_id,
            "profile_fingerprint": profile_fingerprint(profile_id),
            "components": components,
            "classifications": list(ordered),
        }
    )[:32]

    return SemanticFramingAudit(
        framing_fingerprint=framing_fingerprint,
        components=tuple(components),
        self_evaluation_risk=_risk_level(self_eval_hits),
        task_role_clarity=_clarity_level(direct_hits, boundary_hits),
        classifications=ordered,
        decision=decision,
    )


class MainAgentSemanticFramingAuditService:
    """Read-only audit entry point for API and comparison orchestration."""

    def audit_profile_context(
        self,
        audit_input: FramingAuditInput,
        *,
        base_governance: str = MAIN_SYSTEM,
    ) -> SemanticFramingAudit:
        return audit_semantic_framing(
            profile_id=audit_input.profile_id,
            learned_constraints=audit_input.learned_constraints,
            selected_moves=audit_input.selected_moves,
            response_contract_present=audit_input.response_contract_present,
            taxonomy_category=audit_input.taxonomy_category,
            base_governance=base_governance,
        )

    def audit_to_public_dict(
        self,
        audit_input: FramingAuditInput,
        *,
        base_governance: str = MAIN_SYSTEM,
    ) -> dict[str, Any]:
        return self.audit_profile_context(
            audit_input, base_governance=base_governance
        ).to_public_dict()
