"""Artifact presence adapter (D-112)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from app.task_verification.adapters.base import build_evidence
from app.task_verification.models import INSUFFICIENT, INVALID, SUPPORTS_FAIL, SUPPORTS_PASS

ADAPTER_ID = "artifact-presence-verifier-v1"
ADAPTER_VERSION = "1"


def _authorized_scope(context: dict[str, Any]) -> set[str]:
    scope = context.get("authorized_scope") or context.get("authorized_paths") or []
    return {str(p) for p in scope}


def _path_allowed(path: str, scope: set[str]) -> bool:
    if not scope:
        return True
    resolved = str(Path(path).resolve())
    for root in scope:
        try:
            if resolved.startswith(str(Path(root).resolve())):
                return True
        except OSError:
            continue
    return False


class ArtifactPresenceAdapter:
    adapter_id = ADAPTER_ID
    adapter_version = ADAPTER_VERSION
    supported_modes = ("artifact_presence",)

    def run(self, requirement: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        rel_path = str(requirement.get("artifact_path") or requirement.get("path") or "")
        workspace = str(context.get("workspace_root") or ".")
        full = Path(workspace) / rel_path
        scope = _authorized_scope(context)

        if rel_path and not _path_allowed(str(full), scope):
            return build_evidence(
                requirement=requirement,
                adapter_id=ADAPTER_ID,
                adapter_version=ADAPTER_VERSION,
                status=INVALID,
                observations={"reason": "path_outside_authorized_scope", "path": rel_path},
                context=context,
            )

        exists = full.exists()
        nonempty = False
        if exists and full.is_file():
            try:
                nonempty = full.stat().st_size > 0
            except OSError:
                nonempty = False
        elif exists and full.is_dir():
            try:
                nonempty = any(full.iterdir())
            except OSError:
                nonempty = False

        must_exist = bool(requirement.get("must_exist", True))
        must_be_nonempty = bool(requirement.get("must_be_nonempty", False))

        if must_exist and not exists:
            status = SUPPORTS_FAIL
        elif must_be_nonempty and exists and not nonempty:
            status = SUPPORTS_FAIL
        elif must_exist and exists:
            status = SUPPORTS_PASS
        elif not must_exist and not exists:
            status = SUPPORTS_PASS
        else:
            status = INSUFFICIENT

        return build_evidence(
            requirement=requirement,
            adapter_id=ADAPTER_ID,
            adapter_version=ADAPTER_VERSION,
            status=status,
            observations={
                "path": rel_path,
                "exists": exists,
                "nonempty": nonempty,
                "must_exist": must_exist,
                "must_be_nonempty": must_be_nonempty,
            },
            context=context,
            artifact_references=[rel_path] if rel_path else [],
        )
