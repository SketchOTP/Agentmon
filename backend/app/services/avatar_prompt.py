"""Deterministic avatar prompt builder from AvatarGenome."""

from __future__ import annotations

from app.schemas.genomes import AvatarGenome
from app.services.avatar_genome_hash import hash_avatar_genome

__all__ = ["build_avatar_prompt", "hash_avatar_genome"]


_STYLE_DIRECTIVES = (
    "original cartoony mascot creature",
    "cel shading",
    "bold black outlines",
    "full body",
    "no realism",
    "no text",
    "no logos",
    "no watermarks",
)


def build_avatar_prompt(genome: AvatarGenome) -> str:
    """Build a deterministic text prompt from an avatar genome."""
    locked = genome.locked
    mutable = genome.mutable
    details = genome.body_details

    segments: list[str] = [
        ", ".join(_STYLE_DIRECTIVES) + ".",
        f"Base species: {locked.base_species}.",
        f"Primary color palette: {locked.primary_color}.",
        f"Core silhouette: {locked.core_silhouette}.",
        f"Signature mark: {locked.signature_mark}.",
        f"Style lock: {locked.style_lock}.",
    ]

    if genome.visual_vibe:
        segments.append(f"Visual vibe: {genome.visual_vibe}.")

    for key in sorted(details):
        segments.append(f"{key.replace('_', ' ').title()}: {details[key]}.")

    segments.extend(
        [
            f"Aura strength: {mutable.aura_strength}.",
            f"Body size: {mutable.body_size}.",
            f"Posture: {mutable.posture}.",
            f"Mark complexity: {mutable.mark_complexity}.",
        ]
    )

    if mutable.skill_symbols:
        segments.append(f"Skill symbols: {', '.join(sorted(mutable.skill_symbols))}.")

    if mutable.badge_symbols:
        segments.append(f"Badge symbols: {', '.join(sorted(mutable.badge_symbols))}.")

    if mutable.evolution_features:
        segments.append(
            f"Evolution features: {', '.join(sorted(mutable.evolution_features))}."
        )

    if locked.forbidden_traits:
        segments.append(f"Avoid: {', '.join(sorted(locked.forbidden_traits))}.")

    return " ".join(segments)
