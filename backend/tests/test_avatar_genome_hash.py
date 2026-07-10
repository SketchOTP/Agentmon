"""AvatarGenome canonical hash and prompt determinism tests."""

from __future__ import annotations

from app.schemas.genomes import AvatarGenome, AvatarLockedTraits, AvatarMutableTraits
from app.services.avatar_genome_hash import (
    canonical_avatar_genome_dict,
    hash_avatar_genome,
    hash_canonical_payload,
)
from app.services.avatar_prompt import build_avatar_prompt


def _base_locked(**overrides: object) -> AvatarLockedTraits:
    defaults = {
        "base_species": "biped",
        "primary_color": "electric_blue",
        "signature_mark": "chest_gem",
        "style_lock": "cartoony_mascot",
        "forbidden_traits": ["realism", "text", "logos"],
        "core_silhouette": "compact_round",
    }
    defaults.update(overrides)
    return AvatarLockedTraits(**defaults)  # type: ignore[arg-type]


def _base_mutable(**overrides: object) -> AvatarMutableTraits:
    defaults = {
        "aura_strength": "moderate",
        "body_size": "medium",
        "posture": "upright",
        "mark_complexity": "simple",
        "skill_symbols": ["analyze", "summarize"],
        "badge_symbols": ["star", "bolt"],
    }
    defaults.update(overrides)
    return AvatarMutableTraits(**defaults)  # type: ignore[arg-type]


def _genome(**overrides: object) -> AvatarGenome:
    defaults = {
        "locked": _base_locked(),
        "mutable": _base_mutable(),
        "visual_vibe": "neon_comic",
        "body_details": {"eyes": "large_expressive", "hands": "mitt_paws", "mouth": "small"},
    }
    defaults.update(overrides)
    return AvatarGenome(**defaults)  # type: ignore[arg-type]


def test_hash_avatar_genome_returns_sha256_hex() -> None:
    digest = hash_avatar_genome(_genome())
    assert len(digest) == 64
    assert all(ch in "0123456789abcdef" for ch in digest)


def test_hash_is_stable_for_identical_genome() -> None:
    genome = _genome()
    assert hash_avatar_genome(genome) == hash_avatar_genome(genome)


def test_hash_ignores_permuted_list_order() -> None:
    a = _genome(
        locked=_base_locked(forbidden_traits=["text", "realism", "logos"]),
        mutable=_base_mutable(skill_symbols=["summarize", "analyze"], badge_symbols=["bolt", "star"]),
    )
    b = _genome(
        locked=_base_locked(forbidden_traits=["logos", "text", "realism"]),
        mutable=_base_mutable(skill_symbols=["analyze", "summarize"], badge_symbols=["star", "bolt"]),
    )
    assert hash_avatar_genome(a) == hash_avatar_genome(b)


def test_hash_ignores_body_details_key_order() -> None:
    a = _genome(body_details={"eyes": "large_expressive", "hands": "mitt_paws", "mouth": "small"})
    b = _genome(body_details={"mouth": "small", "eyes": "large_expressive", "hands": "mitt_paws"})
    assert hash_avatar_genome(a) == hash_avatar_genome(b)


def test_hash_excludes_transient_metadata_fields() -> None:
    payload = canonical_avatar_genome_dict(_genome())
    polluted = {
        **payload,
        "created_at": "2026-01-01T00:00:00Z",
        "updated_at": "2026-01-02T00:00:00Z",
        "last_verified_at": "2026-01-03T00:00:00Z",
        "embedding_metadata": {"model": "test"},
        "locked": {
            **payload["locked"],
            "embedding_hash": "abc123",
        },
    }
    assert hash_canonical_payload(polluted) == hash_avatar_genome(_genome())


def test_build_avatar_prompt_matches_across_permuted_inputs() -> None:
    a = _genome(
        locked=_base_locked(forbidden_traits=["watermarks", "realism", "text"]),
        mutable=_base_mutable(skill_symbols=["zap", "analyze"], badge_symbols=["moon", "star"]),
        body_details={"mouth": "small", "eyes": "wide", "hands": "mitt"},
    )
    b = _genome(
        locked=_base_locked(forbidden_traits=["text", "realism", "watermarks"]),
        mutable=_base_mutable(skill_symbols=["analyze", "zap"], badge_symbols=["star", "moon"]),
        body_details={"eyes": "wide", "hands": "mitt", "mouth": "small"},
    )
    prompt_a = build_avatar_prompt(a)
    prompt_b = build_avatar_prompt(b)
    assert prompt_a == prompt_b
    assert hash_avatar_genome(a) == hash_avatar_genome(b)
