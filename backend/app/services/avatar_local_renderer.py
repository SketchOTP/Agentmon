"""Deterministic local PNG renderer for avatar genomes (stdlib only)."""

from __future__ import annotations

import struct
import zlib

from app.schemas.genomes import AvatarGenome
from app.services.avatar_genome_hash import hash_avatar_genome

_WIDTH = 64
_HEIGHT = 64


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    payload = tag + data
    crc = zlib.crc32(payload) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + payload + struct.pack(">I", crc)


def _hash_rgb(digest_hex: str, offset: int) -> tuple[int, int, int]:
    start = (offset * 2) % (len(digest_hex) - 6)
    chunk = digest_hex[start : start + 6]
    r = int(chunk[0:2], 16)
    g = int(chunk[2:4], 16)
    b = int(chunk[4:6], 16)
    return r, g, b


def render_avatar_png_bytes(genome: AvatarGenome) -> bytes:
    """Render a small deterministic PNG from genome hash (ponytail: not provider art)."""
    digest = hash_avatar_genome(genome)
    primary = _hash_rgb(digest, 0)
    accent = _hash_rgb(digest, 3)
    raw_rows: list[bytes] = []
    for y in range(_HEIGHT):
        row = bytearray([0])  # filter type None
        for x in range(_WIDTH):
            cx, cy = _WIDTH // 2, _HEIGHT // 2
            dx, dy = abs(x - cx), abs(y - cy)
            inside_body = (dx * dx + dy * dy) <= (_WIDTH // 3) ** 2
            inside_mark = dx <= 2 and dy <= 4 and y < cy
            if inside_mark:
                row.extend(accent)
            elif inside_body:
                row.extend(primary)
            else:
                row.extend((20, 24, 32))
        raw_rows.append(bytes(row))
    raw_data = b"".join(raw_rows)
    compressed = zlib.compress(raw_data, level=9)
    ihdr = struct.pack(">IIBBBBB", _WIDTH, _HEIGHT, 8, 2, 0, 0, 0)
    signature = b"\x89PNG\r\n\x1a\n"
    return signature + _png_chunk(b"IHDR", ihdr) + _png_chunk(b"IDAT", compressed) + _png_chunk(b"IEND", b"")
