"""Avatar evolution image regeneration tests (D-070)."""

from __future__ import annotations

import base64
import json
import sqlite3
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.services.avatar_image_regeneration_service import (
    is_pending_manual_image_path,
    pending_manual_image_path,
    review_avatar_evolution_image,
)
from app.services.provider_service import ProviderService
from tests.conftest import complete_origin
from tests.test_avatar_evolution_genome import _genome_review
from tests.test_evolution_governance import _seed_hatchling_near_evolution
from tests.test_skillsmith_proposal import _xp_ledger_count
from tests.test_tasks import _avatar_snapshot, _evolution_event_count


def _agent_id(client: TestClient) -> str:
    return complete_origin(client)["agent_id"]


def _evolve_agent(client: TestClient) -> dict:
    response = client.post("/api/agent/evolution/review")
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["evolved"] is True
    return payload


def _setup_evolved_genome(client: TestClient) -> dict:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    _seed_hatchling_near_evolution(sqlite, agent_id)
    evolution = _evolve_agent(client)
    genome = _genome_review(client)
    return {"agent_id": agent_id, "evolution": evolution, "genome": genome}


def _image_review(client: TestClient) -> dict:
    response = client.post("/api/agent/avatar/evolution-image-review")
    assert response.status_code == 200, response.text
    return response.json()


def test_prompt_only_mode_creates_pending_image_record(client: TestClient) -> None:
    setup = _setup_evolved_genome(client)
    sqlite = client.app.state.sqlite
    _, images_before = _avatar_snapshot(sqlite)
    genomes_before, _ = _avatar_snapshot(sqlite)

    payload = _image_review(client)

    assert payload["decision"] == "prompt_ready"
    assert payload["generated"] is True
    assert payload["mode"] == "prompt_only"
    assert payload["status"] == "pending_manual_image"
    assert payload["avatar_genome_id"] == setup["genome"]["new_genome_id"]
    assert payload["avatar_prompt"]
    assert payload["prompt_metadata"]["locked_traits_preserved"] is True
    assert is_pending_manual_image_path(payload["image_path"])

    genomes_after, images_after = _avatar_snapshot(sqlite)
    assert genomes_after == genomes_before
    assert len(images_after) == len(images_before) + 1


def test_duplicate_review_is_idempotent(client: TestClient) -> None:
    _setup_evolved_genome(client)
    sqlite = client.app.state.sqlite

    first = _image_review(client)
    _, images_after_first = _avatar_snapshot(sqlite)

    second = _image_review(client)
    _, images_after_second = _avatar_snapshot(sqlite)

    assert first["decision"] == "prompt_ready"
    assert second["decision"] == "prompt_ready"
    assert second["idempotent"] is True
    assert second["avatar_image_id"] == first["avatar_image_id"]
    assert images_after_second == images_after_first


def test_needs_evolved_genome_without_genome_mutation(client: TestClient) -> None:
    agent_id = _agent_id(client)
    sqlite = client.app.state.sqlite
    _seed_hatchling_near_evolution(sqlite, agent_id)
    _evolve_agent(client)
    _, images_before = _avatar_snapshot(sqlite)

    payload = _image_review(client)

    assert payload["decision"] == "needs_evolved_genome"
    assert payload["generated"] is False
    _, images_after = _avatar_snapshot(sqlite)
    assert images_after == images_before


def test_no_avatar_genome_rows_change(client: TestClient) -> None:
    _setup_evolved_genome(client)
    sqlite = client.app.state.sqlite
    genomes_before, _ = _avatar_snapshot(sqlite)
    _image_review(client)
    genomes_after, _ = _avatar_snapshot(sqlite)
    assert genomes_after == genomes_before


def test_no_additional_evolution_event(client: TestClient) -> None:
    _setup_evolved_genome(client)
    kuzu = client.app.state.kuzu
    before = _evolution_event_count(kuzu)
    _image_review(client)
    assert _evolution_event_count(kuzu) == before


