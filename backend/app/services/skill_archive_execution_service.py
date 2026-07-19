"""Governed skill archive execution — archive_duplicate_skill_candidate only (D-081)."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import UTC, datetime
from typing import Any

import kuzu

from app.audit.logger import AuditLogger
from app.db.kuzudb import (
    _kuzu_rel_exists,
    _ordered_pair,
    archive_skill_as_tombstone,
)
from app.services.dedupe_link_influence_service import load_readiness_for_influence
from app.services.skill_archive_proposal_service import (
    HARMFUL_STATUSES,
    PROTECTED_DOMAINS,
    _is_protected_skill,
    _load_skill,
    _pick_weaker_pair,
    _proposal_id,
    _usage_for_skill,
    build_skill_archive_proposals,
)
from app.services.skill_usage_service import aggregate_usage_for_skills

EXECUTABLE_PROPOSAL_TYPES = frozenset({"archive_duplicate_skill_candidate"})
GOVERNANCE_ACTOR = "librarian_archive_governance"
PROPOSAL_SOURCE_SERVICE = "skill_archive_proposal_service"
ARCHIVE_REMOVAL_PREFIX = "governed_duplicate_archive"

GovernanceDecision = str


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _deterministic_tombstone_id(proposal_id: str, candidate_skill_id: str) -> str:
    digest = hashlib.sha256(f"{proposal_id}:{candidate_skill_id}".encode()).hexdigest()[:16]
    return f"tomb_sap_{digest}"


def _embedding_hash(proposal_id: str, candidate_skill_id: str) -> str:
    return hashlib.sha256(f"embed:{proposal_id}:{candidate_skill_id}".encode()).hexdigest()


def find_proposal_by_id(
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection,
    agent_id: str,
    proposal_id: str,
) -> dict[str, Any] | None:
    payload = build_skill_archive_proposals(sqlite, kuzu_conn, agent_id)
    for proposal in payload.get("proposals") or []:
        if str(proposal.get("proposal_id")) == proposal_id:
            return proposal
    return _recover_proposal_by_id(sqlite, kuzu_conn, agent_id, proposal_id)


def _recover_proposal_by_id(
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection,
    agent_id: str,
    proposal_id: str,
) -> dict[str, Any] | None:
    """Recover a proposal shell by deterministic id when live regeneration no longer lists it."""
    readiness = load_readiness_for_influence(sqlite, kuzu_conn, agent_id)
    proposal_types = (
        "archive_duplicate_skill_candidate",
        "review_duplicate_skill_pair",
        "keep_both_due_to_distinct_usage",
        "blocked_due_to_pinned_or_mastered_skill",
        "blocked_due_to_low_confidence_evidence",
    )
    for item in readiness.get("items") or []:
        if str(item.get("link_type")) != "SKILL_DUPLICATES_SKILL":
            continue
        refs = item.get("candidate_refs") or []
        if len(refs) < 2:
            continue
        id_a = str(refs[0]["id"])
        id_b = str(refs[1]["id"])
        readiness_id = str(item.get("readiness_id") or "")
        row_a = _load_skill(sqlite, id_a)
        row_b = _load_skill(sqlite, id_b)
        name_a = str(row_a["name"]) if row_a is not None else str(refs[0].get("label") or id_a)
        name_b = str(row_b["name"]) if row_b is not None else str(refs[1].get("label") or id_b)
        for proposal_type in proposal_types:
            for candidate_id, retain_id, cand_name, ret_name in (
                (id_a, id_b, name_a, name_b),
                (id_b, id_a, name_b, name_a),
            ):
                if _proposal_id(proposal_type, candidate_id, retain_id, readiness_id) != proposal_id:
                    continue
                return {
                    "proposal_id": proposal_id,
                    "proposal_type": proposal_type,
                    "candidate_skill": {"id": candidate_id, "name": cand_name},
                    "retain_skill": {"id": retain_id, "name": ret_name},
                    "evidence": {
                        "dedupe_readiness_id": readiness_id,
                        "dedupe_link_type": "SKILL_DUPLICATES_SKILL",
                        "similarity_reasons": list(item.get("reasons") or []),
                        "usage_comparison": {},
                        "lifecycle_signals": {},
                    },
                }
    prior = _prior_archive_audit(sqlite, proposal_id)
    if prior is not None:
        return prior
    return None


def _prior_archive_audit(
    sqlite: sqlite3.Connection,
    proposal_id: str,
) -> dict[str, Any] | None:
    row = sqlite.execute(
        """
        SELECT details_json FROM audit_log
        WHERE action = 'skill_archive_execute'
          AND resource = ?
          AND outcome = 'success'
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
    if str(details.get("decision")) not in {"archive_skill", "skip_already_archived", "already_archived"}:
        return None
    candidate = details.get("candidate_skill") or {}
    retain = details.get("retain_skill") or {}
    if not candidate.get("id") or not retain.get("id"):
        return None
    return {
        "proposal_id": proposal_id,
        "proposal_type": str(details.get("proposal_type") or "archive_duplicate_skill_candidate"),
        "candidate_skill": {"id": str(candidate["id"]), "name": str(candidate.get("name") or candidate["id"])},
        "retain_skill": {"id": str(retain["id"]), "name": str(retain.get("name") or retain["id"])},
        "evidence": {
            "dedupe_readiness_id": "",
            "dedupe_link_type": "SKILL_DUPLICATES_SKILL",
            "similarity_reasons": [],
            "usage_comparison": {},
            "lifecycle_signals": {},
        },
    }


