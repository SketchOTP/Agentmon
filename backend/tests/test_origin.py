"""Origin Sequence API and persistence tests."""

from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.config import AppConfig
from app.db.kuzudb import KUZU_NODE_METADATA_PROPERTIES, avatar_artifact_filesystem_path, default_avatar_image_path
from app.main import create_app
from app.schemas.genomes import AvatarGenome, AvatarLockedTraits, AvatarMutableTraits
from app.schemas.origin import OriginCompletionResult
from app.schemas.validation_schemas import STRUCTURED_OUTPUT_REGISTRY, validate_structured_output
from app.services.avatar_prompt import build_avatar_prompt
from app.services.birth_certificate_service import BirthCertificateImmutableError, BirthCertificateService
from app.services.origin_service import ORIGIN_STEPS, OriginService, build_avatar_genome, build_personality_genome


def _mock_http(url: str, headers: dict[str, str], body: bytes, timeout: float) -> tuple[int, str]:
    if "/embeddings" in url:
        return 200, json.dumps({"data": [{"embedding": [0.1] * 8}]})
    if "/chat/" in url:
        return 200, json.dumps({"choices": [{"message": {"content": "OK"}}]})
    return 200, "{}"


@pytest.fixture
def client(tmp_path) -> TestClient:
    config = AppConfig(data_dir=tmp_path / "data")
    with TestClient(create_app(config, http_post=_mock_http)) as test_client:
        yield test_client


def _valid_value_for_step(step_id: str) -> str:
    step = next(s for s in ORIGIN_STEPS if s.step_id == step_id)
    if step.step_type == "text":
        return "TestMon"
    return step.options[0]


def _complete_origin(client: TestClient, session_id: str) -> dict:
    for step in ORIGIN_STEPS:
        response = client.post(
            f"/api/origin/step/{step.step_id}",
            json={"session_id": session_id, "value": _valid_value_for_step(step.step_id)},
        )
        assert response.status_code == 200, response.text
        data = response.json()
        if step.step_id != ORIGIN_STEPS[-1].step_id:
            assert data["status"] == "in_progress"
            assert data["current_step"]["step_id"] == ORIGIN_STEPS[ORIGIN_STEPS.index(step) + 1].step_id
    assert data["status"] == "completed"
    assert data["result"] is not None
    return data


def test_origin_start_returns_first_step(client: TestClient) -> None:
    response = client.post("/api/origin/start")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "in_progress"
    assert data["completed_steps"] == 0
    assert data["total_steps"] == len(ORIGIN_STEPS)
    assert data["current_step"]["step_id"] == ORIGIN_STEPS[0].step_id
    assert data["selections"] == {}


def test_origin_status_reflects_progress(client: TestClient) -> None:
    start = client.post("/api/origin/start").json()
    session_id = start["session_id"]
    first_step = ORIGIN_STEPS[0]
    client.post(
        f"/api/origin/step/{first_step.step_id}",
        json={"session_id": session_id, "value": _valid_value_for_step(first_step.step_id)},
    )
    status = client.get("/api/origin/status", params={"session_id": session_id})
    assert status.status_code == 200
    data = status.json()
    assert data["completed_steps"] == 1
    assert first_step.field in data["selections"]


def test_origin_status_after_completion(client: TestClient) -> None:
    session_id = client.post("/api/origin/start").json()["session_id"]
    completed = _complete_origin(client, session_id)

    status = client.get("/api/origin/status", params={"session_id": session_id})
    assert status.status_code == 200, status.text
    data = status.json()

    assert data["status"] == "completed"
    assert data["completed_steps"] == 25
    assert data["total_steps"] == len(ORIGIN_STEPS)
    assert data["current_step"] is None

    expected_selections = {
        step.field: _valid_value_for_step(step.step_id) for step in ORIGIN_STEPS
    }
    assert set(data["selections"]) == set(expected_selections)
    assert data["selections"] == expected_selections

    assert data["result"] is not None
    result = OriginCompletionResult.model_validate(data["result"])
    assert result.agent_id == completed["result"]["agent_id"]
    assert result.birth_certificate_id == completed["result"]["birth_certificate_id"]
    assert result.personality_genome_id == completed["result"]["personality_genome_id"]
    assert result.avatar_genome_id == completed["result"]["avatar_genome_id"]
    assert result.avatar_prompt == completed["result"]["avatar_prompt"]
    assert result.name == "TestMon"


