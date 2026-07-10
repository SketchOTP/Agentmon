"""Deterministic move recommendation (D-054) — mirrors frontend recommend-moves.ts."""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.schemas.moves import MoveSkill, MoveSkillUsage

EXCLUDED_STATUSES = frozenset(
    {"archived", "rejected", "tombstoned", "deprecated", "proposed"}
)

STATUS_BOOST: dict[str, int] = {
    "active": 8,
    "mastered": 8,
    "probation": 6,
    "candidate": 1,
}

STOP_WORDS = frozenset(
    {
        "the",
        "and",
        "for",
        "with",
        "this",
        "that",
        "from",
        "your",
        "have",
        "what",
        "when",
        "where",
        "which",
        "about",
        "into",
        "need",
        "help",
        "please",
        "task",
        "battle",
    }
)

_TOKEN_RE = re.compile(r"\b[a-z][a-z0-9_-]{2,}\b")


@dataclass(frozen=True)
class MoveRecommendation:
    skill_id: str
    score: float
    reasons: tuple[str, ...]


def _tokenize(text: str) -> list[str]:
    return [token for token in _TOKEN_RE.findall(text.lower()) if token not in STOP_WORDS]


def _score_move(prompt: str, skill: MoveSkill) -> MoveRecommendation | None:
    status = skill.status.lower()
    if status in EXCLUDED_STATUSES:
        return None

    prompt_tokens = set(_tokenize(prompt))
    if not prompt_tokens:
        return None

    reasons: list[str] = []
    score = float(STATUS_BOOST.get(status, 0))

    move_tokens = _tokenize(f"{skill.name} {skill.purpose}")
    matched_keywords = [token for token in move_tokens if token in prompt_tokens]
    if matched_keywords:
        score += len(matched_keywords) * 12
        reasons.append(f'Matched prompt keyword: "{matched_keywords[0]}"')

    domain = skill.domain.strip()
    domain_token = domain.lower()
    domain_in_prompt = False
    if domain_token and domain_token != "general":
        domain_in_prompt = domain_token in prompt.lower() or domain_token in prompt_tokens
        if domain_in_prompt:
            score += 15
            reasons.append(f"Domain match: {domain}")

    negative_count = skill.usage.hurt_count + skill.usage.irrelevant_count
    if negative_count > 0:
        score -= min(negative_count * 0.4, 4)
        if negative_count >= 2:
            reasons.append("Higher negative usage history")
    elif skill.usage.usage_count > 0:
        score += 1
        reasons.append("Low negative usage history")

    has_primary_match = bool(matched_keywords) or (
        domain_token != "general" and domain_in_prompt
    )
    if not has_primary_match or score < 6:
        return None

    return MoveRecommendation(
        skill_id=skill.id,
        score=score,
        reasons=tuple(dict.fromkeys(reasons)),
    )


def recommend_moves(prompt: str, skills: list[MoveSkill]) -> list[MoveRecommendation]:
    trimmed = prompt.strip()
    if not trimmed:
        return []

    recommendations = [
        item for skill in skills if (item := _score_move(trimmed, skill)) is not None
    ]
    recommendations.sort(key=lambda item: (-item.score, item.skill_id))
    return recommendations


def _skill(
    *,
    skill_id: str,
    name: str,
    purpose: str,
    domain: str = "general",
    status: str = "probation",
    usage: MoveSkillUsage | None = None,
) -> MoveSkill:
    return MoveSkill(
        id=skill_id,
        name=name,
        purpose=purpose,
        domain=domain,
        status=status,
        usage=usage or MoveSkillUsage(),
    )
