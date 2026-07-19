"""Deterministic duplicate auditor for Skillsmith proposed moves (D-060B)."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass

from app.services.skillsmith_proposal_service import (
    SkillProposalCandidate,
    _normalize_name,
    _token_overlap_ratio,
    assess_duplicate_risk,
)

_PURPOSE_OVERLAP_LIKELY = 0.75
_PURPOSE_OVERLAP_POSSIBLE = 0.5
_PROCEDURE_OVERLAP_LIKELY = 0.6
_NAME_OVERLAP_POSSIBLE = 0.6

_COMPARE_STATUSES = frozenset(
    {"active", "probation", "mastered", "candidate", "proposed"}
)


@dataclass(frozen=True)
class DuplicateAuditResult:
    duplicate_verdict: str
    duplicate_risk: str
    matched_skill_ids: tuple[str, ...]
    matched_tombstone_ids: tuple[str, ...]
    reason: str


def _load_compare_skills(sqlite: sqlite3.Connection, *, exclude_id: str | None) -> list[sqlite3.Row]:
    rows = sqlite.execute(
        """
        SELECT id, name, purpose, domain, procedure, status
        FROM skills
        WHERE status IN ('active', 'probation', 'mastered', 'candidate', 'proposed')
        """
    ).fetchall()
    if exclude_id:
        return [row for row in rows if str(row["id"]) != exclude_id]
    return list(rows)


def _load_tombstones(sqlite: sqlite3.Connection) -> list[sqlite3.Row]:
    return list(
        sqlite.execute(
            "SELECT id, old_skill_name, old_skill_purpose FROM skill_tombstones"
        ).fetchall()
    )


def _candidate_from_row(row: sqlite3.Row) -> SkillProposalCandidate:
    try:
        payload = json.loads(str(row["inputs_schema_json"] or "{}"))
    except json.JSONDecodeError:
        payload = {}
    evidence = payload.get("evidence_task_ids", [])
    if not isinstance(evidence, list):
        evidence = []
    return SkillProposalCandidate(
        name=str(row["name"]),
        purpose=str(row["purpose"]),
        domain=str(row["domain"]),
        procedure=str(row["procedure"]),
        evidence_task_ids=tuple(str(item) for item in evidence),
        confidence=float(payload.get("confidence", 0.0)),
        proposal_reason=str(payload.get("proposal_reason", "")),
        duplicate_risk=str(payload.get("duplicate_risk", "low")),
        safety_notes=str(row["safety_notes"]),
        pattern_key=str(payload.get("pattern_key", "")),
    )


def audit_proposed_skill(
    sqlite: sqlite3.Connection,
    skill_row: sqlite3.Row,
) -> DuplicateAuditResult:
    """Audit a proposed skill for duplicates against inventory and tombstones."""
    candidate = _candidate_from_row(skill_row)
    skill_id = str(skill_row["id"])
    skills = _load_compare_skills(sqlite, exclude_id=skill_id)
    tombstones = _load_tombstones(sqlite)

    normalized_name = _normalize_name(candidate.name)
    matched_skill_ids: list[str] = []
    matched_tombstone_ids: list[str] = []
    verdict = "none"
    risk = "low"
    reasons: list[str] = []

    for row in skills:
        existing_id = str(row["id"])
        existing_name = str(row["name"])
        existing_purpose = str(row["purpose"])
        existing_domain = str(row["domain"])
        existing_procedure = str(row["procedure"])

        if existing_name == candidate.name:
            matched_skill_ids.append(existing_id)
            return DuplicateAuditResult(
                duplicate_verdict="likely_duplicate",
                duplicate_risk="high",
                matched_skill_ids=tuple(matched_skill_ids),
                matched_tombstone_ids=(),
                reason=f"Exact name match with existing move '{existing_name}'.",
            )
        if _normalize_name(existing_name) == normalized_name:
            matched_skill_ids.append(existing_id)
            return DuplicateAuditResult(
                duplicate_verdict="likely_duplicate",
                duplicate_risk="high",
                matched_skill_ids=tuple(matched_skill_ids),
                matched_tombstone_ids=(),
                reason=f"Normalized name match with existing move '{existing_name}'.",
            )

        purpose_overlap = _token_overlap_ratio(candidate.purpose, existing_purpose)
        procedure_overlap = _token_overlap_ratio(candidate.procedure, existing_procedure)
        same_domain = existing_domain.strip().lower() == candidate.domain.strip().lower()

        if purpose_overlap >= _PURPOSE_OVERLAP_LIKELY:
            matched_skill_ids.append(existing_id)
            reasons.append(
                f"High purpose overlap ({purpose_overlap:.0%}) with '{existing_name}'."
            )
            verdict = "likely_duplicate"
            risk = "high"
        elif purpose_overlap >= _PURPOSE_OVERLAP_POSSIBLE:
            matched_skill_ids.append(existing_id)
            reasons.append(
                f"Partial purpose overlap with '{existing_name}'."
            )
            if verdict == "none":
                verdict = "possible_duplicate"
            risk = "medium" if risk == "low" else risk

        if same_domain and procedure_overlap >= _PROCEDURE_OVERLAP_LIKELY:
            matched_skill_ids.append(existing_id)
            reasons.append(
                f"Same domain and procedure overlap with '{existing_name}'."
            )
            verdict = "likely_duplicate"
            risk = "high"

    for row in tombstones:
        tomb_id = str(row["id"])
        tomb_name = str(row["old_skill_name"])
        tomb_purpose = str(row["old_skill_purpose"])
        if tomb_name == candidate.name or _normalize_name(tomb_name) == normalized_name:
            matched_tombstone_ids.append(tomb_id)
            return DuplicateAuditResult(
                duplicate_verdict="tombstone_match",
                duplicate_risk="high",
                matched_skill_ids=tuple(dict.fromkeys(matched_skill_ids)),
                matched_tombstone_ids=tuple(matched_tombstone_ids),
                reason=f"Tombstone match for archived move '{tomb_name}'.",
            )
        if _token_overlap_ratio(candidate.purpose, tomb_purpose) >= _PURPOSE_OVERLAP_LIKELY:
            matched_tombstone_ids.append(tomb_id)
            return DuplicateAuditResult(
                duplicate_verdict="tombstone_match",
                duplicate_risk="high",
                matched_skill_ids=tuple(dict.fromkeys(matched_skill_ids)),
                matched_tombstone_ids=tuple(matched_tombstone_ids),
                reason=f"Purpose overlap with tombstoned move '{tomb_name}'.",
            )
        if _token_overlap_ratio(candidate.name, tomb_name) >= _NAME_OVERLAP_POSSIBLE:
            matched_tombstone_ids.append(tomb_id)
            if verdict == "none":
                verdict = "possible_duplicate"
            risk = "medium" if risk == "low" else risk
            reasons.append(f"Name similarity to tombstoned move '{tomb_name}'.")

    if verdict == "none" and not reasons:
        legacy_risk, legacy_skip = assess_duplicate_risk(
            candidate, skills=skills, tombstones=tombstones
        )
        if legacy_skip and legacy_risk == "high":
            verdict = "likely_duplicate"
            risk = "high"
            reasons.append("Legacy duplicate guard flagged high overlap.")
        elif legacy_risk == "medium":
            verdict = "possible_duplicate"
            risk = "medium"
            reasons.append("Partial overlap detected by legacy guard.")

    unique_skills = tuple(dict.fromkeys(matched_skill_ids))
    unique_tombstones = tuple(dict.fromkeys(matched_tombstone_ids))
    if verdict == "none":
        reason = "No duplicate or tombstone conflict detected."
    else:
        reason = " ".join(dict.fromkeys(reasons))

    return DuplicateAuditResult(
        duplicate_verdict=verdict,
        duplicate_risk=risk,
        matched_skill_ids=unique_skills,
        matched_tombstone_ids=unique_tombstones,
        reason=reason,
    )
