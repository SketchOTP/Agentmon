"""Avatar evolution genome mutation tests (D-069)."""

from __future__ import annotations

import json
import sqlite3
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.schemas.genomes import AvatarGenome, AvatarLockedTraits, AvatarMutableTraits
from app.services.avatar_evolution_service import (
    propose_avatar_genome_mutation,
    review_avatar_evolution_genome,
    validate_avatar_consistency,
)
from tests.conftest import complete_origin
from tests.test_evolution_governance import _seed_hatchling_near_evolution
from tests.test_skillsmith_proposal import _xp_ledger_count
from tests.test_tasks import _avatar_snapshot, _evolution_event_count


def _agent_id(client: TestClient) -> str:
    origin = complete_origin(client)
    return origin["agent_id"]


def _evolve_agent(client: TestClient) -> dict:
    response = client.post("/api/agent/evolution/review")
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["evolved"] is True
    return payload


def _genome_review(client: TestClient) -> dict:
    response = client.post("/api/agent/avatar/evolution-genome-review")
    assert response.status_code == 200, response.text
    return response.json()


def _load_genome(sqlite: sqlite3.Connection, genome_id: str) -> AvatarGenome:
    row = sqlite.execute(
        "SELECT genome_json FROM avatar_genomes WHERE id = ?",
        (genome_id,),
    ).fetchone()
    return AvatarGenome.model_validate_json(row["genome_json"])


