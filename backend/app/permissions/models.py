from __future__ import annotations

from enum import Enum


class PermissionScope(str, Enum):
    READ_PROJECT_FILES = "read_project_files"
    WRITE_PROJECT_FILES = "write_project_files"
    READ_AGENTMON_DB = "read_agentmon_db"
    WRITE_AGENTMON_DB = "write_agentmon_db"
    RUN_SHELL_COMMAND = "run_shell_command"
    ACCESS_NETWORK = "access_network"
    CALL_LLM_PROVIDER = "call_llm_provider"
    CALL_IMAGE_PROVIDER = "call_image_provider"
    MODIFY_SKILLS = "modify_skills"
    MODIFY_GRAPH = "modify_graph"
    MODIFY_AVATAR = "modify_avatar"
    MODIFY_PROVIDER_SETTINGS = "modify_provider_settings"
    MODIFY_PERMISSIONS = "modify_permissions"
    CREATE_BACKUP = "create_backup"
    RESTORE_BACKUP = "restore_backup"


PERMISSION_SCOPES: frozenset[PermissionScope] = frozenset(PermissionScope)

# ponytail: static defaults only; persistence arrives in Phase 1
_DEFAULT_OPERATOR_GRANTS: frozenset[PermissionScope] = frozenset(
    scope
    for scope in PermissionScope
    if scope
    not in {
        PermissionScope.RUN_SHELL_COMMAND,
        PermissionScope.MODIFY_PERMISSIONS,
    }
)

_DEFAULT_AGENT_GRANTS: frozenset[PermissionScope] = frozenset(
    {
        PermissionScope.READ_PROJECT_FILES,
        PermissionScope.READ_AGENTMON_DB,
        PermissionScope.CALL_LLM_PROVIDER,
    }
)


def check_permission(
    actor: str,
    scope: PermissionScope,
    *,
    grants: dict[str, frozenset[PermissionScope]] | None = None,
) -> bool:
    table = grants or {
        "operator": _DEFAULT_OPERATOR_GRANTS,
        "main_agent": _DEFAULT_AGENT_GRANTS,
    }
    allowed = table.get(actor, frozenset())
    return scope in allowed
