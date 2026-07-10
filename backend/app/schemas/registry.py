from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class SchemaStatus(str, Enum):
    IMPLEMENTED = "implemented"
    STUB = "stub"


@dataclass(frozen=True)
class SchemaEntry:
    name: str
    storage: str
    status: SchemaStatus
    description: str


# Full catalog per PROJECT_GOAL; Phase 0 implements Agent, Task, XP Ledger only.
SQLITE_SCHEMAS: tuple[SchemaEntry, ...] = (
    SchemaEntry("agents", "sqlite", SchemaStatus.IMPLEMENTED, "Main AgentMon identity"),
    SchemaEntry("tasks", "sqlite", SchemaStatus.IMPLEMENTED, "User battles"),
    SchemaEntry("xp_ledger", "sqlite", SchemaStatus.IMPLEMENTED, "Append-only XP events"),
    SchemaEntry("task_attempts", "sqlite", SchemaStatus.IMPLEMENTED, "Task execution attempts"),
    SchemaEntry("evaluations", "sqlite", SchemaStatus.IMPLEMENTED, "Evaluator scores"),
    SchemaEntry("truth_audits", "sqlite", SchemaStatus.IMPLEMENTED, "Truth auditor results"),
    SchemaEntry("unknowns", "sqlite", SchemaStatus.IMPLEMENTED, "Research quests"),
    SchemaEntry("skills", "sqlite", SchemaStatus.IMPLEMENTED, "Declarative moves"),
    SchemaEntry("skill_usage", "sqlite", SchemaStatus.IMPLEMENTED, "Per-task skill telemetry"),
    SchemaEntry("skill_tombstones", "sqlite", SchemaStatus.IMPLEMENTED, "Archived skill records"),
    SchemaEntry("provider_configs", "sqlite", SchemaStatus.IMPLEMENTED, "LLM provider metadata"),
    SchemaEntry("provider_capability_tests", "sqlite", SchemaStatus.IMPLEMENTED, "Provider probes"),
    SchemaEntry("system_state", "sqlite", SchemaStatus.IMPLEMENTED, "Runtime flags e.g. search mode"),
    SchemaEntry("backups", "sqlite", SchemaStatus.IMPLEMENTED, "Backup manifests"),
    SchemaEntry("audit_log", "sqlite", SchemaStatus.IMPLEMENTED, "Immutable audit events"),
    SchemaEntry("origin_sessions", "sqlite", SchemaStatus.IMPLEMENTED, "In-progress origin wizard state"),
    SchemaEntry("avatar_genomes", "sqlite", SchemaStatus.IMPLEMENTED, "Avatar genome versions"),
    SchemaEntry("avatar_images", "sqlite", SchemaStatus.IMPLEMENTED, "Rendered avatar image paths"),
    SchemaEntry("birth_certificates", "sqlite", SchemaStatus.IMPLEMENTED, "Immutable agent birth records"),
)

KUZU_NODE_SCHEMAS: tuple[SchemaEntry, ...] = (
    SchemaEntry("Agent", "kuzu", SchemaStatus.IMPLEMENTED, "Brain agent node"),
    SchemaEntry("Task", "kuzu", SchemaStatus.IMPLEMENTED, "Brain task node"),
    SchemaEntry("XPEvent", "kuzu", SchemaStatus.IMPLEMENTED, "Brain XP event node"),
    SchemaEntry("AvatarGenome", "kuzu", SchemaStatus.IMPLEMENTED, "Avatar genome node"),
    SchemaEntry("TaskAttempt", "kuzu", SchemaStatus.IMPLEMENTED, "Attempt node"),
    SchemaEntry("Evaluation", "kuzu", SchemaStatus.IMPLEMENTED, "Evaluation node"),
    SchemaEntry("TruthAudit", "kuzu", SchemaStatus.IMPLEMENTED, "Truth audit node"),
    SchemaEntry("Skill", "kuzu", SchemaStatus.IMPLEMENTED, "Skill node"),
    SchemaEntry("SkillVersion", "kuzu", SchemaStatus.IMPLEMENTED, "Skill version node"),
    SchemaEntry("SkillUsage", "kuzu", SchemaStatus.IMPLEMENTED, "Skill usage node"),
    SchemaEntry("SkillTombstone", "kuzu", SchemaStatus.IMPLEMENTED, "Archived skill node"),
    SchemaEntry("Domain", "kuzu", SchemaStatus.IMPLEMENTED, "Knowledge domain node"),
    SchemaEntry("EvolutionEvent", "kuzu", SchemaStatus.IMPLEMENTED, "Evolution transition node"),
    SchemaEntry("AvatarImage", "kuzu", SchemaStatus.IMPLEMENTED, "Rendered avatar image node"),
    SchemaEntry("Provider", "kuzu", SchemaStatus.IMPLEMENTED, "LLM provider node"),
    SchemaEntry("Model", "kuzu", SchemaStatus.IMPLEMENTED, "Provider model node"),
    SchemaEntry("Unknown", "kuzu", SchemaStatus.IMPLEMENTED, "Unknown quest node"),
    SchemaEntry("ResearchResult", "kuzu", SchemaStatus.IMPLEMENTED, "Research output node"),
    SchemaEntry("KnowledgeClaim", "kuzu", SchemaStatus.IMPLEMENTED, "Knowledge node"),
    SchemaEntry("Source", "kuzu", SchemaStatus.IMPLEMENTED, "Evidence source node"),
    SchemaEntry("Badge", "kuzu", SchemaStatus.IMPLEMENTED, "Achievement badge node"),
    SchemaEntry("PromptTemplate", "kuzu", SchemaStatus.IMPLEMENTED, "Prompt template node"),
    SchemaEntry("Schema", "kuzu", SchemaStatus.IMPLEMENTED, "Structured output schema node"),
    SchemaEntry("Permission", "kuzu", SchemaStatus.IMPLEMENTED, "Permission grant node"),
    SchemaEntry("Config", "kuzu", SchemaStatus.IMPLEMENTED, "Runtime config node"),
    SchemaEntry("UserPreference", "kuzu", SchemaStatus.IMPLEMENTED, "User preference node"),
)

