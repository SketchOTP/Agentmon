"""Deterministic move recommendation tests (D-054)."""

from __future__ import annotations

from app.schemas.moves import MoveSkillUsage
from app.services.move_recommendation_service import _skill, recommend_moves


def test_relevant_move_suggested_for_matching_prompt_keyword() -> None:
    skills = [
        _skill(
            skill_id="debug-move",
            name="Debug Checklist",
            purpose="Step through debugging checklist before answering.",
            domain="coding",
            status="probation",
        ),
        _skill(
            skill_id="recipe-move",
            name="Recipe Formatter",
            purpose="Format cooking steps clearly.",
            domain="cooking",
            status="probation",
        ),
    ]

    recommendations = recommend_moves("Help me debug this Python error", skills)

    assert [item.skill_id for item in recommendations] == ["debug-move"]
    assert any("Matched prompt keyword" in reason for item in recommendations for reason in item.reasons)


def test_irrelevant_move_not_suggested_without_match() -> None:
    skills = [
        _skill(
            skill_id="recipe-move",
            name="Recipe Formatter",
            purpose="Format cooking steps clearly.",
            domain="cooking",
            status="probation",
        ),
    ]

    recommendations = recommend_moves("What is the capital of France?", skills)

    assert recommendations == []


def test_archived_rejected_tombstoned_deprecated_moves_excluded() -> None:
    skills = [
        _skill(
            skill_id="archived",
            name="Debug Archived",
            purpose="debug step by step",
            status="archived",
        ),
        _skill(
            skill_id="rejected",
            name="Debug Rejected",
            purpose="debug step by step",
            status="rejected",
        ),
        _skill(
            skill_id="tombstoned",
            name="Debug Tombstoned",
            purpose="debug step by step",
            status="tombstoned",
        ),
        _skill(
            skill_id="deprecated",
            name="Debug Deprecated",
            purpose="debug step by step",
            status="deprecated",
        ),
    ]

    recommendations = recommend_moves("debug this failure", skills)

    assert recommendations == []


def test_prefers_probation_over_candidate_when_both_match() -> None:
    skills = [
        _skill(
            skill_id="candidate",
            name="Debug Helper",
            purpose="debug checklist",
            status="candidate",
        ),
        _skill(
            skill_id="probation",
            name="Debug Helper Pro",
            purpose="debug checklist",
            status="probation",
        ),
    ]

    recommendations = recommend_moves("debug this issue", skills)

    assert [item.skill_id for item in recommendations] == ["probation", "candidate"]


def test_penalizes_high_negative_usage_as_weak_tie_breaker() -> None:
    low_negative = _skill(
        skill_id="low-neg",
        name="Debug Move",
        purpose="debug checklist",
        status="probation",
        usage=MoveSkillUsage(hurt_count=0, irrelevant_count=0, usage_count=3, helped_count=2),
    )
    high_negative = _skill(
        skill_id="high-neg",
        name="Debug Move Alt",
        purpose="debug checklist",
        status="probation",
        usage=MoveSkillUsage(hurt_count=3, irrelevant_count=2, usage_count=5),
    )

    recommendations = recommend_moves("debug checklist", [high_negative, low_negative])

    assert recommendations[0].skill_id == "low-neg"
    assert any("Low negative usage history" in reason for reason in recommendations[0].reasons)
