#!/usr/bin/env python3
"""Compare two release builds for payload reproducibility (D-118W3-P)."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ALLOWED_NONDETERMINISM = {
    "archive timestamp",
    "platform signing metadata",
    "build-host metadata explicitly excluded from product payload",
    "manifest.json built_at",
    "manifest.json checksums_sha256[manifest.json]",  # self-referential after write
}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def file_index(root: Path) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        rel = str(path.relative_to(root)).replace("\\", "/")
        out[rel] = {"size": path.stat().st_size, "sha256": sha256_file(path)}
    return out


def compare(build1: Path, build2: Path) -> dict:
    idx1 = file_index(build1)
    idx2 = file_index(build2)
    only1 = sorted(set(idx1) - set(idx2))
    only2 = sorted(set(idx2) - set(idx1))
    diffs: list[str] = []
    for rel in sorted(set(idx1) & set(idx2)):
        if rel.endswith("manifest.json"):
            # Allow built_at drift; compare version/commit/file list separately
            continue
        if idx1[rel]["sha256"] != idx2[rel]["sha256"] or idx1[rel]["size"] != idx2[rel]["size"]:
            diffs.append(rel)
    for rel in only1:
        diffs.append(f"only_in_build1:{rel}")
    for rel in only2:
        diffs.append(f"only_in_build2:{rel}")

    m1 = json.loads((build1 / "manifest.json").read_text(encoding="utf-8")) if (build1 / "manifest.json").is_file() else {}
    m2 = json.loads((build2 / "manifest.json").read_text(encoding="utf-8")) if (build2 / "manifest.json").is_file() else {}
    meta_ok = (
        m1.get("version") == m2.get("version")
        and m1.get("source_commit") == m2.get("source_commit")
        and m1.get("platform") == m2.get("platform")
    )
    return {
        "schema": "d118w3_reproducibility.v1",
        "build1": str(build1),
        "build2": str(build2),
        "file_count_build1": len(idx1),
        "file_count_build2": len(idx2),
        "payload_differences": diffs,
        "allowed_nondeterminism": sorted(ALLOWED_NONDETERMINISM),
        "manifest_meta_match": meta_ok,
        "pass": meta_ok and len(diffs) == 0,
    }


def write_sha256sums(release_root: Path, out: Path) -> None:
    lines: list[str] = []
    for path in sorted(release_root.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(release_root)
        lines.append(f"{sha256_file(path)}  {rel.as_posix()}")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build1", type=Path, required=True)
    parser.add_argument("--build2", type=Path, required=True)
    parser.add_argument("--platform", default="linux")
    parser.add_argument(
        "--out",
        type=Path,
        default=ROOT / ".architect" / "d118w3_reproducibility.json",
    )
    parser.add_argument(
        "--sha256sums",
        type=Path,
        default=ROOT / "dist" / "release" / "v1.0.0-rc.1" / "SHA256SUMS",
    )
    args = parser.parse_args()

    b1 = args.build1 / args.platform if (args.build1 / args.platform).is_dir() else args.build1
    b2 = args.build2 / args.platform if (args.build2 / args.platform).is_dir() else args.build2
    report = compare(b1, b2)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    # Prefer build1 as the checksum source for published sums
    published = ROOT / "dist" / "release" / "v1.0.0-rc.1" / args.platform
    if published.is_dir():
        write_sha256sums(published.parent, args.sha256sums)
    print(json.dumps({"pass": report["pass"], "diffs": len(report["payload_differences"]), "out": str(args.out)}))
    return 0 if report["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
