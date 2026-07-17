"""File diff adapter — path boundary and change detection (D-112)."""

from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path
from typing import Any

from app.task_verification.adapters.base import build_evidence
from app.task_verification.models import BLOCKED, INSUFFICIENT, INVALID, SUPPORTS_FAIL, SUPPORTS_PASS, stable_digest

ADAPTER_ID = "file-diff-verifier-v1"
ADAPTER_VERSION = "1"


def _file_fingerprint(path: Path) -> str:
    if not path.is_file():
        return ""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _git_changed(workspace: Path, rel_path: str, base_ref: str) -> bool | None:
    try:
        proc = subprocess.run(
            ["git", "diff", "--name-only", base_ref, "--", rel_path],
            cwd=workspace,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        if proc.returncode != 0:
            return None
        return rel_path in proc.stdout.splitlines() or bool(proc.stdout.strip())
    except (OSError, subprocess.TimeoutExpired):
        return None


class FileDiffAdapter:
    adapter_id = ADAPTER_ID
    adapter_version = ADAPTER_VERSION
    supported_modes = ("file_diff",)

    def run(self, requirement: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        rel_path = str(requirement.get("path") or "")
        workspace = Path(str(context.get("workspace_root") or "."))
        full = workspace / rel_path
        forbidden = list(requirement.get("forbidden_paths") or [])
        scope = {str(p) for p in (context.get("authorized_scope") or context.get("authorized_paths") or [])}

        if forbidden and rel_path in forbidden:
            return build_evidence(
                requirement=requirement,
                adapter_id=ADAPTER_ID,
                adapter_version=ADAPTER_VERSION,
                status=INVALID,
                observations={"reason": "path_forbidden", "path": rel_path},
                context=context,
            )

        if scope:
            resolved = str(full.resolve())
            if not any(resolved.startswith(str(Path(s).resolve())) for s in scope):
                return build_evidence(
                    requirement=requirement,
                    adapter_id=ADAPTER_ID,
                    adapter_version=ADAPTER_VERSION,
                    status=INVALID,
                    observations={"reason": "path_outside_authorized_scope", "path": rel_path},
                    context=context,
                )

        baseline = context.get("baseline_file_hashes") or {}
        current_fp = _file_fingerprint(full) if full.is_file() else ""
        baseline_fp = str(baseline.get(rel_path) or context.get("baseline_fingerprint") or "")

        changed: bool | None = None
        if baseline_fp and current_fp:
            changed = baseline_fp != current_fp
        else:
            base_ref = str(context.get("git_base_ref") or "HEAD")
            changed = _git_changed(workspace, rel_path, base_ref)

        must_change = bool(requirement.get("must_change", False))
        must_not_change = bool(requirement.get("must_not_change", False))

        if changed is None:
            status = INSUFFICIENT
        elif must_change and not changed:
            status = SUPPORTS_FAIL
        elif must_not_change and changed:
            status = SUPPORTS_FAIL
        else:
            status = SUPPORTS_PASS

        public_interface_fp = stable_digest({"path": rel_path, "fingerprint": current_fp}) if current_fp else ""

        return build_evidence(
            requirement=requirement,
            adapter_id=ADAPTER_ID,
            adapter_version=ADAPTER_VERSION,
            status=status,
            observations={
                "path": rel_path,
                "changed": changed,
                "must_change": must_change,
                "must_not_change": must_not_change,
                "public_interface_fingerprint": public_interface_fp,
            },
            context=context,
            artifact_references=[rel_path] if rel_path else [],
        )
