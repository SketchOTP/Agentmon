"""Deterministic autonomous move selection for battles (D-058B)."""

from __future__ import annotations

from dataclasses import dataclass

from app.schemas.moves import MoveSkill
from app.services.move_recommendation_service import EXCLUDED_STATUSES, STATUS_BOOST, _tokenize

READINESS_BOOST: dict[str, int] = {
    "reliable": 10,
    "testing": 6,
    "unproven": 2,
    "needs_review": -4,
    "harmful": -100,
    "dormant": -2,
}

LIFECYCLE_PENALTY: dict[str, int] = {
    "candidate_for_quarantine": -20,
    "candidate_for_archive": -8,
    "needs_review": -4,
}

MIN_SELECT_SCORE = 6
PROBATION_MIN_SELECT_SCORE = 10
PROBATION_MAX_PER_SELECTION = 1


@dataclass(frozen=True)
class CandidateReview:
    skill_id: str
    decision: str
    reason: str


@dataclass(frozen=True)
class AutonomousMoveSelection:
    selection_mode: str
    selected_skill_ids: list[str]
    selection_reason: str
    candidate_reviews: tuple[CandidateReview, ...]


def _score_candidate(
    prompt: str,
    task_domain: str,
    skill: MoveSkill,
) -> tuple[float, str] | None:
    status = skill.status.lower()
    if status in EXCLUDED_STATUSES:
        return None

    readiness = skill.readiness_label.lower()
    if readiness == "harmful":
        return None

    if status == "probation":
        if skill.usage.hurt_count >= 1:
            return None
        if skill.usage.irrelevant_count >= 2:
            return None

    prompt_tokens = set(_tokenize(prompt))
    if not prompt_tokens:
        return None

    score = float(STATUS_BOOST.get(status, 0))
    score += float(READINESS_BOOST.get(readiness, 0))
    score += float(LIFECYCLE_PENALTY.get(skill.lifecycle_proposal, 0))

    reasons: list[str] = []
    move_tokens = _tokenize(f"{skill.name} {skill.purpose}")
    matched_keywords = [token for token in move_tokens if token in prompt_tokens]
    if matched_keywords:
        score += len(matched_keywords) * 12
        reasons.append(f'Prompt/domain match: "{matched_keywords[0]}"')

    domain_token = skill.domain.strip().lower()
    domain_in_prompt = False
    task_domain_token = task_domain.strip().lower()
    if domain_token and domain_token != "general":
        domain_in_prompt = (
            domain_token in prompt.lower()
            or domain_token in prompt_tokens
            or domain_token == task_domain_token
        )
        if domain_in_prompt:
            score += 15
            reasons.append(f"Domain match: {skill.domain}")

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
    if not has_primary_match:
        return None

    min_score = PROBATION_MIN_SELECT_SCORE if status == "probation" else MIN_SELECT_SCORE
    if score < min_score:
        return None

    if not reasons:
        reasons.append("Matched prompt with acceptable telemetry.")
    return score, "; ".join(reasons)


def select_moves_autonomously(
    *,
    prompt: str,
    task_type: str,
    task_domain: str,
    moves: list[MoveSkill],
    slot_capacity: int,
) -> AutonomousMoveSelection:
    """Pick up to slot_capacity moves without LLM calls — deterministic autonomy only."""
    _ = task_type  # reserved for future task-type weighting
    trimmed = prompt.strip()
    if not trimmed or slot_capacity <= 0 or not moves:
        return AutonomousMoveSelection(
            selection_mode="autonomous",
            selected_skill_ids=[],
            selection_reason="No relevant moves for this battle.",
            candidate_reviews=(),
        )

    scored: list[tuple[float, MoveSkill, str]] = []
    reviews: list[CandidateReview] = []

    for skill in moves:
        result = _score_candidate(trimmed, task_domain, skill)
        if result is None:
            reviews.append(
                CandidateReview(
                    skill_id=skill.id,
                    decision="rejected",
                    reason="No prompt/domain relevance or below autonomous threshold.",
                )
            )
            continue
        score, reason = result
        scored.append((score, skill, reason))

    def _status_rank(skill: MoveSkill) -> int:
        status = skill.status.lower()
        if status in {"active", "mastered"}:
            return 0
        if status == "probation":
            return 1
        return 2

    scored.sort(key=lambda item: (-item[0], _status_rank(item[1]), item[1].id))

    selected: list[tuple[float, MoveSkill, str]] = []
    probation_picked = 0
    for entry in scored:
        if len(selected) >= slot_capacity:
            break
        _, skill, _ = entry
        if skill.status.lower() == "probation":
            if probation_picked >= PROBATION_MAX_PER_SELECTION:
                reviews.append(
                    CandidateReview(
                        skill_id=skill.id,
                        decision="rejected",
                        reason="Probation move cap reached; prefer active reliable moves.",
                    )
                )
                continue
            probation_picked += 1
        selected.append(entry)

    selected_ids = [skill.id for _, skill, _ in selected]

    for _, skill, reason in selected:
        reviews.append(
            CandidateReview(skill_id=skill.id, decision="selected", reason=reason)
        )

    if not selected_ids:
        return AutonomousMoveSelection(
            selection_mode="autonomous",
            selected_skill_ids=[],
            selection_reason="No moves matched prompt relevance with acceptable telemetry.",
            candidate_reviews=tuple(reviews),
        )

    primary_reason = selected[0][2]
    return AutonomousMoveSelection(
        selection_mode="autonomous",
        selected_skill_ids=selected_ids,
        selection_reason=primary_reason,
        candidate_reviews=tuple(reviews),
    )
