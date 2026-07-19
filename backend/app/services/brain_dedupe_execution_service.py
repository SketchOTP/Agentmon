"""Brain Dedupe Execution — governed non-destructive duplicate linking only (D-077)."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from typing import Any

import kuzu

from app.audit.logger import AuditLogger
from app.db.kuzudb import (
    _kuzu_rel_exists,
    _ordered_pair,
    sync_skill_duplicates_skill_to_kuzu,
    sync_skill_has_tombstone_to_kuzu,
    sync_skill_to_kuzu,
    sync_skill_tombstone_to_kuzu,
    sync_unknown_duplicates_unknown_to_kuzu,
    sync_unknown_to_kuzu,
)
from app.services.brain_deduper_proposal_service import (
    MEDIUM_SIMILARITY,
    _proposal_id,
    _strongest_similarity_signal,
    build_brain_dedupe_proposals,
)

EXECUTABLE_PROPOSAL_TYPES = frozenset(
    {
        "duplicate_skills",
        "duplicate_unknowns",
        "duplicate_tombstone_resurrection_risk",
    }
)
GOVERNANCE_ACTOR = "graph_deduper_governance"
PROPOSAL_SOURCE_SERVICE = "brain_deduper_proposal_service"
MIN_EXECUTION_CONFIDENCE = MEDIUM_SIMILARITY
ACTIVE_SKILL_STATUSES = frozenset({"active", "probation", "mastered", "candidate", "proposed"})

GovernanceDecision = str  # execute_link | skip_existing_link | blocked_* | unsupported_for_execution


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def find_proposal_by_id(
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection,
    agent_id: str,
    proposal_id: str,
) -> dict[str, Any] | None:
    payload = build_brain_dedupe_proposals(sqlite, kuzu_conn, agent_id)
    for proposal in payload.get("proposals") or []:
        if str(proposal.get("proposal_id")) == proposal_id:
            return proposal
    return None


def is_proposal_executable(proposal_type: str) -> bool:
    return proposal_type in EXECUTABLE_PROPOSAL_TYPES


def _similarity_confidence(similarity: dict[str, Any]) -> float:
    if similarity.get("exact_name") or similarity.get("normalized_name"):
        return 1.0
    scores = [
        float(value)
        for key, value in similarity.items()
        if key.endswith("_similarity") and value is not None
    ]
    return max(scores) if scores else 0.0


def _proposal_id_matches(proposal: dict[str, Any]) -> bool:
    candidate_a = proposal.get("candidate_a") or {}
    candidate_b = proposal.get("candidate_b") or {}
    strongest = _strongest_similarity_signal(proposal.get("similarity") or {})
    expected = _proposal_id(
        str(proposal.get("proposal_type") or ""),
        str(candidate_a.get("id") or ""),
        str(candidate_b.get("id") or ""),
        strongest,
    )
    return expected == str(proposal.get("proposal_id") or "")


def _skill_exists_and_active(sqlite: sqlite3.Connection, skill_id: str) -> bool:
    row = sqlite.execute(
        "SELECT status FROM skills WHERE id = ?",
        (skill_id,),
    ).fetchone()
    if row is None:
        return False
    return str(row["status"]) in ACTIVE_SKILL_STATUSES


def _unknown_exists(sqlite: sqlite3.Connection, unknown_id: str) -> bool:
    row = sqlite.execute("SELECT id FROM unknowns WHERE id = ?", (unknown_id,)).fetchone()
    return row is not None


def _tombstone_exists(sqlite: sqlite3.Connection, tombstone_id: str) -> bool:
    row = sqlite.execute(
        "SELECT id FROM skill_tombstones WHERE id = ?",
        (tombstone_id,),
    ).fetchone()
    return row is not None


def _duplicate_link_exists(
    kuzu_conn: kuzu.Connection,
    proposal_type: str,
    candidate_a: dict[str, Any],
    candidate_b: dict[str, Any],
) -> bool:
    id_a = str(candidate_a.get("id") or "")
    id_b = str(candidate_b.get("id") or "")
    if proposal_type == "duplicate_skills":
        from_id, to_id = _ordered_pair(id_a, id_b)
        return _kuzu_rel_exists(
            kuzu_conn,
            rel_type="SKILL_DUPLICATES_SKILL",
            from_label="Skill",
            from_id=from_id,
            to_label="Skill",
            to_id=to_id,
        )
    if proposal_type == "duplicate_unknowns":
        from_id, to_id = _ordered_pair(id_a, id_b)
        return _kuzu_rel_exists(
            kuzu_conn,
            rel_type="UNKNOWN_DUPLICATES_UNKNOWN",
            from_label="Unknown",
            from_id=from_id,
            to_label="Unknown",
            to_id=to_id,
        )
    if proposal_type == "duplicate_tombstone_resurrection_risk":
        skill_id = id_a if str(candidate_a.get("type")) == "skill" else id_b
        tombstone_id = id_b if str(candidate_b.get("type")) == "skill_tombstone" else id_a
        return _kuzu_rel_exists(
            kuzu_conn,
            rel_type="SKILL_HAS_TOMBSTONE",
            from_label="Skill",
            from_id=skill_id,
            to_label="SkillTombstone",
            to_id=tombstone_id,
        )
    return False


def evaluate_graph_deduper_governance(
    proposal: dict[str, Any],
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection,
) -> tuple[GovernanceDecision, str]:
    """Deterministic Graph Deduper gate before duplicate link execution."""
    proposal_type = str(proposal.get("proposal_type") or "")
    if proposal_type not in EXECUTABLE_PROPOSAL_TYPES:
        return "unsupported_for_execution", "proposal_type_not_executable"

    if not _proposal_id_matches(proposal):
        return "blocked_missing_candidate", "proposal_id_mismatch"

    candidate_a = proposal.get("candidate_a") or {}
    candidate_b = proposal.get("candidate_b") or {}
    id_a = str(candidate_a.get("id") or "")
    id_b = str(candidate_b.get("id") or "")
    if not id_a or not id_b:
        return "blocked_missing_candidate", "missing_candidate_refs"

    similarity = proposal.get("similarity") or {}
    confidence = _similarity_confidence(similarity)
    if confidence < MIN_EXECUTION_CONFIDENCE:
        return "blocked_low_confidence", "similarity_below_execution_threshold"

    if proposal_type == "duplicate_skills":
        if str(candidate_a.get("type")) != "skill" or str(candidate_b.get("type")) != "skill":
            return "blocked_missing_candidate", "invalid_skill_candidate_types"
        if not _skill_exists_and_active(sqlite, id_a) or not _skill_exists_and_active(sqlite, id_b):
            return "blocked_missing_candidate", "skill_candidate_missing_or_inactive"

    elif proposal_type == "duplicate_unknowns":
        if str(candidate_a.get("type")) != "unknown" or str(candidate_b.get("type")) != "unknown":
            return "blocked_missing_candidate", "invalid_unknown_candidate_types"
        if not _unknown_exists(sqlite, id_a) or not _unknown_exists(sqlite, id_b):
            return "blocked_missing_candidate", "unknown_candidate_missing"

    elif proposal_type == "duplicate_tombstone_resurrection_risk":
        skill_ref, tomb_ref = (
            (candidate_a, candidate_b)
            if str(candidate_a.get("type")) == "skill"
            else (candidate_b, candidate_a)
        )
        skill_id = str(skill_ref.get("id") or "")
        tombstone_id = str(tomb_ref.get("id") or "")
        if not _skill_exists_and_active(sqlite, skill_id):
            return "blocked_missing_candidate", "skill_candidate_missing_or_inactive"
        if not _tombstone_exists(sqlite, tombstone_id):
            return "blocked_missing_candidate", "tombstone_candidate_missing"

    if _duplicate_link_exists(kuzu_conn, proposal_type, candidate_a, candidate_b):
        return "skip_existing_link", "duplicate_relationship_already_linked"

    return "execute_link", "governance_approved_non_destructive_duplicate_link"


def _ensure_kuzu_nodes_for_link(
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection,
    proposal_type: str,
    candidate_a: dict[str, Any],
    candidate_b: dict[str, Any],
) -> None:
    if proposal_type == "duplicate_skills":
        for skill_id in (str(candidate_a["id"]), str(candidate_b["id"])):
            row = sqlite.execute("SELECT * FROM skills WHERE id = ?", (skill_id,)).fetchone()
            if row is not None:
                sync_skill_to_kuzu(kuzu_conn, row)
    elif proposal_type == "duplicate_unknowns":
        for unknown_id in (str(candidate_a["id"]), str(candidate_b["id"])):
            row = sqlite.execute("SELECT * FROM unknowns WHERE id = ?", (unknown_id,)).fetchone()
            if row is not None:
                sync_unknown_to_kuzu(kuzu_conn, row)
    elif proposal_type == "duplicate_tombstone_resurrection_risk":
        skill_ref, tomb_ref = (
            (candidate_a, candidate_b)
            if str(candidate_a.get("type")) == "skill"
            else (candidate_b, candidate_a)
        )
        skill_row = sqlite.execute(
            "SELECT * FROM skills WHERE id = ?",
            (str(skill_ref["id"]),),
        ).fetchone()
        tomb_row = sqlite.execute(
            "SELECT * FROM skill_tombstones WHERE id = ?",
            (str(tomb_ref["id"]),),
        ).fetchone()
        if skill_row is not None:
            sync_skill_to_kuzu(kuzu_conn, skill_row)
        if tomb_row is not None:
            sync_skill_tombstone_to_kuzu(kuzu_conn, tomb_row)


def _execute_duplicate_link(
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection,
    *,
    proposal: dict[str, Any],
    linked_at: str,
) -> tuple[list[dict[str, str]], bool]:
    proposal_type = str(proposal["proposal_type"])
    proposal_id = str(proposal["proposal_id"])
    candidate_a = proposal["candidate_a"]
    candidate_b = proposal["candidate_b"]
    _ensure_kuzu_nodes_for_link(sqlite, kuzu_conn, proposal_type, candidate_a, candidate_b)

    warning = False
    if proposal_type == "duplicate_skills":
        created = sync_skill_duplicates_skill_to_kuzu(
            kuzu_conn,
            skill_id_a=str(candidate_a["id"]),
            skill_id_b=str(candidate_b["id"]),
            linked_at=linked_at,
            proposal_id=proposal_id,
        )
    elif proposal_type == "duplicate_unknowns":
        created = sync_unknown_duplicates_unknown_to_kuzu(
            kuzu_conn,
            unknown_id_a=str(candidate_a["id"]),
            unknown_id_b=str(candidate_b["id"]),
            linked_at=linked_at,
            proposal_id=proposal_id,
        )
    else:
        skill_ref, tomb_ref = (
            (candidate_a, candidate_b)
            if str(candidate_a.get("type")) == "skill"
            else (candidate_b, candidate_a)
        )
        skill_id = str(skill_ref["id"])
        tombstone_id = str(tomb_ref["id"])
        existed = _duplicate_link_exists(kuzu_conn, proposal_type, candidate_a, candidate_b)
        sync_skill_has_tombstone_to_kuzu(
            kuzu_conn,
            skill_id=skill_id,
            tombstone_id=tombstone_id,
            linked_at=linked_at,
        )
        created = not existed
        warning = True

    if not created:
        return [], warning

    return [
        {"type": str(candidate_a["type"]), "id": str(candidate_a["id"])},
        {"type": str(candidate_b["type"]), "id": str(candidate_b["id"])},
    ], warning


def _audit_link_attempt(
    audit: AuditLogger,
    *,
    proposal: dict[str, Any],
    decision: GovernanceDecision,
    candidate_refs: list[dict[str, str]],
    linked_refs: list[dict[str, str]],
    skipped_refs: list[dict[str, str]],
    blocked_refs: list[dict[str, str]],
    reason: str | None,
    warning: bool,
    created_at: str,
) -> int:
    details = {
        "proposal_id": proposal.get("proposal_id"),
        "proposal_type": proposal.get("proposal_type"),
        "decision": decision,
        "actor": GOVERNANCE_ACTOR,
        "candidate_refs": candidate_refs,
        "linked_refs": linked_refs,
        "skipped_refs": skipped_refs,
        "blocked_refs": blocked_refs,
        "reason": reason,
        "warning": warning,
        "created_at": created_at,
        "proposal_source": PROPOSAL_SOURCE_SERVICE,
    }
    outcome = "success" if decision in {"execute_link", "skip_existing_link"} else "blocked"
    if decision == "unsupported_for_execution":
        outcome = "blocked"
    return audit.log(
        actor=GOVERNANCE_ACTOR,
        action="brain_dedupe_execute",
        resource=f"proposal:{proposal.get('proposal_id')}",
        details=details,
        outcome=outcome,
    )


def execute_brain_dedupe_proposal(
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection,
    audit: AuditLogger,
    agent_id: str,
    proposal_id: str,
) -> dict[str, Any]:
    """Execute one governed Brain dedupe proposal — non-destructive link only."""
    created_at = _utc_now()
    proposal = find_proposal_by_id(sqlite, kuzu_conn, agent_id, proposal_id)
    if proposal is None:
        stub = {
            "proposal_id": proposal_id,
            "proposal_type": "unknown",
            "candidate_a": {"type": "unknown", "id": ""},
            "candidate_b": {"type": "unknown", "id": ""},
        }
        _audit_link_attempt(
            audit,
            proposal=stub,
            decision="blocked_missing_candidate",
            candidate_refs=[],
            linked_refs=[],
            skipped_refs=[],
            blocked_refs=[],
            reason="proposal_not_found",
            warning=False,
            created_at=created_at,
        )
        return {
            "proposal_id": proposal_id,
            "proposal_type": "unknown",
            "decision": "blocked_missing_candidate",
            "actor": GOVERNANCE_ACTOR,
            "candidate_refs": [],
            "linked_refs": [],
            "skipped_refs": [],
            "blocked_refs": [],
            "reason": "proposal_not_found",
            "warning": False,
            "created_at": created_at,
        }

    proposal_type = str(proposal.get("proposal_type") or "")
    candidate_refs = [
        {"type": str(proposal["candidate_a"]["type"]), "id": str(proposal["candidate_a"]["id"])},
        {"type": str(proposal["candidate_b"]["type"]), "id": str(proposal["candidate_b"]["id"])},
    ]

    if not is_proposal_executable(proposal_type):
        _audit_link_attempt(
            audit,
            proposal=proposal,
            decision="unsupported_for_execution",
            candidate_refs=candidate_refs,
            linked_refs=[],
            skipped_refs=[],
            blocked_refs=[],
            reason="unsupported_proposal_type",
            warning=False,
            created_at=created_at,
        )
        return {
            "proposal_id": proposal_id,
            "proposal_type": proposal_type,
            "decision": "unsupported_for_execution",
            "actor": GOVERNANCE_ACTOR,
            "candidate_refs": candidate_refs,
            "linked_refs": [],
            "skipped_refs": [],
            "blocked_refs": [],
            "reason": "unsupported_proposal_type",
            "warning": False,
            "created_at": created_at,
        }

    decision, gov_reason = evaluate_graph_deduper_governance(proposal, sqlite, kuzu_conn)

    if decision != "execute_link":
        _audit_link_attempt(
            audit,
            proposal=proposal,
            decision=decision,
            candidate_refs=candidate_refs,
            linked_refs=[],
            skipped_refs=candidate_refs if decision == "skip_existing_link" else [],
            blocked_refs=candidate_refs
            if decision in {"blocked_low_confidence", "blocked_missing_candidate"}
            else [],
            reason=gov_reason,
            warning=proposal_type == "duplicate_tombstone_resurrection_risk"
            and decision == "skip_existing_link",
            created_at=created_at,
        )
        return {
            "proposal_id": proposal_id,
            "proposal_type": proposal_type,
            "decision": decision,
            "actor": GOVERNANCE_ACTOR,
            "candidate_refs": candidate_refs,
            "linked_refs": [],
            "skipped_refs": candidate_refs if decision == "skip_existing_link" else [],
            "blocked_refs": candidate_refs
            if decision in {"blocked_low_confidence", "blocked_missing_candidate"}
            else [],
            "reason": gov_reason,
            "warning": proposal_type == "duplicate_tombstone_resurrection_risk"
            and decision == "skip_existing_link",
            "created_at": created_at,
        }

    linked_refs, warning = _execute_duplicate_link(
        sqlite,
        kuzu_conn,
        proposal=proposal,
        linked_at=created_at,
    )
    if not linked_refs:
        decision = "skip_existing_link"
        reason = "duplicate_relationship_already_linked"
    else:
        decision = "execute_link"
        reason = gov_reason

    _audit_link_attempt(
        audit,
        proposal=proposal,
        decision=decision,
        candidate_refs=candidate_refs,
        linked_refs=linked_refs,
        skipped_refs=candidate_refs if decision == "skip_existing_link" else [],
        blocked_refs=[],
        reason=reason,
        warning=warning,
        created_at=created_at,
    )
    return {
        "proposal_id": proposal_id,
        "proposal_type": proposal_type,
        "decision": decision,
        "actor": GOVERNANCE_ACTOR,
        "candidate_refs": candidate_refs,
        "linked_refs": linked_refs,
        "skipped_refs": candidate_refs if decision == "skip_existing_link" else [],
        "blocked_refs": [],
        "reason": reason,
        "warning": warning,
        "created_at": created_at,
    }


def latest_dedupe_status_for_proposal(
    sqlite: sqlite3.Connection,
    proposal_id: str,
) -> dict[str, Any] | None:
    """Read latest dedupe execution audit for UI inspection."""
    row = sqlite.execute(
        """
        SELECT details_json, created_at FROM audit_log
        WHERE action = 'brain_dedupe_execute'
          AND resource = ?
        ORDER BY created_at DESC, id DESC
        LIMIT 1
        """,
        (f"proposal:{proposal_id}",),
    ).fetchone()
    if row is None:
        return None
    try:
        details = json.loads(str(row["details_json"]))
    except json.JSONDecodeError:
        return None
    return {
        "last_decision": details.get("decision"),
        "linked_refs_count": len(details.get("linked_refs") or []),
        "blocked_reason": details.get("reason"),
        "created_at": str(row["created_at"]),
    }
