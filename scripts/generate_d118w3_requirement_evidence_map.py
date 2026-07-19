#!/usr/bin/env python3
"""Generate D-118W3 requirement→evidence map reports (local .architect only)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.production_release.contract import seed_requirements  # noqa: E402
from app.production_release.evidence import write_requirement_evidence_map_reports  # noqa: E402

JSON_OUT = ROOT / ".architect" / "d118w3_requirement_evidence_map.json"
MD_OUT = ROOT / ".architect" / "d118w3_requirement_evidence_map.md"


def main() -> int:
    mappings = write_requirement_evidence_map_reports(
        seed_requirements(),
        json_path=JSON_OUT,
        md_path=MD_OUT,
    )
    print(f"wrote {len(mappings)} mappings → {JSON_OUT} ; {MD_OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
