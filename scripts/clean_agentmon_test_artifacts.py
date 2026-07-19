#!/usr/bin/env python3
"""Remove pytest and AgentMon temp artifacts without touching user data (D-118W2)."""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

PROTECTED_GLOBS = (
    "data/**/*.sqlite",
    "data/**/*.sqlite-*",
    "backups/**",
    ".architect/d118*",
)

DELETE_GLOBS = (
    "**/.pytest_cache",
    "**/__pycache__/pytest*",
    "**/pytest-of-*",
)

TMP_PATTERNS = ("agentmon*", "pytest-*")


def _is_protected(path: Path) -> bool:
    rel = path.relative_to(REPO_ROOT) if path.is_relative_to(REPO_ROOT) else path
    rel_str = str(rel).replace("\\", "/")
    for pattern in PROTECTED_GLOBS:
        if path.match(pattern) or rel.match(pattern):
            return True
        # glob from repo root
        if any(REPO_ROOT.glob(pattern)):
            for candidate in REPO_ROOT.glob(pattern):
                if candidate == path or candidate in path.parents:
                    return True
    if rel_str.startswith("data/") and path.suffix == ".sqlite":
        return True
    if rel_str.startswith("backups/"):
        return True
    if rel_str.startswith(".architect/d118"):
        return True
    if rel_str.startswith("logs/"):
        return True
    return False


def _collect_targets() -> list[Path]:
    targets: list[Path] = []
    for pattern in DELETE_GLOBS:
        targets.extend(REPO_ROOT.glob(pattern))
    tmp_root = Path("/tmp")
    if tmp_root.is_dir():
        for pat in TMP_PATTERNS:
            targets.extend(tmp_root.glob(pat))
    seen: set[Path] = set()
    out: list[Path] = []
    for path in sorted(targets, key=lambda p: len(p.parts), reverse=True):
        if path in seen or not path.exists():
            continue
        if _is_protected(path):
            continue
        seen.add(path)
        out.append(path)
    return out


def _delete(path: Path) -> None:
    if path.is_dir():
        shutil.rmtree(path)
    else:
        path.unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="Print targets only")
    parser.add_argument(
        "--force",
        action="store_true",
        help="Required to delete; without --force behaves as dry-run",
    )
    args = parser.parse_args()

    targets = _collect_targets()
    if not targets:
        print("Nothing to clean.")
        return 0

    dry = args.dry_run or not args.force
    for path in targets:
        action = "would delete" if dry else "deleted"
        print(f"{action}: {path}")
        if not dry:
            _delete(path)

    print(f"{'Would remove' if dry else 'Removed'} {len(targets)} path(s).")
    if dry and not args.dry_run:
        print("Re-run with --force to delete.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
