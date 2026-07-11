"""Avatar image regeneration from approved evolved AvatarGenome (D-070B–E)."""

from __future__ import annotations

import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import kuzu

from app.audit.logger import AuditLogger
from app.db.kuzudb import (
    avatar_artifact_filesystem_path,
    default_avatar_image_path,
    delete_avatar_image_artifact_file,
    dual_write_avatar_image,
)
from app.schemas.genomes import AvatarGenome
from app.services.avatar_evolution_service import EvolutionEventRecord, _latest_evolution_event
from app.services.avatar_genome_hash import hash_avatar_genome
from app.services.avatar_prompt import build_avatar_prompt
from app.services.origin_service import _write_png_durable
from app.services.provider_service import ProviderService

_AVATAR_IMAGE_ACTOR = "avatar_evolution_image"
_PENDING_MANUAL_PREFIX = "pending_manual_image/"


@dataclass(frozen=True)
class AvatarEvolutionImageRecord:
    agent_id: str
    decision: str
    reason: str
    generated: bool
    idempotent: bool
    mode: str | None
    status: str | None
    evolution_event_id: str | None
    avatar_genome_id: str | None
    genome_version: int | None
    avatar_image_id: str | None
    image_path: str | None
    avatar_prompt: str | None
    prompt_metadata: dict[str, Any] | None
    provider_id: str | None
    provider_model: str | None
    reviewed_at: str


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def pending_manual_image_path(genome_id: str) -> str:
    return f"{_PENDING_MANUAL_PREFIX}{genome_id}"


def is_pending_manual_image_path(image_path: str) -> bool:
    return image_path.startswith(_PENDING_MANUAL_PREFIX)


def _active_agent_id(sqlite: sqlite3.Connection) -> str:
    row = sqlite.execute(
        "SELECT id FROM agents ORDER BY created_at ASC LIMIT 1"
    ).fetchone()
    if row is None:
        raise ValueError("no active agent; complete Origin Sequence first")
    return str(row["id"])


def _load_genome_row(
    sqlite: sqlite3.Connection,
    genome_id: str,
) -> tuple[AvatarGenome, str, int]:
    row = sqlite.execute(
        """
        SELECT genome_json, avatar_prompt, version
        FROM avatar_genomes WHERE id = ?
        """,
        (genome_id,),
    ).fetchone()
    if row is None:
        raise ValueError(f"avatar genome {genome_id} not found")
    genome = AvatarGenome.model_validate_json(row["genome_json"])
    return genome, str(row["avatar_prompt"]), int(row["version"])


def _genome_linked_to_evolution_event(
    kuzu_conn: kuzu.Connection,
    *,
    evolution_event_id: str,
    genome_id: str,
) -> bool:
    result = kuzu_conn.execute(
        """
        MATCH (e:EvolutionEvent {id: $event_id})-[:EVOLUTION_MUTATED_AVATAR_GENOME]->(g:AvatarGenome {id: $genome_id})
        RETURN COUNT(*) AS n
        """,
        {"event_id": evolution_event_id, "genome_id": genome_id},
    )
    return int(result.get_next()[0]) > 0


def _existing_image_for_genome(
    sqlite: sqlite3.Connection,
    genome_id: str,
) -> sqlite3.Row | None:
    return sqlite.execute(
        """
        SELECT id, image_path, created_at
        FROM avatar_images
        WHERE genome_id = ?
        ORDER BY created_at DESC
        LIMIT 1
        """,
        (genome_id,),
    ).fetchone()


def _build_prompt_metadata(genome: AvatarGenome, avatar_prompt: str) -> dict[str, Any]:
    locked = genome.locked
    checks = {
        "base_species": locked.base_species in avatar_prompt,
        "primary_color": locked.primary_color in avatar_prompt,
        "signature_mark": locked.signature_mark in avatar_prompt,
        "style_lock": locked.style_lock in avatar_prompt,
        "core_silhouette": locked.core_silhouette in avatar_prompt,
    }
    return {
        "locked_traits": locked.model_dump(),
        "genome_hash": hash_avatar_genome(genome),
        "avatar_prompt": avatar_prompt,
        "locked_traits_in_prompt": checks,
        "locked_traits_preserved": all(checks.values()),
    }


