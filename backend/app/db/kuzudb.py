from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

import kuzu

# §10.3 metadata properties required on Phase 1 node tables created in D-030.
# Pre-existing nodes (Agent, Task, Skill, …) may lack these — additive ALTER
# is unsupported; gaps documented per-table below, not forcibly reshaped.
KUZU_NODE_METADATA_PROPERTIES: tuple[str, ...] = (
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
)

_KUZU_META_DDL = """
    source STRING DEFAULT 'system',
    confidence STRING DEFAULT 'medium',
    updated_at STRING,
    last_verified_at STRING,
    expiry_policy STRING DEFAULT '',
    owner STRING DEFAULT 'system',
    status STRING DEFAULT 'active',
    embedding_model STRING DEFAULT '',
    embedding_dim INT64 DEFAULT 0
"""

# ponytail: pre-existing Agent node lacks §10.3 metadata properties (see KUZU_NODE_METADATA_PROPERTIES).
AGENT_NODE_DDL = """
CREATE NODE TABLE IF NOT EXISTS Agent(
    id STRING,
    name STRING,
    level INT64,
    total_xp INT64 DEFAULT 0,
    current_level_xp INT64 DEFAULT 0,
    status STRING,
    created_at STRING,
    PRIMARY KEY(id)
);
"""

AGENT_XP_MIGRATION_DDL: tuple[str, ...] = (
    "ALTER TABLE Agent ADD total_xp INT64 DEFAULT 0;",
    "ALTER TABLE Agent ADD current_level_xp INT64 DEFAULT 0;",
    "ALTER TABLE Agent ADD evolution_stage STRING DEFAULT 'Hatchling';",
)

BADGE_NODE_DDL = """
CREATE NODE TABLE IF NOT EXISTS Badge(
    id STRING,
    name STRING,
    domain STRING,
    created_at STRING,
    PRIMARY KEY(id)
);
"""

AGENT_EARNED_BADGE_DDL = """
CREATE REL TABLE IF NOT EXISTS AGENT_EARNED_BADGE(
    FROM Agent TO Badge,
    earned_at STRING
);
"""

TASK_NODE_DDL = """
CREATE NODE TABLE IF NOT EXISTS Task(
    id STRING,
    status STRING,
    domain STRING,
    created_at STRING,
    PRIMARY KEY(id)
);
"""

XP_EVENT_NODE_DDL = """
CREATE NODE TABLE IF NOT EXISTS XPEvent(
    id STRING,
    agent_id STRING,
    xp_delta INT64,
    event_type STRING,
    created_at STRING,
    PRIMARY KEY(id)
);
"""

AGENT_COMPLETED_TASK_DDL = """
CREATE REL TABLE IF NOT EXISTS AGENT_COMPLETED_TASK(
    FROM Agent TO Task,
    completed_at STRING
);
"""

TASK_EARNED_XP_DDL = """
CREATE REL TABLE IF NOT EXISTS TASK_EARNED_XP(
    FROM Task TO XPEvent,
    recorded_at STRING
);
"""

AVATAR_GENOME_NODE_DDL = """
CREATE NODE TABLE IF NOT EXISTS AvatarGenome(
    id STRING,
    agent_id STRING,
    base_species STRING,
    primary_color STRING,
    signature_mark STRING,
    style_lock STRING,
    avatar_prompt STRING,
    created_at STRING,
    PRIMARY KEY(id)
);
"""

AGENT_HAS_AVATAR_DDL = """
CREATE REL TABLE IF NOT EXISTS AGENT_HAS_AVATAR(
    FROM Agent TO AvatarGenome,
    linked_at STRING
);
"""

TASK_ATTEMPT_NODE_DDL = """
CREATE NODE TABLE IF NOT EXISTS TaskAttempt(
    id STRING,
    task_id STRING,
    agent_id STRING,
    status STRING,
    created_at STRING,
    PRIMARY KEY(id)
);
"""

EVALUATION_NODE_DDL = """
CREATE NODE TABLE IF NOT EXISTS Evaluation(
    id STRING,
    task_attempt_id STRING,
    verdict STRING,
    total_score INT64,
    created_at STRING,
    PRIMARY KEY(id)
);
"""

TRUTH_AUDIT_NODE_DDL = """
CREATE NODE TABLE IF NOT EXISTS TruthAudit(
    id STRING,
    task_attempt_id STRING,
    penalty_xp INT64,
    created_at STRING,
    PRIMARY KEY(id)
);
"""

UNKNOWN_NODE_DDL = """
CREATE NODE TABLE IF NOT EXISTS Unknown(
    id STRING,
    task_id STRING,
    description STRING,
    unknown_type STRING,
    status STRING,
    created_at STRING,
    PRIMARY KEY(id)
);
"""

TASK_HAS_ATTEMPT_DDL = """
CREATE REL TABLE IF NOT EXISTS TASK_HAS_ATTEMPT(
    FROM Task TO TaskAttempt,
    created_at STRING
);
"""

EVALUATION_SCORED_ATTEMPT_DDL = """
CREATE REL TABLE IF NOT EXISTS EVALUATION_SCORED_ATTEMPT(
    FROM Evaluation TO TaskAttempt,
    scored_at STRING
);
"""

TASK_PRODUCED_UNKNOWN_DDL = """
CREATE REL TABLE IF NOT EXISTS TASK_PRODUCED_UNKNOWN(
    FROM Task TO Unknown,
    created_at STRING
);
"""

RESEARCH_RESULT_NODE_DDL = """
CREATE NODE TABLE IF NOT EXISTS ResearchResult(
    id STRING,
    unknown_id STRING,
    agent_id STRING,
    explanation STRING,
    summary STRING,
    confidence STRING,
    status STRING,
    created_at STRING,
    PRIMARY KEY(id)
);
"""

KNOWLEDGE_CLAIM_NODE_DDL = """
CREATE NODE TABLE IF NOT EXISTS KnowledgeClaim(
    id STRING,
    claim_text STRING,
    confidence STRING,
    domain STRING,
    created_at STRING,
    PRIMARY KEY(id)
);
"""

SOURCE_NODE_DDL = """
CREATE NODE TABLE IF NOT EXISTS Source(
    id STRING,
    title STRING,
    url STRING,
    source_type STRING,
    retrieved_at STRING,
    created_at STRING,
    PRIMARY KEY(id)
);
"""

SKILL_NODE_DDL = """
CREATE NODE TABLE IF NOT EXISTS Skill(
    id STRING,
    name STRING,
    purpose STRING,
    domain STRING,
    version INT64,
    status STRING,
    trust_level STRING,
    procedure STRING,
    inputs_schema_json STRING,
    outputs_schema_json STRING,
    safety_notes STRING,
    pinned BOOL,
    usage_count INT64,
    success_count INT64,
    failure_count INT64,
    success_rate DOUBLE,
    avg_score_delta DOUBLE,
    token_cost_avg DOUBLE,
    created_at STRING,
    updated_at STRING,
    last_used_at STRING,
    PRIMARY KEY(id)
);
"""

SKILL_TOMBSTONE_NODE_DDL = """
CREATE NODE TABLE IF NOT EXISTS SkillTombstone(
    id STRING,
    old_skill_name STRING,
    old_skill_purpose STRING,
    removal_reason STRING,
    embedding_hash STRING,
    archived_at STRING,
    PRIMARY KEY(id)
);
"""