def is_proposal_executable(proposal_type: str) -> bool:
    return proposal_type in EXECUTABLE_PROPOSAL_TYPES


def _proposal_id_matches(proposal: dict[str, Any]) -> bool:
    candidate = proposal.get("candidate_skill") or {}
    retain = proposal.get("retain_skill") or {}
    evidence = proposal.get("evidence") or {}
    expected = _proposal_id(
        str(proposal.get("proposal_type") or ""),
        str(candidate.get("id") or ""),
        str(retain.get("id") or ""),
        str(evidence.get("dedupe_readiness_id") or ""),
    )
    return expected == str(proposal.get("proposal_id") or "")


def _readiness_item_by_id(
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection,
    agent_id: str,
    readiness_id: str,
) -> dict[str, Any] | None:
    payload = load_readiness_for_influence(sqlite, kuzu_conn, agent_id)
    for item in payload.get("items") or []:
        if str(item.get("readiness_id")) == readiness_id:
            return item
    return None


def _duplicate_evidence_exists(
    kuzu_conn: kuzu.Connection,
    *,
    candidate_id: str,
    retain_id: str,
) -> bool:
    from_id, to_id = _ordered_pair(candidate_id, retain_id)
    return _kuzu_rel_exists(
        kuzu_conn,
        rel_type="SKILL_DUPLICATES_SKILL",
        from_label="Skill",
        from_id=from_id,
        to_label="Skill",
        to_id=to_id,
    )


def _existing_tombstone_for_skill(
    kuzu_conn: kuzu.Connection,
    skill_id: str,
) -> str | None:
    result = kuzu_conn.execute(
        """
        MATCH (s:Skill {id: $skill_id})-[:SKILL_HAS_TOMBSTONE]->(st:SkillTombstone)
        RETURN st.id
        ORDER BY st.id ASC
        LIMIT 1
        """,
        {"skill_id": skill_id},
    )
    if result.has_next():
        return str(result.get_next()[0])
    return None


def _tombstone_exists(sqlite: sqlite3.Connection, tombstone_id: str) -> bool:
    row = sqlite.execute(
        "SELECT id FROM skill_tombstones WHERE id = ?",
        (tombstone_id,),
    ).fetchone()
    return row is not None


