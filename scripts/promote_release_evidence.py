#!/usr/bin/env python3
"""Promote release requirements from a frozen evidence manifest (D-118W3-W)."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.production_release.contract import seed_blockers, seed_requirements  # noqa: E402
from app.production_release.evidence import (  # noqa: E402
    ReleaseEvidenceManifest,
    build_requirement_evidence_map,
)
from app.production_release.readiness import ProductionReleaseReadinessService  # noqa: E402


def git_head() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    except subprocess.CalledProcessError:
        return "unknown"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--manifest",
        type=Path,
        default=ROOT / ".architect" / "d118w3_evidence_manifest.json",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=ROOT / ".architect" / "d118w3_evidence_promotion.json",
    )
    parser.add_argument("--commit", default=None)
    args = parser.parse_args()

    commit = args.commit or git_head()
    if args.manifest.is_file():
        raw = json.loads(args.manifest.read_text(encoding="utf-8"))
        manifest = ReleaseEvidenceManifest.model_validate(raw)
    else:
        manifest = ReleaseEvidenceManifest(
            source_commit=commit,
            requirement_mappings=build_requirement_evidence_map(seed_requirements()),
        ).seal()
        args.manifest.parent.mkdir(parents=True, exist_ok=True)
        args.manifest.write_text(
            json.dumps(manifest.model_dump(), indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )

    service = ProductionReleaseReadinessService(
        source_commit=commit,
        requirements=seed_requirements(),
        blockers=seed_blockers(),
        evidence_manifest=manifest,
    )
    promotion = service.promote_evidence(manifest)
    readiness = service.readiness_summary()
    decision = service.decide().model_dump()
    payload = {
        "promotion": promotion,
        "readiness": readiness,
        "decision": decision,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "validated": promotion["validated"],
                "partially_validated": promotion["partially_validated"],
                "decision": decision["decision"],
                "out": str(args.out),
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