SKILL_VERSION_NODE_DDL = f"""
CREATE NODE TABLE IF NOT EXISTS SkillVersion(
    id STRING,
    skill_id STRING,
    version INT64,
    procedure STRING,
    created_at STRING,
    {_KUZU_META_DDL},
    PRIMARY KEY(id)
);
"""

SKILL_USAGE_NODE_DDL = f"""
CREATE NODE TABLE IF NOT EXISTS SkillUsage(
    id STRING,
    skill_id STRING,
    task_id STRING,
    selected BOOL,
    applied BOOL,
    created_at STRING,
    {_KUZU_META_DDL},
    PRIMARY KEY(id)
);
"""

DOMAIN_NODE_DDL = f"""
CREATE NODE TABLE IF NOT EXISTS Domain(
    id STRING,
    name STRING,
    created_at STRING,
    {_KUZU_META_DDL},
    PRIMARY KEY(id)
);
"""

EVOLUTION_EVENT_NODE_DDL = f"""
CREATE NODE TABLE IF NOT EXISTS EvolutionEvent(
    id STRING,
    agent_id STRING,
    from_stage STRING,
    to_stage STRING,
    created_at STRING,
    {_KUZU_META_DDL},
    PRIMARY KEY(id)
);
"""

AVATAR_IMAGE_NODE_DDL = f"""
CREATE NODE TABLE IF NOT EXISTS AvatarImage(
    id STRING,
    agent_id STRING,
    genome_id STRING,
    image_path STRING,
    created_at STRING,
    {_KUZU_META_DDL},
    PRIMARY KEY(id)
);
"""

PROVIDER_NODE_DDL = f"""
CREATE NODE TABLE IF NOT EXISTS Provider(
    id STRING,
    name STRING,
    provider_type STRING,
    base_url STRING,
    created_at STRING,
    {_KUZU_META_DDL},
    PRIMARY KEY(id)
);
"""

MODEL_NODE_DDL = f"""
CREATE NODE TABLE IF NOT EXISTS Model(
    id STRING,
    provider_id STRING,
    model_name STRING,
    role STRING,
    created_at STRING,
    {_KUZU_META_DDL},
    PRIMARY KEY(id)
);
"""

PROMPT_TEMPLATE_NODE_DDL = f"""
CREATE NODE TABLE IF NOT EXISTS PromptTemplate(
    id STRING,
    name STRING,
    role STRING,
    template_text STRING,
    version INT64,
    created_at STRING,
    {_KUZU_META_DDL},
    PRIMARY KEY(id)
);
"""

SCHEMA_NODE_DDL = f"""
CREATE NODE TABLE IF NOT EXISTS Schema(
    id STRING,
    name STRING,
    schema_json STRING,
    schema_type STRING,
    created_at STRING,
    {_KUZU_META_DDL},
    PRIMARY KEY(id)
);
"""

PERMISSION_NODE_DDL = f"""
CREATE NODE TABLE IF NOT EXISTS Permission(
    id STRING,
    actor STRING,
    scope STRING,
    granted BOOL,
    created_at STRING,
    {_KUZU_META_DDL},
    PRIMARY KEY(id)
);
"""

CONFIG_NODE_DDL = f"""
CREATE NODE TABLE IF NOT EXISTS Config(
    id STRING,
    config_key STRING,
    value_json STRING,
    created_at STRING,
    {_KUZU_META_DDL},
    PRIMARY KEY(id)
);
"""

USER_PREFERENCE_NODE_DDL = f"""
CREATE NODE TABLE IF NOT EXISTS UserPreference(
    id STRING,
    agent_id STRING,
    preference_key STRING,
    preference_value STRING,
    created_at STRING,
    {_KUZU_META_DDL},
    PRIMARY KEY(id)
);
"""

UNKNOWN_RESOLVED_BY_RESEARCH_DDL = """
CREATE REL TABLE IF NOT EXISTS UNKNOWN_RESOLVED_BY_RESEARCH(
    FROM Unknown TO ResearchResult,
    resolved_at STRING
);
"""

RESEARCH_CREATED_KNOWLEDGE_DDL = """
CREATE REL TABLE IF NOT EXISTS RESEARCH_CREATED_KNOWLEDGE(
    FROM ResearchResult TO KnowledgeClaim,
    created_at STRING
);
"""

KNOWLEDGE_SUPPORTED_BY_SOURCE_DDL = """
CREATE REL TABLE IF NOT EXISTS KNOWLEDGE_SUPPORTED_BY_SOURCE(
    FROM KnowledgeClaim TO Source,
    linked_at STRING
);
"""

TASK_USED_SKILL_DDL = """
CREATE REL TABLE IF NOT EXISTS TASK_USED_SKILL(
    FROM Task TO Skill,
    used_at STRING
);
"""

SKILL_HAS_TOMBSTONE_DDL = """
CREATE REL TABLE IF NOT EXISTS SKILL_HAS_TOMBSTONE(
    FROM Skill TO SkillTombstone,
    linked_at STRING
);
"""

SKILL_DUPLICATES_SKILL_DDL = """
CREATE REL TABLE IF NOT EXISTS SKILL_DUPLICATES_SKILL(
    FROM Skill TO Skill,
    linked_at STRING,
    proposal_id STRING,
    link_source STRING
);
"""

UNKNOWN_DUPLICATES_UNKNOWN_DDL = """
CREATE REL TABLE IF NOT EXISTS UNKNOWN_DUPLICATES_UNKNOWN(
    FROM Unknown TO Unknown,
    linked_at STRING,
    proposal_id STRING,
    link_source STRING
);
"""

TRUTH_AUDIT_FLAGGED_CLAIM_DDL = """
CREATE REL TABLE IF NOT EXISTS TRUTH_AUDIT_FLAGGED_CLAIM(
    FROM TruthAudit TO KnowledgeClaim,
    flagged_at STRING
);
"""

SKILL_USED_IN_TASK_DDL = """
CREATE REL TABLE IF NOT EXISTS SKILL_USED_IN_TASK(
    FROM Skill TO Task,
    used_at STRING
);
"""

EVOLUTION_TRIGGERED_BY_DDL = """
CREATE REL TABLE IF NOT EXISTS EVOLUTION_TRIGGERED_BY(
    FROM EvolutionEvent TO Agent,
    triggered_at STRING
);
"""

AVATAR_IMAGE_GENERATED_FROM_DDL = """
CREATE REL TABLE IF NOT EXISTS AVATAR_IMAGE_GENERATED_FROM(
    FROM AvatarImage TO AvatarGenome,
    generated_at STRING
);
"""

AVATAR_GENOME_DERIVED_FROM_DDL = """
CREATE REL TABLE IF NOT EXISTS AVATAR_GENOME_DERIVED_FROM(
    FROM AvatarGenome TO Agent,
    derived_at STRING
);
"""

EVOLUTION_MUTATED_AVATAR_GENOME_DDL = """
CREATE REL TABLE IF NOT EXISTS EVOLUTION_MUTATED_AVATAR_GENOME(
    FROM EvolutionEvent TO AvatarGenome,
    mutated_at STRING
);
"""

AVATAR_GENOME_EVOLVED_FROM_DDL = """
CREATE REL TABLE IF NOT EXISTS AVATAR_GENOME_EVOLVED_FROM(
    FROM AvatarGenome TO AvatarGenome,
    evolved_at STRING
);
"""

PROVIDER_RUNS_MODEL_DDL = """
CREATE REL TABLE IF NOT EXISTS PROVIDER_RUNS_MODEL(
    FROM Provider TO Model,
    assigned_at STRING
);
"""

