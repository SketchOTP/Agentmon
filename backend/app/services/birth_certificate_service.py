"""Birth certificate persistence with application-layer immutability guard."""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any

from app.schemas.genomes import BirthCertificate


class BirthCertificateImmutableError(RuntimeError):
    """Raised when update or delete is attempted on a birth certificate."""


class BirthCertificateService:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def create(self, *, commit: bool = True, **fields: Any) -> BirthCertificate:
        cert_id = fields.get("id") or str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()
        record = BirthCertificate(
            id=cert_id,
            agent_id=fields["agent_id"],
            name=fields["name"],
            species=fields["species"],
            born_date=fields.get("born_date", now),
            starting_type=fields["starting_type"],
            nature=fields["nature"],
            starter_moves=fields["starter_moves"],
            original_form=fields["original_form"],
            locked_visual_traits=fields["locked_visual_traits"],
            creator_preferences=fields["creator_preferences"],
            first_avatar_prompt=fields["first_avatar_prompt"],
            personality_genome_id=fields["personality_genome_id"],
            avatar_genome_id=fields["avatar_genome_id"],
            created_at=now,
        )
        self._connection.execute(
            """
            INSERT INTO birth_certificates (
                id, agent_id, name, species, born_date, starting_type, nature,
                starter_moves_json, original_form_json, locked_visual_traits_json,
                creator_preferences_json, first_avatar_prompt,
                personality_genome_id, avatar_genome_id, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record.id,
                record.agent_id,
                record.name,
                record.species,
                record.born_date,
                record.starting_type,
                record.nature,
                json.dumps(record.starter_moves, separators=(",", ":"), sort_keys=True),
                json.dumps(record.original_form, separators=(",", ":"), sort_keys=True),
                json.dumps(record.locked_visual_traits, separators=(",", ":"), sort_keys=True),
                json.dumps(record.creator_preferences, separators=(",", ":"), sort_keys=True),
                record.first_avatar_prompt,
                record.personality_genome_id,
                record.avatar_genome_id,
                record.created_at,
            ),
        )
        if commit:
            self._connection.commit()
        return record

    def get(self, cert_id: str) -> BirthCertificate | None:
        row = self._connection.execute(
            "SELECT * FROM birth_certificates WHERE id = ?", (cert_id,)
        ).fetchone()
        if row is None:
            return None
        return self._row_to_model(row)

    def update(self, cert_id: str, **fields: Any) -> None:
        raise BirthCertificateImmutableError("birth certificates are immutable")

    def delete(self, cert_id: str) -> None:
        raise BirthCertificateImmutableError("birth certificates are immutable")

    @staticmethod
    def _row_to_model(row: sqlite3.Row) -> BirthCertificate:
        return BirthCertificate(
            id=row["id"],
            agent_id=row["agent_id"],
            name=row["name"],
            species=row["species"],
            born_date=row["born_date"],
            starting_type=row["starting_type"],
            nature=row["nature"],
            starter_moves=json.loads(row["starter_moves_json"]),
            original_form=json.loads(row["original_form_json"]),
            locked_visual_traits=json.loads(row["locked_visual_traits_json"]),
            creator_preferences=json.loads(row["creator_preferences_json"]),
            first_avatar_prompt=row["first_avatar_prompt"],
            personality_genome_id=row["personality_genome_id"],
            avatar_genome_id=row["avatar_genome_id"],
            created_at=row["created_at"],
        )
