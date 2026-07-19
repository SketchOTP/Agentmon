"""Immutable semantic task-framing profiles for D-100."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from typing import Any

REGISTERED_PROFILES = frozenset(
    {
        "generic-agentmon@1",
        "direct-answerer@1",
        "formatting-specialist@1",
        "factual-evidence-specialist@1",
        "format-and-evidence-specialist@1",
    }
)

REGISTERED_PROFILE_IDS = REGISTERED_PROFILES

COMPARISON_ARMS = frozenset({"generic", "direct_answerer", "category_specialist"})

_DIRECT_ANSWERER_INSTRUCTION = (
    "You are the task executor.\n\n"
    "Complete the user's task directly.\n\n"
    "Do not evaluate, grade, score, audit, or review your own answer.\n"
    "Do not report whether your answer passes.\n"
    "Do not describe the evaluation process.\n"
    "Do not produce evaluator metadata unless the task explicitly requests it.\n"
    "External systems perform evaluation, truth auditing, XP calculation, and learning after your answer.\n\n"
    "Return only the task answer in the required response contract."
)

_FORMATTING_SPECIALIST_INSTRUCTION = (
    "Your role in this task is direct response production under an explicit output contract.\n\n"
    "Determine the requested content, then express that content exactly in the required format.\n\n"
    "Do not evaluate your own work.\n"
    "Do not emit scoring, verdict, rubric, audit, XP, confidence, or pass/fail metadata unless explicitly requested by the task.\n"
    "Do not discuss the response contract.\n"
    "Do not describe your process.\n"
    "Do not add explanatory material outside the required output."
)

_FACTUAL_SPECIALIST_INSTRUCTION = (
    "Your role in this task is to answer the question directly using the supplied evidence.\n\n"
    "Use only claims supported by the task evidence or clearly established context.\n"
    "Resolve contradictions using the stated source priority.\n"
    "When evidence is insufficient, state the uncertainty required by the task.\n"
    "Do not evaluate, grade, score, audit, or review your own answer.\n"
    "Do not emit evaluator metadata.\n"
    "Return the answer through the required response contract."
)

_COMBINED_SPECIALIST_INSTRUCTION = (
    f"{_FORMATTING_SPECIALIST_INSTRUCTION}\n\n{_FACTUAL_SPECIALIST_INSTRUCTION}"
)

_EVALUATOR_MOVE_MARKERS = (
    "evaluation score",
    "return an evaluation",
    "grade every output",
    "score your answer",
    "verdict for your response",
)
_SELF_EVAL_LESSON_MARKERS = (
    "evaluate your own",
    "self-assess",
    "score every answer",
    "return a verdict",
    "evaluation score",
    "return an evaluation",
)


@dataclass(frozen=True)
class SemanticFramingProfile:
    profile_id: str
    instruction: str
    allowed_categories: frozenset[str]


_PROFILES: dict[str, SemanticFramingProfile] = {
    "generic-agentmon@1": SemanticFramingProfile(
        profile_id="generic-agentmon@1",
        instruction="",
        allowed_categories=frozenset(
            {"formatting", "simple_factual", "combined_formatting_factual"}
        ),
    ),
    "direct-answerer@1": SemanticFramingProfile(
        profile_id="direct-answerer@1",
        instruction=_DIRECT_ANSWERER_INSTRUCTION,
        allowed_categories=frozenset(
            {"formatting", "simple_factual", "combined_formatting_factual"}
        ),
    ),
    "formatting-specialist@1": SemanticFramingProfile(
        profile_id="formatting-specialist@1",
        instruction=_FORMATTING_SPECIALIST_INSTRUCTION,
        allowed_categories=frozenset({"formatting", "combined_formatting_factual"}),
    ),
    "factual-evidence-specialist@1": SemanticFramingProfile(
        profile_id="factual-evidence-specialist@1",
        instruction=_FACTUAL_SPECIALIST_INSTRUCTION,
        allowed_categories=frozenset({"simple_factual", "combined_formatting_factual"}),
    ),
    "format-and-evidence-specialist@1": SemanticFramingProfile(
        profile_id="format-and-evidence-specialist@1",
        instruction=_COMBINED_SPECIALIST_INSTRUCTION,
        allowed_categories=frozenset({"combined_formatting_factual"}),
    ),
}


def _stable_digest(payload: object) -> str:
    encoded = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


def resolve_profile(profile_id: str) -> SemanticFramingProfile:
    if profile_id not in REGISTERED_PROFILES:
        raise ValueError(f"unregistered_profile:{profile_id}")
    return _PROFILES[profile_id]


def profile_fingerprint(profile_id: str) -> str:
    profile = resolve_profile(profile_id)
    return _stable_digest(
        {"profile_id": profile.profile_id, "instruction": profile.instruction}
    )[:32]


def list_registered_profiles() -> list[dict[str, str]]:
    return [
        {
            "profile_id": profile_id,
            "fingerprint": profile_fingerprint(profile_id),
            "allowed_categories": sorted(_PROFILES[profile_id].allowed_categories),
        }
        for profile_id in sorted(REGISTERED_PROFILES)
    ]


def reject_arbitrary_framing_text(text: str, *, profile_id: str | None = None) -> None:
    """Reject API or campaign records that supply unregistered runtime framing text."""
    if not text or not text.strip():
        return
    if profile_id and profile_id in REGISTERED_PROFILES:
        if text.strip() == resolve_profile(profile_id).instruction.strip():
            return
    raise ValueError("arbitrary_runtime_framing_text_rejected")


def category_profile_for_arm(arm: str, taxonomy_category: str) -> str:
    if arm == "generic":
        return "generic-agentmon@1"
    if arm == "direct_answerer":
        return "direct-answerer@1"
    if arm != "category_specialist":
        raise ValueError(f"unsupported_comparison_arm:{arm}")
    category = taxonomy_category.strip().lower()
    if category == "formatting":
        return "formatting-specialist@1"
    if category == "simple_factual":
        return "factual-evidence-specialist@1"
    if category == "combined_formatting_factual":
        return "format-and-evidence-specialist@1"
    raise ValueError(f"category_profile_mismatch:{taxonomy_category}")


def compile_main_agent_system_with_framing(
    *,
    base_system: str,
    agent_name: str,
    profile_id: str,
    response_contract_addon: str = "",
    learned_constraints_addon: str = "",
    skill_system_addon: str = "",
) -> str:
    """Precedence: governance → semantic framing → contract → lessons → moves."""
    profile = resolve_profile(profile_id)
    system = f"{base_system.strip()}\nAgent name: {agent_name}"
    if profile.instruction.strip():
        system = f"{system}\n\n{profile.instruction.strip()}"
    for addon in (
        response_contract_addon,
        learned_constraints_addon,
        skill_system_addon,
    ):
        if addon.strip():
            system = f"{system}\n\n{addon.strip()}"
    return system


def detect_framing_conflicts(
    profile_id: str,
    taxonomy_category: str,
    learned_constraints: list[str] | tuple[str, ...] | None = None,
    selected_moves: list[str] | tuple[str, ...] | None = None,
    governance_text: str = "",
    *,
    response_contract_addon: str = "",
    active_profile_ids: list[str] | tuple[str, ...] | None = None,
) -> tuple[bool, list[str], str]:
    conflicts: list[str] = []
    try:
        profile = resolve_profile(profile_id)
    except ValueError:
        return True, ["unregistered_profile"], "blocked_framing_conflict"

    if active_profile_ids and len([p for p in active_profile_ids if p]) > 1:
        conflicts.append("multiple_active_profiles")

    category = taxonomy_category.strip().lower()
    if category and category not in profile.allowed_categories:
        conflicts.append("category_profile_mismatch")

    lessons = [text.lower() for text in (learned_constraints or []) if text.strip()]
    moves = [text.lower() for text in (selected_moves or []) if text.strip()]
    governance = governance_text.lower()
    contract = response_contract_addon.lower()

    if profile_id != "generic-agentmon@1" and "do not evaluate" in profile.instruction.lower():
        for lesson in lessons:
            if any(marker in lesson for marker in _SELF_EVAL_LESSON_MARKERS):
                conflicts.append("framing_lesson_conflict")
                break
        for move in moves:
            if any(marker in move for marker in _EVALUATOR_MOVE_MARKERS):
                conflicts.append("framing_move_conflict")
                break

    if contract and (
        "evaluate your own" in contract
        or "include your score" in contract
        or "return a verdict" in contract
    ):
        conflicts.append("framing_contract_conflict")

    if governance and profile.instruction:
        if re.search(r"\bevaluate your (own )?answer\b", governance):
            conflicts.append("framing_governance_conflict")

    blocked = bool(conflicts)
    decision = "blocked_framing_conflict" if blocked else "eligible"
    return blocked, list(dict.fromkeys(conflicts)), decision


def framing_profile_metadata(profile_id: str) -> dict[str, Any]:
    profile = resolve_profile(profile_id)
    return {
        "profile_id": profile.profile_id,
        "fingerprint": profile_fingerprint(profile_id),
        "allowed_categories": sorted(profile.allowed_categories),
        "is_canonical_control": not profile.instruction.strip(),
    }