MODEL_ASSIGNED_TO_ROLE_DDL = """
CREATE REL TABLE IF NOT EXISTS MODEL_ASSIGNED_TO_ROLE(
    FROM Model TO Provider,
    role STRING,
    assigned_at STRING
);
"""

PROMPT_TEMPLATE_USED_BY_AGENT_DDL = """
CREATE REL TABLE IF NOT EXISTS PROMPT_TEMPLATE_USED_BY_AGENT(
    FROM PromptTemplate TO Agent,
    used_at STRING
);
"""

PROMPT_EXPECTS_SCHEMA_DDL = """
CREATE REL TABLE IF NOT EXISTS PROMPT_EXPECTS_SCHEMA(
    FROM PromptTemplate TO Schema,
    linked_at STRING
);
"""

SCHEMA_VALIDATES_OUTPUT_DDL = """
CREATE REL TABLE IF NOT EXISTS SCHEMA_VALIDATES_OUTPUT(
    FROM Schema TO Evaluation,
    validated_at STRING
);
"""

# Phase 1 Kuzu targets for schema completeness (D-030 directive subset).
KUZU_PHASE_1_NODE_TABLES: tuple[str, ...] = (
    "Agent",
    "Task",
    "TaskAttempt",
    "Evaluation",
    "TruthAudit",
    "XPEvent",
    "Unknown",
    "ResearchResult",
    "KnowledgeClaim",
    "Source",
    "Skill",
    "SkillVersion",
    "SkillUsage",
    "SkillTombstone",
    "Domain",
    "Badge",
    "EvolutionEvent",
    "AvatarGenome",
    "AvatarImage",
    "Provider",
    "Model",
    "PromptTemplate",
    "Schema",
    "Permission",
    "Config",
    "UserPreference",
)

KUZU_PHASE_1_REL_TABLES: tuple[str, ...] = (
    "AGENT_COMPLETED_TASK",
    "TASK_HAS_ATTEMPT",
    "TASK_USED_SKILL",
    "TASK_PRODUCED_UNKNOWN",
    "TASK_EARNED_XP",
    "EVALUATION_SCORED_ATTEMPT",
    "TRUTH_AUDIT_FLAGGED_CLAIM",
    "UNKNOWN_RESOLVED_BY_RESEARCH",
    "RESEARCH_CREATED_KNOWLEDGE",
    "SKILL_HAS_TOMBSTONE",
    "SKILL_USED_IN_TASK",
    "EVOLUTION_TRIGGERED_BY",
    "AVATAR_IMAGE_GENERATED_FROM",
    "AVATAR_GENOME_DERIVED_FROM",
    "PROVIDER_RUNS_MODEL",
    "MODEL_ASSIGNED_TO_ROLE",
    "PROMPT_TEMPLATE_USED_BY_AGENT",
    "PROMPT_EXPECTS_SCHEMA",
    "SCHEMA_VALIDATES_OUTPUT",
)

KUZU_PHASE_1_NEW_NODE_TABLES: tuple[str, ...] = (
    "SkillVersion",
    "SkillUsage",
    "Domain",
    "EvolutionEvent",
    "AvatarImage",
    "Provider",
    "Model",
    "PromptTemplate",
    "Schema",
    "Permission",
    "Config",
    "UserPreference",
)

CORE_NODE_DDL: tuple[str, ...] = (
    AGENT_NODE_DDL,
    TASK_NODE_DDL,
    XP_EVENT_NODE_DDL,
    AVATAR_GENOME_NODE_DDL,
    TASK_ATTEMPT_NODE_DDL,
    EVALUATION_NODE_DDL,
    TRUTH_AUDIT_NODE_DDL,
    UNKNOWN_NODE_DDL,
    RESEARCH_RESULT_NODE_DDL,
    KNOWLEDGE_CLAIM_NODE_DDL,
    SOURCE_NODE_DDL,
    BADGE_NODE_DDL,
    SKILL_NODE_DDL,
    SKILL_TOMBSTONE_NODE_DDL,
    SKILL_VERSION_NODE_DDL,
    SKILL_USAGE_NODE_DDL,
    DOMAIN_NODE_DDL,
    EVOLUTION_EVENT_NODE_DDL,
    AVATAR_IMAGE_NODE_DDL,
    PROVIDER_NODE_DDL,
    MODEL_NODE_DDL,
    PROMPT_TEMPLATE_NODE_DDL,
    SCHEMA_NODE_DDL,
    PERMISSION_NODE_DDL,
    CONFIG_NODE_DDL,
    USER_PREFERENCE_NODE_DDL,
)

KUZU_PHASE_1_REL_ENDPOINTS: dict[str, tuple[str, str]] = {
    "AGENT_COMPLETED_TASK": ("Agent", "Task"),
    "TASK_HAS_ATTEMPT": ("Task", "TaskAttempt"),
    "TASK_USED_SKILL": ("Task", "Skill"),
    "TASK_PRODUCED_UNKNOWN": ("Task", "Unknown"),
    "TASK_EARNED_XP": ("Task", "XPEvent"),
    "EVALUATION_SCORED_ATTEMPT": ("Evaluation", "TaskAttempt"),
    "TRUTH_AUDIT_FLAGGED_CLAIM": ("TruthAudit", "KnowledgeClaim"),
    "UNKNOWN_RESOLVED_BY_RESEARCH": ("Unknown", "ResearchResult"),
    "RESEARCH_CREATED_KNOWLEDGE": ("ResearchResult", "KnowledgeClaim"),
    "SKILL_HAS_TOMBSTONE": ("Skill", "SkillTombstone"),
    "SKILL_USED_IN_TASK": ("Skill", "Task"),
    "EVOLUTION_TRIGGERED_BY": ("EvolutionEvent", "Agent"),
    "AVATAR_IMAGE_GENERATED_FROM": ("AvatarImage", "AvatarGenome"),
    "AVATAR_GENOME_DERIVED_FROM": ("AvatarGenome", "Agent"),
    "PROVIDER_RUNS_MODEL": ("Provider", "Model"),
    "MODEL_ASSIGNED_TO_ROLE": ("Model", "Provider"),
    "PROMPT_TEMPLATE_USED_BY_AGENT": ("PromptTemplate", "Agent"),
    "PROMPT_EXPECTS_SCHEMA": ("PromptTemplate", "Schema"),
    "SCHEMA_VALIDATES_OUTPUT": ("Schema", "Evaluation"),
}

KUZU_PHASE_1_REL_DDL: dict[str, str] = {
    "AGENT_COMPLETED_TASK": AGENT_COMPLETED_TASK_DDL,
    "TASK_HAS_ATTEMPT": TASK_HAS_ATTEMPT_DDL,
    "TASK_USED_SKILL": TASK_USED_SKILL_DDL,
    "TASK_PRODUCED_UNKNOWN": TASK_PRODUCED_UNKNOWN_DDL,
    "TASK_EARNED_XP": TASK_EARNED_XP_DDL,
    "EVALUATION_SCORED_ATTEMPT": EVALUATION_SCORED_ATTEMPT_DDL,
    "TRUTH_AUDIT_FLAGGED_CLAIM": TRUTH_AUDIT_FLAGGED_CLAIM_DDL,
    "UNKNOWN_RESOLVED_BY_RESEARCH": UNKNOWN_RESOLVED_BY_RESEARCH_DDL,
    "RESEARCH_CREATED_KNOWLEDGE": RESEARCH_CREATED_KNOWLEDGE_DDL,
    "SKILL_HAS_TOMBSTONE": SKILL_HAS_TOMBSTONE_DDL,
    "SKILL_USED_IN_TASK": SKILL_USED_IN_TASK_DDL,
    "EVOLUTION_TRIGGERED_BY": EVOLUTION_TRIGGERED_BY_DDL,
    "AVATAR_IMAGE_GENERATED_FROM": AVATAR_IMAGE_GENERATED_FROM_DDL,
    "AVATAR_GENOME_DERIVED_FROM": AVATAR_GENOME_DERIVED_FROM_DDL,
    "PROVIDER_RUNS_MODEL": PROVIDER_RUNS_MODEL_DDL,
    "MODEL_ASSIGNED_TO_ROLE": MODEL_ASSIGNED_TO_ROLE_DDL,
    "PROMPT_TEMPLATE_USED_BY_AGENT": PROMPT_TEMPLATE_USED_BY_AGENT_DDL,
    "PROMPT_EXPECTS_SCHEMA": PROMPT_EXPECTS_SCHEMA_DDL,
    "SCHEMA_VALIDATES_OUTPUT": SCHEMA_VALIDATES_OUTPUT_DDL,
}