KUZU_EDGE_SCHEMAS: tuple[SchemaEntry, ...] = (
    SchemaEntry("AGENT_COMPLETED_TASK", "kuzu", SchemaStatus.IMPLEMENTED, "Agent to task"),
    SchemaEntry("TASK_EARNED_XP", "kuzu", SchemaStatus.IMPLEMENTED, "Task to XP event"),
    SchemaEntry("AGENT_HAS_AVATAR", "kuzu", SchemaStatus.IMPLEMENTED, "Agent to avatar genome"),
    SchemaEntry("TASK_HAS_ATTEMPT", "kuzu", SchemaStatus.IMPLEMENTED, "Task to attempt"),
    SchemaEntry("EVALUATION_SCORED_ATTEMPT", "kuzu", SchemaStatus.IMPLEMENTED, "Evaluation edge"),
    SchemaEntry("TASK_PRODUCED_UNKNOWN", "kuzu", SchemaStatus.IMPLEMENTED, "Task to unknown quest"),
    SchemaEntry("UNKNOWN_RESOLVED_BY_RESEARCH", "kuzu", SchemaStatus.IMPLEMENTED, "Unknown to research"),
    SchemaEntry("RESEARCH_CREATED_KNOWLEDGE", "kuzu", SchemaStatus.IMPLEMENTED, "Research to claim"),
    SchemaEntry("KNOWLEDGE_SUPPORTED_BY_SOURCE", "kuzu", SchemaStatus.IMPLEMENTED, "Claim to source"),
    SchemaEntry("TASK_USED_SKILL", "kuzu", SchemaStatus.IMPLEMENTED, "Task to skill"),
    SchemaEntry("SKILL_HAS_TOMBSTONE", "kuzu", SchemaStatus.IMPLEMENTED, "Skill to tombstone"),
    SchemaEntry("TRUTH_AUDIT_FLAGGED_CLAIM", "kuzu", SchemaStatus.IMPLEMENTED, "Truth audit to claim"),
    SchemaEntry("SKILL_USED_IN_TASK", "kuzu", SchemaStatus.IMPLEMENTED, "Skill to task usage"),
    SchemaEntry("EVOLUTION_TRIGGERED_BY", "kuzu", SchemaStatus.IMPLEMENTED, "Evolution event to agent"),
    SchemaEntry("AVATAR_IMAGE_GENERATED_FROM", "kuzu", SchemaStatus.IMPLEMENTED, "Avatar image to genome"),
    SchemaEntry("AVATAR_GENOME_DERIVED_FROM", "kuzu", SchemaStatus.IMPLEMENTED, "Avatar genome to agent"),
    SchemaEntry("PROVIDER_RUNS_MODEL", "kuzu", SchemaStatus.IMPLEMENTED, "Provider to model"),
    SchemaEntry("MODEL_ASSIGNED_TO_ROLE", "kuzu", SchemaStatus.IMPLEMENTED, "Model role assignment"),
    SchemaEntry("PROMPT_TEMPLATE_USED_BY_AGENT", "kuzu", SchemaStatus.IMPLEMENTED, "Prompt template to agent"),
    SchemaEntry("PROMPT_EXPECTS_SCHEMA", "kuzu", SchemaStatus.IMPLEMENTED, "Prompt template to schema"),
    SchemaEntry("SCHEMA_VALIDATES_OUTPUT", "kuzu", SchemaStatus.IMPLEMENTED, "Schema to evaluation output"),
)


def implemented_sqlite_tables() -> list[str]:
    return [entry.name for entry in SQLITE_SCHEMAS if entry.status is SchemaStatus.IMPLEMENTED]


def stub_sqlite_tables() -> list[str]:
    return [entry.name for entry in SQLITE_SCHEMAS if entry.status is SchemaStatus.STUB]


def registry_summary() -> dict[str, list[dict[str, str]]]:
    def serialize(entries: tuple[SchemaEntry, ...]) -> list[dict[str, str]]:
        return [
            {
                "name": entry.name,
                "storage": entry.storage,
                "status": entry.status.value,
                "description": entry.description,
            }
            for entry in entries
        ]

    return {
        "sqlite": serialize(SQLITE_SCHEMAS),
        "kuzu_nodes": serialize(KUZU_NODE_SCHEMAS),
        "kuzu_edges": serialize(KUZU_EDGE_SCHEMAS),
    }