def _resolve_evolution_event(
    kuzu_conn: kuzu.Connection,
    agent_id: str,
    evolution_event_id: str | None,
) -> EvolutionEventRecord | None:
    if evolution_event_id:
        result = kuzu_conn.execute(
            """
            MATCH (e:EvolutionEvent {id: $id, agent_id: $agent_id})
            RETURN e.id, e.agent_id, e.from_stage, e.to_stage, e.created_at
            """,
            {"id": evolution_event_id, "agent_id": agent_id},
        )
        if not result.has_next():
            return None
        row = result.get_next()
        return EvolutionEventRecord(
            id=str(row[0]),
            agent_id=str(row[1]),
            from_stage=str(row[2]),
            to_stage=str(row[3]),
            created_at=str(row[4]),
        )
    return _latest_evolution_event(kuzu_conn, agent_id)


def _record_from_existing(
    *,
    agent_id: str,
    evolution_event_id: str,
    genome_id: str,
    genome_version: int,
    avatar_prompt: str,
    prompt_metadata: dict[str, Any],
    image_row: sqlite3.Row,
    reviewed_at: str,
) -> AvatarEvolutionImageRecord:
    image_path = str(image_row["image_path"])
    pending = is_pending_manual_image_path(image_path)
    return AvatarEvolutionImageRecord(
        agent_id=agent_id,
        decision="prompt_ready" if pending else "already_generated",
        reason=(
            "Evolved avatar prompt already recorded for manual image generation."
            if pending
            else "Evolved avatar image already generated for this genome and evolution event."
        ),
        generated=False,
        idempotent=True,
        mode="prompt_only" if pending else "provider",
        status="pending_manual_image" if pending else "generated",
        evolution_event_id=evolution_event_id,
        avatar_genome_id=genome_id,
        genome_version=genome_version,
        avatar_image_id=str(image_row["id"]),
        image_path=image_path,
        avatar_prompt=avatar_prompt,
        prompt_metadata=prompt_metadata,
        provider_id=None,
        provider_model=None,
        reviewed_at=reviewed_at,
    )