# Non–Phase-1 rel tables (endpoints always created in CORE_NODE_DDL).
KUZU_EXTRA_REL_DDL: tuple[str, ...] = (
    AGENT_HAS_AVATAR_DDL,
    AGENT_EARNED_BADGE_DDL,
    KNOWLEDGE_SUPPORTED_BY_SOURCE_DDL,
    EVOLUTION_MUTATED_AVATAR_GENOME_DDL,
    AVATAR_GENOME_EVOLVED_FROM_DDL,
    SKILL_DUPLICATES_SKILL_DDL,
    UNKNOWN_DUPLICATES_UNKNOWN_DDL,
)

CORE_REL_DDL: tuple[str, ...] = (
    *KUZU_PHASE_1_REL_DDL.values(),
    *KUZU_EXTRA_REL_DDL,
)


def connect_kuzu(path: Path) -> tuple[kuzu.Database, kuzu.Connection]:
    path.parent.mkdir(parents=True, exist_ok=True)
    database = kuzu.Database(str(path))
    connection = kuzu.Connection(database)
    return database, connection


def _apply_kuzu_migrations(connection: kuzu.Connection, migrations: tuple[str, ...]) -> None:
    for ddl in migrations:
        try:
            connection.execute(ddl)
        except RuntimeError as exc:
            # ponytail: warm DBs may already have columns from CREATE or prior migration
            msg = str(exc).lower()
            if "already exists" in msg or "already has property" in msg:
                continue
            raise


def _kuzu_show_tables(connection: kuzu.Connection) -> tuple[set[str], set[str]]:
    node_names: set[str] = set()
    rel_names: set[str] = set()
    result = connection.execute("CALL show_tables() RETURN *")
    while result.has_next():
        row = result.get_next()
        name = str(row[1])
        table_type = str(row[2])
        if table_type == "NODE":
            node_names.add(name)
        elif table_type == "REL":
            rel_names.add(name)
    return node_names, rel_names


def initialize_kuzu(connection: kuzu.Connection) -> dict[str, list[str] | list[dict[str, str]]]:
    for ddl in CORE_NODE_DDL:
        connection.execute(ddl)
    _apply_kuzu_migrations(connection, AGENT_XP_MIGRATION_DDL)

    node_names, _ = _kuzu_show_tables(connection)
    skipped_phase1: list[dict[str, str]] = []
    for rel_name in KUZU_PHASE_1_REL_TABLES:
        from_node, to_node = KUZU_PHASE_1_REL_ENDPOINTS[rel_name]
        missing = [n for n in (from_node, to_node) if n not in node_names]
        if missing:
            skipped_phase1.append(
                {
                    "rel": rel_name,
                    "reason": f"missing endpoint node table(s): {', '.join(missing)}",
                }
            )
            continue
        connection.execute(KUZU_PHASE_1_REL_DDL[rel_name])

    for ddl in KUZU_EXTRA_REL_DDL:
        connection.execute(ddl)

    node_names, rel_names = _kuzu_show_tables(connection)
    return {
        "nodes": sorted(node_names),
        "edges": sorted(rel_names),
        "skipped_phase1_rels": skipped_phase1,
    }


def close_kuzu(
    database: kuzu.Database | None,
    connection: kuzu.Connection | None,
) -> None:
    """No-op close hook; caller must nullify refs and gc.collect()."""
    del connection, database


def bootstrap_kuzu(path: Path) -> tuple[kuzu.Database, kuzu.Connection, dict[str, list[str]]]:
    database, connection = connect_kuzu(path)
    summary = initialize_kuzu(connection)
    return database, connection, summary


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _field(row: Mapping[str, Any] | sqlite3.Row, key: str, default: Any = None) -> Any:
    try:
        value = row[key]
    except (KeyError, IndexError):
        return default
    return default if value is None else value


def _sqlite_bool(value: Any) -> bool:
    return bool(value)


def _kuzu_node_exists(connection: kuzu.Connection, label: str, node_id: str) -> bool:
    result = connection.execute(
        f"MATCH (n:{label} {{id: $id}}) RETURN n.id",
        {"id": node_id},
    )
    return result.has_next()


def sync_task_to_kuzu(connection: kuzu.Connection, row: Mapping[str, Any] | sqlite3.Row) -> None:
    """Upsert Task node from a SQLite tasks row."""
    task_id = str(_field(row, "id"))
    created_at = _field(row, "started_at") or _field(row, "completed_at") or _utc_now()
    params = {
        "id": task_id,
        "status": str(_field(row, "status", "pending")),
        "domain": str(_field(row, "domain", "general")),
        "created_at": str(created_at),
    }
    if _kuzu_node_exists(connection, "Task", task_id):
        connection.execute(
            """
            MATCH (t:Task {id: $id})
            SET t.status = $status, t.domain = $domain, t.created_at = $created_at
            """,
            params,
        )
    else:
        connection.execute(
            """
            CREATE (t:Task {
                id: $id, status: $status, domain: $domain, created_at: $created_at
            })
            """,
            params,
        )


def sync_xp_event_to_kuzu(connection: kuzu.Connection, row: Mapping[str, Any] | sqlite3.Row) -> None:
    """Upsert XPEvent node and edges from a SQLite xp_ledger row."""
    xp_id = str(_field(row, "id"))
    agent_id = str(_field(row, "agent_id"))
    task_id = _field(row, "task_id")
    skill_id = _field(row, "related_skill_id")
    created_at = str(_field(row, "created_at", _utc_now()))
    params = {
        "id": xp_id,
        "agent_id": agent_id,
        "delta": int(_field(row, "xp_delta", 0)),
        "event_type": str(_field(row, "event_type", "")),
        "ts": created_at,
    }
    if _kuzu_node_exists(connection, "XPEvent", xp_id):
        connection.execute(
            """
            MATCH (x:XPEvent {id: $id})
            SET x.agent_id = $agent_id,
                x.xp_delta = $delta,
                x.event_type = $event_type,
                x.created_at = $ts
            """,
            params,
        )
    else:
        connection.execute(
            """
            CREATE (x:XPEvent {
                id: $id, agent_id: $agent_id, xp_delta: $delta,
                event_type: $event_type, created_at: $ts
            })
            """,
            params,
        )
    if task_id:
        existing = connection.execute(
            """
            MATCH (t:Task {id: $task_id})-[r:TASK_EARNED_XP]->(x:XPEvent {id: $xp_id})
            RETURN r.recorded_at
            """,
            {"task_id": str(task_id), "xp_id": xp_id},
        )
        if not existing.has_next():
            connection.execute(
                """
                MATCH (t:Task {id: $task_id}), (x:XPEvent {id: $xp_id})
                CREATE (t)-[:TASK_EARNED_XP {recorded_at: $ts}]->(x)
                """,
                {"task_id": str(task_id), "xp_id": xp_id, "ts": created_at},
            )
    if skill_id:
        try:
            existing = connection.execute(
                """
                MATCH (s:Skill {id: $skill_id})-[r:SKILL_EARNED_XP]->(x:XPEvent {id: $xp_id})
                RETURN r.recorded_at
                """,
                {"skill_id": str(skill_id), "xp_id": xp_id},
            )
            if not existing.has_next():
                connection.execute(
                    """
                    MATCH (s:Skill {id: $skill_id}), (x:XPEvent {id: $xp_id})
                    CREATE (s)-[:SKILL_EARNED_XP {recorded_at: $ts}]->(x)
                    """,
                    {"skill_id": str(skill_id), "xp_id": xp_id, "ts": created_at},
                )
        except RuntimeError:
            # ponytail: SKILL_EARNED_XP rel may be absent on older Kuzu DBs; XPEvent still recorded
            pass


