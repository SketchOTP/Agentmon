"""Test execution adapter — authorized commands only (D-112)."""

from __future__ import annotations

import subprocess
from typing import Any

from app.task_verification.adapters.base import build_evidence
from app.task_verification.models import BLOCKED, INSUFFICIENT, INVALID, SUPPORTS_FAIL, SUPPORTS_PASS, stable_digest

ADAPTER_ID = "test-execution-verifier-v1"
ADAPTER_VERSION = "1"


class TestExecutionAdapter:
    adapter_id = ADAPTER_ID
    adapter_version = ADAPTER_VERSION
    supported_modes = ("test_execution", "command_exit")

    def run(self, requirement: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        command_id = str(requirement.get("command_id") or "")
        authorized = {
            str(c.get("command_id") or ""): c
            for c in (context.get("authorized_commands") or [])
            if isinstance(c, dict)
        }
        if command_id not in authorized:
            return build_evidence(
                requirement=requirement,
                adapter_id=ADAPTER_ID,
                adapter_version=ADAPTER_VERSION,
                status=INVALID,
                observations={"reason": "command_not_authorized", "command_id": command_id},
                context=context,
            )

        spec = authorized[command_id]
        argv = list(spec.get("argv") or spec.get("command") or [])
        if not argv:
            return build_evidence(
                requirement=requirement,
                adapter_id=ADAPTER_ID,
                adapter_version=ADAPTER_VERSION,
                status=BLOCKED,
                observations={"reason": "empty_command_spec", "command_id": command_id},
                context=context,
            )

        cwd = str(context.get("workspace_root") or ".")
        dry_run = bool(context.get("dry_run_commands"))
        expected_exit = int(requirement.get("expected_exit_code", spec.get("expected_exit_code", 0)))

        if dry_run:
            exit_code = int(spec.get("simulated_exit_code", expected_exit))
            stdout_fp = stable_digest(spec.get("simulated_stdout") or "")
            stderr_fp = stable_digest(spec.get("simulated_stderr") or "")
        else:
            try:
                proc = subprocess.run(
                    argv,
                    cwd=cwd,
                    capture_output=True,
                    text=True,
                    timeout=int(spec.get("timeout_seconds") or 120),
                    check=False,
                )
                exit_code = proc.returncode
                stdout_fp = stable_digest(proc.stdout)
                stderr_fp = stable_digest(proc.stderr)
            except (OSError, subprocess.TimeoutExpired) as exc:
                return build_evidence(
                    requirement=requirement,
                    adapter_id=ADAPTER_ID,
                    adapter_version=ADAPTER_VERSION,
                    status=BLOCKED,
                    observations={"reason": "execution_failed", "error": str(exc)},
                    context=context,
                )

        status = SUPPORTS_PASS if exit_code == expected_exit else SUPPORTS_FAIL
        exec_ref = "exec-" + stable_digest({"command_id": command_id, "exit_code": exit_code})[:24]

        return build_evidence(
            requirement=requirement,
            adapter_id=ADAPTER_ID,
            adapter_version=ADAPTER_VERSION,
            status=status,
            observations={
                "command_id": command_id,
                "exit_code": exit_code,
                "expected_exit_code": expected_exit,
                "stdout_fingerprint": stdout_fp,
                "stderr_fingerprint": stderr_fp,
            },
            context=context,
            execution_reference=exec_ref,
        )