def test_complete_origin_persists_genomes_and_birth_certificate(client: TestClient) -> None:
    session_id = client.post("/api/origin/start").json()["session_id"]
    completed = _complete_origin(client, session_id)
    result = completed["result"]
    sqlite = client.app.state.sqlite

    agent = sqlite.execute("SELECT * FROM agents WHERE id = ?", (result["agent_id"],)).fetchone()
    assert agent is not None
    assert agent["name"] == "TestMon"
    personality = json.loads(agent["personality_genome_json"])
    assert personality["primary_purpose"] == ORIGIN_STEPS[0].options[0]

    avatar_row = sqlite.execute(
        "SELECT * FROM avatar_genomes WHERE id = ?", (result["avatar_genome_id"],)
    ).fetchone()
    assert avatar_row is not None
    assert avatar_row["avatar_prompt"] == result["avatar_prompt"]

    cert = sqlite.execute(
        "SELECT * FROM birth_certificates WHERE id = ?", (result["birth_certificate_id"],)
    ).fetchone()
    assert cert is not None
    assert cert["name"] == "TestMon"
    assert cert["first_avatar_prompt"] == result["avatar_prompt"]
    assert cert["personality_genome_id"] == result["personality_genome_id"]
    assert cert["avatar_genome_id"] == result["avatar_genome_id"]

    avatar_image = sqlite.execute(
        "SELECT * FROM avatar_images WHERE genome_id = ?", (result["avatar_genome_id"],)
    ).fetchone()
    assert avatar_image is not None
    assert avatar_image["agent_id"] == result["agent_id"]
    assert avatar_image["image_path"] == default_avatar_image_path(result["avatar_genome_id"])


def test_birth_certificate_sqlite_triggers_block_update_and_delete(client: TestClient) -> None:
    session_id = client.post("/api/origin/start").json()["session_id"]
    result = _complete_origin(client, session_id)["result"]
    sqlite = client.app.state.sqlite
    cert_id = result["birth_certificate_id"]

    with pytest.raises(Exception, match="immutable"):
        sqlite.execute("UPDATE birth_certificates SET name = 'Hacked' WHERE id = ?", (cert_id,))
    with pytest.raises(Exception, match="immutable"):
        sqlite.execute("DELETE FROM birth_certificates WHERE id = ?", (cert_id,))


def test_birth_certificate_app_guard_blocks_update_and_delete(client: TestClient) -> None:
    service = BirthCertificateService(client.app.state.sqlite)
    with pytest.raises(BirthCertificateImmutableError):
        service.update("any-id", name="nope")
    with pytest.raises(BirthCertificateImmutableError):
        service.delete("any-id")


def test_avatar_prompt_is_deterministic() -> None:
    genome = AvatarGenome(
        locked=AvatarLockedTraits(
            base_species="biped",
            primary_color="electric_blue",
            signature_mark="chest_gem",
            style_lock="cartoony_mascot",
            forbidden_traits=["realism", "text"],
            core_silhouette="compact_round",
        ),
        mutable=AvatarMutableTraits(
            aura_strength="moderate",
            body_size="medium",
            posture="upright",
            mark_complexity="simple",
            skill_symbols=["analyze"],
            badge_symbols=[],
        ),
        visual_vibe="neon_comic",
        body_details={"eyes": "large_expressive", "hands": "mitt_paws"},
    )
    prompt_a = build_avatar_prompt(genome)
    prompt_b = build_avatar_prompt(genome)
    assert prompt_a == prompt_b
    assert "cel shading" in prompt_a
    assert "bold black outlines" in prompt_a
    assert "full body" in prompt_a
    assert "no realism" in prompt_a
    assert "no text" in prompt_a
    assert "no logos" in prompt_a


def test_kuzu_agent_avatar_nodes_and_edge(client: TestClient) -> None:
    session_id = client.post("/api/origin/start").json()["session_id"]
    result = _complete_origin(client, session_id)["result"]
    kuzu = client.app.state.kuzu

    agent_rows = kuzu.execute(
        "MATCH (a:Agent {id: $id}) RETURN a.id, a.name",
        {"id": result["agent_id"]},
    )
    assert agent_rows.has_next()
    agent = agent_rows.get_next()
    assert agent[0] == result["agent_id"]

    genome_rows = kuzu.execute(
        "MATCH (g:AvatarGenome {id: $id}) RETURN g.base_species, g.avatar_prompt",
        {"id": result["avatar_genome_id"]},
    )
    assert genome_rows.has_next()

    edge_rows = kuzu.execute(
        """
        MATCH (a:Agent {id: $agent_id})-[:AGENT_HAS_AVATAR]->(g:AvatarGenome {id: $genome_id})
        RETURN g.id
        """,
        {"agent_id": result["agent_id"], "genome_id": result["avatar_genome_id"]},
    )
    assert edge_rows.has_next()


