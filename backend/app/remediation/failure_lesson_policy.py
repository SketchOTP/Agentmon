"""Bounded failure-lesson policy (D-095K)."""

from __future__ import annotations

from dataclasses import dataclass

CONTEXT_COMPILER_VERSION = "1"
LESSON_SCHEMA_VERSION = "1"

_PASS_VERDICTS = frozenset({"excellent", "pass"})
_TRUSTED_PECE_DECISIONS = frozenset({"trusted", "watch"})


@dataclass(frozen=True)
class FailureLessonPolicy:
    maximum_lessons_per_battle: int = 3
    maximum_instruction_characters: int = 700
    maximum_evidence_metadata_in_context: int = 0
    maximum_duplicate_capability_lessons: int = 1
    allow_watch_status_lessons: bool = True
    schema_version: str = LESSON_SCHEMA_VERSION
    context_compiler_version: str = CONTEXT_COMPILER_VERSION


DEFAULT_FAILURE_LESSON_POLICY = FailureLessonPolicy()
