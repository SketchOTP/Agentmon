#!/usr/bin/env python3
"""Accessibility gate harness for D-118W4-H.

Delegates to scripts/a11y_gate_probe.mjs (frontend Playwright) so we do not
add a Python playwright dependency.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT_PATH = ROOT / ".architect" / "d118w4_accessibility_audit.json"
PROBE = ROOT / "scripts" / "a11y_gate_probe.mjs"


def _commit_short() -> str:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, text=True
        ).strip()
    except subprocess.CalledProcessError:
        return "unknown"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--base-url",
        default=os.environ.get("PLAYWRIGHT_BASE_URL", "http://localhost:3054"),
    )
    parser.add_argument("--out", type=Path, default=OUT_PATH)
    parser.add_argument("--commit", default=None)
    args = parser.parse_args()

    commit = args.commit or _commit_short()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["COMMIT"] = commit
    env["NODE_PATH"] = str(ROOT / "frontend" / "node_modules")
    # Run from frontend so Node resolves the local playwright package.
    frontend_probe = ROOT / "frontend" / "a11y_gate_probe.mjs"
    if not frontend_probe.is_file():
        frontend_probe.write_text(PROBE.read_text(encoding="utf-8"), encoding="utf-8")
    proc = subprocess.run(
        ["node", str(frontend_probe.name), args.base_url, str(args.out.resolve())],
        cwd=ROOT / "frontend",
        env=env,
        capture_output=True,
        text=True,
    )
    sys.stdout.write(proc.stdout)
    sys.stderr.write(proc.stderr)
    if args.out.is_file():
        report = json.loads(args.out.read_text())
        report["source_commit"] = commit
        args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
        print(
            json.dumps(
                {
                    "pass": report.get("pass"),
                    "pages": len(report.get("pages") or []),
                    "out": str(args.out),
                }
            )
        )
        return 0 if report.get("pass") else 1
    print(json.dumps({"pass": False, "error": proc.stderr or proc.stdout or "probe failed"}))
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
