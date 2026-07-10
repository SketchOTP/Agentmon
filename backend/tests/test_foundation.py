from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import AppConfig, load_app_config
from app.db.kuzudb import bootstrap_kuzu
from app.db.sqlite import bootstrap_sqlite, initialize_sqlite
from app.main import create_app
from app.permissions.models import PermissionScope, check_permission
from app.schemas.registry import (
    KUZU_EDGE_SCHEMAS,
    KUZU_NODE_SCHEMAS,
    SchemaStatus,
    SQLITE_SCHEMAS,
    stub_sqlite_tables,
)

AVATAR_IMAGES_COLUMNS: dict[str, str] = {
    "id": "TEXT",
    "agent_id": "TEXT",
    "genome_id": "TEXT",
    "image_path": "TEXT",
    "created_at": "TEXT",
}

KUZU_DEFERRED_NODE_TABLES = frozenset(
    {
        "CodeFile",
        "Function",
        "Class",
        "APIEndpoint",
        "DatabaseTable",
        "FrontendPage",
        "FrontendComponent",
        "Conflict",
        "BackupSnapshot",
    }
)

KUZU_PHASE_1_CONFIG_NODES = frozenset(
    {"PromptTemplate", "Schema", "Permission", "Config", "UserPreference"}
)

KUZU_PHASE_1_CONFIG_RELS = frozenset(
    {
        "PROMPT_TEMPLATE_USED_BY_AGENT",
        "PROMPT_EXPECTS_SCHEMA",
        "SCHEMA_VALIDATES_OUTPUT",
    }
)


@pytest.fixture
def tmp_data_dir(tmp_path: Path) -> Path:
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    return data_dir


def test_load_app_config_defaults(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    config = load_app_config()
    assert config.data_dir == Path("data")
    assert config.embedding_provider.base_url == "http://localhost:1234/v1"


def test_load_app_config_yaml_override(tmp_path: Path) -> None:
    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        "data_dir: custom_data\nenvironment: test\n",
        encoding="utf-8",
    )
    config = load_app_config(config_path)
    assert config.data_dir == Path("custom_data")
    assert config.environment == "test"


def test_sqlite_initializes_core_tables(tmp_data_dir: Path) -> None:
    db_path = tmp_data_dir / "agentmon.sqlite"
    connection, audit = bootstrap_sqlite(db_path)

    tables = {
        row[0]
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )
    }
    assert {
        "agents",
        "tasks",
        "xp_ledger",
        "audit_log",
        "task_attempts",
        "evaluations",
        "skills",
        "skill_usage",
        "skill_tombstones",
        "backups",
        "avatar_images",
    }.issubset(tables)

    audit_id = audit.log(actor="test", action="probe", resource="foundation")
    assert audit_id >= 1
    connection.close()


def test_xp_ledger_is_append_only(tmp_data_dir: Path) -> None:
    connection = sqlite3.connect(tmp_data_dir / "ledger.sqlite")
    initialize_sqlite(connection)
    connection.execute(
        """
        INSERT INTO agents (id, name, created_at, updated_at)
        VALUES ('a1', 'TestMon', '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')
        """
    )
    connection.execute(
        """
        INSERT INTO xp_ledger (
            id, agent_id, event_type, xp_delta, reason, created_at
        ) VALUES ('x1', 'a1', 'task_reward', 10, 'verified usefulness', '2026-01-01T00:00:00Z')
        """
    )
    connection.commit()
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        connection.execute("UPDATE xp_ledger SET xp_delta = 99 WHERE id = 'x1'")
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        connection.execute("DELETE FROM xp_ledger WHERE id = 'x1'")
    connection.close()


def test_kuzu_initializes_core_graph(tmp_data_dir: Path) -> None:
    _, connection, summary = bootstrap_kuzu(tmp_data_dir / "kuzu_brain")
    assert "Agent" in summary["nodes"]
    assert "Task" in summary["nodes"]
    assert "TaskAttempt" in summary["nodes"]
    assert "Evaluation" in summary["nodes"]
    assert "TruthAudit" in summary["nodes"]
    assert "Unknown" in summary["nodes"]
    assert "ResearchResult" in summary["nodes"]
    assert "KnowledgeClaim" in summary["nodes"]
    assert "Source" in summary["nodes"]
    assert "Skill" in summary["nodes"]
    assert "SkillTombstone" in summary["nodes"]
    assert "AGENT_COMPLETED_TASK" in summary["edges"]
    assert "TASK_HAS_ATTEMPT" in summary["edges"]
    assert "EVALUATION_SCORED_ATTEMPT" in summary["edges"]
    assert "TASK_PRODUCED_UNKNOWN" in summary["edges"]
    assert "UNKNOWN_RESOLVED_BY_RESEARCH" in summary["edges"]
    assert "TASK_USED_SKILL" in summary["edges"]
    assert "SKILL_HAS_TOMBSTONE" in summary["edges"]