def evaluate_librarian_archive_governance(
    proposal: dict[str, Any],
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection,
    agent_id: str,
) -> tuple[GovernanceDecision, str]:
    """Deterministic Librarian gate before archive execution."""
    proposal_type = str(proposal.get("proposal_type") or "")
    if proposal_type not in EXECUTABLE_PROPOSAL_TYPES:
        return "unsupported_for_execution", "proposal_type_not_executable"

    if not _proposal_id_matches(proposal):
        return "blocked_missing_candidate", "proposal_id_mismatch"

    candidate = proposal.get("candidate_skill") or {}
    retain = proposal.get("retain_skill") or {}
    candidate_id = str(candidate.get("id") or "")
    retain_id = str(retain.get("id") or "")
    if not candidate_id or not retain_id:
        return "blocked_missing_candidate", "missing_skill_refs"
    if candidate_id == retain_id:
        return "blocked_no_clear_weaker_skill", "candidate_equals_retain"

    candidate_row = _load_skill(sqlite, candidate_id)
    retain_row = _load_skill(sqlite, retain_id)
    if candidate_row is None:
        return "blocked_missing_candidate", "candidate_skill_missing"
    if retain_row is None:
        return "blocked_missing_retain_skill", "retain_skill_missing"

    if str(candidate_row["status"]) == "archived":
        return "skip_already_archived", "candidate_already_archived"

    domain = str(candidate_row["domain"]).strip().lower()
    protected, _ = _is_protected_skill(candidate_row)
    if protected:
        if bool(candidate_row["pinned"]):
            return "blocked_pinned", "candidate_pinned"
        if str(candidate_row["status"]) == "mastered":
            return "blocked_mastered", "candidate_mastered"
        if domain in PROTECTED_DOMAINS:
            return "blocked_core_skill", "candidate_core_skill"

    if str(retain_row["status"]) in HARMFUL_STATUSES:
        return "blocked_missing_retain_skill", "retain_skill_harmful_status"

    if not _duplicate_evidence_exists(kuzu_conn, candidate_id=candidate_id, retain_id=retain_id):
        return "blocked_low_confidence", "missing_governed_duplicate_evidence"

    evidence = proposal.get("evidence") or {}
    readiness_id = str(evidence.get("dedupe_readiness_id") or "")
    readiness_item = _readiness_item_by_id(sqlite, kuzu_conn, agent_id, readiness_id)
    if readiness_item is None:
        return "blocked_low_confidence", "dedupe_readiness_missing"
    if str(readiness_item.get("readiness_label")) != "ready_for_proposal_influence":
        return "blocked_low_confidence", "readiness_not_permitted_for_archive"

    usage_rollups = aggregate_usage_for_skills(sqlite, [candidate_id, retain_id])
    usage_candidate = _usage_for_skill(sqlite, candidate_id, usage_rollups=usage_rollups)
    usage_retain = _usage_for_skill(sqlite, retain_id, usage_rollups=usage_rollups)
    weaker, retain_pick, _ = _pick_weaker_pair(
        candidate_row,
        retain_row,
        usage_candidate,
        usage_retain,
    )
    if weaker is None or retain_pick is None:
        return "blocked_no_clear_weaker_skill", "no_clear_weaker_skill"
    if str(weaker["id"]) != candidate_id or str(retain_pick["id"]) != retain_id:
        return "blocked_no_clear_weaker_skill", "proposal_weaker_skill_mismatch"

    return "archive_skill", "governance_approved_non_destructive_archive"


def _audit_archive_attempt(
    audit: AuditLogger,
    *,
    proposal: dict[str, Any],
    decision: GovernanceDecision,
    candidate_skill: dict[str, Any] | None,
    retain_skill: dict[str, Any] | None,
    tombstone_id: str | None,
    reason: str | None,
    created_at: str,
) -> int:
    details = {
        "proposal_id": proposal.get("proposal_id"),
        "proposal_type": proposal.get("proposal_type"),
        "decision": decision,
        "actor": GOVERNANCE_ACTOR,
        "candidate_skill": candidate_skill,
        "retain_skill": retain_skill,
        "tombstone_id": tombstone_id,
        "reason": reason,
        "created_at": created_at,
        "proposal_source": PROPOSAL_SOURCE_SERVICE,
    }
    if decision in {"archive_skill", "skip_already_archived", "already_archived"}:
        outcome = "success"
    elif decision == "unsupported_for_execution":
        outcome = "blocked"
    else:
        outcome = "blocked"
    return audit.log(
        actor=GOVERNANCE_ACTOR,
        action="skill_archive_execute",
        resource=f"proposal:{proposal.get('proposal_id')}",
        details=details,
        outcome=outcome,
    )


