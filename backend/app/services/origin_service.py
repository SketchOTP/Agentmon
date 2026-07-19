"""Origin Sequence service: questionnaire flow, genome persistence, birth certificate."""

from __future__ import annotations

import json
import os
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import kuzu

from app.db.kuzudb import (
    avatar_artifact_filesystem_path,
    default_avatar_image_path,
    delete_avatar_image_artifact_file,
    insert_avatar_image_sqlite,
    refresh_avatar_image_graph_to_kuzu,
    sync_avatar_genome_derived_from_to_kuzu,
    sync_avatar_image_graph_to_kuzu,
)
from app.schemas.genomes import (
    AvatarGenome,
    AvatarLockedTraits,
    AvatarMutableTraits,
    PersonalityGenome,
)
from app.schemas.origin import (
    OriginCompletionResult,
    OriginStartResponse,
    OriginStatusResponse,
    OriginStepDefinition,
    OriginStepPayload,
    OriginStepResponse,
)
from app.services.avatar_local_renderer import render_avatar_png_bytes
from app.services.avatar_prompt import build_avatar_prompt
from app.services.birth_certificate_service import BirthCertificateService

_SPECTRUM_OPTIONS = ["low", "balanced", "high"]

# Standard Origin — 25 questions per PROJECT_GOAL §23.1
ORIGIN_STEPS: tuple[OriginStepDefinition, ...] = (
    OriginStepDefinition(
        step_id="primary_purpose",
        field="primary_purpose",
        question="What is your AgentMon's primary purpose?",
        step_type="choice",
        options=["research_assistant", "coding_partner", "creative_collaborator", "general_companion"],
    ),
    OriginStepDefinition(
        step_id="direct_gentle",
        field="direct_gentle",
        question="How should your AgentMon communicate: direct or gentle?",
        step_type="spectrum",
        options=_SPECTRUM_OPTIONS,
    ),
    OriginStepDefinition(
        step_id="serious_playful",
        field="serious_playful",
        question="Should your AgentMon be more serious or playful?",
        step_type="spectrum",
        options=_SPECTRUM_OPTIONS,
    ),
    OriginStepDefinition(
        step_id="concise_detailed",
        field="concise_detailed",
        question="Prefer concise answers or detailed explanations?",
        step_type="spectrum",
        options=_SPECTRUM_OPTIONS,
    ),
    OriginStepDefinition(
        step_id="cautious_bold",
        field="cautious_bold",
        question="Should your AgentMon be cautious or bold when suggesting actions?",
        step_type="spectrum",
        options=_SPECTRUM_OPTIONS,
    ),
    OriginStepDefinition(
        step_id="logical_creative",
        field="logical_creative",
        question="Lean logical and structured, or creative and exploratory?",
        step_type="spectrum",
        options=_SPECTRUM_OPTIONS,
    ),
    OriginStepDefinition(
        step_id="independent_asks_first",
        field="independent_asks_first",
        question="Act independently or ask before taking action?",
        step_type="spectrum",
        options=_SPECTRUM_OPTIONS,
    ),
    OriginStepDefinition(
        step_id="skeptical_encouraging",
        field="skeptical_encouraging",
        question="Be skeptical and questioning, or encouraging and supportive?",
        step_type="spectrum",
        options=_SPECTRUM_OPTIONS,
    ),
    OriginStepDefinition(
        step_id="fast_thorough",
        field="fast_thorough",
        question="Prioritize speed or thoroughness?",
        step_type="spectrum",
        options=_SPECTRUM_OPTIONS,
    ),
    OriginStepDefinition(
        step_id="uncertainty_policy",
        field="uncertainty_policy",
        question="When uncertain, your AgentMon should:",
        step_type="choice",
        options=["admit_unknown", "research_first", "ask_user", "flag_for_review"],
    ),
    OriginStepDefinition(
        step_id="bad_idea_response",
        field="bad_idea_response",
        question="When you suggest a bad idea, your AgentMon should:",
        step_type="choice",
        options=["push_back_gently", "push_back_directly", "offer_alternative", "defer_to_user"],
    ),
    OriginStepDefinition(
        step_id="creature_base",
        field="creature_base",
        question="Choose a creature base for your AgentMon:",
        step_type="choice",
        options=["quadruped", "biped", "serpentine", "floating", "insectoid", "amorphous"],
    ),
    OriginStepDefinition(
        step_id="visual_vibe",
        field="visual_vibe",
        question="What visual vibe fits your AgentMon?",
        step_type="choice",
        options=["neon_comic", "soft_pastel", "bold_geometric", "mystic_glow", "retro_pixel"],
    ),
    OriginStepDefinition(
        step_id="color_palette",
        field="color_palette",
        question="Pick a primary color palette:",
        step_type="choice",
        options=["electric_blue", "sunset_orange", "forest_green", "violet_pulse", "monochrome_silver"],
    ),
    OriginStepDefinition(
        step_id="body_shape",
        field="body_shape",
        question="Choose a body shape:",
        step_type="choice",
        options=["compact_round", "lean_athletic", "stocky_powerful", "elongated_graceful"],
    ),
    OriginStepDefinition(
        step_id="hands",
        field="hands",
        question="Describe hand style:",
        step_type="choice",
        options=["three_fingered", "mitt_paws", "delicate_claws", "gloved_stubs"],
    ),
    OriginStepDefinition(
        step_id="feet",
        field="feet",
        question="Describe foot style:",
        step_type="choice",
        options=["rounded_paws", "hoofed", "webbed", "hovering_base"],
    ),
    OriginStepDefinition(
        step_id="eyes",
        field="eyes",
        question="Choose eye style:",
        step_type="choice",
        options=["large_expressive", "narrow_focused", "glowing_orbs", "single_cyclops"],
    ),
    OriginStepDefinition(
        step_id="mouth",
        field="mouth",
        question="Choose mouth style:",
        step_type="choice",
        options=["small_smile", "toothy_grin", "beak", "minimal_line"],
    ),
    OriginStepDefinition(
        step_id="signature_mark",
        field="signature_mark",
        question="Pick a signature mark:",
        step_type="choice",
        options=["chest_gem", "forehead_glyph", "tail_tip_flame", "wing_markings", "back_spiral"],
    ),
    OriginStepDefinition(
        step_id="style_lock",
        field="style_lock",
        question="Lock the art style:",
        step_type="choice",
        options=["cartoony_mascot", "neon_poster", "soft_storybook", "sharp_angular"],
    ),
    OriginStepDefinition(
        step_id="name",
        field="name",
        question="Name your AgentMon:",
        step_type="text",
        min_length=1,
        max_length=64,
    ),
    OriginStepDefinition(
        step_id="relationship_mode",
        field="relationship_mode",
        question="How should your AgentMon relate to you?",
        step_type="choice",
        options=["partner", "mentor", "sidekick", "guardian"],
    ),
    OriginStepDefinition(
        step_id="starter_move_preference",
        field="starter_move_preference",
        question="Pick a starter move preference:",
        step_type="choice",
        options=["analyze", "scout", "shield", "spark", "synthesize"],
    ),
    OriginStepDefinition(
        step_id="starting_type",
        field="starting_type",
        question="Choose a starting type:",
        step_type="choice",
        options=["curious", "steadfast", "nimble", "sage", "bold"],
    ),
)

