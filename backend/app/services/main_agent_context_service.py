"""Canonical Main Agent learned-constraints context compiler (D-095K/L)."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from app.remediation.failure_lesson_policy import (
    DEFAULT_FAILURE_LESSON_POLICY,
    FailureLessonPolicy,
)
from app.services.failure_lesson_retrieval_service import RetrievedFailureLesson

_SECTION_HEADER = "LEARNED CONSTRAINTS"


def _stable_digest(payload: object) -> str:
    encoded = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


def build_learned_constraints_section(
    lessons: list[RetrievedFailureLesson],
    *,
    policy: FailureLessonPolicy | None = None,
) -> str:
    """Compile bounded learned constraints — generalized instructions only."""
    policy = policy or DEFAULT_FAILURE_LESSON_POLICY
    if not lessons:
        return ""
    lines: list[str] = [_SECTION_HEADER, ""]
    char_budget = policy.maximum_instruction_characters * policy.maximum_lessons_per_battle
    used = len(_SECTION_HEADER) + 2
    for lesson in lessons[: policy.maximum_lessons_per_battle]:
        text = lesson.generalized_instruction.strip()
        if not text:
            continue
        bullet = f"- {text[: policy.maximum_instruction_characters]}"
        if used + len(bullet) + 1 > char_budget:
            break
        lines.append(bullet)
        used += len(bullet) + 1
    if len(lines) <= 2:
        return ""
    return "\n".join(lines)


def context_fingerprint(
    lessons: list[RetrievedFailureLesson],
    *,
    policy: FailureLessonPolicy | None = None,
) -> str:
    policy = policy or DEFAULT_FAILURE_LESSON_POLICY
    return _stable_digest(
        {
            "compiler_version": policy.context_compiler_version,
            "lesson_ids": [lesson.lesson_id for lesson in lessons],
            "instructions": [lesson.generalized_instruction for lesson in lessons],
        }
    )[:32]


def compile_main_agent_system(
    *,
    base_system: str,
    agent_name: str,
    response_contract_addon: str = "",
    learned_constraints_addon: str,
    skill_system_addon: str,
) -> str:
    """Governance-compatible prompt order: base → contract → learned constraints → skills."""
    system = f"{base_system}\nAgent name: {agent_name}"
    for addon in (
        response_contract_addon,
        learned_constraints_addon,
        skill_system_addon,
    ):
        if addon.strip():
            system = f"{system}\n\n{addon.strip()}"
    return system


def learned_constraints_metadata(
    lessons: list[RetrievedFailureLesson],
    *,
    context_fp: str,
) -> dict[str, Any]:
    return {
        "lesson_ids": [lesson.lesson_id for lesson in lessons],
        "context_fingerprint": context_fp,
        "lesson_count": len(lessons),
    }
