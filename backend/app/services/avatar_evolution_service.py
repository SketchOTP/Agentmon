"""Governed avatar genome mutation from completed EvolutionEvent (D-069B–D)."""

from __future__ import annotations

import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

import kuzu

from app.audit.logger import AuditLogger
from app.db.kuzudb import (
    sync_avatar_genome_derived_from_to_kuzu,
    sync_avatar_genome_evolved_from_to_kuzu,
    sync_avatar_genome_node_to_kuzu,
    sync_evolution_mutated_avatar_genome_to_kuzu,
)
from app.schemas.avatar_evolution import AvatarConsistencyReview
from app.schemas.genomes import AvatarGenome, AvatarMutableTraits
from app.services.avatar_prompt import build_avatar_prompt

_AVATAR_EVOLUTION_ACTOR = "avatar_evolution_governance"
_ALLOWED_MUTABLE_FIELDS = frozenset(
    {"aura_strength", "posture", "mark_complexity", "skill_symbols", "evolution_features", "badge_symbols"}
)
_AURA_BY_STAGE: dict[str, str] = {
    "Trained": "strong",
    "Specialist": "intense",
    "Expert": "radiant",
    "Master": "overwhelming",
    "Legendary": "mythic",
}
_POSTURE_BY_STAGE: dict[str, str] = {
    "Trained": "confident",
    "Specialist": "focused",
    "Expert": "commanding",
    "Master": "heroic",
    "Legendary": "transcendent",
}
_MARK_BY_STAGE: dict[str, str] = {
    "Trained": "moderate",
    "Specialist": "intricate",
    "Expert": "elaborate",
    "Master": "ornate",
    "Legendary": "legendary",
}
_MAX_SKILL_SYMBOLS = 5


@dataclass(frozen=True)
class EvolutionEventRecord:
    id: str
    agent_id: str
    from_stage: str
    to_stage: str
    created_at: str


@dataclass(frozen=True)
class AvatarEvolutionGenomeRecord:
    agent_id: str
    decision: str
    reason: str
    mutated: bool
    idempotent: bool
    evolution_event_id: str | None
    previous_genome_id: str | None
    new_genome_id: str | None
    previous_stage: str | None
    new_stage: str | None
    genome_version: int | None
    consistency: AvatarConsistencyReview | None
    reviewed_at: str


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _active_agent_id(sqlite: sqlite3.Connection) -> str:
    row = sqlite.execute(
        "SELECT id FROM agents ORDER BY created_at ASC LIMIT 1"
    ).fetchone()
    if row is None:
        raise ValueError("no active agent; complete Origin Sequence first")
    return str(row["id"])


def _load_avatar_genome(sqlite: sqlite3.Connection, genome_id: str) -> tuple[AvatarGenome, int]:
    row = sqlite.execute(
        "SELECT genome_json, version FROM avatar_genomes WHERE id = ?",
        (genome_id,),
    ).fetchone()
    if row is None:
        raise ValueError(f"avatar genome {genome_id} not found")
    return AvatarGenome.model_validate_json(row["genome_json"]), int(row["version"])


