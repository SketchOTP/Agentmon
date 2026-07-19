#!/usr/bin/env python3
"""Export D-118 master-brief coverage artifacts into .architect/ (uncommitted)."""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.production_release.contract import SOURCE_CHECKPOINT, seed_blockers, seed_requirements  # noqa: E402
from app.production_release.models import disposition_for_status, summarize_counts  # noqa: E402
from app.production_release.readiness import ProductionReleaseReadinessService  # noqa: E402


def main() -> int:
    out_dir = ROOT / ".architect"
    out_dir.mkdir(parents=True, exist_ok=True)
    audit_dir = out_dir / "d118_release_audit"
    audit_dir.mkdir(parents=True, exist_ok=True)

    service = ProductionReleaseReadinessService()
    reqs = seed_requirements()
    blockers = seed_blockers()
    counts = summarize_counts(reqs)
    dispositions = [
        {
            "requirement_id": r.requirement_id,
            "status": r.status,
            "disposition": disposition_for_status(r.status, r.release_class),
            "title": r.title,
            "severity_if_missing": r.severity_if_missing,
            "notes": r.notes,
        }
        for r in reqs
    ]

    payload = {
        "schema": "d118_master_brief_coverage.v1",
        "generated_at": datetime.now(UTC).isoformat(),
        "source_checkpoint": SOURCE_CHECKPOINT,
        "counts": counts,
        "requirements": [r.model_dump() for r in reqs],
        "dispositions": dispositions,
        "blockers": [b.model_dump() for b in blockers],
        "decision": service.decide().model_dump(),
        "readiness": service.readiness_summary(),
    }

    json_path = out_dir / "d118_master_brief_coverage.json"
    json_path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    lines = [
        "# D-118 Master Brief Coverage",
        "",
        f"Generated: {payload['generated_at']}",
        f"Source checkpoint: `{SOURCE_CHECKPOINT}`",
        f"Coverage (validated + N/A proven): **{counts['coverage_percent']}%**",
        f"Decision: `{payload['decision']['decision']}`",
        "",
        "## Status counts",
        "",
    ]
    for key, value in sorted(counts["by_status"].items()):
        lines.append(f"- `{key}`: {value}")
    lines.extend(["", "## Blockers", ""])
    for b in blockers:
        lines.append(f"- **{b.severity}** `{b.blocker_id}` — {b.title} ({b.status})")
    lines.extend(["", "## Requirements", ""])
    for r in reqs:
        lines.append(
            f"- `{r.requirement_id}` §{r.source_section} **{r.status}** — {r.title}"
        )
        if r.notes:
            lines.append(f"  - {r.notes}")
    md_path = out_dir / "d118_master_brief_coverage.md"
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    (audit_dir / "release_contract_snapshot.json").write_text(
        json.dumps(service.freeze_audit(), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(f"wrote {json_path}")
    print(f"wrote {md_path}")
    print(f"decision={payload['decision']['decision']} coverage={counts['coverage_percent']}%")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