def test_avatar_images_table_exists_with_expected_columns(tmp_data_dir: Path) -> None:
    connection = sqlite3.connect(tmp_data_dir / "avatar_images.sqlite")
    connection.execute("PRAGMA foreign_keys = ON")
    initialize_sqlite(connection)

    row = connection.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='avatar_images'"
    ).fetchone()
    assert row is not None
    sql = str(row[0]).upper()
    assert "FOREIGN KEY" in sql
    assert "AGENT_ID" in sql
    assert "GENOME_ID" in sql

    columns = {
        str(info[1]): str(info[2]).upper()
        for info in connection.execute("PRAGMA table_info(avatar_images)")
    }
    assert columns == AVATAR_IMAGES_COLUMNS
    connection.close()


def test_avatar_images_foreign_keys_reject_invalid_parents(tmp_data_dir: Path) -> None:
    connection = sqlite3.connect(tmp_data_dir / "avatar_images_fk.sqlite")
    connection.execute("PRAGMA foreign_keys = ON")
    initialize_sqlite(connection)
    now = "2026-01-01T00:00:00Z"
    connection.execute(
        """
        INSERT INTO agents (id, name, created_at, updated_at)
        VALUES ('a1', 'TestMon', ?, ?)
        """,
        (now, now),
    )
    connection.execute(
        """
        INSERT INTO avatar_genomes (
            id, agent_id, genome_json, avatar_prompt, version, created_at
        ) VALUES ('g1', 'a1', '{}', 'prompt', 1, ?)
        """,
        (now,),
    )
    connection.commit()

    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(
            """
            INSERT INTO avatar_images (
                id, agent_id, genome_id, image_path, created_at
            ) VALUES ('img1', 'missing-agent', 'g1', '/tmp/x.png', ?)
            """,
            (now,),
        )
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(
            """
            INSERT INTO avatar_images (
                id, agent_id, genome_id, image_path, created_at
            ) VALUES ('img2', 'a1', 'missing-genome', '/tmp/x.png', ?)
            """,
            (now,),
        )

    connection.execute(
        """
        INSERT INTO avatar_images (
            id, agent_id, genome_id, image_path, created_at
        ) VALUES ('img3', 'a1', 'g1', '/tmp/ok.png', ?)
        """,
        (now,),
    )
    connection.commit()
    connection.close()


def test_kuzu_phase_1_config_nodes_and_rels_initialized(tmp_data_dir: Path) -> None:
    _, _, summary = bootstrap_kuzu(tmp_data_dir / "kuzu_config")
    nodes = set(summary["nodes"])
    edges = set(summary["edges"])
    assert KUZU_PHASE_1_CONFIG_NODES.issubset(nodes)
    assert KUZU_PHASE_1_CONFIG_RELS.issubset(edges)
    assert summary.get("skipped_phase1_rels", []) == []


def test_deferred_kuzu_schemas_not_initialized(tmp_data_dir: Path) -> None:
    _, _, summary = bootstrap_kuzu(tmp_data_dir / "kuzu_deferred")
    nodes = set(summary["nodes"])
    edges = set(summary["edges"])
    assert KUZU_DEFERRED_NODE_TABLES.isdisjoint(nodes)
    deferred_rels = {
        "CODEFILE_DEFINES_FUNCTION",
        "CONFLICTS_WITH",
        "BACKUP_CONTAINS",
    }
    assert deferred_rels.isdisjoint(edges)