# Fast Birth — condensed ~10-step path (D-118W2-E)
FAST_BIRTH_STEP_IDS: tuple[str, ...] = (
    "primary_purpose",
    "direct_gentle",
    "serious_playful",
    "concise_detailed",
    "cautious_bold",
    "logical_creative",
    "independent_asks_first",
    "relationship_mode",
    "starter_move_preference",
    "starting_type",
)

_STEP_BY_ID: dict[str, OriginStepDefinition] = {s.step_id: s for s in ORIGIN_STEPS}
_STEP_ORDER: list[str] = [s.step_id for s in ORIGIN_STEPS]
_FAST_STEP_ORDER: list[str] = [sid for sid in FAST_BIRTH_STEP_IDS if sid in _STEP_BY_ID]

_SPECTRUM_SCORES = {"low": 0.15, "balanced": 0.5, "high": 0.85}


class OriginSessionNotFoundError(KeyError):
    pass


class OriginStepError(ValueError):
    pass


class AvatarGenomeNotFoundError(KeyError):
    pass


class AvatarGenerationError(RuntimeError):
    pass


def _write_png_durable(path: Path, png_bytes: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    try:
        tmp_path.write_bytes(png_bytes)
        with tmp_path.open("rb") as handle:
            os.fsync(handle.fileno())
        tmp_path.replace(path)
        with path.open("rb") as handle:
            os.fsync(handle.fileno())
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


class OriginService:
    def __init__(
        self,
        sqlite: sqlite3.Connection,
        kuzu: kuzu.Connection,
        data_dir: Path,
    ) -> None:
        self._sqlite = sqlite
        self._kuzu = kuzu
        self._data_dir = data_dir
        self._birth_certs = BirthCertificateService(sqlite)

    def start(self, mode: str = "standard") -> OriginStartResponse:
        if mode not in {"standard", "fast_birth"}:
            raise OriginStepError(f"unsupported origin mode: {mode}")
        session_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()
        seed = {"_origin_mode": mode}
        self._sqlite.execute(
            """
            INSERT INTO origin_sessions (id, status, step_index, selections_json, result_json, created_at, updated_at)
            VALUES (?, 'in_progress', 0, ?, NULL, ?, ?)
            """,
            (session_id, json.dumps(seed, sort_keys=True), now, now),
        )
        self._sqlite.commit()
        return self._session_response(session_id)

    def _step_order_for(self, selections: dict[str, str]) -> list[str]:
        if selections.get("_origin_mode") == "fast_birth":
            return list(_FAST_STEP_ORDER)
        return list(_STEP_ORDER)

    def submit_step(self, step_id: str, session_id: str, value: str) -> OriginStepResponse:
        row = self._get_session_row(session_id)
        if row["status"] == "completed":
            raise OriginStepError("origin sequence already completed")

        selections = json.loads(row["selections_json"])
        step_order = self._step_order_for(selections)
        expected_step_id = step_order[row["step_index"]]
        if step_id != expected_step_id:
            raise OriginStepError(f"expected step '{expected_step_id}', got '{step_id}'")

        step = _STEP_BY_ID[step_id]
        self._validate_step_value(step, value)

        selections[step.field] = value
        next_index = row["step_index"] + 1
        now = datetime.now(timezone.utc).isoformat()

        if next_index >= len(step_order):
            if selections.get("_origin_mode") == "fast_birth":
                selections = self._apply_fast_birth_defaults(selections)
            result = self._complete_origin(session_id, selections)
            result_json = json.dumps(result.model_dump(), separators=(",", ":"), sort_keys=True)
            self._sqlite.execute(
                """
                UPDATE origin_sessions
                SET status = 'completed', step_index = ?, selections_json = ?, result_json = ?, updated_at = ?
                WHERE id = ?
                """,
                (next_index, json.dumps(selections, sort_keys=True), result_json, now, session_id),
            )
            self._sqlite.commit()
            response = self._session_response(session_id)
            return OriginStepResponse(**response.model_dump(), result=result)

        self._sqlite.execute(
            """
            UPDATE origin_sessions
            SET step_index = ?, selections_json = ?, updated_at = ?
            WHERE id = ?
            """,
            (next_index, json.dumps(selections, sort_keys=True), now, session_id),
        )
        self._sqlite.commit()
        response = self._session_response(session_id)
        return OriginStepResponse(**response.model_dump(), result=None)

    def status(self, session_id: str) -> OriginStatusResponse:
        row = self._get_session_row(session_id)
        base = self._session_response(session_id)
        result = None
        if row["result_json"]:
            result = OriginCompletionResult.model_validate(json.loads(row["result_json"]))
        return OriginStatusResponse(**base.model_dump(), result=result)

    def _get_session_row(self, session_id: str) -> sqlite3.Row:
        row = self._sqlite.execute(
            "SELECT * FROM origin_sessions WHERE id = ?", (session_id,)
        ).fetchone()
        if row is None:
            raise OriginSessionNotFoundError(session_id)
        return row

    def _session_response(self, session_id: str) -> OriginStartResponse:
        row = self._get_session_row(session_id)
        selections = json.loads(row["selections_json"])
        step_order = self._step_order_for(selections)
        step_index = row["step_index"]
        current_step = None
        if row["status"] == "in_progress" and step_index < len(step_order):
            current_step = self._step_payload(_STEP_BY_ID[step_order[step_index]])
        public_selections = {k: v for k, v in selections.items() if not k.startswith("_")}
        return OriginStartResponse(
            session_id=session_id,
            status=row["status"],
            current_step=current_step,
            completed_steps=step_index,
            total_steps=len(step_order),
            selections=public_selections,
        )

    @staticmethod
    def _apply_fast_birth_defaults(selections: dict[str, str]) -> dict[str, str]:
        """Fill Standard Origin fields omitted by Fast Birth with balanced defaults."""
        defaults = {
            "name": "AgentMon",
            "creature_base": "biped",
            "body_shape": "compact_round",
            "hands": "mitt_paws",
            "feet": "rounded_paws",
            "eyes": "large_expressive",
            "mouth": "small_smile",
            "color_palette": "electric_blue",
            "signature_mark": "chest_gem",
            "style_lock": "cartoony_mascot",
            "visual_vibe": "neon_comic",
            "skeptical_encouraging": "balanced",
            "fast_thorough": "balanced",
            "uncertainty_policy": "admit_unknown",
            "bad_idea_response": "push_back_gently",
        }
        merged = dict(defaults)
        merged.update(selections)
        return merged

    @staticmethod
    def _step_payload(step: OriginStepDefinition) -> OriginStepPayload:
        return OriginStepPayload(
            step_id=step.step_id,
            field=step.field,
            question=step.question,
            step_type=step.step_type,
            options=step.options,
        )

    @staticmethod
    def _validate_step_value(step: OriginStepDefinition, value: str) -> None:
        if step.step_type == "text":
            if len(value) < step.min_length or len(value) > step.max_length:
                raise OriginStepError(
                    f"text value must be {step.min_length}-{step.max_length} characters"
                )
            return
        if value not in step.options:
            raise OriginStepError(f"invalid value '{value}' for step '{step.step_id}'")

    def refresh_avatar_png_for_genome(self, genome_id: str) -> None:
        """Idempotently render PNG for a persisted genome and refresh graph metadata."""
        row = self._sqlite.execute(
            "SELECT id, agent_id, genome_json FROM avatar_genomes WHERE id = ?",
            (genome_id,),
        ).fetchone()
        if row is None:
            raise AvatarGenomeNotFoundError(genome_id)

        image_row = self._sqlite.execute(
            "SELECT id, image_path, created_at FROM avatar_images WHERE genome_id = ? ORDER BY created_at DESC LIMIT 1",
            (genome_id,),
        ).fetchone()
        if image_row is None:
            raise AvatarGenomeNotFoundError(genome_id)

        genome = AvatarGenome.model_validate_json(row["genome_json"])
        image_id = image_row["id"]
        agent_id = row["agent_id"]
        image_path = image_row["image_path"]
        generated_at = datetime.now(timezone.utc).isoformat()
        fs_path = avatar_artifact_filesystem_path(self._data_dir, genome_id)

        png_bytes = render_avatar_png_bytes(genome)
        artifact_written = False
        kuzu_started = False

        try:
            _write_png_durable(fs_path, png_bytes)
            artifact_written = True

            self._kuzu.execute("BEGIN TRANSACTION")
            kuzu_started = True
            refresh_avatar_image_graph_to_kuzu(
                self._kuzu,
                image_id=image_id,
                agent_id=agent_id,
                genome_id=genome_id,
                image_path=image_path,
                created_at=generated_at,
            )
            self._kuzu.execute("COMMIT")
            kuzu_started = False
        except Exception as exc:
            if kuzu_started:
                try:
                    self._kuzu.execute("ROLLBACK")
                except Exception:
                    pass
            if artifact_written:
                delete_avatar_image_artifact_file(fs_path)
            raise AvatarGenerationError(str(exc)) from exc

    def _complete_origin(self, session_id: str, selections: dict[str, str]) -> OriginCompletionResult:
        personality = build_personality_genome(selections)
        avatar = build_avatar_genome(selections)
        avatar_prompt = build_avatar_prompt(avatar)

        agent_id = str(uuid.uuid4())
        avatar_genome_id = str(uuid.uuid4())
        avatar_image_id = str(uuid.uuid4())
        personality_genome_id = f"{agent_id}:personality"
        now = datetime.now(timezone.utc).isoformat()
        name = selections["name"]
        species = selections["creature_base"].replace("_", " ").title()
        image_path = default_avatar_image_path(avatar_genome_id)
        fs_path = avatar_artifact_filesystem_path(self._data_dir, avatar_genome_id)

        png_bytes = render_avatar_png_bytes(avatar)
        artifact_written = False

        try:
            _write_png_durable(fs_path, png_bytes)
            artifact_written = True

            self._sqlite.execute("BEGIN IMMEDIATE")
            try:
                self._sqlite.execute(
                    """
                    INSERT INTO agents (
                        id, name, species_name, level, total_xp, current_level_xp,
                        evolution_stage, current_avatar_genome_id, personality_genome_json,
                        created_at, updated_at
                    ) VALUES (?, ?, ?, 1, 0, 0, 'Hatchling', ?, ?, ?, ?)
                    """,
                    (
                        agent_id,
                        name,
                        species,
                        avatar_genome_id,
                        personality.model_dump_json(),
                        now,
                        now,
                    ),
                )
                self._sqlite.execute(
                    """
                    INSERT INTO avatar_genomes (
                        id, agent_id, genome_json, avatar_prompt, version, created_at
                    ) VALUES (?, ?, ?, ?, 1, ?)
                    """,
                    (
                        avatar_genome_id,
                        agent_id,
                        avatar.model_dump_json(),
                        avatar_prompt,
                        now,
                    ),
                )

                starter_moves = [selections["starter_move_preference"]]
                nature = selections["starting_type"]
                original_form = {
                    "creature_base": selections["creature_base"],
                    "body_shape": selections["body_shape"],
                    "hands": selections["hands"],
                    "feet": selections["feet"],
                    "eyes": selections["eyes"],
                    "mouth": selections["mouth"],
                }
                locked_visual = avatar.locked.model_dump()
                creator_preferences = {
                    "primary_purpose": selections["primary_purpose"],
                    "relationship_mode": selections["relationship_mode"],
                    "visual_vibe": selections["visual_vibe"],
                    "uncertainty_policy": selections["uncertainty_policy"],
                }

                cert = self._birth_certs.create(
                    agent_id=agent_id,
                    name=name,
                    species=species,
                    starting_type=selections["starting_type"],
                    nature=nature,
                    starter_moves=starter_moves,
                    original_form=original_form,
                    locked_visual_traits=locked_visual,
                    creator_preferences=creator_preferences,
                    first_avatar_prompt=avatar_prompt,
                    personality_genome_id=personality_genome_id,
                    avatar_genome_id=avatar_genome_id,
                    commit=False,
                )

                insert_avatar_image_sqlite(
                    self._sqlite,
                    image_id=avatar_image_id,
                    agent_id=agent_id,
                    genome_id=avatar_genome_id,
                    image_path=image_path,
                    created_at=now,
                )

                self._kuzu.execute("BEGIN TRANSACTION")
                try:
                    self._persist_kuzu(
                        agent_id=agent_id,
                        name=name,
                        avatar_genome_id=avatar_genome_id,
                        avatar=avatar,
                        avatar_prompt=avatar_prompt,
                        avatar_image_id=avatar_image_id,
                        image_path=image_path,
                        created_at=now,
                    )
                    self._kuzu.execute("COMMIT")
                except Exception:
                    self._kuzu.execute("ROLLBACK")
                    raise

                self._sqlite.commit()
            except Exception:
                self._sqlite.rollback()
                raise
        except Exception:
            if artifact_written:
                delete_avatar_image_artifact_file(fs_path)
            raise

        return OriginCompletionResult(
            agent_id=agent_id,
            birth_certificate_id=cert.id,
            personality_genome_id=personality_genome_id,
            avatar_genome_id=avatar_genome_id,
            avatar_prompt=avatar_prompt,
            name=name,
        )

    def _persist_kuzu(
        self,
        *,
        agent_id: str,
        name: str,
        avatar_genome_id: str,
        avatar: AvatarGenome,
        avatar_prompt: str,
        avatar_image_id: str,
        image_path: str,
        created_at: str,
    ) -> None:
        self._kuzu.execute(
            "CREATE (a:Agent {id: $id, name: $name, level: 1, total_xp: 0, current_level_xp: 0, evolution_stage: 'Hatchling', status: 'active', created_at: $ts})",
            {"id": agent_id, "name": name, "ts": created_at},
        )
        locked = avatar.locked
        self._kuzu.execute(
            """
            CREATE (g:AvatarGenome {
                id: $id, agent_id: $agent_id, base_species: $base_species,
                primary_color: $primary_color, signature_mark: $signature_mark,
                style_lock: $style_lock, avatar_prompt: $prompt, created_at: $ts
            })
            """,
            {
                "id": avatar_genome_id,
                "agent_id": agent_id,
                "base_species": locked.base_species,
                "primary_color": locked.primary_color,
                "signature_mark": locked.signature_mark,
                "style_lock": locked.style_lock,
                "prompt": avatar_prompt,
                "ts": created_at,
            },
        )
        self._kuzu.execute(
            """
            MATCH (a:Agent {id: $agent_id}), (g:AvatarGenome {id: $genome_id})
            CREATE (a)-[:AGENT_HAS_AVATAR {linked_at: $ts}]->(g)
            """,
            {"agent_id": agent_id, "genome_id": avatar_genome_id, "ts": created_at},
        )
        sync_avatar_genome_derived_from_to_kuzu(
            self._kuzu,
            avatar_genome_id=avatar_genome_id,
            agent_id=agent_id,
            derived_at=created_at,
        )
        sync_avatar_image_graph_to_kuzu(
            self._kuzu,
            image_id=avatar_image_id,
            agent_id=agent_id,
            genome_id=avatar_genome_id,
            image_path=image_path,
            created_at=created_at,
        )


def spectrum_score(value: str) -> float:
    return _SPECTRUM_SCORES.get(value, 0.5)


def build_personality_genome(selections: dict[str, str]) -> PersonalityGenome:
    return PersonalityGenome(
        primary_purpose=selections["primary_purpose"],
        direct_gentle=selections["direct_gentle"],
        serious_playful=selections["serious_playful"],
        concise_detailed=selections["concise_detailed"],
        cautious_bold=selections["cautious_bold"],
        logical_creative=selections["logical_creative"],
        independent_asks_first=selections["independent_asks_first"],
        skeptical_encouraging=selections["skeptical_encouraging"],
        fast_thorough=selections["fast_thorough"],
        uncertainty_policy=selections["uncertainty_policy"],
        bad_idea_response=selections["bad_idea_response"],
        relationship_mode=selections["relationship_mode"],
        starter_move_preference=selections["starter_move_preference"],
        starting_type=selections["starting_type"],
        directness_score=spectrum_score(selections["direct_gentle"]),
        playfulness_score=spectrum_score(selections["serious_playful"]),
        verbosity_score=spectrum_score(selections["concise_detailed"]),
        boldness_score=spectrum_score(selections["cautious_bold"]),
        creativity_score=spectrum_score(selections["logical_creative"]),
        autonomy_score=spectrum_score(selections["independent_asks_first"]),
        encouragement_score=spectrum_score(selections["skeptical_encouraging"]),
        thoroughness_score=spectrum_score(selections["fast_thorough"]),
        risk_awareness_score=1.0 - spectrum_score(selections["cautious_bold"]),
        precision_score=1.0 - spectrum_score(selections["logical_creative"]),
        adaptability_score=spectrum_score(selections["logical_creative"]),
        empathy_score=1.0 - spectrum_score(selections["direct_gentle"]),
        initiative_score=spectrum_score(selections["independent_asks_first"]),
    )


def build_avatar_genome(selections: dict[str, str]) -> AvatarGenome:
    forbidden = ["realism", "text", "logos", "watermarks", "extra_fingers", "malformed_limbs"]
    return AvatarGenome(
        locked=AvatarLockedTraits(
            base_species=selections["creature_base"],
            primary_color=selections["color_palette"],
            signature_mark=selections["signature_mark"],
            style_lock=selections["style_lock"],
            forbidden_traits=forbidden,
            core_silhouette=selections["body_shape"],
        ),
        mutable=AvatarMutableTraits(
            aura_strength="moderate",
            body_size="medium",
            posture="upright",
            mark_complexity="simple",
            skill_symbols=[selections["starter_move_preference"]],
            badge_symbols=[],
        ),
        visual_vibe=selections["visual_vibe"],
        body_details={
            "hands": selections["hands"],
            "feet": selections["feet"],
            "eyes": selections["eyes"],
            "mouth": selections["mouth"],
        },
    )