def test_no_xp_ledger_rows_written(client: TestClient) -> None:
    _setup_evolved_genome(client)
    sqlite = client.app.state.sqlite
    before = _xp_ledger_count(sqlite)
    _image_review(client)
    assert _xp_ledger_count(sqlite) == before


def test_provider_mode_uses_image_boundary_only(client: TestClient) -> None:
    setup = _setup_evolved_genome(client)
    sqlite = client.app.state.sqlite
    kuzu = client.app.state.kuzu
    audit = client.app.state.audit
    provider_service: ProviderService = client.app.state.provider_service
    data_dir = client.app.state.config.data_dir

    sqlite.execute(
        """
        UPDATE provider_configs
        SET provider_type = 'openai_compatible',
            base_url = 'http://image.test',
            default_model = 'dall-e-2'
        WHERE provider_role = 'image'
        """
    )
    sqlite.commit()

    fake_png = b"\x89PNG\r\n\x1a\nfake"
    b64 = base64.b64encode(fake_png).decode()

    def mock_http(url: str, headers: dict, body: bytes, timeout: float) -> tuple[int, str]:
        if "/images/generations" in url:
            return 200, json.dumps({"data": [{"b64_json": b64}]})
        raise AssertionError(f"unexpected provider URL: {url}")

    with patch.object(provider_service, "_http_post", side_effect=mock_http):
        record = review_avatar_evolution_image(
            sqlite,
            kuzu,
            audit,
            provider_service,
            data_dir,
            setup["agent_id"],
        )

    assert record.decision == "generated"
    assert record.mode == "provider"
    assert record.status == "generated"
    assert record.image_path == f"/avatars/{setup['genome']['new_genome_id']}.png"


def test_kuzu_avatar_image_lineage_sync(client: TestClient) -> None:
    setup = _setup_evolved_genome(client)
    kuzu = client.app.state.kuzu
    payload = _image_review(client)
    genome_id = setup["genome"]["new_genome_id"]
    image_id = payload["avatar_image_id"]

    node = kuzu.execute(
        """
        MATCH (i:AvatarImage {id: $image_id})
        RETURN i.genome_id, i.image_path
        """,
        {"image_id": image_id},
    )
    assert node.has_next()
    row = node.get_next()
    assert str(row[0]) == genome_id

    edge = kuzu.execute(
        """
        MATCH (i:AvatarImage {id: $image_id})-[:AVATAR_IMAGE_GENERATED_FROM]->(g:AvatarGenome {id: $genome_id})
        RETURN COUNT(*) AS n
        """,
        {"image_id": image_id, "genome_id": genome_id},
    )
    assert int(edge.get_next()[0]) == 1


def test_inspection_note_prompt_ready(client: TestClient) -> None:
    _setup_evolved_genome(client)
    payload = _image_review(client)
    assert "manual image generation" in payload["inspection_note"].lower()


def test_no_chat_provider_called_for_image(client: TestClient) -> None:
    _setup_evolved_genome(client)
    provider_service: ProviderService = client.app.state.provider_service

    with patch.object(provider_service, "chat_completion") as chat_mock:
        payload = _image_review(client)
        chat_mock.assert_not_called()

    assert payload["decision"] == "prompt_ready"


def test_image_review_writes_audit_log(client: TestClient) -> None:
    _setup_evolved_genome(client)
    sqlite = client.app.state.sqlite
    _image_review(client)

    row = sqlite.execute(
        """
        SELECT details_json FROM audit_log
        WHERE action = 'avatar_evolution_image_review'
        ORDER BY created_at DESC LIMIT 1
        """
    ).fetchone()
    details = json.loads(row["details_json"])
    assert details["decision"] == "prompt_ready"
    assert details["evolution_event_id"]


def test_pending_manual_path_helper() -> None:
    path = pending_manual_image_path("genome-123")
    assert path == "pending_manual_image/genome-123"
    assert is_pending_manual_image_path(path)
