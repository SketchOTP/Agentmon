#!/usr/bin/env python3
"""Document Monster vs Operator UI parity expectations for v1 RC (D-118W2)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT_PATH = ROOT / ".architect" / "d118_ui_parity.json"

# Parity checklist: diegetic Monster surfaces vs operator/governance surfaces.
CHECKLIST = [
    {
        "area": "battle_console",
        "monster": "Submit ordinary battles and view creature responses",
        "operator": "Same API; operator sees audit/eval traces in ledger views",
        "parity": "partial",
        "notes": "Monster diegetic copy may hide governance detail by design",
    },
    {
        "area": "moves_skills",
        "monster": "Equip moves and skills from creature dashboard",
        "operator": "Skillsmith proposals require operator approval path",
        "parity": "expected_split",
        "notes": "Agent cannot self-activate skills",
    },
    {
        "area": "permissions",
        "monster": "No direct permission mutation UI for main agent",
        "operator": "/permissions route + POST /api/permissions/state",
        "parity": "operator_only",
        "notes": "Kill switch for destructive scopes is operator-facing",
    },
    {
        "area": "provider_lab",
        "monster": "No provider credential editing",
        "operator": "Provider Lab configures LLM/image routes",
        "parity": "operator_only",
        "notes": "Exact Response Production panel is operator-only; Path D active",
    },
    {
        "area": "backup_restore",
        "monster": "Not exposed in diegetic UI",
        "operator": "/backup-restore route",
        "parity": "operator_only",
        "notes": "P0 backup path validated separately",
    },
    {
        "area": "evolution_lab",
        "monster": "Evolution Lab placeholder in RC",
        "operator": "Post-battle evolution via API with governance gates",
        "parity": "partial",
        "notes": "Some dashboard routes remain placeholder in v1.0.0-rc.1",
    },
    {
        "area": "golden_eval",
        "monster": "Not diegetic",
        "operator": "Golden Eval Suite route for competency campaigns",
        "parity": "operator_only",
        "notes": "Release qualification harness, not player feature",
    },
]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=OUT_PATH)
    args = parser.parse_args()

    report = {
        "schema": "d118_ui_parity.v1",
        "version": "v1.0.0-rc.1",
        "checklist": CHECKLIST,
        "summary": {
            "items": len(CHECKLIST),
            "operator_only": sum(1 for c in CHECKLIST if c["parity"] == "operator_only"),
            "partial": sum(1 for c in CHECKLIST if c["parity"] == "partial"),
        },
        "pass": True,
        "note": "Documentation artifact; does not assert Playwright green",
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"pass": True, "items": len(CHECKLIST), "out": str(args.out)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
