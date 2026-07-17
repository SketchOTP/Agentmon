"""Artifact content adapter — structural checks only, no semantic quality (D-112)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from app.task_verification.adapters.base import build_evidence
from app.task_verification.models import BLOCKED, INSUFFICIENT, INVALID, SUPPORTS_FAIL, SUPPORTS_PASS

ADAPTER_ID = "artifact-content-verifier-v1"
ADAPTER_VERSION = "1"

try:
    import yaml  # type: ignore[import-untyped]
except ImportError:  # ponytail: stdlib-only; YAML optional if PyYAML installed elsewhere
    yaml = None  # type: ignore[assignment]


class ArtifactContentAdapter:
    adapter_id = ADAPTER_ID
    adapter_version = ADAPTER_VERSION
    supported_modes = ("artifact_content",)

    def run(self, requirement: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        rel_path = str(requirement.get("artifact_path") or "")
        workspace = str(context.get("workspace_root") or ".")
        full = Path(workspace) / rel_path
        checks = list(requirement.get("content_checks") or [])
        if not full.is_file():
            return build_evidence(
                requirement=requirement,
                adapter_id=ADAPTER_ID,
                adapter_version=ADAPTER_VERSION,
                status=INSUFFICIENT,
                observations={"reason": "artifact_not_found", "path": rel_path},
                context=context,
            )

        try:
            text = full.read_text(encoding="utf-8")
        except OSError as exc:
            return build_evidence(
                requirement=requirement,
                adapter_id=ADAPTER_ID,
                adapter_version=ADAPTER_VERSION,
                status=BLOCKED,
                observations={"reason": "read_failed", "error": str(exc)},
                context=context,
            )

        results: list[dict[str, Any]] = []
        any_fail = False
        for check in checks:
            ctype = str(check.get("type") if isinstance(check, dict) else check)
            if ctype == "heading":
                pattern = str(check.get("pattern") or check.get("heading") or "")
                ok = bool(pattern and re.search(re.escape(pattern), text, re.MULTILINE))
                results.append({"type": "heading", "pattern": pattern, "passed": ok})
                any_fail = any_fail or not ok
            elif ctype == "marker":
                marker = str(check.get("marker") or "")
                ok = marker in text
                results.append({"type": "marker", "marker": marker, "passed": ok})
                any_fail = any_fail or not ok
            elif ctype == "json_valid":
                try:
                    json.loads(text)
                    ok = True
                except json.JSONDecodeError:
                    ok = False
                results.append({"type": "json_valid", "passed": ok})
                any_fail = any_fail or not ok
            elif ctype == "yaml_valid":
                if yaml is None:
                    results.append({"type": "yaml_valid", "passed": False, "reason": "yaml_unavailable"})
                    any_fail = True
                else:
                    try:
                        yaml.safe_load(text)
                        ok = True
                    except Exception:
                        ok = False
                    results.append({"type": "yaml_valid", "passed": ok})
                    any_fail = any_fail or not ok
            elif ctype == "forbidden_content":
                forbidden = str(check.get("text") or "")
                ok = forbidden not in text
                results.append({"type": "forbidden_content", "forbidden": forbidden, "passed": ok})
                any_fail = any_fail or not ok
            elif ctype == "max_size_bytes":
                limit = int(check.get("limit") or check.get("max_size_bytes") or 0)
                ok = len(text.encode("utf-8")) <= limit if limit else True
                results.append({"type": "max_size_bytes", "limit": limit, "passed": ok})
                any_fail = any_fail or not ok
            else:
                results.append({"type": ctype, "passed": False, "reason": "unsupported_check_type"})
                any_fail = True

        status = SUPPORTS_FAIL if any_fail else SUPPORTS_PASS if results else INSUFFICIENT
        return build_evidence(
            requirement=requirement,
            adapter_id=ADAPTER_ID,
            adapter_version=ADAPTER_VERSION,
            status=status,
            observations={"path": rel_path, "check_results": results},
            context=context,
            artifact_references=[rel_path],
        )
