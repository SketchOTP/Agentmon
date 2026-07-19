#!/usr/bin/env python3
"""Check free disk space before release packaging or soak runs (D-118W2)."""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA_DIR = REPO_ROOT / "data"
GB = 1024**3


def free_bytes(path: Path) -> int:
    path.mkdir(parents=True, exist_ok=True)
    usage = shutil.disk_usage(path)
    return int(usage.free)


def check_paths(paths: list[Path], min_bytes: int) -> tuple[bool, list[str]]:
    failures: list[str] = []
    for path in paths:
        try:
            free = free_bytes(path)
        except OSError as exc:
            failures.append(f"{path}: cannot read disk usage ({exc})")
            continue
        if free < min_bytes:
            failures.append(
                f"{path}: {free / GB:.2f} GB free, need at least {min_bytes / GB:.2f} GB"
            )
    return (len(failures) == 0, failures)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--min-gb",
        type=float,
        default=2.0,
        help="Minimum free space required on each checked path (default: 2)",
    )
    parser.add_argument(
        "--path",
        type=Path,
        action="append",
        default=None,
        help="Additional path to check (repeatable). Defaults: data/, /tmp, cwd",
    )
    args = parser.parse_args()

    min_bytes = int(args.min_gb * GB)
    paths = args.path or [DEFAULT_DATA_DIR, Path("/tmp"), Path.cwd()]
    ok, failures = check_paths(paths, min_bytes)

    if ok:
        summary = ", ".join(f"{p}={free_bytes(p) / GB:.2f}GB" for p in paths)
        print(f"OK: sufficient disk space ({summary})")
        return 0

    print("ERROR: insufficient disk space for release operations:", file=sys.stderr)
    for line in failures:
        print(f"  - {line}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
