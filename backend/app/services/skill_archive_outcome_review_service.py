"""Read-only archive outcome integrity review (D-082).

Derives deterministic reviews from archive execution audit evidence and current state.
Never mutates skills, tombstones, proposals, Kuzu, XP, unknowns, evolution, or avatar state.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from typing import Any

import kuzu

from app.schemas.moves import MoveSkill, MoveSkillUsage
from app.services.autonomous_move_selector_service import _score_candidate
from app.services.move_lifecycle_proposal_service import compute_move_lifecycle_proposal
from app.services.move_readiness_service import compute_move_readiness
from app.services.move_recommendation_service import EXCLUDED_STATUSES
from app.services.skill_archive_execution_service import (
    EXECUTABLE_PROPOSAL_TYPES,
    is_proposal_executable,
)
from app.services.skill_archive_proposal_service import (
    HARMFUL_STATUSES,
    _load_skill,
    build_skill_archive_proposals,
)
from app.services.skill_usage_service import aggregate_usage_for_skills

MAX_REVIEWS = 50
SUCCESS_DECISIONS = frozenset({"archive_skill", "skip_already_archived", "already_archived"})
ARCHIVE_XP_REASON_PREFIX = "skill_archive"


def _deterministic_review_id(
    proposal_id: str,
    candidate_skill_id: str,
    tombstone_id: str | None,
    audit_log_id: int,
) -> str:
    payload = f"{proposal_id}:{candidate_skill_id}:{tombstone_id or ''}:{audit_log_id}"
    digest = hashlib.sha256(payload.encode()).hexdigest()[:16]
    return f"saor_{digest}"


def _skill_fingerprint(row: sqlite3.Row) -> tuple[Any, ...]:
    return (
        str(row["id"]),
        str(row["name"]),
        str(row["procedure"]),
        str(row["trust_level"]),
        int(row["usage_count"]),
        int(row["success_count"]),
        int(row["failure_count"]),
        bool(row["pinned"]),
        str(row["status"]),
    )


def _retain_fingerprint(row: sqlite3.Row) -> tuple[Any, ...]:
    return (
        str(row["status"]),
        str(row["trust_level"]),
        int(row["usage_count"]),
        int(row["success_count"]),
        int(row["failure_count"]),
        str(row["procedure"]),
    )


def _move_skill_from_row(row: sqlite3.Row, *, usage_rollups: dict[str, dict[str, Any]]) -> MoveSkill:
    skill_id = str(row["id"])
    rollup = usage_rollups.get(skill_id) or {}
    usage = MoveSkillUsage(
        usage_count=int(rollup.get("usage_count") or row["usage_count"] or 0),
        helped_count=int(rollup.get("helped_count") or row["success_count"] or 0),
        hurt_count=int(rollup.get("hurt_count") or row["failure_count"] or 0),
        irrelevant_count=int(rollup.get("irrelevant_count") or 0),
        last_used_at=rollup.get("last_used_at"),
        last_task_id=rollup.get("last_task_id"),
    )
    readiness = compute_move_readiness(usage)
    lifecycle = compute_move_lifecycle_proposal(usage)
    return MoveSkill(
        id=skill_id,
        name=str(row["name"]),
        purpose=str(row["purpose"]),
        domain=str(row["domain"]),
        status=str(row["status"]),
        trust_level=str(row["trust_level"]),
        usage=usage,
        readiness_label=readiness.label,
        readiness_reason=readiness.reason,
        lifecycle_proposal=lifecycle.label,
        lifecycle_reason=lifecycle.reason,
    )


def _kuzu_available(kuzu_conn: kuzu.Connection | None) -> bool:
    if kuzu_conn is None:
        return False
    try:
        result = kuzu_conn.execute("RETURN 1")
        return result.has_next()
    except Exception:
        return False


def _kuzu_has_tombstone_link(
    kuzu_conn: kuzu.Connection,
    *,
    skill_id: str,
    tombstone_id: str,
) -> bool | None:
    try:
        result = kuzu_conn.execute(
            """
            MATCH (s:Skill {id: $skill_id})-[:SKILL_HAS_TOMBSTONE]->(st:SkillTombstone {id: $tombstone_id})
            RETURN st.id
            LIMIT 1
            """,
            {"skill_id": skill_id, "tombstone_id": tombstone_id},
        )
        return result.has_next()
    except Exception:
        return None


def _tombstones_for_candidate(sqlite: sqlite3.Connection, candidate_id: str) -> list[sqlite3.Row]:
    candidate_row = _load_skill(sqlite, candidate_id)
    if candidate_row is None:
        return []
    name = str(candidate_row["name"])
    purpose = str(candidate_row["purpose"])
    return list(
        sqlite.execute(
            """
            SELECT * FROM skill_tombstones
            WHERE old_skill_name = ? AND old_skill_purpose = ?
            ORDER BY id ASC
            """,
            (name, purpose),
        ).fetchall()
    )


def _load_successful_archive_audits(sqlite: sqlite3.Connection) -> list[sqlite3.Row]:
    rows = sqlite.execute(
        """
        SELECT id, details_json, created_at
        FROM audit_log
        WHERE action = 'skill_archive_execute'
          AND outcome = 'success'
        ORDER BY created_at ASC, id ASC
        """
    ).fetchall()
    audits: list[sqlite3.Row] = []
    seen_proposals: set[str] = set()
    for row in rows:
        try:
            details = json.loads(str(row["details_json"]))
        except json.JSONDecodeError:
            continue
        decision = str(details.get("decision") or "")
        if decision not in SUCCESS_DECISIONS:
            continue
        proposal_id = str(details.get("proposal_id") or "")
        if not proposal_id or proposal_id in seen_proposals:
            continue
        seen_proposals.add(proposal_id)
        audits.append(row)
        if len(audits) >= MAX_REVIEWS:
            break
    return audits


def _xp_events_for_archive(sqlite: sqlite3.Connection, *, proposal_id: str, candidate_id: str) -> int:
    row = sqlite.execute(
        """
        SELECT COUNT(*) AS n FROM xp_ledger
        WHERE reason LIKE ?
           OR reason LIKE ?
           OR related_skill_id = ?
        """,
        (
            f"%{ARCHIVE_XP_REASON_PREFIX}%",
            f"%{proposal_id}%",
            candidate_id,
        ),
    ).fetchone()
    return int(row["n"]) if row else 0


def _proposal_chain_reexecutable(
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection,
    agent_id: str,
    *,
    proposal_id: str,
    candidate_id: str,
    retain_id: str,
    readiness_id: str,
    last_decision: str,
) -> bool:
    if last_decision not in SUCCESS_DECISIONS:
        return False
    payload = build_skill_archive_proposals(sqlite, kuzu_conn, agent_id)
    for proposal in payload.get("proposals") or []:
        if str(proposal.get("proposal_type") or "") != "archive_duplicate_skill_candidate":
            continue
        if not is_proposal_executable(str(proposal.get("proposal_type") or "")):
            continue
        cand = proposal.get("candidate_skill") or {}
        ret = proposal.get("retain_skill") or {}
        evidence = proposal.get("evidence") or {}
        same_pair = str(cand.get("id")) == candidate_id and str(ret.get("id")) == retain_id
        same_readiness = str(evidence.get("dedupe_readiness_id") or "") == readiness_id
        if same_pair and (same_readiness or str(proposal.get("proposal_id")) == proposal_id):
            return True
    return False


def _review_one_execution(
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection,
    agent_id: str,
    *,
    audit_row: sqlite3.Row,
    proposal_lookup: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    audit_log_id = int(audit_row["id"])
    try:
        details = json.loads(str(audit_row["details_json"]))
    except json.JSONDecodeError:
        return {
            "review_id": _deterministic_review_id("unknown", "", None, audit_log_id),
            "proposal_id": "unknown",
            "execution_decision": "archive_skill",
            "status": "blocked",
            "candidate_skill": {"id": "", "name": "", "current_status": "missing"},
            "retain_skill": {"id": "", "name": "", "current_status": "missing"},
            "checks": {},
            "missing_signals": ["audit_details_json"],
            "inconsistencies": ["Archive audit details could not be parsed"],
            "evidence": {"audit_log_id": audit_log_id},
            "recommended_action": "Investigate archive audit record integrity.",
            "repair_execution_supported": False,
        }

    proposal_id = str(details.get("proposal_id") or "")
    decision = str(details.get("decision") or "archive_skill")
    candidate_ref = details.get("candidate_skill") or {}
    retain_ref = details.get("retain_skill") or {}
    candidate_id = str(candidate_ref.get("id") or "")
    retain_id = str(retain_ref.get("id") or "")
    tombstone_id = details.get("tombstone_id")
    tombstone_id_str = str(tombstone_id) if tombstone_id else None

    proposal = proposal_lookup.get(proposal_id) or {}
    evidence = proposal.get("evidence") or {}
    readiness_id = str(evidence.get("dedupe_readiness_id") or "")

    missing_signals: list[str] = []
    inconsistencies: list[str] = []
    checks: dict[str, bool] = {}

    candidate_row = _load_skill(sqlite, candidate_id) if candidate_id else None
    retain_row = _load_skill(sqlite, retain_id) if retain_id else None

    tombstone_rows: list[sqlite3.Row] = []
    audit_tombstone: sqlite3.Row | None = None
    if tombstone_id_str:
        audit_tombstone = sqlite.execute(
            "SELECT * FROM skill_tombstones WHERE id = ?",
            (tombstone_id_str,),
        ).fetchone()
    if candidate_id:
        tombstone_rows = _tombstones_for_candidate(sqlite, candidate_id)
    elif audit_tombstone is not None:
        tombstone_rows = [audit_tombstone]

    checks["candidate_row_preserved"] = candidate_row is not None
    if not checks["candidate_row_preserved"]:
        inconsistencies.append("Candidate skill row is missing")

    checks["candidate_archived"] = (
        candidate_row is not None and str(candidate_row["status"]) == "archived"
    )
    if candidate_row is not None and not checks["candidate_archived"]:
        inconsistencies.append(f"Candidate status is {candidate_row['status']}, expected archived")

    checks["candidate_fields_unchanged"] = False
    compare_tomb = audit_tombstone if audit_tombstone is not None else (tombstone_rows[0] if len(tombstone_rows) == 1 else None)
    if candidate_row is not None and compare_tomb is not None:
        name_ok = str(candidate_row["name"]) == str(compare_tomb["old_skill_name"])
        purpose_ok = str(candidate_row["purpose"]) == str(compare_tomb["old_skill_purpose"])
        checks["candidate_fields_unchanged"] = name_ok and purpose_ok
        if not name_ok:
            inconsistencies.append("Candidate name does not match tombstone old_skill_name")
        if not purpose_ok:
            inconsistencies.append(
                "Candidate purpose does not match tombstone old_skill_purpose"
            )
    elif candidate_row is not None and tombstone_id_str is None:
        checks["candidate_fields_unchanged"] = True

    if candidate_row is not None:
        if bool(candidate_row["pinned"]):
            inconsistencies.append("Archived candidate is still pinned")
        if str(candidate_row["status"]) == "mastered":
            inconsistencies.append("Archived candidate is mastered")

    checks["retain_skill_unchanged"] = False
    checks["retain_skill_not_boosted"] = False
    if retain_row is None:
        inconsistencies.append("Retain skill row is missing")
    else:
        harmful = str(retain_row["status"]) in HARMFUL_STATUSES
        archived_retain = str(retain_row["status"]) == "archived"
        checks["retain_skill_unchanged"] = not harmful and not archived_retain
        if harmful or archived_retain:
            inconsistencies.append(f"Retain skill status is {retain_row['status']}")

        usage_cmp = evidence.get("usage_comparison") or {}
        retain_usage_key = None
        for key, payload in usage_cmp.items():
            if isinstance(payload, dict) and str(payload.get("id")) == retain_id:
                retain_usage_key = payload
                break
        if retain_usage_key:
            current_usage = int(retain_row["usage_count"])
            baseline_usage = int(retain_usage_key.get("usage_count") or 0)
            checks["retain_skill_not_boosted"] = current_usage <= baseline_usage
            if current_usage > baseline_usage:
                inconsistencies.append("Retain skill usage_count increased after archive execution")
        else:
            checks["retain_skill_not_boosted"] = checks["retain_skill_unchanged"]

    checks["single_tombstone_exists"] = len(tombstone_rows) == 1
    if audit_tombstone is not None and tombstone_id_str:
        checks["single_tombstone_exists"] = (
            len(tombstone_rows) == 1 and str(audit_tombstone["id"]) == tombstone_id_str
        )
    if len(tombstone_rows) == 0:
        inconsistencies.append("No matching tombstone found")
    elif len(tombstone_rows) > 1:
        inconsistencies.append(f"Expected one tombstone, found {len(tombstone_rows)}")

    if tombstone_rows and candidate_id:
        reason = str(tombstone_rows[0]["removal_reason"])
        if proposal_id not in reason and "governed_duplicate_archive" not in reason:
            inconsistencies.append("Tombstone removal_reason does not reference archive execution")

    kuzu_ok = _kuzu_available(kuzu_conn)
    kuzu_link: bool | None = None
    if not kuzu_ok:
        missing_signals.append("kuzu_unavailable")
        checks["kuzu_tombstone_link_exists"] = False
    elif tombstone_id_str and candidate_id:
        kuzu_link = _kuzu_has_tombstone_link(
            kuzu_conn, skill_id=candidate_id, tombstone_id=tombstone_id_str
        )
        if kuzu_link is None:
            missing_signals.append("kuzu_query_failed")
            checks["kuzu_tombstone_link_exists"] = False
        else:
            checks["kuzu_tombstone_link_exists"] = kuzu_link
            if not kuzu_link:
                inconsistencies.append("SKILL_HAS_TOMBSTONE relationship missing in Kuzu")
    else:
        checks["kuzu_tombstone_link_exists"] = False
        if decision == "archive_skill":
            missing_signals.append("tombstone_id_for_kuzu_check")

    usage_rollups = aggregate_usage_for_skills(
        sqlite, [sid for sid in (candidate_id, retain_id) if sid]
    )
    checks["candidate_selector_ineligible"] = True
    if candidate_row is not None:
        move = _move_skill_from_row(candidate_row, usage_rollups=usage_rollups)
        if move.status.lower() not in EXCLUDED_STATUSES:
            scored = _score_candidate("archive outcome eligibility probe", "general", move)
            checks["candidate_selector_ineligible"] = scored is None
            if scored is not None:
                inconsistencies.append("Archived candidate remains selector-eligible")
        else:
            checks["candidate_selector_ineligible"] = True

    reexecutable = _proposal_chain_reexecutable(
        sqlite,
        kuzu_conn,
        agent_id,
        proposal_id=proposal_id,
        candidate_id=candidate_id,
        retain_id=retain_id,
        readiness_id=readiness_id,
        last_decision=decision,
    )
    checks["proposal_not_reexecutable"] = not reexecutable
    if reexecutable:
        inconsistencies.append("Executed archive chain still presented as executable")

    xp_hits = _xp_events_for_archive(sqlite, proposal_id=proposal_id, candidate_id=candidate_id)
    checks["xp_unchanged"] = xp_hits == 0
    if xp_hits > 0:
        inconsistencies.append("XP ledger events reference archive execution")

    if not candidate_id or not retain_id:
        status = "blocked"
        missing_signals.append("audit_skill_refs")
    elif not kuzu_ok and not inconsistencies:
        status = "limited"
    elif missing_signals and not inconsistencies:
        status = "watch"
    elif inconsistencies:
        status = "inconsistent"
    else:
        status = "verified"

    if decision == "archive_skill" and not checks.get("single_tombstone_exists"):
        status = "inconsistent"

    recommended = "No action required. Archive outcome is internally consistent."
    if status == "inconsistent":
        recommended = "Investigate archive outcome integrity."
    elif status == "watch":
        recommended = "Monitor archive outcome; non-critical signals are missing."
    elif status == "limited":
        recommended = "SQLite evidence consistent; Kuzu projection unavailable or limited."
    elif status == "blocked":
        recommended = "Critical archive evidence unavailable; outcome cannot be trusted."

    review_id = _deterministic_review_id(
        proposal_id, candidate_id, tombstone_id_str, audit_log_id
    )

    return {
        "review_id": review_id,
        "proposal_id": proposal_id,
        "execution_decision": decision,
        "status": status,
        "candidate_skill": {
            "id": candidate_id,
            "name": str(candidate_row["name"]) if candidate_row else str(candidate_ref.get("name") or ""),
            "current_status": str(candidate_row["status"]) if candidate_row else "missing",
        },
        "retain_skill": {
            "id": retain_id,
            "name": str(retain_row["name"]) if retain_row else str(retain_ref.get("name") or ""),
            "current_status": str(retain_row["status"]) if retain_row else "missing",
        },
        "checks": checks,
        "missing_signals": sorted(set(missing_signals)),
        "inconsistencies": inconsistencies,
        "evidence": {
            "tombstone_id": tombstone_id_str,
            "audit_log_id": audit_log_id,
            "dedupe_readiness_id": readiness_id or None,
            "kuzu_relationship_supported": True,
            "kuzu_available": kuzu_ok,
            "skill_archived_as_supported": False,
        },
        "recommended_action": recommended,
        "repair_execution_supported": False,
    }


def build_skill_archive_outcome_reviews(
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection,
    agent_id: str,
    *,
    proposal_id: str | None = None,
    status: str | None = None,
    candidate_skill_id: str | None = None,
) -> dict[str, Any]:
    """Derive bounded read-only archive outcome reviews from execution audit evidence."""
    audits = _load_successful_archive_audits(sqlite)
    proposal_payload = build_skill_archive_proposals(sqlite, kuzu_conn, agent_id)
    proposal_lookup = {
        str(p.get("proposal_id")): p for p in proposal_payload.get("proposals") or []
    }

    reviews: list[dict[str, Any]] = []
    for audit_row in audits:
        review = _review_one_execution(
            sqlite,
            kuzu_conn,
            agent_id,
            audit_row=audit_row,
            proposal_lookup=proposal_lookup,
        )
        if proposal_id and review["proposal_id"] != proposal_id:
            continue
        if status and review["status"] != status:
            continue
        if candidate_skill_id and review["candidate_skill"]["id"] != candidate_skill_id:
            continue
        reviews.append(review)

    overall = "healthy"
    if reviews:
        statuses = {str(r["status"]) for r in reviews}
        if "inconsistent" in statuses or "blocked" in statuses:
            overall = "inconsistent"
        elif "watch" in statuses or "limited" in statuses or "missing_signal" in statuses:
            overall = "watch"
        else:
            overall = "verified"

    missing_signals: list[str] = []
    if not audits:
        missing_signals.append("no_successful_archive_executions")
    missing_signals.append("skill_archived_as_unsupported")

    return {
        "overall_status": overall,
        "reviews": reviews[:MAX_REVIEWS],
        "missing_signals": sorted(set(missing_signals)),
        "bounds": {"max_reviews": MAX_REVIEWS},
        "inspection_note": (
            "Read-only Archive Outcome Review. SKILL_ARCHIVED_AS is unsupported by current schema. "
            "No repair, retry, or mutation triggered."
        ),
    }


def review_for_proposal(
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection,
    agent_id: str,
    proposal_id: str,
) -> dict[str, Any] | None:
    payload = build_skill_archive_outcome_reviews(
        sqlite, kuzu_conn, agent_id, proposal_id=proposal_id
    )
    reviews = payload.get("reviews") or []
    return reviews[0] if reviews else None


def build_archive_outcome_health_from_reviews(
    reviews_payload: dict[str, Any],
) -> dict[str, Any]:
    """Aggregate archive integrity metrics for Brain Health — read-only."""
    reviews = reviews_payload.get("reviews") or []

    def _metric(value: int | str, *, status: str = "healthy", reason: str | None = None) -> dict[str, Any]:
        return {"value": value, "status": status, "reason": reason}

    execution_count = len(reviews)
    verified = sum(1 for r in reviews if r.get("status") == "verified")
    inconsistent = sum(1 for r in reviews if r.get("status") == "inconsistent")
    missing_tombstone = sum(
        1 for r in reviews if not (r.get("checks") or {}).get("single_tombstone_exists")
    )
    duplicate_tombstone = sum(
        1
        for r in reviews
        if any("Expected one tombstone" in msg for msg in (r.get("inconsistencies") or []))
    )
    selector_leak = sum(
        1 for r in reviews if not (r.get("checks") or {}).get("candidate_selector_ineligible")
    )

    if inconsistent > 0 or selector_leak > 0:
        health_status = "watch"
    elif execution_count == 0:
        health_status = "healthy"
    elif verified == execution_count:
        health_status = "healthy"
    else:
        health_status = "watch"

    category_status = health_status
    if inconsistent > 0:
        category_status = "watch"

    return {
        "status": category_status,
        "archive_execution_count": _metric(execution_count),
        "verified_archive_outcome_count": _metric(verified),
        "inconsistent_archive_outcome_count": _metric(
            inconsistent,
            status="watch" if inconsistent > 0 else "healthy",
        ),
        "missing_archive_tombstone_count": _metric(
            missing_tombstone,
            status="watch" if missing_tombstone > 0 else "healthy",
        ),
        "duplicate_archive_tombstone_count": _metric(
            duplicate_tombstone,
            status="watch" if duplicate_tombstone > 0 else "healthy",
        ),
        "archived_skill_selector_leak_count": _metric(
            selector_leak,
            status="watch" if selector_leak > 0 else "healthy",
        ),
        "archive_outcome_health_status": _metric(health_status),
        "readiness_influence_note": (
            "Archive outcome integrity influences Brain Health visibility only. "
            "Duplicate bloat is not reduced until verified archive state."
        ),
    }


def is_archive_proposal_executable_after_execution(last_decision: str | None) -> bool:
    if last_decision in SUCCESS_DECISIONS:
        return False
    return True
