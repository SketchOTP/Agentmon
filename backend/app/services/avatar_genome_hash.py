"""Canonical SHA-256 identity hash for AvatarGenome (input-side determinism only)."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from app.schemas.genomes import AvatarGenome

# ponytail: genome identity only — record/embedding metadata must not affect cache keys
_TRANSIENT_KEYS = frozenset(
    {
        "created_at",
        "updated_at",
        "last_verified_at",
        "embedding",
        "embedding_hash",
        "embedding_metadata",
        "embedding_json",
        "embedding_vector",
    }
)


def _canonicalize(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: _canonicalize(item)
            for key, item in sorted(value.items())
            if key not in _TRANSIENT_KEYS
        }
    if isinstance(value, list):
        items = [_canonicalize(item) for item in value]
        return sorted(items, key=_sort_key)
    return value


def _sort_key(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def canonical_avatar_genome_dict(genome: AvatarGenome) -> dict[str, Any]:
    """Return a recursively key-sorted, list-sorted genome dict for hashing."""
    return _canonicalize(genome.model_dump(mode="python"))


def hash_avatar_genome(genome: AvatarGenome) -> str:
    """Stable SHA-256 hex digest for avatar prompt/image cache keys."""
    return hash_canonical_payload(genome.model_dump(mode="python"))


def hash_canonical_payload(payload: dict[str, Any]) -> str:
    """Hash any genome-shaped dict after canonicalization and transient-field removal."""
    canonical = _canonicalize(payload)
    canonical_json = json.dumps(canonical, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(canonical_json.encode("utf-8")).hexdigest()