def test_schema_registry_includes_avatar_images_and_phase_1_config_kuzu() -> None:
    sqlite_names = {entry.name for entry in SQLITE_SCHEMAS}
    assert "avatar_images" in sqlite_names
    kuzu_nodes = {entry.name for entry in KUZU_NODE_SCHEMAS}
    kuzu_edges = {entry.name for entry in KUZU_EDGE_SCHEMAS}
    assert KUZU_PHASE_1_CONFIG_NODES.issubset(kuzu_nodes)
    assert KUZU_PHASE_1_CONFIG_RELS.issubset(kuzu_edges)
    for entry in (*SQLITE_SCHEMAS, *KUZU_NODE_SCHEMAS, *KUZU_EDGE_SCHEMAS):
        assert entry.status is SchemaStatus.IMPLEMENTED


def test_downstream_services_have_no_sqlite_column_mismatches() -> None:
    from tests.sqlite_consumer_audit_helpers import audit_consumer_files

    target_files = frozenset(
        {
            "app/services/origin_service.py",
            "app/services/skill_lifecycle_service.py",
            "app/services/skill_evaluator_service.py",
        }
    )
    _refs, mismatches, _ = audit_consumer_files(file_filter=target_files)
    assert mismatches == []


def test_permission_defaults() -> None:
    assert check_permission("operator", PermissionScope.READ_AGENTMON_DB)
    assert not check_permission("main_agent", PermissionScope.WRITE_AGENTMON_DB)
    assert not check_permission("main_agent", PermissionScope.MODIFY_PERMISSIONS)


def test_skill_usage_foreign_key(tmp_data_dir: Path) -> None:
    connection = sqlite3.connect(tmp_data_dir / "skills.sqlite")
    connection.execute("PRAGMA foreign_keys = ON")
    initialize_sqlite(connection)
    connection.execute(
        """
        INSERT INTO agents (id, name, created_at, updated_at)
        VALUES ('a1', 'TestMon', '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')
        """
    )
    connection.execute(
        """
        INSERT INTO tasks (id, user_prompt, status, started_at)
        VALUES ('t1', 'probe', 'done', '2026-01-01T00:00:00Z')
        """
    )
    connection.execute(
        """
        INSERT INTO skills (
            id, name, purpose, domain, created_at, updated_at
        ) VALUES (
            's1', 'Probe Move', 'test FK', 'general',
            '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z'
        )
        """
    )
    connection.execute(
        """
        INSERT INTO skill_usage (
            id, skill_id, task_id, created_at
        ) VALUES (
            'u1', 's1', 't1', '2026-01-01T00:00:00Z'
        )
        """
    )
    connection.commit()
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(
            """
            INSERT INTO skill_usage (
                id, skill_id, task_id, created_at
            ) VALUES (
                'u2', 'missing-skill', 't1', '2026-01-01T00:00:00Z'
            )
            """
        )
    connection.close()


def test_schema_registry_marks_implemented_sqlite() -> None:
    implemented = {entry.name for entry in SQLITE_SCHEMAS if entry.status is SchemaStatus.IMPLEMENTED}
    assert {
        "agents",
        "tasks",
        "xp_ledger",
        "audit_log",
        "task_attempts",
        "evaluations",
        "skills",
        "skill_usage",
        "skill_tombstones",
        "backups",
        "avatar_images",
    }.issubset(implemented)
    assert stub_sqlite_tables() == []


def test_fastapi_startup_initializes_databases(tmp_data_dir: Path) -> None:
    config = AppConfig(data_dir=tmp_data_dir)

    def mock_http(url: str, headers: dict[str, str], body: bytes, timeout: float) -> tuple[int, str]:
        if "/embeddings" in url:
            return 200, '{"data":[{"embedding":[0.1]}]}'
        if "/chat/" in url:
            return 200, '{"choices":[{"message":{"content":"OK"}}]}'
        return 200, "{}"

    with TestClient(create_app(config, http_post=mock_http)) as client:
        response = client.get("/health")
        assert response.status_code == 200
        assert response.json()["status"] == "ok"

        schemas = client.get("/api/schemas").json()
        sqlite_names = {entry["name"] for entry in schemas["sqlite"]}
        assert "agents" in sqlite_names
        assert "skills" in sqlite_names
        skill_entry = next(entry for entry in schemas["sqlite"] if entry["name"] == "skills")
        assert skill_entry["status"] == "implemented"
        assert not any(entry["status"] == "stub" for entry in schemas["sqlite"])

    assert config.sqlite_path.is_file()
    assert config.kuzu_path.exists()
