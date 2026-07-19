"""D-110 semantic failure diagnosis loader (D-111C) — append-only evidence."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

DEFAULT_DIAGNOSIS_PATH = Path(".architect/d111_d110_semantic_failure_diagnosis.json")


def load_d110_semantic_failure_diagnosis(
    path: Path | str | None = None,
) -> dict[str, Any]:
    """Load local D-111C diagnosis artifact. Does not mutate historical D-110 rows."""
    p = Path(path) if path else DEFAULT_DIAGNOSIS_PATH
    if not p.is_absolute():
        # Resolve relative to repo root (cwd or parents).
        candidates = [Path.cwd() / p, *[(Path.cwd() / "..").resolve() / p]]
        for root in [Path.cwd(), *Path.cwd().parents]:
            cand = root / p
            if cand.exists():
                p = cand
                break
        else:
            for cand in candidates:
                if cand.exists():
                    p = cand
                    break
    if not p.exists():
        return {
            "diagnosis_id": "missing",
            "shared_pipeline_defect": False,
            "invocation_count": 0,
            "primary_classification_counts": {},
            "error": f"diagnosis_file_missing:{p}",
        }
    data = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("diagnosis must be object")
    return data


def diagnosis_summary(diagnosis: dict[str, Any]) -> dict[str, Any]:
    return {
        "diagnosis_id": diagnosis.get("diagnosis_id"),
        "source_selection_id": diagnosis.get("source_selection_id"),
        "source_commit": diagnosis.get("source_commit"),
        "invocation_count": diagnosis.get("invocation_count"),
        "primary_classification_counts": diagnosis.get("primary_classification_counts") or {},
        "shared_pipeline_defect": bool(diagnosis.get("shared_pipeline_defect")),
        "architectural_pattern": diagnosis.get("architectural_pattern"),
        "historical_evidence_immutable": bool(
            diagnosis.get("historical_evidence_immutable", True)
        ),
    }
