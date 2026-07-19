#!/usr/bin/env python3
"""AgentMon v1 lifecycle smoke via TestClient and temp data_dir (D-118W2)."""

from __future__ import annotations

import argparse
import gc
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from fastapi.testclient import TestClient  # noqa: E402

from app.config import AppConfig  # noqa: E402
from app.main import create_app  # noqa: E402
from app.services.origin_service import ORIGIN_STEPS  # noqa: E402
from tests.conftest import mock_task_http  # noqa: E402

OUT_PATH = ROOT / ".architect" / "d118_e2e_lifecycle.json"


def run_lifecycle(data_dir: Path) -> dict:
    steps: list[dict] = []
    config = AppConfig(data_dir=data_dir)
    with TestClient(create_app(config, http_post=mock_task_http)) as client:
        health = client.get("/health")
        steps.append({"step": "health", "status": health.status_code, "ok": health.status_code == 200})

        agent_resp = client.get("/api/agent/summary")
        has_agent = agent_resp.status_code == 200

        if has_agent:
            steps.append(
                {
                    "step": "origin",
                    "status": "skipped",
                    "ok": True,
                    "detail": "agent already exists in data_dir",
                }
            )
        else:
            start = client.post("/api/origin/start")
            steps.append({"step": "origin_start", "status": start.status_code, "ok": start.status_code == 200})
            session_id = start.json().get("session_id") if start.status_code == 200 else None
            origin_ok = start.status_code == 200 and session_id
            if origin_ok:
                for step in ORIGIN_STEPS:
                    value = "E2EMon" if step.step_type == "text" else step.options[0]
                    resp = client.post(
                        f"/api/origin/step/{step.step_id}",
                        json={"session_id": session_id, "value": value},
                    )
                    origin_ok = resp.status_code == 200
                    if not origin_ok:
                        break
            steps.append({"step": "origin_complete", "status": 200 if origin_ok else 500, "ok": origin_ok})

        schemas = client.get("/api/schemas")
        steps.append({"step": "schemas", "status": schemas.status_code, "ok": schemas.status_code == 200})

        perms = client.get("/api/permissions/state")
        steps.append({"step": "permissions_state", "status": perms.status_code, "ok": perms.status_code == 200})

        release = client.get("/api/agent/production-release-readiness")
        steps.append(
            {
                "step": "production_release_readiness",
                "status": release.status_code,
                "ok": release.status_code == 200,
            }
        )

        kuzu = getattr(client.app.state, "kuzu", None)
        kuzu_db = getattr(client.app.state, "kuzu_db", None)
        client.app.state.kuzu = None
        client.app.state.kuzu_db = None
        del kuzu, kuzu_db
        gc.collect()

    limitations = [
        "Does not award final XP states directly",
        "Skips origin when agent row already present",
        "Uses mock_task_http; no live provider or D-117 exact-response",
    ]
    return {
        "schema": "d118_e2e_lifecycle.v1",
        "data_dir": str(data_dir),
        "steps": steps,
        "limitations": limitations,
        "pass": all(s.get("ok") for s in steps),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=OUT_PATH)
    parser.add_argument("--data-dir", type=Path, default=None)
    args = parser.parse_args()

    if args.data_dir:
        report = run_lifecycle(args.data_dir)
    else:
        with tempfile.TemporaryDirectory(prefix="agentmon-e2e-") as tmp:
            report = run_lifecycle(Path(tmp) / "data")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"pass": report["pass"], "steps": len(report["steps"]), "out": str(args.out)}))
    return 0 if report["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