def sync_skill_to_kuzu(connection: kuzu.Connection, row: Mapping[str, Any] | sqlite3.Row) -> None:
    """Upsert Skill node from a SQLite skills row with correct Kuzu types."""
    skill_id = str(_field(row, "id"))
    token_cost = _field(row, "token_cost_avg")
    params: dict[str, Any] = {
        "id": skill_id,
        "name": str(_field(row, "name", "")),
        "purpose": str(_field(row, "purpose", "")),
        "domain": str(_field(row, "domain", "general")),
        "version": int(_field(row, "version", 1)),
        "status": str(_field(row, "status", "draft")),
        "trust_level": str(_field(row, "trust_level", "untrusted")),
        "procedure": str(_field(row, "procedure", "")),
        "inputs_schema_json": str(_field(row, "inputs_schema_json", "{}")),
        "outputs_schema_json": str(_field(row, "outputs_schema_json", "{}")),
        "safety_notes": str(_field(row, "safety_notes", "")),
        "pinned": _sqlite_bool(_field(row, "pinned", 0)),
        "usage_count": int(_field(row, "usage_count", 0)),
        "success_count": int(_field(row, "success_count", 0)),
        "failure_count": int(_field(row, "failure_count", 0)),
        "success_rate": float(_field(row, "success_rate", 0.0)),
        "avg_score_delta": float(_field(row, "avg_score_delta", 0.0)),
        "token_cost_avg": float(token_cost) if token_cost is not None else None,
        "created_at": str(_field(row, "created_at", _utc_now())),
        "updated_at": str(_field(row, "updated_at", _utc_now())),
        "last_used_at": _field(row, "last_used_at"),
    }
    if _kuzu_node_exists(connection, "Skill", skill_id):
        connection.execute(
            """
            MATCH (s:Skill {id: $id})
            SET s.name = $name,
                s.purpose = $purpose,
                s.domain = $domain,
                s.version = $version,
                s.status = $status,
                s.trust_level = $trust_level,
                s.procedure = $procedure,
                s.inputs_schema_json = $inputs_schema_json,
                s.outputs_schema_json = $outputs_schema_json,
                s.safety_notes = $safety_notes,
                s.pinned = $pinned,
                s.usage_count = $usage_count,
                s.success_count = $success_count,
                s.failure_count = $failure_count,
                s.success_rate = $success_rate,
                s.avg_score_delta = $avg_score_delta,
                s.token_cost_avg = $token_cost_avg,
                s.created_at = $created_at,
                s.updated_at = $updated_at,
                s.last_used_at = $last_used_at
            """,
            params,
        )
    else:
        connection.execute(
            """
            CREATE (s:Skill {
                id: $id,
                name: $name,
                purpose: $purpose,
                domain: $domain,
                version: $version,
                status: $status,
                trust_level: $trust_level,
                procedure: $procedure,
                inputs_schema_json: $inputs_schema_json,
                outputs_schema_json: $outputs_schema_json,
                safety_notes: $safety_notes,
                pinned: $pinned,
                usage_count: $usage_count,
                success_count: $success_count,
                failure_count: $failure_count,
                success_rate: $success_rate,
                avg_score_delta: $avg_score_delta,
                token_cost_avg: $token_cost_avg,
                created_at: $created_at,
                updated_at: $updated_at,
                last_used_at: $last_used_at
            })
            """,
            params,
        )


def sync_skill_tombstone_to_kuzu(
    connection: kuzu.Connection,
    row: Mapping[str, Any] | sqlite3.Row,
) -> None:
    """Upsert SkillTombstone node from a SQLite skill_tombstones row."""
    tombstone_id = str(_field(row, "id"))
    params = {
        "id": tombstone_id,
        "old_skill_name": str(_field(row, "old_skill_name", "")),
        "old_skill_purpose": str(_field(row, "old_skill_purpose", "")),
        "removal_reason": str(_field(row, "removal_reason", "")),
        "embedding_hash": str(_field(row, "embedding_hash", "")),
        "archived_at": str(_field(row, "archived_at", _utc_now())),
    }
    if _kuzu_node_exists(connection, "SkillTombstone", tombstone_id):
        connection.execute(
            """
            MATCH (st:SkillTombstone {id: $id})
            SET st.old_skill_name = $old_skill_name,
                st.old_skill_purpose = $old_skill_purpose,
                st.removal_reason = $removal_reason,
                st.embedding_hash = $embedding_hash,
                st.archived_at = $archived_at
            """,
            params,
        )
    else:
        connection.execute(
            """
            CREATE (st:SkillTombstone {
                id: $id,
                old_skill_name: $old_skill_name,
                old_skill_purpose: $old_skill_purpose,
                removal_reason: $removal_reason,
                embedding_hash: $embedding_hash,
                archived_at: $archived_at
            })
            """,
            params,
        )


def sync_task_used_skill_to_kuzu(
    connection: kuzu.Connection,
    *,
    task_id: str,
    skill_id: str,
    used_at: str,
) -> None:
    """Ensure TASK_USED_SKILL edge exists and reflects the latest usage timestamp."""
    existing = connection.execute(
        """
        MATCH (t:Task {id: $task_id})-[r:TASK_USED_SKILL]->(s:Skill {id: $skill_id})
        RETURN r.used_at
        """,
        {"task_id": task_id, "skill_id": skill_id},
    )
    if existing.has_next():
        connection.execute(
            """
            MATCH (t:Task {id: $task_id})-[r:TASK_USED_SKILL]->(s:Skill {id: $skill_id})
            SET r.used_at = $used_at
            """,
            {"task_id": task_id, "skill_id": skill_id, "used_at": used_at},
        )
        return
    connection.execute(
        """
        MATCH (t:Task {id: $task_id}), (s:Skill {id: $skill_id})
        CREATE (t)-[:TASK_USED_SKILL {used_at: $used_at}]->(s)
        """,
        {"task_id": task_id, "skill_id": skill_id, "used_at": used_at},
    )


