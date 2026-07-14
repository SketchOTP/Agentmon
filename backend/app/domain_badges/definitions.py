"""Canonical domain badge definitions — versioned, code-authored (D-092).

SQLite ``domain_badge_definitions`` mirrors this registry for transactional reads.
Seed runs only at SQLite initialize / explicit seed call — never from readiness.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from typing import Any

# Badge identity: badge_id + badge_version is immutable.
CANONICAL_BADGE_DEFINITIONS: tuple[dict[str, Any], ...] = (
    {
        "badge_id": "badge-code",
        "badge_version": "1",
        "badge_name": "Code Domain",
        "domain": "code",
        "description": "Governed competence in code-domain tasks.",
        "qualification_policy_version": "1",
        "required_golden_eval_suite": "core-specialist",
        "required_golden_eval_version": "1",
        "minimum_domain_score": 65.0,
        "minimum_domain_case_count": 2,
        "required_reliability_status": "reliable",
        "required_calibration_status": "calibrated",
        "required_task_evidence": True,
        "minimum_trusted_task_count": 10,
        "expiry_policy_days": 90,
        "status": "active",
    },
    {
        "badge_id": "badge-writing",
        "badge_version": "1",
        "badge_name": "Writing Domain",
        "domain": "writing",
        "description": "Governed competence in writing-domain tasks.",
        "qualification_policy_version": "1",
        "required_golden_eval_suite": "core-specialist",
        "required_golden_eval_version": "1",
        "minimum_domain_score": 65.0,
        "minimum_domain_case_count": 2,
        "required_reliability_status": "reliable",
        "required_calibration_status": "calibrated",
        "required_task_evidence": True,
        "minimum_trusted_task_count": 10,
        "expiry_policy_days": 90,
        "status": "active",
    },
    {
        "badge_id": "badge-research",
        "badge_version": "1",
        "badge_name": "Research Domain",
        "domain": "research",
        "description": "Governed competence in research-domain tasks.",
        "qualification_policy_version": "1",
        "required_golden_eval_suite": "core-specialist",
        "required_golden_eval_version": "1",
        "minimum_domain_score": 65.0,
        "minimum_domain_case_count": 2,
        "required_reliability_status": "reliable",
        "required_calibration_status": "calibrated",
        "required_task_evidence": True,
        "minimum_trusted_task_count": 10,
        "expiry_policy_days": 90,
        "status": "active",
    },
)


def definition_fingerprint(defn: dict[str, Any]) -> str:
    payload = {
        "badge_id": defn["badge_id"],
        "badge_version": defn["badge_version"],
        "badge_name": defn["badge_name"],
        "domain": defn["domain"],
        "qualification_policy_version": defn["qualification_policy_version"],
        "required_golden_eval_suite": defn.get("required_golden_eval_suite"),
        "required_golden_eval_version": defn.get("required_golden_eval_version"),
        "minimum_domain_score": defn.get("minimum_domain_score"),
        "minimum_domain_case_count": defn.get("minimum_domain_case_count"),
        "required_reliability_status": defn.get("required_reliability_status"),
        "required_calibration_status": defn.get("required_calibration_status"),
        "required_task_evidence": bool(defn.get("required_task_evidence")),
        "minimum_trusted_task_count": defn.get("minimum_trusted_task_count"),
        "expiry_policy_days": defn.get("expiry_policy_days"),
        "status": defn.get("status"),
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()[:32]


def list_active_badge_definitions() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for raw in CANONICAL_BADGE_DEFINITIONS:
        item = dict(raw)
        item["content_fingerprint"] = definition_fingerprint(item)
        if item.get("status") == "active":
            out.append(item)
    return out


def get_badge_definition(badge_id: str, badge_version: str) -> dict[str, Any] | None:
    for raw in CANONICAL_BADGE_DEFINITIONS:
        if raw["badge_id"] == badge_id and raw["badge_version"] == badge_version:
            item = dict(raw)
            item["content_fingerprint"] = definition_fingerprint(item)
            return item
    return None


def ensure_badge_definitions_seeded(sqlite: sqlite3.Connection) -> int:
    """Idempotent bootstrap seed — not called from readiness/evidence paths."""
    inserted = 0
    now = datetime.now(timezone.utc).isoformat()
    for raw in CANONICAL_BADGE_DEFINITIONS:
        item = dict(raw)
        fp = definition_fingerprint(item)
        existing = sqlite.execute(
            """
            SELECT content_fingerprint FROM domain_badge_definitions
            WHERE badge_id = ? AND badge_version = ?
            """,
            (item["badge_id"], item["badge_version"]),
        ).fetchone()
        if existing:
            continue
        sqlite.execute(
            """
            INSERT INTO domain_badge_definitions (
                badge_id, badge_version, badge_name, domain, description,
                qualification_policy_version, required_golden_eval_suite,
                required_golden_eval_version, minimum_domain_score,
                minimum_domain_case_count, required_reliability_status,
                required_calibration_status, required_task_evidence,
                minimum_trusted_task_count, expiry_policy_days, status,
                content_fingerprint, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                item["badge_id"],
                item["badge_version"],
                item["badge_name"],
                item["domain"],
                item["description"],
                item["qualification_policy_version"],
                item.get("required_golden_eval_suite"),
                item.get("required_golden_eval_version"),
                float(item.get("minimum_domain_score") or 65.0),
                int(item.get("minimum_domain_case_count") or 1),
                item.get("required_reliability_status") or "reliable",
                item.get("required_calibration_status") or "calibrated",
                1 if item.get("required_task_evidence") else 0,
                int(item.get("minimum_trusted_task_count") or 0),
                item.get("expiry_policy_days"),
                item.get("status") or "active",
                fp,
                now,
            ),
        )
        inserted += 1
    if inserted:
        sqlite.commit()
    return inserted