def test_kuzu_avatar_image_node_metadata_and_relationships(client: TestClient) -> None:
    session_id = client.post("/api/origin/start").json()["session_id"]
    result = _complete_origin(client, session_id)["result"]
    kuzu = client.app.state.kuzu
    genome_id = result["avatar_genome_id"]
    agent_id = result["agent_id"]

    image_rows = kuzu.execute(
        """
        MATCH (i:AvatarImage {genome_id: $genome_id})
        RETURN i.id, i.agent_id, i.image_path, i.source, i.confidence, i.status,
               i.created_at, i.updated_at, i.last_verified_at, i.expiry_policy,
               i.owner, i.embedding_model, i.embedding_dim
        """,
        {"genome_id": genome_id},
    )
    assert image_rows.has_next()
    row = image_rows.get_next()
    assert row[1] == agent_id
    assert row[2] == default_avatar_image_path(genome_id)
    assert row[3] == "system"
    assert row[4] == "high"
    assert row[5] == "active"
    assert row[6] == row[7]
    assert row[6] is not None

    derived_rows = kuzu.execute(
        """
        MATCH (g:AvatarGenome {id: $genome_id})-[:AVATAR_GENOME_DERIVED_FROM]->(a:Agent {id: $agent_id})
        RETURN g.id, a.id
        """,
        {"genome_id": genome_id, "agent_id": agent_id},
    )
    assert derived_rows.has_next()

    generated_rows = kuzu.execute(
        """
        MATCH (i:AvatarImage {genome_id: $genome_id})-[:AVATAR_IMAGE_GENERATED_FROM]->(g:AvatarGenome {id: $genome_id})
        RETURN i.id, g.id
        """,
        {"genome_id": genome_id},
    )
    assert generated_rows.has_next()

    data_dir = client.app.state.config.data_dir
    fs_path = avatar_artifact_filesystem_path(data_dir, genome_id)
    assert fs_path.is_file()
    assert fs_path.stat().st_size > 0

    for prop in KUZU_NODE_METADATA_PROPERTIES:
        assert prop in {
            "source",
            "confidence",
            "created_at",
            "updated_at",
            "last_verified_at",
            "expiry_policy",
            "owner",
            "status",
            "embedding_model",
            "embedding_dim",
        }


def test_no_parallel_avatar_generate_route(client: TestClient) -> None:
    response = client.post("/api/avatar/generate", json={"genome_id": "any"})
    assert response.status_code == 404


def test_origin_completion_persists_avatar_png_artifact(client: TestClient) -> None:
    session_id = client.post("/api/origin/start").json()["session_id"]
    completed = _complete_origin(client, session_id)
    genome_id = completed["result"]["avatar_genome_id"]
    fs_path = avatar_artifact_filesystem_path(client.app.state.config.data_dir, genome_id)
    assert fs_path.is_file()
    assert fs_path.stat().st_size > 0
    assert completed["result"]["avatar_genome_id"] == genome_id


def test_origin_avatar_refresh_does_not_mutate_genome_row(client: TestClient) -> None:
    session_id = client.post("/api/origin/start").json()["session_id"]
    completed = _complete_origin(client, session_id)
    genome_id = completed["result"]["avatar_genome_id"]
    sqlite = client.app.state.sqlite
    before = sqlite.execute(
        "SELECT genome_json, avatar_prompt, version FROM avatar_genomes WHERE id = ?",
        (genome_id,),
    ).fetchone()
    assert before is not None

    service = OriginService(
        sqlite,
        client.app.state.kuzu,
        client.app.state.config.data_dir,
    )
    service.refresh_avatar_png_for_genome(genome_id)

    after = sqlite.execute(
        "SELECT genome_json, avatar_prompt, version FROM avatar_genomes WHERE id = ?",
        (genome_id,),
    ).fetchone()
    assert after is not None
    assert after["genome_json"] == before["genome_json"]
    assert after["avatar_prompt"] == before["avatar_prompt"]
    assert after["version"] == before["version"]


