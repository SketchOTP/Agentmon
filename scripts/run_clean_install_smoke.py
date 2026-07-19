#!/usr/bin/env python3
"""Simulate clean install from a release artifact directory (D-118W2)."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ARTIFACT = REPO_ROOT / "dist" / "release" / "v1.0.0-rc.1" / "linux"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_checksums(install_root: Path, manifest: dict) -> list[str]:
    errors: list[str] = []
    expected = manifest.get("checksums_sha256") or {}
    for rel, want in expected.items():
        path = install_root / rel
        if not path.is_file():
            errors.append(f"missing file: {rel}")
            continue
        got = sha256_file(path)
        if got != want:
            errors.append(f"checksum mismatch: {rel}")
    return errors


def health_check(install_root: Path, manifest: dict) -> list[str]:
    errors: list[str] = []
    docs = install_root / "docs" / "QUICK_START.md"
    if not docs.is_file():
        errors.append("docs/QUICK_START.md missing after install")
    readme = install_root / "README.md"
    if not readme.is_file():
        errors.append("README.md missing after install")
    if manifest.get("version") != "v1.0.0-rc.1":
        errors.append("manifest version unexpected")
    launcher = install_root / "bin" / "agentmon"
    if not launcher.is_file():
        errors.append("bin/agentmon launcher missing")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--artifact-dir",
        type=Path,
        default=DEFAULT_ARTIFACT,
        help="Release artifact directory to copy and verify",
    )
    args = parser.parse_args()

    artifact = args.artifact_dir.resolve()
    if not artifact.is_dir():
        print(f"ERROR: artifact dir not found: {artifact}", file=sys.stderr)
        return 1

    manifest_path = artifact / "manifest.json"
    if not manifest_path.is_file():
        print("ERROR: manifest.json missing", file=sys.stderr)
        return 1

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    with tempfile.TemporaryDirectory(prefix="agentmon-clean-install-") as tmp:
        install_root = Path(tmp) / "install"
        shutil.copytree(artifact, install_root)
        errors = verify_checksums(install_root, manifest)
        errors.extend(health_check(install_root, manifest))

    report = {
        "schema": "d118_clean_install_smoke.v1",
        "artifact_dir": str(artifact),
        "pass": len(errors) == 0,
        "errors": errors,
    }
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