def _skill_ref(row: sqlite3.Row | None, *, fallback_id: str, fallback_name: str | None = None) -> dict[str, str]:
    if row is None:
        return {"type": "skill", "id": fallback_id, "name": fallback_name or fallback_id}
    return {"type": "skill", "id": str(row["id"]), "name": str(row["name"])}


def execute_skill_archive_proposal(
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection,
    audit: AuditLogger,
    agent_id: str,
    proposal_id: str,
) -> dict[str, Any]:
    """Execute one governed skill archive proposal — weaker duplicate archive only."""
    created_at = _utc_now()
    proposal = find_proposal_by_id(sqlite, kuzu_conn, agent_id, proposal_id)
    if proposal is None:
        stub = {
            "proposal_id": proposal_id,
            "proposal_type": "unknown",
            "candidate_skill": {"id": "", "name": ""},
            "retain_skill": {"id": "", "name": ""},
        }
        _audit_archive_attempt(
            audit,
            proposal=stub,
            decision="blocked_missing_candidate",
            candidate_skill=None,
            retain_skill=None,
            tombstone_id=None,
            reason="proposal_not_found",
            created_at=created_at,
        )
        return {
            "proposal_id": proposal_id,
            "proposal_type": "unknown",
            "decision": "blocked_missing_candidate",
            "actor": GOVERNANCE_ACTOR,
            "candidate_skill": None,
            "retain_skill": None,
            "tombstone_id": None,
            "reason": "proposal_not_found",
            "created_at": created_at,
        }

    proposal_type = str(proposal.get("proposal_type") or "")
    candidate = proposal.get("candidate_skill") or {}
    retain = proposal.get("retain_skill") or {}
    candidate_id = str(candidate.get("id") or "")
    retain_id = str(retain.get("id") or "")

    if not is_proposal_executable(proposal_type):
        _audit_archive_attempt(
            audit,
            proposal=proposal,
            decision="unsupported_for_execution",
            candidate_skill={"type": "skill", **candidate},
            retain_skill={"type": "skill", **retain},
            tombstone_id=None,
            reason="unsupported_proposal_type",
            created_at=created_at,
        )
        return {
            "proposal_id": proposal_id,
            "proposal_type": proposal_type,
            "decision": "unsupported_for_execution",
            "actor": GOVERNANCE_ACTOR,
            "candidate_skill": {"type": "skill", **candidate},
            "retain_skill": {"type": "skill", **retain},
            "tombstone_id": None,
            "reason": "unsupported_proposal_type",
            "created_at": created_at,
        }

    decision, gov_reason = evaluate_librarian_archive_governance(
        proposal, sqlite, kuzu_conn, agent_id
    )

    if decision in {"skip_already_archived", "already_archived"}:
        tombstone_id = _existing_tombstone_for_skill(kuzu_conn, candidate_id)
        if tombstone_id is None:
            tombstone_id = _deterministic_tombstone_id(proposal_id, candidate_id)
            if not _tombstone_exists(sqlite, tombstone_id):
                tombstone_id = None
        candidate_row = _load_skill(sqlite, candidate_id)
        retain_row = _load_skill(sqlite, retain_id)
        _audit_archive_attempt(
            audit,
            proposal=proposal,
            decision=decision,
            candidate_skill=_skill_ref(candidate_row, fallback_id=candidate_id, fallback_name=candidate.get("name")),
            retain_skill=_skill_ref(retain_row, fallback_id=retain_id, fallback_name=retain.get("name")),
            tombstone_id=tombstone_id,
            reason=gov_reason,
            created_at=created_at,
        )
        return {
            "proposal_id": proposal_id,
            "proposal_type": proposal_type,
            "decision": decision,
            "actor": GOVERNANCE_ACTOR,
            "candidate_skill": _skill_ref(candidate_row, fallback_id=candidate_id, fallback_name=candidate.get("name")),
            "retain_skill": _skill_ref(retain_row, fallback_id=retain_id, fallback_name=retain.get("name")),
            "tombstone_id": tombstone_id,
            "reason": gov_reason,
            "created_at": created_at,
        }

    if decision != "archive_skill":
        candidate_row = _load_skill(sqlite, candidate_id)
        retain_row = _load_skill(sqlite, retain_id)
        _audit_archive_attempt(
            audit,
            proposal=proposal,
            decision=decision,
            candidate_skill=_skill_ref(candidate_row, fallback_id=candidate_id, fallback_name=candidate.get("name")),
            retain_skill=_skill_ref(retain_row, fallback_id=retain_id, fallback_name=retain.get("name")),
            tombstone_id=None,
            reason=gov_reason,
            created_at=created_at,
        )
        return {
            "proposal_id": proposal_id,
            "proposal_type": proposal_type,
            "decision": decision,
            "actor": GOVERNANCE_ACTOR,
            "candidate_skill": _skill_ref(candidate_row, fallback_id=candidate_id, fallback_name=candidate.get("name")),
            "retain_skill": _skill_ref(retain_row, fallback_id=retain_id, fallback_name=retain.get("name")),
            "tombstone_id": None,
            "reason": gov_reason,
            "created_at": created_at,
        }

    tombstone_id = _deterministic_tombstone_id(proposal_id, candidate_id)
    removal_reason = f"{ARCHIVE_REMOVAL_PREFIX}:{proposal_id}"

    sqlite.execute("BEGIN IMMEDIATE")
    try:
        if _tombstone_exists(sqlite, tombstone_id):
            sqlite.execute(
                "UPDATE skills SET status = 'archived', updated_at = ? WHERE id = ?",
                (created_at, candidate_id),
            )
        else:
            tombstone_id = archive_skill_as_tombstone(
                sqlite,
                kuzu_conn,
                candidate_id,
                removal_reason=removal_reason,
                embedding_hash=_embedding_hash(proposal_id, candidate_id),
                tombstone_id=tombstone_id,
                archived_at=created_at,
            )
        sqlite.commit()
    except Exception:
        sqlite.rollback()
        raise

    candidate_row = _load_skill(sqlite, candidate_id)
    retain_after = _load_skill(sqlite, retain_id)

    _audit_archive_attempt(
        audit,
        proposal=proposal,
        decision="archive_skill",
        candidate_skill=_skill_ref(candidate_row, fallback_id=candidate_id, fallback_name=candidate.get("name")),
        retain_skill=_skill_ref(retain_after, fallback_id=retain_id, fallback_name=retain.get("name")),
        tombstone_id=tombstone_id,
        reason=gov_reason,
        created_at=created_at,
    )
    return {
        "proposal_id": proposal_id,
        "proposal_type": proposal_type,
        "decision": "archive_skill",
        "actor": GOVERNANCE_ACTOR,
        "candidate_skill": _skill_ref(candidate_row, fallback_id=candidate_id, fallback_name=candidate.get("name")),
        "retain_skill": _skill_ref(retain_after, fallback_id=retain_id, fallback_name=retain.get("name")),
        "tombstone_id": tombstone_id,
        "reason": gov_reason,
        "created_at": created_at,
    }


def latest_archive_status_for_proposal(
    sqlite: sqlite3.Connection,
    proposal_id: str,
) -> dict[str, Any] | None:
    """Read latest archive execution audit for UI inspection."""
    row = sqlite.execute(
        """
        SELECT details_json, created_at FROM audit_log
        WHERE action = 'skill_archive_execute'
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
    candidate = details.get("candidate_skill") or {}
    return {
        "last_decision": details.get("decision"),
        "archived_candidate_id": candidate.get("id"),
        "tombstone_id": details.get("tombstone_id"),
        "blocked_reason": details.get("reason"),
        "created_at": str(row["created_at"]),
    }