def test_origin_completion_png_write_failure_leaves_no_db_or_artifact(
    client: TestClient,
) -> None:
    session_id = client.post("/api/origin/start").json()["session_id"]
    for step in ORIGIN_STEPS[:-1]:
        response = client.post(
            f"/api/origin/step/{step.step_id}",
            json={"session_id": session_id, "value": _valid_value_for_step(step.step_id)},
        )
        assert response.status_code == 200, response.text

    sqlite = client.app.state.sqlite
    before_agents = sqlite.execute("SELECT COUNT(*) FROM agents").fetchone()[0]

    with patch(
        "app.services.origin_service._write_png_durable",
        side_effect=OSError("disk full"),
    ):
        with pytest.raises(OSError, match="disk full"):
            client.post(
                f"/api/origin/step/{ORIGIN_STEPS[-1].step_id}",
                json={
                    "session_id": session_id,
                    "value": _valid_value_for_step(ORIGIN_STEPS[-1].step_id),
                },
            )

    after_agents = sqlite.execute("SELECT COUNT(*) FROM agents").fetchone()[0]
    assert after_agents == before_agents
    assert sqlite.execute("SELECT COUNT(*) FROM avatar_images").fetchone()[0] == 0

    avatars_dir = client.app.state.config.data_dir / "avatars"
    assert not any(avatars_dir.glob("*.png")) if avatars_dir.is_dir() else True


def test_origin_avatar_refresh_kuzu_failure_cleans_artifact(client: TestClient) -> None:
    session_id = client.post("/api/origin/start").json()["session_id"]
    completed = _complete_origin(client, session_id)
    genome_id = completed["result"]["avatar_genome_id"]
    fs_path = avatar_artifact_filesystem_path(client.app.state.config.data_dir, genome_id)
    assert fs_path.is_file()

    service = OriginService(
        client.app.state.sqlite,
        client.app.state.kuzu,
        client.app.state.config.data_dir,
    )
    fs_path.unlink()

    with patch(
        "app.services.origin_service.refresh_avatar_image_graph_to_kuzu",
        side_effect=RuntimeError("kuzu edge refresh failed"),
    ):
        with pytest.raises(Exception):
            service.refresh_avatar_png_for_genome(genome_id)

    assert not fs_path.exists()

    kuzu = client.app.state.kuzu
    preserved = kuzu.execute(
        """
        MATCH (i:AvatarImage {genome_id: $genome_id})-[:AVATAR_IMAGE_GENERATED_FROM]->(g:AvatarGenome {id: $genome_id})
        RETURN i.id
        """,
        {"genome_id": genome_id},
    )
    assert preserved.has_next()


def test_origin_avatar_refresh_reuses_existing_sqlite_row(client: TestClient) -> None:
    session_id = client.post("/api/origin/start").json()["session_id"]
    completed = _complete_origin(client, session_id)
    genome_id = completed["result"]["avatar_genome_id"]
    sqlite = client.app.state.sqlite
    before = sqlite.execute(
        "SELECT id FROM avatar_images WHERE genome_id = ?", (genome_id,)
    ).fetchone()
    assert before is not None

    service = OriginService(
        sqlite,
        client.app.state.kuzu,
        client.app.state.config.data_dir,
    )
    service.refresh_avatar_png_for_genome(genome_id)
    service.refresh_avatar_png_for_genome(genome_id)

    after_rows = sqlite.execute(
        "SELECT id FROM avatar_images WHERE genome_id = ?", (genome_id,)
    ).fetchall()
    assert len(after_rows) == 1
    assert after_rows[0]["id"] == before["id"]


