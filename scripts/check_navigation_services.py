#!/usr/bin/env python3
"""Development-only health checks for AgentMon navigation services (D-094R).

Performs no AgentMon product writes. Exits nonzero when a required service fails.
"""

from __future__ import annotations

import json
import os
import re
import socket
import subprocess
import sys
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_COCOINDEX_SOCKET = Path.home() / ".cocoindex_code" / "daemon.sock"
MIMIR_ENV_FILE = Path.home() / ".config" / "mimir" / "env"
SERENA_PROJECT = REPO_ROOT


@dataclass
class ServiceStatus:
    status: str
    classification: str | None = None
    endpoint: str | None = None
    workspace: str | None = None
    query_test: str = "not_run"
    details: dict[str, Any] = field(default_factory=dict)


def load_mimir_env() -> dict[str, str]:
    env: dict[str, str] = {}
    if not MIMIR_ENV_FILE.is_file():
        return env
    for line in MIMIR_ENV_FILE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        if key.startswith("export "):
            key = key.removeprefix("export ").strip()
        env[key.strip()] = value.strip().strip('"').strip("'")
    return env


def classify_socket(path: Path) -> tuple[str, str]:
    if not path.exists():
        return "unhealthy", "socket_missing"
    if path.is_socket():
        return "healthy", "socket_present"
    return "unhealthy", "stale_socket"


def mimir_repo_paths(host_root: str | None) -> list[str]:
    if not host_root:
        return [str(REPO_ROOT)]
    container_root = os.environ.get("MIMIR_CONTAINER_REPO_ROOT")
    paths = [str(REPO_ROOT)]
    if container_root:
        rel = REPO_ROOT.name
        paths.append(str(Path(container_root) / rel))
    return paths


def check_mimir_http(endpoint: str, api_key: str | None) -> tuple[bool, str]:
    url = endpoint.rstrip("/")
    if not url.endswith("/mcp"):
        url = f"{url}/mcp"
    headers = {}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    req = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            return resp.status < 500, f"http_{resp.status}"
    except urllib.error.HTTPError as exc:
        # MCP endpoint may reject GET; 4xx still proves reachability.
        return exc.code < 500, f"http_{exc.code}"
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return False, f"unreachable:{type(exc).__name__}"


def check_cocoindex_query(repo: Path) -> tuple[bool, str]:
    try:
        proc = subprocess.run(
            ["ccc", "search", "--limit", "1", "maybe_run_post_battle_learning_cycle"],
            cwd=repo,
            capture_output=True,
            text=True,
            timeout=90,
            check=False,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
        return False, str(exc)
    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout or "").strip().splitlines()
        return False, tail[-1] if tail else f"exit_{proc.returncode}"
    if "post_battle_learning_service.py" in (proc.stdout or ""):
        return True, "passed"
    return False, "unexpected_output"


def serena_agentmon_running() -> bool:
    try:
        proc = subprocess.run(
            ["pgrep", "-f", f"serena start-mcp-server --project {SERENA_PROJECT}"],
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError:
        return False
    return proc.returncode == 0 and bool(proc.stdout.strip())


def serena_path_ok() -> tuple[bool, str]:
    path = os.environ.get("PATH", "")
    needs = ("/usr/bin", "node")
    missing = [name for name in needs if name not in path]
    if missing:
        return False, f"missing_in_PATH:{','.join(missing)}"
    return True, "passed"


def check_serena_query_heuristic() -> tuple[bool, str]:
    if not serena_agentmon_running():
        return False, "process_not_running"
    ok, reason = serena_path_ok()
    if not ok:
        return False, reason
    target = REPO_ROOT / "backend/app/services/post_battle_learning_service.py"
    if not target.is_file():
        return False, "target_missing"
    text = target.read_text(encoding="utf-8")
    if "def maybe_run_post_battle_learning_cycle" in text:
        return True, "passed"
    return False, "symbol_missing"


def build_report() -> dict[str, Any]:
    mimir_env = {**load_mimir_env(), **{k: v for k, v in os.environ.items() if k.startswith("MIMIR_")}}
    mimir_endpoint = mimir_env.get("MIMIR_ENDPOINT", "http://127.0.0.1:8787")
    mimir_api_key = mimir_env.get("MIMIR_API_KEY")

    mimir = ServiceStatus(status="unhealthy", endpoint=mimir_endpoint)
    reachable, reach_detail = check_mimir_http(mimir_endpoint, mimir_api_key)
    if reachable:
        mimir.status = "healthy"
        mimir.classification = "service_reachable"
        mimir.query_test = reach_detail
    else:
        mimir.classification = "service_unreachable"
        mimir.query_test = reach_detail

    proxy_ok, proxy_detail = check_mimir_http("http://127.0.0.1:8787", mimir_api_key)
    mimir.details = {
        "repo_paths": mimir_repo_paths(mimir_env.get("MIMIR_HOST_REPO_ROOT")),
        "local_proxy": "healthy" if proxy_ok else "unhealthy",
        "local_proxy_detail": proxy_detail,
        "project_slug": "agentmon",
    }

    coco_socket = DEFAULT_COCOINDEX_SOCKET
    coco = ServiceStatus(status="unhealthy", endpoint=f"unix://{coco_socket}")
    sock_status, sock_class = classify_socket(coco_socket)
    coco.classification = sock_class
    if sock_status == "healthy":
        try:
            proc = subprocess.run(
                ["ccc", "daemon", "status"],
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
            daemon_ok = proc.returncode == 0
        except (FileNotFoundError, subprocess.TimeoutExpired):
            daemon_ok = False
        query_ok, query_detail = check_cocoindex_query(REPO_ROOT)
        coco.query_test = query_detail
        if daemon_ok and query_ok:
            coco.status = "healthy"
        else:
            coco.status = "unhealthy"
            if not daemon_ok:
                coco.classification = "process_not_running"
    else:
        coco.status = sock_status

    serena = ServiceStatus(
        status="unhealthy",
        workspace=str(SERENA_PROJECT),
        endpoint="stdio://serena",
    )
    if serena_agentmon_running():
        query_ok, query_detail = check_serena_query_heuristic()
        serena.query_test = query_detail
        if query_ok:
            serena.status = "healthy"
            serena.classification = "service_healthy"
        else:
            serena.classification = "environment_mismatch"
    else:
        serena.classification = "process_not_running"
        serena.query_test = "process_not_running"

    services = {
        "mimir": asdict(mimir),
        "cocoindex": asdict(coco),
        "serena": asdict(serena),
    }
    required = ("mimir", "cocoindex", "serena")
    overall = "healthy" if all(services[name]["status"] == "healthy" for name in required) else "unhealthy"
    return {
        "status": overall,
        "repository": str(REPO_ROOT),
        "services": services,
    }


def main() -> int:
    report = build_report()
    json.dump(report, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0 if report["status"] == "healthy" else 1


if __name__ == "__main__":
    raise SystemExit(main())
