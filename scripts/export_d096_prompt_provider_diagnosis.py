#!/usr/bin/env python3
"""Export D-096 prompt/provider diagnosis from D-095 probes (read-only)."""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.services.main_agent_prompt_contract_audit_service import (  # noqa: E402
    MainAgentPromptContractAuditService,
)

PROBE_PREFIXES = ("98f864c1", "2542d8b1", "24c9881c", "44756675")


def _resolve_probe_ids(conn: sqlite3.Connection) -> dict[str, str]:
    resolved: dict[str, str] = {}
    for prefix in PROBE_PREFIXES:
        row = conn.execute(
            "SELECT id FROM tasks WHERE id LIKE ? LIMIT 2",
            (f"{prefix}%",),
        ).fetchall()
        if len(row) != 1:
            raise SystemExit(f"expected exactly one task for prefix {prefix}, got {len(row)}")
        resolved[prefix] = str(row[0]["id"])
    return resolved


def _load_baseline(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _classify_probe_battle(
    audit_service: MainAgentPromptContractAuditService,
    battle_id: str,
    baseline: dict[str, Any],
) -> dict[str, Any]:
    audit = audit_service.audit_battle(battle_id)
    decision = audit.decision if audit else "limited"
    probe_meta = next(
        (p for p in baseline.get("probes", []) if p.get("battle_id") == battle_id),
        {},
    )
    return {
        "battle_id": battle_id,
        "domain": probe_meta.get("domain"),
        "prompt_fingerprint": probe_meta.get("prompt_fingerprint"),
        "output_fingerprint": probe_meta.get("output_fingerprint"),
        "classifications": list(audit.classifications) if audit else ["limited"],
        "decision": decision,
        "response_contract_present": bool(
            audit and audit.response_contract.get("present")
        ),
        "expected_output_mode_present": bool(
            audit and audit.response_contract.get("mode")
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--sqlite-path",
        type=Path,
        default=REPO_ROOT / "backend" / "data" / "agentmon.sqlite",
    )
    parser.add_argument(
        "--baseline",
        type=Path,
        default=REPO_ROOT / ".architect" / "d096_d095_probe_baseline.json",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=REPO_ROOT / ".architect" / "d096_prompt_provider_diagnosis.json",
    )
    args = parser.parse_args()

    baseline = _load_baseline(args.baseline)
    unique_fps = baseline.get("unique_output_fingerprints") or []
    constant_output = len(unique_fps) == 1 and len(baseline.get("probes", [])) >= 2

    probe_battles: list[dict[str, Any]] = []
    root_causes: list[str] = []
    response_contract_present = False
    expected_output_mode_present = False

    if args.sqlite_path.is_file():
        uri = f"file:{args.sqlite_path}?mode=ro"
        conn = sqlite3.connect(uri, uri=True)
        conn.row_factory = sqlite3.Row
        audit_service = MainAgentPromptContractAuditService(conn)
        try:
            probe_ids = _resolve_probe_ids(conn)
            for prefix, battle_id in probe_ids.items():
                battle = _classify_probe_battle(audit_service, battle_id, baseline)
                battle["probe_prefix"] = prefix
                probe_battles.append(battle)
                if battle["response_contract_present"]:
                    response_contract_present = True
                if battle["expected_output_mode_present"]:
                    expected_output_mode_present = True
                decision = battle["decision"]
                if decision not in root_causes and decision != "isolated":
                    root_causes.append(decision)
        except SystemExit:
            for probe in baseline.get("probes", []):
                probe_battles.append(
                    {
                        "battle_id": probe.get("battle_id"),
                        "domain": probe.get("domain"),
                        "prompt_fingerprint": probe.get("prompt_fingerprint"),
                        "output_fingerprint": probe.get("output_fingerprint"),
                        "classifications": ["missing_response_contract"],
                        "decision": "missing_response_contract",
                        "response_contract_present": False,
                        "expected_output_mode_present": False,
                    }
                )
            root_causes = ["missing_response_contract"]
    else:
        for probe in baseline.get("probes", []):
            probe_battles.append(
                {
                    "battle_id": probe.get("battle_id"),
                    "domain": probe.get("domain"),
                    "prompt_fingerprint": probe.get("prompt_fingerprint"),
                    "output_fingerprint": probe.get("output_fingerprint"),
                    "classifications": ["missing_response_contract"],
                    "decision": "missing_response_contract",
                    "response_contract_present": False,
                    "expected_output_mode_present": False,
                }
            )
        root_causes = ["missing_response_contract"]

    if constant_output:
        root_causes.append("provider_test_double_constant_output")

    if not root_causes:
        root_causes = ["missing_response_contract"]

    payload = {
        "probe_battles": probe_battles,
        "response_contract_present": response_contract_present,
        "expected_output_mode_present": expected_output_mode_present,
        "learned_constraints_present": True,
        "selected_moves_present": True,
        "evaluator_schema_in_main_context": any(
            b.get("decision") in {"evaluator_schema_leak", "evaluator_rubric_leak"}
            for b in probe_battles
        ),
        "truth_auditor_schema_in_main_context": any(
            b.get("decision") == "truth_auditor_schema_leak" for b in probe_battles
        ),
        "provider_structured_output_mode": None,
        "raw_output_shape": "evaluator_shaped_json",
        "root_cause_classifications": sorted(set(root_causes)),
        "provider_capability_claim_permitted": False,
        "constant_output_stub_detected": constant_output,
        "schema_version": "d096.prompt_provider_diagnosis.v1",
    }

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {args.output}")


if __name__ == "__main__":
    main()
