"""Diagnostic bundle export (D-118W2-S) — redacted by default."""

from __future__ import annotations

import platform
import shutil
import sqlite3
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/diagnostics", tags=["diagnostics"])


class DiagnosticBundleRequest(BaseModel):
    include_recent_errors: bool = True
    include_provider_summaries: bool = True
    # Explicit opt-in only — never include by default
    include_raw_task_content: bool = False
    include_database_contents: bool = False


class DiagnosticBundleResponse(BaseModel):
    generated_at: str
    application_version: str
    source_commit: str | None
    operating_system: str
    schema_versions: dict[str, str] = Field(default_factory=dict)
    health_checks: dict[str, Any] = Field(default_factory=dict)
    provider_capability_summaries: list[dict[str, Any]] = Field(default_factory=list)
    recent_error_codes: list[str] = Field(default_factory=list)
    disk_space_status: dict[str, Any] = Field(default_factory=dict)
    active_governance_state: dict[str, Any] = Field(default_factory=dict)
    exclusions: list[str] = Field(default_factory=list)
    opt_in_refused: list[str] = Field(default_factory=list)


def _git_commit(repo: Path) -> str | None:
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "HEAD"],
            cwd=str(repo),
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=5,
        )
        return out.strip()
    except (OSError, subprocess.SubprocessError):
        return None


@router.post("/bundle", response_model=DiagnosticBundleResponse)
def create_diagnostic_bundle(
    request: Request,
    body: DiagnosticBundleRequest | None = None,
) -> DiagnosticBundleResponse:
    body = body or DiagnosticBundleRequest()
    config = request.app.state.config
    sqlite: sqlite3.Connection = request.app.state.sqlite
    exclusions = [
        "API keys",
        "provider secrets",
        "raw task content",
        "full prompts",
        "personal files",
        "database contents",
        "avatar source images",
    ]
    opt_in_refused: list[str] = []
    if body.include_raw_task_content:
        opt_in_refused.append("include_raw_task_content refused — not implemented in v1.0.0-rc.1")
    if body.include_database_contents:
        opt_in_refused.append("include_database_contents refused — not implemented in v1.0.0-rc.1")

    usage = shutil.disk_usage(str(config.data_dir))
    disk = {
        "path": str(config.data_dir),
        "total_bytes": usage.total,
        "free_bytes": usage.free,
        "used_bytes": usage.used,
    }

    providers: list[dict[str, Any]] = []
    if body.include_provider_summaries:
        rows = sqlite.execute(
            """
            SELECT id, name, provider_type, provider_role, default_model, is_active
            FROM provider_configs
            """
        ).fetchall()
        for row in rows:
            providers.append(
                {
                    "provider_id": row[0],
                    "name": row[1],
                    "provider_type": row[2],
                    "provider_role": row[3],
                    # Redacted model identity — type only, no secrets
                    "model_family": (row[4] or "").split("/")[0] or "unspecified",
                    "is_active": bool(row[5]),
                }
            )

    errors: list[str] = []
    if body.include_recent_errors:
        err_rows = sqlite.execute(
            """
            SELECT action, outcome FROM audit_log
            WHERE outcome IN ('error', 'failure', 'blocked', 'partial')
            ORDER BY created_at DESC LIMIT 20
            """
        ).fetchall()
        errors = [f"{r[0]}:{r[1]}" for r in err_rows]

    governance: dict[str, Any] = {
        "d117_deployment_id": "erpd-d048060bd00daaadff54ebd3",
        "note": "Diagnostic does not mutate D-117 state.",
    }
    try:
        row = sqlite.execute(
            """
            SELECT status, kill_switch_status FROM exact_response_production_deployments
            WHERE deployment_id = ?
            """,
            ("erpd-d048060bd00daaadff54ebd3",),
        ).fetchone()
        if row:
            governance["d117_status"] = row[0]
            governance["d117_kill_switch"] = row[1]
    except sqlite3.Error:
        governance["d117_status"] = "unavailable"

    repo_root = Path(__file__).resolve().parents[3]
    return DiagnosticBundleResponse(
        generated_at=datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        application_version="v1.0.0-rc.1",
        source_commit=_git_commit(repo_root),
        operating_system=f"{platform.system()} {platform.release()}",
        schema_versions={"sqlite_core": "section_10_2", "kuzu": "phase1"},
        health_checks={"sqlite": "open", "data_dir": str(config.data_dir)},
        provider_capability_summaries=providers,
        recent_error_codes=errors,
        disk_space_status=disk,
        active_governance_state=governance,
        exclusions=exclusions,
        opt_in_refused=opt_in_refused,
    )
