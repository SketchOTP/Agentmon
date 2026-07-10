"""Conservative read-only move lifecycle readiness from battle telemetry (D-055)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from app.schemas.moves import MoveSkillUsage

ReadinessLabel = str

MIN_RELIABLE_USAGE = 5
HARMFUL_HURT_COUNT = 2
HIGH_IRRELEVANT_RATE = 0.5
MIN_IRRELEVANT_FOR_REVIEW = 2
DORMANT_AFTER_DAYS = 30
RELIABLE_MIN_HELPED_RATE = 0.6
RELIABLE_MAX_NEGATIVE_RATE = 0.25


@dataclass(frozen=True)
class MoveReadiness:
    label: ReadinessLabel
    reason: str


def _parse_last_used(last_used_at: str | None) -> datetime | None:
    if not last_used_at:
        return None
    normalized = last_used_at.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def compute_move_readiness(
    usage: MoveSkillUsage,
    *,
    now: datetime | None = None,
) -> MoveReadiness:
    """Derive informational readiness from usage telemetry only — no skill mutation."""
    count = usage.usage_count
    helped = usage.helped_count
    hurt = usage.hurt_count
    irrelevant = usage.irrelevant_count

    if count <= 0:
        return MoveReadiness("unproven", "No battle usage yet.")

    if hurt >= HARMFUL_HURT_COUNT:
        return MoveReadiness("harmful", f"Repeated hurt outcomes ({hurt} hurt).")

    reference = now or datetime.now(UTC)
    last_used = _parse_last_used(usage.last_used_at)
    if last_used is not None:
        cutoff = reference - timedelta(days=DORMANT_AFTER_DAYS)
        if last_used < cutoff:
            return MoveReadiness(
                "dormant",
                f"No recent usage (last used {last_used.date().isoformat()}).",
            )

    irrelevant_rate = irrelevant / count
    if irrelevant >= MIN_IRRELEVANT_FOR_REVIEW and irrelevant_rate >= HIGH_IRRELEVANT_RATE:
        return MoveReadiness("needs_review", "High irrelevant rate.")

    if count >= MIN_RELIABLE_USAGE:
        helped_rate = helped / count
        negative_rate = (hurt + irrelevant) / count
        if (
            helped_rate >= RELIABLE_MIN_HELPED_RATE
            and hurt == 0
            and negative_rate <= RELIABLE_MAX_NEGATIVE_RATE
        ):
            return MoveReadiness(
                "reliable",
                f"{count} uses, {helped} helped, {hurt} hurt.",
            )

    if hurt >= 1:
        return MoveReadiness(
            "needs_review",
            f"Mixed outcomes ({helped} helped, {hurt} hurt).",
        )

    if count < MIN_RELIABLE_USAGE:
        return MoveReadiness("testing", f"{count} uses, not enough evidence.")

    return MoveReadiness("needs_review", "Mixed or weak evidence.")