def sync_skill_has_tombstone_to_kuzu(
    connection: kuzu.Connection,
    *,
    skill_id: str,
    tombstone_id: str,
    linked_at: str,
) -> None:
    """Ensure SKILL_HAS_TOMBSTONE edge exists and reflects the latest link timestamp."""
    existing = connection.execute(
        """
        MATCH (s:Skill {id: $skill_id})-[r:SKILL_HAS_TOMBSTONE]->(st:SkillTombstone {id: $tombstone_id})
        RETURN r.linked_at
        """,
        {"skill_id": skill_id, "tombstone_id": tombstone_id},
    )
    if existing.has_next():
        connection.execute(
            """
            MATCH (s:Skill {id: $skill_id})-[r:SKILL_HAS_TOMBSTONE]->(st:SkillTombstone {id: $tombstone_id})
            SET r.linked_at = $linked_at
            """,
            {"skill_id": skill_id, "tombstone_id": tombstone_id, "linked_at": linked_at},
        )
        return
    connection.execute(
        """
        MATCH (s:Skill {id: $skill_id}), (st:SkillTombstone {id: $tombstone_id})
        CREATE (s)-[:SKILL_HAS_TOMBSTONE {linked_at: $linked_at}]->(st)
        """,
        {"skill_id": skill_id, "tombstone_id": tombstone_id, "linked_at": linked_at},
    )


def sync_unknown_to_kuzu(connection: kuzu.Connection, row: Mapping[str, Any] | sqlite3.Row) -> None:
    """Upsert Unknown node from a SQLite unknowns row — projection only."""
    unknown_id = str(_field(row, "id"))
    params = {
        "id": unknown_id,
        "task_id": str(_field(row, "task_id", "")),
        "description": str(_field(row, "description", "")),
        "unknown_type": str(_field(row, "unknown_type", "")),
        "status": str(_field(row, "status", "")),
        "created_at": str(_field(row, "created_at", _utc_now())),
    }
    if _kuzu_node_exists(connection, "Unknown", unknown_id):
        connection.execute(
            """
            MATCH (u:Unknown {id: $id})
            SET u.task_id = $task_id,
                u.description = $description,
                u.unknown_type = $unknown_type,
                u.status = $status,
                u.created_at = $created_at
            """,
            params,
        )
    else:
        connection.execute(
            """
            CREATE (u:Unknown {
                id: $id,
                task_id: $task_id,
                description: $description,
                unknown_type: $unknown_type,
                status: $status,
                created_at: $created_at
            })
            """,
            params,
        )


def _ordered_pair(left_id: str, right_id: str) -> tuple[str, str]:
    return (left_id, right_id) if left_id <= right_id else (right_id, left_id)


def _kuzu_rel_exists(
    connection: kuzu.Connection,
    *,
    rel_type: str,
    from_label: str,
    from_id: str,
    to_label: str,
    to_id: str,
) -> bool:
    result = connection.execute(
        f"""
        MATCH (a:{from_label} {{id: $from_id}})-[r:{rel_type}]->(b:{to_label} {{id: $to_id}})
        RETURN r
        """,
        {"from_id": from_id, "to_id": to_id},
    )
    return result.has_next()


def sync_skill_duplicates_skill_to_kuzu(
    connection: kuzu.Connection,
    *,
    skill_id_a: str,
    skill_id_b: str,
    linked_at: str,
    proposal_id: str,
    link_source: str = "graph_deduper_governance",
) -> bool:
    """Ensure canonical SKILL_DUPLICATES_SKILL edge exists. Returns True if newly created."""
    from_id, to_id = _ordered_pair(skill_id_a, skill_id_b)
    if _kuzu_rel_exists(
        connection,
        rel_type="SKILL_DUPLICATES_SKILL",
        from_label="Skill",
        from_id=from_id,
        to_label="Skill",
        to_id=to_id,
    ):
        return False
    connection.execute(
        """
        MATCH (a:Skill {id: $from_id}), (b:Skill {id: $to_id})
        CREATE (a)-[:SKILL_DUPLICATES_SKILL {
            linked_at: $linked_at,
            proposal_id: $proposal_id,
            link_source: $link_source
        }]->(b)
        """,
        {
            "from_id": from_id,
            "to_id": to_id,
            "linked_at": linked_at,
            "proposal_id": proposal_id,
            "link_source": link_source,
        },
    )
    return True


def sync_unknown_duplicates_unknown_to_kuzu(
    connection: kuzu.Connection,
    *,
    unknown_id_a: str,
    unknown_id_b: str,
    linked_at: str,
    proposal_id: str,
    link_source: str = "graph_deduper_governance",
) -> bool:
    """Ensure canonical UNKNOWN_DUPLICATES_UNKNOWN edge exists. Returns True if newly created."""
    from_id, to_id = _ordered_pair(unknown_id_a, unknown_id_b)
    if _kuzu_rel_exists(
        connection,
        rel_type="UNKNOWN_DUPLICATES_UNKNOWN",
        from_label="Unknown",
        from_id=from_id,
        to_label="Unknown",
        to_id=to_id,
    ):
        return False
    connection.execute(
        """
        MATCH (a:Unknown {id: $from_id}), (b:Unknown {id: $to_id})
        CREATE (a)-[:UNKNOWN_DUPLICATES_UNKNOWN {
            linked_at: $linked_at,
            proposal_id: $proposal_id,
            link_source: $link_source
        }]->(b)
        """,
        {
            "from_id": from_id,
            "to_id": to_id,
            "linked_at": linked_at,
            "proposal_id": proposal_id,
            "link_source": link_source,
        },
    )
    return True


def create_skill(
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection,
    *,
    name: str,
    purpose: str,
    domain: str = "general",
    skill_id: str | None = None,
    **fields: Any,
) -> str:
    """Create a skill in SQLite and sync the Skill node to Kuzu."""
    now = _utc_now()
    skill_id = skill_id or str(uuid.uuid4())
    sqlite.execute(
        """
        INSERT INTO skills (
            id, name, purpose, domain, version, status, trust_level, procedure,
            inputs_schema_json, outputs_schema_json, safety_notes, pinned,
            usage_count, success_count, failure_count, success_rate,
            avg_score_delta, token_cost_avg, created_at, updated_at, last_used_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            skill_id,
            name,
            purpose,
            domain,
            int(fields.get("version", 1)),
            str(fields.get("status", "draft")),
            str(fields.get("trust_level", "untrusted")),
            str(fields.get("procedure", "")),
            str(fields.get("inputs_schema_json", "{}")),
            str(fields.get("outputs_schema_json", "{}")),
            str(fields.get("safety_notes", "")),
            int(fields.get("pinned", 0)),
            int(fields.get("usage_count", 0)),
            int(fields.get("success_count", 0)),
            int(fields.get("failure_count", 0)),
            float(fields.get("success_rate", 0.0)),
            float(fields.get("avg_score_delta", 0.0)),
            fields.get("token_cost_avg"),
            now,
            now,
            fields.get("last_used_at"),
        ),
    )
    row = sqlite.execute("SELECT * FROM skills WHERE id = ?", (skill_id,)).fetchone()
    assert row is not None
    sync_skill_to_kuzu(kuzu_conn, row)
    return skill_id


def update_skill(
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection,
    skill_id: str,
    **fields: Any,
) -> None:
    """Update a skill in SQLite and sync the Skill node to Kuzu."""
    if not fields:
        return
    allowed = {
        "name",
        "purpose",
        "domain",
        "version",
        "status",
        "trust_level",
        "procedure",
        "inputs_schema_json",
        "outputs_schema_json",
        "safety_notes",
        "pinned",
        "usage_count",
        "success_count",
        "failure_count",
        "success_rate",
        "avg_score_delta",
        "token_cost_avg",
        "last_used_at",
    }
    updates = {key: value for key, value in fields.items() if key in allowed}
    if not updates:
        return
    updates["updated_at"] = _utc_now()
    assignments = ", ".join(f"{key} = ?" for key in updates)
    sqlite.execute(
        f"UPDATE skills SET {assignments} WHERE id = ?",
        (*updates.values(), skill_id),
    )
    row = sqlite.execute("SELECT * FROM skills WHERE id = ?", (skill_id,)).fetchone()
    if row is None:
        raise ValueError(f"skill {skill_id} not found")
    sync_skill_to_kuzu(kuzu_conn, row)


def record_skill_usage(
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection,
    *,
    skill_id: str,
    task_id: str,
    usage_id: str | None = None,
    created_at: str | None = None,
    **fields: Any,
) -> str:
    """Record skill usage in SQLite and sync TASK_USED_SKILL in Kuzu."""
    created_at = created_at or _utc_now()
    usage_id = usage_id or str(uuid.uuid4())
    sqlite.execute(
        """
        INSERT INTO skill_usage (
            id, skill_id, task_id, selected, applied, helped, hurt, irrelevant,
            score_before, score_after, evaluator_notes, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            usage_id,
            skill_id,
            task_id,
            int(fields.get("selected", 0)),
            int(fields.get("applied", 0)),
            int(fields.get("helped", 0)),
            int(fields.get("hurt", 0)),
            int(fields.get("irrelevant", 0)),
            fields.get("score_before"),
            fields.get("score_after"),
            str(fields.get("evaluator_notes", "")),
            created_at,
        ),
    )
    task_row = sqlite.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    skill_row = sqlite.execute("SELECT * FROM skills WHERE id = ?", (skill_id,)).fetchone()
    if task_row is not None:
        sync_task_to_kuzu(kuzu_conn, task_row)
    if skill_row is not None:
        sync_skill_to_kuzu(kuzu_conn, skill_row)
    sync_task_used_skill_to_kuzu(
        kuzu_conn,
        task_id=task_id,
        skill_id=skill_id,
        used_at=created_at,
    )
    return usage_id