def review_avatar_evolution_image(
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection,
    audit: AuditLogger,
    provider_service: ProviderService,
    data_dir: Path,
    agent_id: str | None = None,
    *,
    evolution_event_id: str | None = None,
) -> AvatarEvolutionImageRecord:
    """Generate avatar image or prompt-only record from approved evolved genome (read-only)."""
    resolved_agent_id = agent_id or _active_agent_id(sqlite)
    reviewed_at = _utc_now()

    agent_row = sqlite.execute(
        "SELECT current_avatar_genome_id FROM agents WHERE id = ?",
        (resolved_agent_id,),
    ).fetchone()
    if agent_row is None:
        raise ValueError(f"agent {resolved_agent_id} not found")
    genome_id = agent_row["current_avatar_genome_id"]
    if not genome_id:
        return AvatarEvolutionImageRecord(
            agent_id=resolved_agent_id,
            decision="blocked",
            reason="Agent has no current avatar genome.",
            generated=False,
            idempotent=False,
            mode=None,
            status=None,
            evolution_event_id=None,
            avatar_genome_id=None,
            genome_version=None,
            avatar_image_id=None,
            image_path=None,
            avatar_prompt=None,
            prompt_metadata=None,
            provider_id=None,
            provider_model=None,
            reviewed_at=reviewed_at,
        )

    genome_id_str = str(genome_id)
    event = _resolve_evolution_event(kuzu_conn, resolved_agent_id, evolution_event_id)
    if event is None:
        audit.log(
            actor=_AVATAR_IMAGE_ACTOR,
            action="avatar_evolution_image_review",
            resource=f"agent:{resolved_agent_id}",
            details={"decision": "needs_evolution_event"},
            outcome="success",
        )
        return AvatarEvolutionImageRecord(
            agent_id=resolved_agent_id,
            decision="needs_evolution_event",
            reason="Completed EvolutionEvent with approved evolved genome required.",
            generated=False,
            idempotent=False,
            mode=None,
            status=None,
            evolution_event_id=evolution_event_id,
            avatar_genome_id=genome_id_str,
            genome_version=None,
            avatar_image_id=None,
            image_path=None,
            avatar_prompt=None,
            prompt_metadata=None,
            provider_id=None,
            provider_model=None,
            reviewed_at=reviewed_at,
        )

    if not _genome_linked_to_evolution_event(
        kuzu_conn,
        evolution_event_id=event.id,
        genome_id=genome_id_str,
    ):
        audit.log(
            actor=_AVATAR_IMAGE_ACTOR,
            action="avatar_evolution_image_review",
            resource=f"agent:{resolved_agent_id}",
            details={
                "decision": "needs_evolved_genome",
                "evolution_event_id": event.id,
                "avatar_genome_id": genome_id_str,
            },
            outcome="success",
        )
        return AvatarEvolutionImageRecord(
            agent_id=resolved_agent_id,
            decision="needs_evolved_genome",
            reason="Approved evolved AvatarGenome required; run avatar genome evolution review first.",
            generated=False,
            idempotent=False,
            mode=None,
            status=None,
            evolution_event_id=event.id,
            avatar_genome_id=genome_id_str,
            genome_version=None,
            avatar_image_id=None,
            image_path=None,
            avatar_prompt=None,
            prompt_metadata=None,
            provider_id=None,
            provider_model=None,
            reviewed_at=reviewed_at,
        )

    genome, stored_prompt, genome_version = _load_genome_row(sqlite, genome_id_str)
    avatar_prompt = build_avatar_prompt(genome)
    if avatar_prompt != stored_prompt:
        avatar_prompt = stored_prompt
    prompt_metadata = _build_prompt_metadata(genome, avatar_prompt)

    existing = _existing_image_for_genome(sqlite, genome_id_str)
    if existing is not None:
        record = _record_from_existing(
            agent_id=resolved_agent_id,
            evolution_event_id=event.id,
            genome_id=genome_id_str,
            genome_version=genome_version,
            avatar_prompt=avatar_prompt,
            prompt_metadata=prompt_metadata,
            image_row=existing,
            reviewed_at=reviewed_at,
        )
        audit.log(
            actor=_AVATAR_IMAGE_ACTOR,
            action="avatar_evolution_image_review",
            resource=f"agent:{resolved_agent_id}",
            details={
                "decision": record.decision,
                "evolution_event_id": event.id,
                "avatar_genome_id": genome_id_str,
                "avatar_image_id": record.avatar_image_id,
                "idempotent": True,
            },
            outcome="success",
        )
        return record

    image_provider = provider_service.get_active_provider("image")
    provider_type = (image_provider or {}).get("provider_type", "prompt_only")
    image_id = str(uuid.uuid4())
    provider_id = image_provider["id"] if image_provider else None
    provider_model = (image_provider or {}).get("default_model") or None

    if image_provider is None or provider_type == "prompt_only":
        image_path = pending_manual_image_path(genome_id_str)
        sqlite.execute("BEGIN IMMEDIATE")
        try:
            dual_write_avatar_image(
                sqlite,
                kuzu_conn,
                agent_id=resolved_agent_id,
                genome_id=genome_id_str,
                image_id=image_id,
                image_path=image_path,
                created_at=reviewed_at,
            )
            sqlite.commit()
        except Exception:
            sqlite.rollback()
            raise

        audit.log(
            actor=_AVATAR_IMAGE_ACTOR,
            action="avatar_evolution_image_review",
            resource=f"agent:{resolved_agent_id}",
            details={
                "decision": "prompt_ready",
                "mode": "prompt_only",
                "status": "pending_manual_image",
                "evolution_event_id": event.id,
                "avatar_genome_id": genome_id_str,
                "avatar_image_id": image_id,
                "prompt_metadata": prompt_metadata,
            },
            outcome="success",
        )
        return AvatarEvolutionImageRecord(
            agent_id=resolved_agent_id,
            decision="prompt_ready",
            reason="Evolved avatar prompt ready for manual image generation.",
            generated=True,
            idempotent=False,
            mode="prompt_only",
            status="pending_manual_image",
            evolution_event_id=event.id,
            avatar_genome_id=genome_id_str,
            genome_version=genome_version,
            avatar_image_id=image_id,
            image_path=image_path,
            avatar_prompt=avatar_prompt,
            prompt_metadata=prompt_metadata,
            provider_id=provider_id,
            provider_model=provider_model,
            reviewed_at=reviewed_at,
        )

    png_bytes = provider_service.generate_image(image_provider, avatar_prompt)
    image_path = default_avatar_image_path(genome_id_str)
    fs_path = avatar_artifact_filesystem_path(data_dir, genome_id_str)
    artifact_written = False

    try:
        _write_png_durable(fs_path, png_bytes)
        artifact_written = True
        sqlite.execute("BEGIN IMMEDIATE")
        try:
            dual_write_avatar_image(
                sqlite,
                kuzu_conn,
                agent_id=resolved_agent_id,
                genome_id=genome_id_str,
                image_id=image_id,
                image_path=image_path,
                created_at=reviewed_at,
            )
            sqlite.commit()
        except Exception:
            sqlite.rollback()
            raise
    except Exception as exc:
        if artifact_written:
            delete_avatar_image_artifact_file(fs_path)
        audit.log(
            actor=_AVATAR_IMAGE_ACTOR,
            action="avatar_evolution_image_review",
            resource=f"agent:{resolved_agent_id}",
            details={
                "decision": "blocked",
                "evolution_event_id": event.id,
                "avatar_genome_id": genome_id_str,
                "error": str(exc),
            },
            outcome="failure",
        )
        raise

    audit.log(
        actor=_AVATAR_IMAGE_ACTOR,
        action="avatar_evolution_image_review",
        resource=f"agent:{resolved_agent_id}",
        details={
            "decision": "generated",
            "mode": "provider",
            "status": "generated",
            "evolution_event_id": event.id,
            "avatar_genome_id": genome_id_str,
            "avatar_image_id": image_id,
            "provider_id": provider_id,
            "provider_model": provider_model,
            "image_path": image_path,
        },
        outcome="success",
    )
    return AvatarEvolutionImageRecord(
        agent_id=resolved_agent_id,
        decision="generated",
        reason="Evolved avatar image generated.",
        generated=True,
        idempotent=False,
        mode="provider",
        status="generated",
        evolution_event_id=event.id,
        avatar_genome_id=genome_id_str,
        genome_version=genome_version,
        avatar_image_id=image_id,
        image_path=image_path,
        avatar_prompt=avatar_prompt,
        prompt_metadata=prompt_metadata,
        provider_id=provider_id,
        provider_model=provider_model,
        reviewed_at=reviewed_at,
    )


def avatar_evolution_image_to_response(record: AvatarEvolutionImageRecord) -> dict[str, Any]:
    if record.decision == "generated" or (
        record.decision == "already_generated" and record.status == "generated"
    ):
        inspection_note = "Evolved avatar image generated."
    elif record.decision in {"prompt_ready"} or record.status == "pending_manual_image":
        inspection_note = "Evolved avatar prompt ready for manual image generation."
    elif record.decision == "needs_evolved_genome":
        inspection_note = "Avatar genome evolution review must complete before image regeneration."
    else:
        inspection_note = record.reason

    return {
        "decision": record.decision,
        "reason": record.reason,
        "generated": record.generated,
        "idempotent": record.idempotent,
        "mode": record.mode,
        "status": record.status,
        "agent_id": record.agent_id,
        "evolution_event_id": record.evolution_event_id,
        "avatar_genome_id": record.avatar_genome_id,
        "genome_version": record.genome_version,
        "avatar_image_id": record.avatar_image_id,
        "image_path": record.image_path,
        "avatar_prompt": record.avatar_prompt,
        "prompt_metadata": record.prompt_metadata,
        "provider_id": record.provider_id,
        "provider_model": record.provider_model,
        "inspection_note": inspection_note,
    }
