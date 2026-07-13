#!/usr/bin/env python3
"""Run task-pipeline test groups repeatedly; stop on first failure."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
PYTEST = REPO_ROOT / "backend" / ".venv" / "bin" / "pytest"
DEFAULT_GROUPS = [
    "backend/tests/test_tasks.py",
    "backend/tests/test_skill_usage_telemetry.py",
    "backend/tests/test_post_battle_learning.py",
    "backend/tests/test_post_battle_evolution.py",
    "backend/tests/test_evolution_task_truth_confidence.py",
]


def run_iteration(groups: list[str]) -> subprocess.CompletedProcess[str]:
    cmd = [str(PYTEST), *groups, "-q", "--tb=short"]
    return subprocess.run(
        cmd,
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--iterations",
        type=int,
        default=20,
        help="Number of consecutive passes required (default: 20)",
    )
    parser.add_argument(
        "--groups",
        nargs="*",
        default=DEFAULT_GROUPS,
        help="Pytest paths to run each iteration",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=REPO_ROOT / ".architect" / "d089_stability_gate_result.json",
        help="JSON result path",
    )
    args = parser.parse_args()

    if not PYTEST.is_file():
        print(f"pytest not found: {PYTEST}", file=sys.stderr)
        return 2

    failures: list[dict[str, object]] = []
    failed_iteration: int | None = None

    for iteration in range(1, args.iterations + 1):
        result = run_iteration(args.groups)
        if result.returncode != 0:
            failed_iteration = iteration
            failures.append(
                {
                    "iteration": iteration,
                    "returncode": result.returncode,
                    "stdout_tail": result.stdout[-4000:],
                    "stderr_tail": result.stderr[-4000:],
                }
            )
            break

    payload = {
        "status": "passed" if failed_iteration is None else "failed",
        "iterations": args.iterations,
        "failed_iteration": failed_iteration,
        "test_groups": [Path(g).name for g in args.groups],
        "failures": failures,
    }

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    if failed_iteration is None:
        print(f"{args.iterations}/{args.iterations} passed")
        return 0

    print(
        f"failed on iteration {failed_iteration}/{args.iterations}; "
        f"see {args.output}",
        file=sys.stderr,
    )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
