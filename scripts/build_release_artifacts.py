#!/usr/bin/env python3
"""Build Linux and Windows-layout release artifact directories (D-118W2)."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
VERSION = "v1.0.0-rc.1"
RELEASE_ROOT = REPO_ROOT / "dist" / "release" / VERSION

EXCLUDE_DIR_NAMES = {
    ".agent",
    ".architect",
    "node_modules",
    ".venv",
    "savepoints",
    "__pycache__",
    ".pytest_cache",
    ".git",
}
EXCLUDE_FILE_SUFFIXES = {".sqlite", ".sqlite-wal", ".sqlite-shm"}
EXCLUDE_FILE_NAMES = {".env", ".env.local", "credentials.json"}


def git_head() -> str:
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "HEAD"],
            cwd=REPO_ROOT,
            text=True,
            stderr=subprocess.DEVNULL,
        )
        return out.strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return "unknown"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def should_exclude(path: Path, rel: Path) -> bool:
    if path.name in EXCLUDE_FILE_NAMES:
        return True
    if path.suffix in EXCLUDE_FILE_SUFFIXES:
        return True
    parts = set(rel.parts)
    if parts & EXCLUDE_DIR_NAMES:
        return True
    if "test" in rel.parts and rel.suffix in {".sqlite", ".db"}:
        return True
    return False


def copy_tree(src: Path, dst: Path) -> list[Path]:
    copied: list[Path] = []
    for item in src.rglob("*"):
        if not item.is_file():
            continue
        rel = item.relative_to(src)
        if should_exclude(item, rel):
            continue
        target = dst / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(item, target)
        copied.append(target)
    return copied


def write_launch_script(out_dir: Path, platform: str) -> Path:
    if platform == "linux":
        script = out_dir / "bin" / "agentmon"
        script.parent.mkdir(parents=True, exist_ok=True)
        script.write_text(
            """#!/usr/bin/env bash
# AgentMon v1.0.0-rc.1 launcher (D-118W2)
# Starts backend (uvicorn) and frontend (next start) when built.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export AGENTMON_DATA_DIR="${AGENTMON_DATA_DIR:-$ROOT/data}"
echo "AgentMon RC launcher"
echo "  Backend:  cd $ROOT/backend && python -m uvicorn app.main:app --host 127.0.0.1 --port 8018"
echo "  Frontend: cd $ROOT/frontend && npm run start -- -p 3018"
echo "Set AGENTMON_DATA_DIR to isolate user data. See docs/QUICK_START.md."
""",
            encoding="utf-8",
        )
        script.chmod(0o755)
        return script

    bat = out_dir / "bin" / "agentmon.bat"
    bat.parent.mkdir(parents=True, exist_ok=True)
    bat.write_text(
        """@echo off
REM AgentMon v1.0.0-rc.1 launcher (Windows layout)
set ROOT=%~dp0..
echo AgentMon RC launcher
echo   Backend:  cd /d %ROOT%\\backend ^& python -m uvicorn app.main:app --host 127.0.0.1 --port 8018
echo   Frontend: cd /d %ROOT%\\frontend ^& npm run start -- -p 3018
echo Set AGENTMON_DATA_DIR to isolate user data. See docs\\QUICK_START.md.
""",
        encoding="utf-8",
    )
    return bat


def build_platform(platform: str, commit: str, *, release_root: Path, version: str) -> dict:
    out_dir = release_root / platform
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)

    # Source slices
    for sub in ("backend", "frontend", "scripts"):
        src = REPO_ROOT / sub
        if src.is_dir():
            copy_tree(src, out_dir / sub)

    docs_dst = out_dir / "docs"
    docs_src = REPO_ROOT / "docs"
    if docs_src.is_dir():
        copy_tree(docs_src, docs_dst)

    for extra in ("README.md", "THIRD_PARTY_NOTICES.md"):
        src = REPO_ROOT / extra
        if src.is_file():
            shutil.copy2(src, out_dir / extra)

    write_launch_script(out_dir, platform)

    files = [p for p in out_dir.rglob("*") if p.is_file()]
    checksums = {str(p.relative_to(out_dir)).replace("\\", "/"): sha256_file(p) for p in files}

    lock_info: dict[str, str | None] = {
        "backend_pyproject": None,
        "frontend_package_lock": None,
    }
    pyproject = REPO_ROOT / "backend" / "pyproject.toml"
    if pyproject.is_file():
        lock_info["backend_pyproject"] = sha256_file(pyproject)
    pkg_lock = REPO_ROOT / "frontend" / "package-lock.json"
    if pkg_lock.is_file():
        lock_info["frontend_package_lock"] = sha256_file(pkg_lock)

    manifest = {
        "schema": "agentmon_release_manifest.v1",
        "version": version,
        "platform": platform,
        "source_commit": commit,
        "built_at": datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "schema_version_note": "SQLite CORE_DDL via backend/app/schemas/sqlite_ddl.py; Kuzu brain optional",
        "dependency_locks": lock_info,
        "file_count": len(files),
        "checksums_sha256": checksums,
        "excludes": sorted(EXCLUDE_DIR_NAMES | {".env", "*.sqlite"}),
    }
    manifest_path = out_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--platforms",
        nargs="+",
        default=["linux", "windows"],
        choices=["linux", "windows"],
    )
    parser.add_argument("--version", default=VERSION, help="Release version label")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="Override release root (default: dist/release/<version>)",
    )
    args = parser.parse_args()

    version = args.version
    release_root = (
        args.output_dir if args.output_dir is not None else (REPO_ROOT / "dist" / "release" / version)
    )
    commit = git_head()
    release_root.mkdir(parents=True, exist_ok=True)
    index: dict[str, object] = {
        "version": version,
        "source_commit": commit,
        "platforms": {},
    }
    for platform in args.platforms:
        manifest = build_platform(platform, commit, release_root=release_root, version=version)
        index["platforms"][platform] = {
            "path": str(release_root / platform),
            "file_count": manifest["file_count"],
        }
        print(f"Built {platform} artifact at {release_root / platform}")

    (release_root / "index.json").write_text(
        json.dumps(index, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
