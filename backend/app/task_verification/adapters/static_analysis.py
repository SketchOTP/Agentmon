"""Static analysis adapter — configured tools from context (D-112)."""

from __future__ import annotations

import subprocess
from typing import Any

from app.task_verification.adapters.base import build_evidence
from app.task_verification.models import BLOCKED, INSUFFICIENT, SUPPORTS_FAIL, SUPPORTS_PASS, stable_digest

ADAPTER_ID = "static-analysis-verifier-v1"
ADAPTER_VERSION = "1"


class StaticAnalysisAdapter:
    adapter_id = ADAPTER_ID
    adapter_version = ADAPTER_VERSION
    supported_modes = ("static_analysis",)

    def run(self, requirement: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        tool_id = str(requirement.get("tool_id") or requirement.get("source_reference") or "")
        tools = {
            str(t.get("tool_id") or ""): t
            for t in (context.get("static_analysis_tools") or [])
            if isinstance(t, dict)
        }
        proj = context.get("project_configuration") or {}
        if isinstance(proj, dict):
            for t in proj.get("static_analysis_tools") or []:
                if isinstance(t, dict):
                    tools[str(t.get("tool_id") or "")] = t

        if tool_id not in tools:
            return build_evidence(
                requirement=requirement,
                adapter_id=ADAPTER_ID,
                adapter_version=ADAPTER_VERSION,
                status=BLOCKED,
                observations={"reason": "tool_unavailable", "tool_id": tool_id},
                context=context,
            )

        spec = tools[tool_id]
        simulated = (context.get("simulated_static_analysis") or {}).get(tool_id)
        if simulated is not None:
            passed = bool(simulated.get("passed", True))
            tool_version = str(simulated.get("tool_version") or spec.get("tool_version") or "unknown")
            findings_fp = stable_digest(simulated.get("findings") or [])
        else:
            argv = list(spec.get("argv") or [])
            if not argv:
                return build_evidence(
                    requirement=requirement,
                    adapter_id=ADAPTER_ID,
                    adapter_version=ADAPTER_VERSION,
                    status=BLOCKED,
                    observations={"reason": "tool_argv_missing", "tool_id": tool_id},
                    context=context,
                )
            cwd = str(context.get("workspace_root") or ".")
            try:
                proc = subprocess.run(
                    argv,
                    cwd=cwd,
                    capture_output=True,
                    text=True,
                    timeout=int(spec.get("timeout_seconds") or 120),
                    check=False,
                )
                passed = proc.returncode == 0
                tool_version = str(spec.get("tool_version") or "unknown")
                findings_fp = stable_digest(proc.stdout + proc.stderr)
            except (OSError, subprocess.TimeoutExpired) as exc:
                return build_evidence(
                    requirement=requirement,
                    adapter_id=ADAPTER_ID,
                    adapter_version=ADAPTER_VERSION,
                    status=BLOCKED,
                    observations={"reason": "tool_execution_failed", "error": str(exc)},
                    context=context,
                )

        status = SUPPORTS_PASS if passed else SUPPORTS_FAIL
        return build_evidence(
            requirement=requirement,
            adapter_id=ADAPTER_ID,
            adapter_version=ADAPTER_VERSION,
            status=status,
            observations={
                "tool_id": tool_id,
                "tool_version": tool_version,
                "passed": passed,
                "findings_fingerprint": findings_fp,
            },
            context=context,
            execution_reference=f"static-{tool_id}-{tool_version}",
        )