def test_completed_evolution_event_produces_one_new_genome(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    _seed_hatchling_near_evolution(sqlite, agent_id)
    evolution = _evolve_agent(client)
    genomes_before, _ = _avatar_snapshot(sqlite)

    payload = _genome_review(client)

    assert payload["decision"] == "mutated"
    assert payload["mutated"] is True
    assert payload["evolution_event_id"] == evolution["evolution_event_id"]
    assert payload["new_genome_id"]
    assert payload["genome_version"] == 2
    genomes_after, images_after = _avatar_snapshot(sqlite)
    assert len(genomes_after) == len(genomes_before) + 1
    assert images_after == _avatar_snapshot(sqlite)[1]

    agent_row = sqlite.execute(
        "SELECT current_avatar_genome_id FROM agents WHERE id = ?",
        (agent_id,),
    ).fetchone()
    assert agent_row["current_avatar_genome_id"] == payload["new_genome_id"]


def test_duplicate_review_does_not_create_second_genome(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    _seed_hatchling_near_evolution(sqlite, agent_id)
    _evolve_agent(client)

    first = _genome_review(client)
    genomes_after_first, _ = _avatar_snapshot(sqlite)

    second = _genome_review(client)
    genomes_after_second, _ = _avatar_snapshot(sqlite)

    assert first["decision"] == "mutated"
    assert second["decision"] == "already_mutated"
    assert second["idempotent"] is True
    assert second["new_genome_id"] == first["new_genome_id"]
    assert genomes_after_second == genomes_after_first


def test_readiness_without_evolution_event_cannot_mutate_genome(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    _seed_hatchling_near_evolution(sqlite, agent_id)
    genomes_before, _ = _avatar_snapshot(sqlite)
    agent_before = sqlite.execute(
        "SELECT current_avatar_genome_id FROM agents WHERE id = ?",
        (agent_id,),
    ).fetchone()

    payload = _genome_review(client)

    assert payload["decision"] == "needs_evolution_event"
    assert payload["mutated"] is False
    genomes_after, _ = _avatar_snapshot(sqlite)
    agent_after = sqlite.execute(
        "SELECT current_avatar_genome_id FROM agents WHERE id = ?",
        (agent_id,),
    ).fetchone()
    assert genomes_after == genomes_before
    assert agent_after["current_avatar_genome_id"] == agent_before["current_avatar_genome_id"]


def test_locked_traits_preserved_exactly(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    _seed_hatchling_near_evolution(sqlite, agent_id)
    prior_id = sqlite.execute(
        "SELECT current_avatar_genome_id FROM agents WHERE id = ?",
        (agent_id,),
    ).fetchone()["current_avatar_genome_id"]
    prior = _load_genome(sqlite, prior_id)
    _evolve_agent(client)

    payload = _genome_review(client)
    new_genome = _load_genome(sqlite, payload["new_genome_id"])

    assert new_genome.locked.model_dump() == prior.locked.model_dump()


def test_mutable_traits_change_for_evolution_stage(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    _seed_hatchling_near_evolution(sqlite, agent_id)
    prior_id = sqlite.execute(
        "SELECT current_avatar_genome_id FROM agents WHERE id = ?",
        (agent_id,),
    ).fetchone()["current_avatar_genome_id"]
    prior = _load_genome(sqlite, prior_id)
    _evolve_agent(client)

    payload = _genome_review(client)
    new_genome = _load_genome(sqlite, payload["new_genome_id"])

    assert new_genome.mutable.aura_strength != prior.mutable.aura_strength
    assert new_genome.mutable.posture != prior.mutable.posture
    assert new_genome.mutable.mark_complexity != prior.mutable.mark_complexity
    assert any("evolved_to_trained" in feature for feature in new_genome.mutable.evolution_features)


def test_consistency_validation_failure_blocks_persistence(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    audit = client.app.state.audit
    _seed_hatchling_near_evolution(sqlite, agent_id)
    _evolve_agent(client)
    genomes_before, _ = _avatar_snapshot(sqlite)

    prior = AvatarGenome(
        locked=AvatarLockedTraits(
            base_species="fox",
            primary_color="blue",
            signature_mark="star",
            style_lock="cartoon",
            forbidden_traits=["text", "logos", "watermarks"],
            core_silhouette="round",
        ),
        mutable=AvatarMutableTraits(),
    )
    bad = prior.model_copy(
        update={"locked": prior.locked.model_copy(update={"primary_color": "red"})},
    )

    with patch(
        "app.services.avatar_evolution_service.propose_avatar_genome_mutation",
        return_value=bad,
    ):
        record = review_avatar_evolution_genome(sqlite, kuzu, audit, agent_id)

    assert record.decision == "validation_failed"
    assert record.mutated is False
    assert record.consistency is not None
    assert not record.consistency.passed
    genomes_after, _ = _avatar_snapshot(sqlite)
    assert genomes_after == genomes_before


def test_kuzu_lineage_sync_for_mutated_genome(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    _seed_hatchling_near_evolution(sqlite, agent_id)
    prior_id = sqlite.execute(
        "SELECT current_avatar_genome_id FROM agents WHERE id = ?",
        (agent_id,),
    ).fetchone()["current_avatar_genome_id"]
    evolution = _evolve_agent(client)
    payload = _genome_review(client)
    new_id = payload["new_genome_id"]

    event_edge = kuzu.execute(
        """
        MATCH (e:EvolutionEvent {id: $event_id})-[:EVOLUTION_MUTATED_AVATAR_GENOME]->(g:AvatarGenome {id: $genome_id})
        RETURN COUNT(*) AS n
        """,
        {"event_id": evolution["evolution_event_id"], "genome_id": new_id},
    )
    assert int(event_edge.get_next()[0]) == 1

    lineage_edge = kuzu.execute(
        """
        MATCH (new:AvatarGenome {id: $new_id})-[:AVATAR_GENOME_EVOLVED_FROM]->(prior:AvatarGenome {id: $prior_id})
        RETURN COUNT(*) AS n
        """,
        {"new_id": new_id, "prior_id": prior_id},
    )
    assert int(lineage_edge.get_next()[0]) == 1


def test_no_avatar_images_created(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    _seed_hatchling_near_evolution(sqlite, agent_id)
    _, images_before = _avatar_snapshot(sqlite)
    _evolve_agent(client)
    _genome_review(client)
    _, images_after = _avatar_snapshot(sqlite)
    assert images_after == images_before


def test_no_image_provider_called(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    _seed_hatchling_near_evolution(sqlite, agent_id)
    _evolve_agent(client)

    with patch("app.services.avatar_local_renderer.render_avatar_png_bytes") as render_mock:
        payload = _genome_review(client)
        render_mock.assert_not_called()

    assert payload["decision"] == "mutated"


def test_no_xp_ledger_rows_written(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    _seed_hatchling_near_evolution(sqlite, agent_id)
    _evolve_agent(client)
    before = _xp_ledger_count(sqlite)
    _genome_review(client)
    assert _xp_ledger_count(sqlite) == before


def test_no_additional_evolution_event_created(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    _seed_hatchling_near_evolution(sqlite, agent_id)
    _evolve_agent(client)
    events_before = _evolution_event_count(kuzu)
    _genome_review(client)
    assert _evolution_event_count(kuzu) == events_before


def test_validate_avatar_consistency_rejects_locked_drift() -> None:
    prior = AvatarGenome(
        locked=AvatarLockedTraits(
            base_species="fox",
            primary_color="blue",
            signature_mark="star",
            style_lock="cartoon",
            forbidden_traits=["text", "logos", "watermarks"],
            core_silhouette="round",
        ),
        mutable=AvatarMutableTraits(aura_strength="moderate"),
    )
    proposed = propose_avatar_genome_mutation(
        prior,
        from_stage="Hatchling",
        to_stage="Trained",
        mastered_skill_names=[],
        badge_names=[],
    )
    proposed_bad = proposed.model_copy(
        update={"locked": proposed.locked.model_copy(update={"primary_color": "red"})},
    )
    review = validate_avatar_consistency(prior, proposed_bad, to_stage="Trained")
    assert not review.passed
    assert not review.locked_traits_preserved


def test_genome_review_response_includes_image_pending_note(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    _seed_hatchling_near_evolution(sqlite, agent_id)
    _evolve_agent(client)

    payload = _genome_review(client)

    assert "Image regeneration pending future directive" in payload["image_generation_note"]
    assert "Avatar genome updated from evolution" in payload["inspection_note"]


def test_genome_review_writes_audit_log(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    _seed_hatchling_near_evolution(sqlite, agent_id)
    _evolve_agent(client)
    _genome_review(client)

    row = sqlite.execute(
        """
        SELECT details_json FROM audit_log
        WHERE action = 'avatar_evolution_genome_review'
        ORDER BY created_at DESC LIMIT 1
        """
    ).fetchone()
    details = json.loads(row["details_json"])
    assert details["decision"] == "mutated"