def archive_skill_as_tombstone(
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection,
    skill_id: str,
    *,
    removal_reason: str,
    embedding_hash: str,
    tombstone_id: str | None = None,
    archived_at: str | None = None,
) -> str:
    """Archive a skill into skill_tombstones and sync SkillTombstone + SKILL_HAS_TOMBSTONE."""
    skill_row = sqlite.execute("SELECT * FROM skills WHERE id = ?", (skill_id,)).fetchone()
    if skill_row is None:
        raise ValueError(f"skill {skill_id} not found")
    archived_at = archived_at or _utc_now()
    tombstone_id = tombstone_id or str(uuid.uuid4())
    sqlite.execute(
        """
        INSERT INTO skill_tombstones (
            id, old_skill_name, old_skill_purpose, removal_reason,
            embedding_hash, archived_at
        ) VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            tombstone_id,
            skill_row["name"],
            skill_row["purpose"],
            removal_reason,
            embedding_hash,
            archived_at,
        ),
    )
    sqlite.execute(
        "UPDATE skills SET status = 'archived', updated_at = ? WHERE id = ?",
        (archived_at, skill_id),
    )
    tombstone_row = sqlite.execute(
        "SELECT * FROM skill_tombstones WHERE id = ?",
        (tombstone_id,),
    ).fetchone()
    updated_skill = sqlite.execute("SELECT * FROM skills WHERE id = ?", (skill_id,)).fetchone()
    assert tombstone_row is not None and updated_skill is not None
    sync_skill_to_kuzu(kuzu_conn, updated_skill)
    sync_skill_tombstone_to_kuzu(kuzu_conn, tombstone_row)
    sync_skill_has_tombstone_to_kuzu(
        kuzu_conn,
        skill_id=skill_id,
        tombstone_id=tombstone_id,
        linked_at=archived_at,
    )
    return tombstone_id


def default_avatar_image_path(genome_id: str) -> str:
    """Default rendered avatar path keyed by genome id."""
    return f"/avatars/{genome_id}.png"


def avatar_artifact_filesystem_path(data_dir: Path, genome_id: str) -> Path:
    """Filesystem location for persisted avatar PNG artifacts."""
    return data_dir / "avatars" / f"{genome_id}.png"


def delete_avatar_image_artifact_file(path: Path) -> None:
    """Remove a partial or orphaned avatar PNG artifact if present."""
    if path.is_file():
        path.unlink(missing_ok=True)


def _kuzu_system_metadata(
    created_at: str,
    *,
    confidence: str = "high",
) -> dict[str, Any]:
    """Explicit §10.3 metadata for Phase-1 nodes (updated_at mirrors created_at)."""
    return {
        "source": "system",
        "confidence": confidence,
        "created_at": created_at,
        "updated_at": created_at,
        "last_verified_at": "",
        "expiry_policy": "",
        "owner": "system",
        "status": "active",
        "embedding_model": "",
        "embedding_dim": 0,
    }


def insert_avatar_image_sqlite(
    sqlite: sqlite3.Connection,
    *,
    image_id: str,
    agent_id: str,
    genome_id: str,
    image_path: str,
    created_at: str,
) -> None:
    """Insert one avatar_images row. Caller owns the SQLite transaction boundary."""
    sqlite.execute(
        """
        INSERT INTO avatar_images (id, agent_id, genome_id, image_path, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (image_id, agent_id, genome_id, image_path, created_at),
    )


def sync_avatar_image_node_to_kuzu(
    connection: kuzu.Connection,
    *,
    image_id: str,
    agent_id: str,
    genome_id: str,
    image_path: str,
    created_at: str,
) -> None:
    """Upsert AvatarImage node with full §10.3 metadata. Caller owns Kuzu transaction."""
    meta = _kuzu_system_metadata(created_at)
    params: dict[str, Any] = {
        "id": image_id,
        "agent_id": agent_id,
        "genome_id": genome_id,
        "image_path": image_path,
        **meta,
    }
    if _kuzu_node_exists(connection, "AvatarImage", image_id):
        connection.execute(
            """
            MATCH (i:AvatarImage {id: $id})
            SET i.agent_id = $agent_id,
                i.genome_id = $genome_id,
                i.image_path = $image_path,
                i.source = $source,
                i.confidence = $confidence,
                i.created_at = $created_at,
                i.updated_at = $updated_at,
                i.last_verified_at = $last_verified_at,
                i.expiry_policy = $expiry_policy,
                i.owner = $owner,
                i.status = $status,
                i.embedding_model = $embedding_model,
                i.embedding_dim = $embedding_dim
            """,
            params,
        )
    else:
        connection.execute(
            """
            CREATE (i:AvatarImage {
                id: $id,
                agent_id: $agent_id,
                genome_id: $genome_id,
                image_path: $image_path,
                source: $source,
                confidence: $confidence,
                created_at: $created_at,
                updated_at: $updated_at,
                last_verified_at: $last_verified_at,
                expiry_policy: $expiry_policy,
                owner: $owner,
                status: $status,
                embedding_model: $embedding_model,
                embedding_dim: $embedding_dim
            })
            """,
            params,
        )


def sync_avatar_image_generated_from_to_kuzu(
    connection: kuzu.Connection,
    *,
    image_id: str,
    genome_id: str,
    generated_at: str,
) -> None:
    """Link AvatarImage to AvatarGenome via AVATAR_IMAGE_GENERATED_FROM."""
    connection.execute(
        """
        MATCH (i:AvatarImage {id: $image_id}), (g:AvatarGenome {id: $genome_id})
        CREATE (i)-[:AVATAR_IMAGE_GENERATED_FROM {generated_at: $generated_at}]->(g)
        """,
        {"image_id": image_id, "genome_id": genome_id, "generated_at": generated_at},
    )


def delete_avatar_image_generated_from_edges(
    connection: kuzu.Connection,
    *,
    image_id: str,
    genome_id: str,
) -> None:
    """Remove AVATAR_IMAGE_GENERATED_FROM edges for refresh/cleanup."""
    connection.execute(
        """
        MATCH (i:AvatarImage {id: $image_id})-[r:AVATAR_IMAGE_GENERATED_FROM]->(g:AvatarGenome {id: $genome_id})
        DELETE r
        """,
        {"image_id": image_id, "genome_id": genome_id},
    )


def delete_avatar_image_kuzu_graph(
    connection: kuzu.Connection,
    *,
    image_id: str,
    genome_id: str,
) -> None:
    """Delete AvatarImage node and its AVATAR_IMAGE_GENERATED_FROM edges."""
    delete_avatar_image_generated_from_edges(
        connection,
        image_id=image_id,
        genome_id=genome_id,
    )
    connection.execute(
        "MATCH (i:AvatarImage {id: $image_id}) DELETE i",
        {"image_id": image_id},
    )


def delete_avatar_image_sqlite_row(sqlite: sqlite3.Connection, *, image_id: str) -> None:
    """Delete one avatar_images row. Caller owns transaction boundary."""
    sqlite.execute("DELETE FROM avatar_images WHERE id = ?", (image_id,))


def refresh_avatar_image_graph_to_kuzu(
    connection: kuzu.Connection,
    *,
    image_id: str,
    agent_id: str,
    genome_id: str,
    image_path: str,
    created_at: str,
) -> None:
    """Upsert AvatarImage and refresh AVATAR_IMAGE_GENERATED_FROM after durable PNG write."""
    sync_avatar_image_node_to_kuzu(
        connection,
        image_id=image_id,
        agent_id=agent_id,
        genome_id=genome_id,
        image_path=image_path,
        created_at=created_at,
    )
    delete_avatar_image_generated_from_edges(
        connection,
        image_id=image_id,
        genome_id=genome_id,
    )
    sync_avatar_image_generated_from_to_kuzu(
        connection,
        image_id=image_id,
        genome_id=genome_id,
        generated_at=created_at,
    )


def sync_avatar_genome_derived_from_to_kuzu(
    connection: kuzu.Connection,
    *,
    avatar_genome_id: str,
    agent_id: str,
    derived_at: str,
) -> None:
    """Link AvatarGenome to Agent via AVATAR_GENOME_DERIVED_FROM."""
    connection.execute(
        """
        MATCH (g:AvatarGenome {id: $genome_id}), (a:Agent {id: $agent_id})
        CREATE (g)-[:AVATAR_GENOME_DERIVED_FROM {derived_at: $derived_at}]->(a)
        """,
        {"genome_id": avatar_genome_id, "agent_id": agent_id, "derived_at": derived_at},
    )


def sync_avatar_genome_node_to_kuzu(
    connection: kuzu.Connection,
    *,
    avatar_genome_id: str,
    agent_id: str,
    base_species: str,
    primary_color: str,
    signature_mark: str,
    style_lock: str,
    avatar_prompt: str,
    created_at: str,
) -> None:
    """Insert AvatarGenome node fields used by graph inspection."""
    connection.execute(
        """
        CREATE (g:AvatarGenome {
            id: $id,
            agent_id: $agent_id,
            base_species: $base_species,
            primary_color: $primary_color,
            signature_mark: $signature_mark,
            style_lock: $style_lock,
            avatar_prompt: $prompt,
            created_at: $created_at
        })
        """,
        {
            "id": avatar_genome_id,
            "agent_id": agent_id,
            "base_species": base_species,
            "primary_color": primary_color,
            "signature_mark": signature_mark,
            "style_lock": style_lock,
            "prompt": avatar_prompt,
            "created_at": created_at,
        },
    )


def sync_evolution_mutated_avatar_genome_to_kuzu(
    connection: kuzu.Connection,
    *,
    evolution_event_id: str,
    avatar_genome_id: str,
    mutated_at: str,
) -> None:
    """Link EvolutionEvent to mutated AvatarGenome."""
    connection.execute(
        """
        MATCH (e:EvolutionEvent {id: $event_id}), (g:AvatarGenome {id: $genome_id})
        CREATE (e)-[:EVOLUTION_MUTATED_AVATAR_GENOME {mutated_at: $mutated_at}]->(g)
        """,
        {
            "event_id": evolution_event_id,
            "genome_id": avatar_genome_id,
            "mutated_at": mutated_at,
        },
    )


def sync_avatar_genome_evolved_from_to_kuzu(
    connection: kuzu.Connection,
    *,
    new_genome_id: str,
    prior_genome_id: str,
    evolved_at: str,
) -> None:
    """Link new AvatarGenome lineage to prior AvatarGenome."""
    connection.execute(
        """
        MATCH (new:AvatarGenome {id: $new_id}), (prior:AvatarGenome {id: $prior_id})
        CREATE (new)-[:AVATAR_GENOME_EVOLVED_FROM {evolved_at: $evolved_at}]->(prior)
        """,
        {
            "new_id": new_genome_id,
            "prior_id": prior_genome_id,
            "evolved_at": evolved_at,
        },
    )


def sync_avatar_image_graph_to_kuzu(
    connection: kuzu.Connection,
    *,
    image_id: str,
    agent_id: str,
    genome_id: str,
    image_path: str,
    created_at: str,
) -> None:
    """Sync AvatarImage node and AVATAR_IMAGE_GENERATED_FROM. Caller owns Kuzu transaction."""
    sync_avatar_image_node_to_kuzu(
        connection,
        image_id=image_id,
        agent_id=agent_id,
        genome_id=genome_id,
        image_path=image_path,
        created_at=created_at,
    )
    sync_avatar_image_generated_from_to_kuzu(
        connection,
        image_id=image_id,
        genome_id=genome_id,
        generated_at=created_at,
    )


def dual_write_avatar_image(
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection,
    *,
    agent_id: str,
    genome_id: str,
    image_id: str | None = None,
    image_path: str | None = None,
    created_at: str | None = None,
) -> tuple[str, str]:
    """Insert avatar_images in SQLite and sync AvatarImage + edge to Kuzu.

    Manages an explicit Kuzu write transaction. SQLite rollback remains the caller's
    responsibility when this runs inside a broader SQLite transaction.
    """
    created_at = created_at or _utc_now()
    resolved_image_id = image_id or str(uuid.uuid4())
    resolved_path = image_path or default_avatar_image_path(genome_id)

    insert_avatar_image_sqlite(
        sqlite,
        image_id=resolved_image_id,
        agent_id=agent_id,
        genome_id=genome_id,
        image_path=resolved_path,
        created_at=created_at,
    )

    kuzu_conn.execute("BEGIN TRANSACTION")
    try:
        sync_avatar_image_graph_to_kuzu(
            kuzu_conn,
            image_id=resolved_image_id,
            agent_id=agent_id,
            genome_id=genome_id,
            image_path=resolved_path,
            created_at=created_at,
        )
        kuzu_conn.execute("COMMIT")
    except Exception:
        kuzu_conn.execute("ROLLBACK")
        raise

    return resolved_image_id, resolved_path