def test_origin_completion_rolls_back_sqlite_and_kuzu_on_write_failure(
    client: TestClient,
) -> None:
    session_id = client.post("/api/origin/start").json()["session_id"]
    for step in ORIGIN_STEPS[:-1]:
        response = client.post(
            f"/api/origin/step/{step.step_id}",
            json={"session_id": session_id, "value": _valid_value_for_step(step.step_id)},
        )
        assert response.status_code == 200, response.text

    kuzu_stub = MagicMock(name="kuzu_stub")

    def _execute(query: str, params: dict | None = None) -> MagicMock:
        if query.strip().upper().startswith("BEGIN TRANSACTION"):
            return MagicMock()
        if query.strip().upper().startswith("ROLLBACK"):
            return MagicMock()
        raise RuntimeError("kuzu write failed")

    kuzu_stub.execute.side_effect = _execute
    original_kuzu = client.app.state.kuzu
    client.app.state.kuzu = kuzu_stub
    try:
        with pytest.raises(RuntimeError, match="kuzu write failed"):
            client.post(
                f"/api/origin/step/{ORIGIN_STEPS[-1].step_id}",
                json={
                    "session_id": session_id,
                    "value": _valid_value_for_step(ORIGIN_STEPS[-1].step_id),
                },
            )
    finally:
        client.app.state.kuzu = original_kuzu

    sqlite = client.app.state.sqlite
    assert sqlite.execute("SELECT COUNT(*) FROM agents").fetchone()[0] == 0
    assert sqlite.execute("SELECT COUNT(*) FROM avatar_genomes").fetchone()[0] == 0
    assert sqlite.execute("SELECT COUNT(*) FROM avatar_images").fetchone()[0] == 0
    assert sqlite.execute("SELECT COUNT(*) FROM birth_certificates").fetchone()[0] == 0

    session = sqlite.execute(
        "SELECT status FROM origin_sessions WHERE id = ?", (session_id,)
    ).fetchone()
    assert session["status"] == "in_progress"

    live = client.app.state.kuzu.execute(
        "MATCH (i:AvatarImage) RETURN count(*)",
    )
    assert live.has_next()
    assert int(live.get_next()[0]) == 0

    avatars_dir = client.app.state.config.data_dir / "avatars"
    assert not any(avatars_dir.glob("*.png")) if avatars_dir.is_dir() else True


def test_birth_certificate_create_respects_commit_flag(client: TestClient) -> None:
    sqlite = client.app.state.sqlite
    service = BirthCertificateService(sqlite)
    sqlite.execute("BEGIN IMMEDIATE")
    sqlite.execute(
        """
        INSERT INTO agents (
            id, name, species_name, level, total_xp, current_level_xp,
            evolution_stage, current_avatar_genome_id, personality_genome_json,
            created_at, updated_at
        ) VALUES (
            'agent-defer', 'Defer', 'Test', 1, 0, 0, 'Hatchling', 'genome-defer',
            '{}', '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z'
        )
        """
    )
    cert = service.create(
        agent_id="agent-defer",
        name="Defer",
        species="Test",
        starting_type="curious",
        nature="curious",
        starter_moves=["analyze"],
        original_form={"creature_base": "biped"},
        locked_visual_traits={"style_lock": "cartoony_mascot"},
        creator_preferences={"primary_purpose": "research_assistant"},
        first_avatar_prompt="prompt",
        personality_genome_id="agent-defer:personality",
        avatar_genome_id="genome-defer",
        commit=False,
    )
    pending = sqlite.execute(
        "SELECT COUNT(*) FROM birth_certificates WHERE id = ?", (cert.id,)
    ).fetchone()[0]
    assert int(pending) == 1
    sqlite.rollback()
    after = sqlite.execute(
        "SELECT COUNT(*) FROM birth_certificates WHERE id = ?", (cert.id,)
    ).fetchone()[0]
    assert int(after) == 0


def test_structured_output_registry_includes_origin_schemas() -> None:
    names = set(STRUCTURED_OUTPUT_REGISTRY)
    assert {"PersonalityGenome", "AvatarGenome", "BirthCertificate"}.issubset(names)

    selections = {step.field: _valid_value_for_step(step.step_id) for step in ORIGIN_STEPS}
    personality = build_personality_genome(selections)
    avatar = build_avatar_genome(selections)
    validate_structured_output("PersonalityGenome", personality.model_dump())
    validate_structured_output("AvatarGenome", avatar.model_dump())


def test_origin_wrong_step_id_rejected(client: TestClient) -> None:
    session_id = client.post("/api/origin/start").json()["session_id"]
    response = client.post(
        "/api/origin/step/name",
        json={"session_id": session_id, "value": "TestMon"},
    )
    assert response.status_code == 400


def test_origin_tables_exist(client: TestClient) -> None:
    tables = {
        row[0]
        for row in client.app.state.sqlite.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )
    }
    assert {"origin_sessions", "birth_certificates", "avatar_genomes"}.issubset(tables)

    triggers = {
        row[0]
        for row in client.app.state.sqlite.execute(
            "SELECT name FROM sqlite_master WHERE type='trigger'"
        )
    }
    assert "prevent_birth_cert_update" in triggers
    assert "prevent_birth_cert_delete" in triggers