def _latest_evolution_event(
    kuzu_conn: kuzu.Connection,
    agent_id: str,
) -> EvolutionEventRecord | None:
    result = kuzu_conn.execute(
        """
        MATCH (e:EvolutionEvent {agent_id: $agent_id})
        RETURN e.id, e.agent_id, e.from_stage, e.to_stage, e.created_at
        ORDER BY e.created_at DESC
        LIMIT 1
        """,
        {"agent_id": agent_id},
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


def _mutated_genome_for_event(
    kuzu_conn: kuzu.Connection,
    evolution_event_id: str,
) -> str | None:
    result = kuzu_conn.execute(
        """
        MATCH (e:EvolutionEvent {id: $event_id})-[:EVOLUTION_MUTATED_AVATAR_GENOME]->(g:AvatarGenome)
        RETURN g.id
        LIMIT 1
        """,
        {"event_id": evolution_event_id},
    )
    if result.has_next():
        return str(result.get_next()[0])
    return None


def _mastered_skill_names(sqlite: sqlite3.Connection, agent_id: str) -> list[str]:
    del agent_id  # ponytail: single-agent repo; skills table has no agent_id column
    rows = sqlite.execute(
        """
        SELECT name FROM skills
        WHERE status = 'mastered'
        ORDER BY name ASC
        """
    ).fetchall()
    return [str(row["name"]) for row in rows]


def _badge_names(kuzu_conn: kuzu.Connection, agent_id: str) -> list[str]:
    result = kuzu_conn.execute(
        """
        MATCH (a:Agent {id: $agent_id})-[:AGENT_EARNED_BADGE]->(b:Badge)
        RETURN b.name
        ORDER BY b.name ASC
        """,
        {"agent_id": agent_id},
    )
    names: list[str] = []
    while result.has_next():
        names.append(str(result.get_next()[0]))
    return names


def propose_avatar_genome_mutation(
    prior: AvatarGenome,
    *,
    from_stage: str,
    to_stage: str,
    mastered_skill_names: list[str],
    badge_names: list[str],
) -> AvatarGenome:
    """Deterministic avatar designer — mutate only allowed fields for the target stage."""
    aura = _AURA_BY_STAGE.get(to_stage, prior.mutable.aura_strength)
    posture = _POSTURE_BY_STAGE.get(to_stage, prior.mutable.posture)
    mark_complexity = _MARK_BY_STAGE.get(to_stage, prior.mutable.mark_complexity)
    skill_symbols = sorted(mastered_skill_names)[:_MAX_SKILL_SYMBOLS]
    if not skill_symbols and prior.mutable.skill_symbols:
        skill_symbols = list(prior.mutable.skill_symbols)
    evolution_features = [
        f"evolved_to_{to_stage.lower()}",
        f"stage_transition_{from_stage.lower()}_to_{to_stage.lower()}",
    ]
    badge_symbols = badge_names if badge_names else list(prior.mutable.badge_symbols)

    return AvatarGenome(
        locked=prior.locked.model_copy(deep=True),
        mutable=AvatarMutableTraits(
            aura_strength=aura,
            body_size=prior.mutable.body_size,
            posture=posture,
            mark_complexity=mark_complexity,
            skill_symbols=skill_symbols,
            badge_symbols=badge_symbols,
            evolution_features=evolution_features,
        ),
        visual_vibe=prior.visual_vibe,
        body_details=dict(prior.body_details),
    )


def _locked_traits_preserved(prior: AvatarGenome, proposed: AvatarGenome) -> bool:
    return prior.locked.model_dump() == proposed.locked.model_dump()


def _no_visual_drift(prior: AvatarGenome, proposed: AvatarGenome) -> bool:
    if prior.visual_vibe != proposed.visual_vibe:
        return False
    if prior.body_details != proposed.body_details:
        return False
    if prior.mutable.body_size != proposed.mutable.body_size:
        return False
    return True


def _derived_from_prior(prior: AvatarGenome, proposed: AvatarGenome) -> bool:
    prior_mutable = prior.mutable.model_dump()
    proposed_mutable = proposed.mutable.model_dump()
    for field in prior_mutable:
        if field in _ALLOWED_MUTABLE_FIELDS:
            continue
        if prior_mutable[field] != proposed_mutable[field]:
            return False
    return True


def _matches_evolution_stage(proposed: AvatarGenome, to_stage: str) -> bool:
    features = proposed.mutable.evolution_features
    if not features:
        return False
    expected = f"evolved_to_{to_stage.lower()}"
    return expected in features


def _no_banned_content(proposed: AvatarGenome) -> bool:
    forbidden = {item.lower() for item in proposed.locked.forbidden_traits}
    required = {"text", "logos", "watermarks"}
    if not required.issubset(forbidden):
        return False
    banned_tokens = {"logo", "logos", "watermark", "watermarks", "text", "realism"}
    for symbol in (
        *proposed.mutable.skill_symbols,
        *proposed.mutable.badge_symbols,
        *proposed.mutable.evolution_features,
    ):
        lowered = symbol.lower()
        if any(token == lowered or f" {token} " in f" {lowered} " for token in banned_tokens):
            return False
    return True


def validate_avatar_consistency(
    prior: AvatarGenome,
    proposed: AvatarGenome,
    *,
    to_stage: str,
) -> AvatarConsistencyReview:
    """Avatar Consistency Evaluator — block persistence when identity drifts."""
    reasons: list[str] = []
    locked_ok = _locked_traits_preserved(prior, proposed)
    derived_ok = _derived_from_prior(prior, proposed)
    stage_ok = _matches_evolution_stage(proposed, to_stage)
    drift_ok = _no_visual_drift(prior, proposed)
    banned_ok = _no_banned_content(proposed)

    if not locked_ok:
        reasons.append("locked traits must be preserved exactly")
    if not derived_ok:
        reasons.append("only allowed mutable traits may change")
    if not stage_ok:
        reasons.append("evolution_features must match target evolution stage")
    if not drift_ok:
        reasons.append("visual vibe, body details, and body size must not drift")
    if not banned_ok:
        reasons.append("forbidden text/logos/watermarks must remain blocked")

    passed = locked_ok and derived_ok and stage_ok and drift_ok and banned_ok
    return AvatarConsistencyReview(
        passed=passed,
        locked_traits_preserved=locked_ok,
        derived_from_prior=derived_ok,
        matches_evolution_stage=stage_ok,
        no_visual_drift=drift_ok,
        no_banned_content=banned_ok,
        reasons=reasons,
    )


def _persist_mutated_genome(
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection,
    *,
    agent_id: str,
    prior_genome_id: str,
    prior_version: int,
    proposed: AvatarGenome,
    avatar_prompt: str,
    evolution_event: EvolutionEventRecord,
    reviewed_at: str,
) -> str:
    new_genome_id = str(uuid.uuid4())
    new_version = prior_version + 1
    locked = proposed.locked

    sqlite.execute("BEGIN IMMEDIATE")
    try:
        sqlite.execute(
            """
            INSERT INTO avatar_genomes (
                id, agent_id, genome_json, avatar_prompt, version, created_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                new_genome_id,
                agent_id,
                proposed.model_dump_json(),
                avatar_prompt,
                new_version,
                reviewed_at,
            ),
        )
        sqlite.execute(
            """
            UPDATE agents
            SET current_avatar_genome_id = ?, updated_at = ?
            WHERE id = ?
            """,
            (new_genome_id, reviewed_at, agent_id),
        )

        kuzu_conn.execute("BEGIN TRANSACTION")
        try:
            sync_avatar_genome_node_to_kuzu(
                kuzu_conn,
                avatar_genome_id=new_genome_id,
                agent_id=agent_id,
                base_species=locked.base_species,
                primary_color=locked.primary_color,
                signature_mark=locked.signature_mark,
                style_lock=locked.style_lock,
                avatar_prompt=avatar_prompt,
                created_at=reviewed_at,
            )
            sync_avatar_genome_derived_from_to_kuzu(
                kuzu_conn,
                avatar_genome_id=new_genome_id,
                agent_id=agent_id,
                derived_at=reviewed_at,
            )
            sync_avatar_genome_evolved_from_to_kuzu(
                kuzu_conn,
                new_genome_id=new_genome_id,
                prior_genome_id=prior_genome_id,
                evolved_at=reviewed_at,
            )
            sync_evolution_mutated_avatar_genome_to_kuzu(
                kuzu_conn,
                evolution_event_id=evolution_event.id,
                avatar_genome_id=new_genome_id,
                mutated_at=reviewed_at,
            )
            kuzu_conn.execute(
                """
                MATCH (a:Agent {id: $agent_id}), (g:AvatarGenome {id: $genome_id})
                CREATE (a)-[:AGENT_HAS_AVATAR {linked_at: $linked_at}]->(g)
                """,
                {
                    "agent_id": agent_id,
                    "genome_id": new_genome_id,
                    "linked_at": reviewed_at,
                },
            )
            kuzu_conn.execute("COMMIT")
        except Exception:
            kuzu_conn.execute("ROLLBACK")
            raise

        sqlite.commit()
    except Exception:
        sqlite.rollback()
        raise

    return new_genome_id


def review_avatar_evolution_genome(
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection,
    audit: AuditLogger,
    agent_id: str | None = None,
    *,
    evolution_event_id: str | None = None,
) -> AvatarEvolutionGenomeRecord:
    """Mutate avatar genome from the latest completed EvolutionEvent when valid."""
    resolved_agent_id = agent_id or _active_agent_id(sqlite)
    reviewed_at = _utc_now()

    agent_row = sqlite.execute(
        """
        SELECT current_avatar_genome_id, evolution_stage
        FROM agents WHERE id = ?
        """,
        (resolved_agent_id,),
    ).fetchone()
    if agent_row is None:
        raise ValueError(f"agent {resolved_agent_id} not found")
    if not agent_row["current_avatar_genome_id"]:
        raise ValueError("agent has no current avatar genome")

    event: EvolutionEventRecord | None
    if evolution_event_id:
        result = kuzu_conn.execute(
            """
            MATCH (e:EvolutionEvent {id: $id, agent_id: $agent_id})
            RETURN e.id, e.agent_id, e.from_stage, e.to_stage, e.created_at
            """,
            {"id": evolution_event_id, "agent_id": resolved_agent_id},
        )
        if not result.has_next():
            return AvatarEvolutionGenomeRecord(
                agent_id=resolved_agent_id,
                decision="blocked",
                reason=f"EvolutionEvent {evolution_event_id} not found for agent.",
                mutated=False,
                idempotent=False,
                evolution_event_id=evolution_event_id,
                previous_genome_id=str(agent_row["current_avatar_genome_id"]),
                new_genome_id=None,
                previous_stage=None,
                new_stage=None,
                genome_version=None,
                consistency=None,
                reviewed_at=reviewed_at,
            )
        row = result.get_next()
        event = EvolutionEventRecord(
            id=str(row[0]),
            agent_id=str(row[1]),
            from_stage=str(row[2]),
            to_stage=str(row[3]),
            created_at=str(row[4]),
        )
    else:
        event = _latest_evolution_event(kuzu_conn, resolved_agent_id)

    if event is None:
        audit.log(
            actor=_AVATAR_EVOLUTION_ACTOR,
            action="avatar_evolution_genome_review",
            resource=f"agent:{resolved_agent_id}",
            details={"decision": "needs_evolution_event"},
            outcome="success",
        )
        return AvatarEvolutionGenomeRecord(
            agent_id=resolved_agent_id,
            decision="needs_evolution_event",
            reason="Completed EvolutionEvent required; readiness alone cannot mutate avatar genome.",
            mutated=False,
            idempotent=False,
            evolution_event_id=None,
            previous_genome_id=str(agent_row["current_avatar_genome_id"]),
            new_genome_id=None,
            previous_stage=None,
            new_stage=None,
            genome_version=None,
            consistency=None,
            reviewed_at=reviewed_at,
        )

    existing_genome_id = _mutated_genome_for_event(kuzu_conn, event.id)
    if existing_genome_id:
        version_row = sqlite.execute(
            "SELECT version FROM avatar_genomes WHERE id = ?",
            (existing_genome_id,),
        ).fetchone()
        audit.log(
            actor=_AVATAR_EVOLUTION_ACTOR,
            action="avatar_evolution_genome_review",
            resource=f"agent:{resolved_agent_id}",
            details={
                "decision": "already_mutated",
                "evolution_event_id": event.id,
                "new_genome_id": existing_genome_id,
                "idempotent": True,
            },
            outcome="success",
        )
        return AvatarEvolutionGenomeRecord(
            agent_id=resolved_agent_id,
            decision="already_mutated",
            reason="Avatar genome already mutated for this EvolutionEvent.",
            mutated=False,
            idempotent=True,
            evolution_event_id=event.id,
            previous_genome_id=str(agent_row["current_avatar_genome_id"]),
            new_genome_id=existing_genome_id,
            previous_stage=event.from_stage,
            new_stage=event.to_stage,
            genome_version=int(version_row["version"]) if version_row else None,
            consistency=None,
            reviewed_at=reviewed_at,
        )

    prior_genome_id = str(agent_row["current_avatar_genome_id"])
    prior_genome, prior_version = _load_avatar_genome(sqlite, prior_genome_id)
    mastered = _mastered_skill_names(sqlite, resolved_agent_id)
    badges = _badge_names(kuzu_conn, resolved_agent_id)
    proposed = propose_avatar_genome_mutation(
        prior_genome,
        from_stage=event.from_stage,
        to_stage=event.to_stage,
        mastered_skill_names=mastered,
        badge_names=badges,
    )
    avatar_prompt = build_avatar_prompt(proposed)
    consistency = validate_avatar_consistency(
        prior_genome,
        proposed,
        to_stage=event.to_stage,
    )

    if not consistency.passed:
        audit.log(
            actor=_AVATAR_EVOLUTION_ACTOR,
            action="avatar_evolution_genome_review",
            resource=f"agent:{resolved_agent_id}",
            details={
                "decision": "validation_failed",
                "evolution_event_id": event.id,
                "consistency": consistency.model_dump(),
            },
            outcome="failure",
        )
        return AvatarEvolutionGenomeRecord(
            agent_id=resolved_agent_id,
            decision="validation_failed",
            reason=consistency.reasons[0] if consistency.reasons else "consistency validation failed",
            mutated=False,
            idempotent=False,
            evolution_event_id=event.id,
            previous_genome_id=prior_genome_id,
            new_genome_id=None,
            previous_stage=event.from_stage,
            new_stage=event.to_stage,
            genome_version=None,
            consistency=consistency,
            reviewed_at=reviewed_at,
        )

    try:
        new_genome_id = _persist_mutated_genome(
            sqlite,
            kuzu_conn,
            agent_id=resolved_agent_id,
            prior_genome_id=prior_genome_id,
            prior_version=prior_version,
            proposed=proposed,
            avatar_prompt=avatar_prompt,
            evolution_event=event,
            reviewed_at=reviewed_at,
        )
    except Exception as exc:
        audit.log(
            actor=_AVATAR_EVOLUTION_ACTOR,
            action="avatar_evolution_genome_review",
            resource=f"agent:{resolved_agent_id}",
            details={
                "decision": "blocked",
                "evolution_event_id": event.id,
                "error": str(exc),
            },
            outcome="failure",
        )
        raise

    audit.log(
        actor=_AVATAR_EVOLUTION_ACTOR,
        action="avatar_evolution_genome_review",
        resource=f"agent:{resolved_agent_id}",
        details={
            "decision": "mutated",
            "evolution_event_id": event.id,
            "previous_genome_id": prior_genome_id,
            "new_genome_id": new_genome_id,
            "from_stage": event.from_stage,
            "to_stage": event.to_stage,
            "genome_version": prior_version + 1,
            "consistency": consistency.model_dump(),
        },
        outcome="success",
    )

    return AvatarEvolutionGenomeRecord(
        agent_id=resolved_agent_id,
        decision="mutated",
        reason=(
            f"Avatar genome mutated for evolution {event.from_stage} → {event.to_stage}. "
            "Image regeneration pending future directive."
        ),
        mutated=True,
        idempotent=False,
        evolution_event_id=event.id,
        previous_genome_id=prior_genome_id,
        new_genome_id=new_genome_id,
        previous_stage=event.from_stage,
        new_stage=event.to_stage,
        genome_version=prior_version + 1,
        consistency=consistency,
        reviewed_at=reviewed_at,
    )


def avatar_evolution_genome_to_response(record: AvatarEvolutionGenomeRecord) -> dict[str, Any]:
    note = (
        "Avatar genome updated from evolution. Image regeneration pending future directive."
        if record.decision in {"mutated", "already_mutated"}
        else "Avatar genome mutation requires a completed EvolutionEvent."
    )
    return {
        "decision": record.decision,
        "reason": record.reason,
        "mutated": record.mutated,
        "idempotent": record.idempotent,
        "agent_id": record.agent_id,
        "evolution_event_id": record.evolution_event_id,
        "previous_genome_id": record.previous_genome_id,
        "new_genome_id": record.new_genome_id,
        "previous_stage": record.previous_stage,
        "new_stage": record.new_stage,
        "genome_version": record.genome_version,
        "consistency": record.consistency.model_dump() if record.consistency else None,
        "image_generation_note": "Image regeneration pending future directive.",
        "inspection_note": note,
    }
