"""Dedupe Link Influence Readiness — read-only evaluation only (D-078).

Inspects existing governed duplicate evidence links (created by D-077) and
decides whether each link is mature, reliable, and safe enough to *later*
influence Brain Health scoring, skill selection, archive proposals, or unknown
handling. It NEVER executes that influence and mutates nothing.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from typing import Any

import kuzu

from app.services.brain_deduper_proposal_service import (
    HIGH_SIMILARITY,
    MEDIUM_SIMILARITY,
    MIN_WATCH_OVERLAP,
    _kuzu_query_rows,
    _skill_similarity,
)
from app.services.skillsmith_proposal_service import _normalize_name, _token_overlap_ratio

MAX_READINESS_ITEMS = 50
GOVERNANCE_LINK_SOURCE = "graph_deduper_governance"

ACTIVE_SKILL_STATUSES = frozenset(
    {"active", "probation", "mastered", "candidate", "proposed"}
)
HARMFUL_SKILL_STATUSES = frozenset({"rejected", "archived", "quarantined", "harmful"})
OPEN_UNKNOWN_STATUSES = frozenset({"queued", "researching", "failed"})
RESOLVED_UNKNOWN_STATUSES = frozenset({"resolved"})

# D-078 is read-only. These influences are permitted only in FUTURE directives.
INFLUENCE_BRAIN_HEALTH = "brain_health_scoring"
INFLUENCE_ARCHIVE_PROPOSAL = "archive_proposal_generation"
INFLUENCE_SKILL_SELECTION = "skill_selection"
INFLUENCE_UNKNOWN_HANDLING = "unknown_handling"

# Never allowed to happen now (or as a side effect of readiness).
FORBIDDEN_CURRENT_INFLUENCES = [
    "move_selection",
    "skill_status_mutation",
    "automatic_archive",
    "unknown_status_mutation",
]


def _confidence(similarity: dict[str, Any]) -> float:
    if similarity.get("exact_name") or similarity.get("normalized_name"):
        return 1.0
    scores = [
        float(value)
        for key, value in similarity.items()
        if key.endswith("_similarity") and value is not None
    ]
    return round(max(scores), 2) if scores else 0.0


def _latest_link_audit_id(sqlite: sqlite3.Connection, proposal_id: str | None) -> str | None:
    """Latest brain_dedupe_execute audit id for a link's proposal, if recorded."""
    if not proposal_id:
        return None
    row = sqlite.execute(
        """
        SELECT id FROM audit_log
        WHERE action = 'brain_dedupe_execute' AND resource = ?
        ORDER BY created_at DESC, id DESC
        LIMIT 1
        """,
        (f"proposal:{proposal_id}",),
    ).fetchone()
    return str(row["id"]) if row is not None else None


def _readiness_id(link_type: str, candidate_ids: list[str], audit_id: str | None) -> str:
    payload = {
        "link_type": link_type,
        "candidate_ids": sorted(candidate_ids),
        "audit_id": audit_id or "",
    }
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()[:16]
    return f"dlr_{digest}"


def _link_already_influenced(sqlite: sqlite3.Connection, proposal_id: str | None) -> bool:
    """Whether a future directive already recorded influence for this link.

    D-078 records no such audit, so this is currently always False; kept so the
    readiness label stays conservative once influence is actually enabled.
    """
    if not proposal_id:
        return False
    row = sqlite.execute(
        """
        SELECT 1 FROM audit_log
        WHERE action = 'dedupe_link_influence_applied' AND resource = ?
        LIMIT 1
        """,
        (f"proposal:{proposal_id}",),
    ).fetchone()
    return row is not None


def _load_skill(sqlite: sqlite3.Connection, skill_id: str) -> sqlite3.Row | None:
    return sqlite.execute("SELECT * FROM skills WHERE id = ?", (skill_id,)).fetchone()


def _load_unknown(sqlite: sqlite3.Connection, unknown_id: str) -> sqlite3.Row | None:
    return sqlite.execute(
        "SELECT id, description, status, research_result_id FROM unknowns WHERE id = ?",
        (unknown_id,),
    ).fetchone()


def _load_tombstone(sqlite: sqlite3.Connection, tombstone_id: str) -> sqlite3.Row | None:
    return sqlite.execute(
        "SELECT id, old_skill_name, old_skill_purpose, removal_reason FROM skill_tombstones WHERE id = ?",
        (tombstone_id,),
    ).fetchone()


def _skill_duplicate_readiness(
    sqlite: sqlite3.Connection,
    *,
    id_a: str,
    id_b: str,
    link_source: str | None,
    proposal_id: str | None,
    audit_id: str | None,
) -> dict[str, Any]:
    row_a = _load_skill(sqlite, id_a)
    row_b = _load_skill(sqlite, id_b)
    candidate_refs = [
        {
            "type": "skill",
            "id": id_a,
            "label": str(row_a["name"]) if row_a is not None else None,
        },
        {
            "type": "skill",
            "id": id_b,
            "label": str(row_b["name"]) if row_b is not None else None,
        },
    ]
    reasons: list[str] = ["Governed duplicate link exists"]
    blocking: list[str] = []
    forbidden = list(FORBIDDEN_CURRENT_INFLUENCES)

    if row_a is None or row_b is None:
        blocking.append("One or both duplicate-linked skills no longer exist")
        return _item(
            "SKILL_DUPLICATES_SKILL", candidate_refs, "blocked", 0.0, reasons, blocking, [], forbidden, audit_id
        )

    similarity, sim_reasons = _skill_similarity(row_a, row_b)
    confidence = _confidence(similarity)
    reasons.extend(sim_reasons)

    if link_source == GOVERNANCE_LINK_SOURCE:
        reasons.append("Duplicate link is governance-derived")
    elif link_source:
        reasons.append(f"Duplicate link is operator-forced ({link_source})")

    status_a = str(row_a["status"])
    status_b = str(row_b["status"])
    pinned = bool(row_a["pinned"]) or bool(row_b["pinned"])
    mastered = "mastered" in {status_a, status_b}
    harmful = bool({status_a, status_b} & HARMFUL_SKILL_STATUSES)
    both_active = status_a in ACTIVE_SKILL_STATUSES and status_b in ACTIVE_SKILL_STATUSES
    usage_ok = int(row_a["usage_count"]) > 0 and int(row_b["usage_count"]) > 0

    if both_active:
        reasons.append("Both skills remain active")

    if _link_already_influenced(sqlite, proposal_id):
        reasons.append("Link has already influenced prior decisions")
        blocking.append("Link already influenced; hold further influence pending review")
        return _item(
            "SKILL_DUPLICATES_SKILL", candidate_refs, "watch", confidence, reasons, blocking,
            [INFLUENCE_BRAIN_HEALTH], forbidden, audit_id,
        )

    if harmful:
        blocking.append(
            "One linked skill is rejected/archived; governance must reconcile conflicting evidence before influence"
        )
        return _item(
            "SKILL_DUPLICATES_SKILL", candidate_refs, "watch", confidence, reasons, blocking,
            [INFLUENCE_BRAIN_HEALTH], forbidden, audit_id,
        )

    if confidence < MEDIUM_SIMILARITY:
        blocking.append("Similarity evidence is below the influence threshold")
        label = "watch" if confidence >= MIN_WATCH_OVERLAP else "not_ready"
        allowed = [INFLUENCE_BRAIN_HEALTH] if label == "watch" else []
        return _item(
            "SKILL_DUPLICATES_SKILL", candidate_refs, label, confidence, reasons, blocking,
            allowed, forbidden, audit_id,
        )

    if pinned or mastered:
        blocking.append(
            "Pinned/mastered skill blocks automatic archive influence; future governance review only"
        )
        return _item(
            "SKILL_DUPLICATES_SKILL", candidate_refs, "ready_for_health_influence", confidence,
            reasons, blocking, [INFLUENCE_BRAIN_HEALTH], forbidden, audit_id,
        )

    if confidence >= HIGH_SIMILARITY and both_active and usage_ok:
        return _item(
            "SKILL_DUPLICATES_SKILL", candidate_refs, "ready_for_proposal_influence", confidence,
            reasons, blocking,
            [INFLUENCE_BRAIN_HEALTH, INFLUENCE_ARCHIVE_PROPOSAL, INFLUENCE_SKILL_SELECTION],
            forbidden, audit_id,
        )

    if confidence >= HIGH_SIMILARITY:
        if not usage_ok:
            reasons.append("Insufficient usage history for archive proposal influence")
        return _item(
            "SKILL_DUPLICATES_SKILL", candidate_refs, "ready_for_health_influence", confidence,
            reasons, blocking, [INFLUENCE_BRAIN_HEALTH], forbidden, audit_id,
        )

    # MEDIUM <= confidence < HIGH
    return _item(
        "SKILL_DUPLICATES_SKILL", candidate_refs, "watch", confidence, reasons, blocking,
        [INFLUENCE_BRAIN_HEALTH], forbidden, audit_id,
    )


def _unknown_duplicate_readiness(
    sqlite: sqlite3.Connection,
    *,
    id_a: str,
    id_b: str,
    link_source: str | None,
    proposal_id: str | None,
    audit_id: str | None,
) -> dict[str, Any]:
    row_a = _load_unknown(sqlite, id_a)
    row_b = _load_unknown(sqlite, id_b)
    candidate_refs = [
        {
            "type": "unknown",
            "id": id_a,
            "label": str(row_a["description"])[:80] if row_a is not None else None,
        },
        {
            "type": "unknown",
            "id": id_b,
            "label": str(row_b["description"])[:80] if row_b is not None else None,
        },
    ]
    reasons: list[str] = ["Governed duplicate link exists"]
    blocking: list[str] = []
    forbidden = list(FORBIDDEN_CURRENT_INFLUENCES)

    if row_a is None or row_b is None:
        blocking.append("One or both duplicate-linked unknowns no longer exist")
        return _item(
            "UNKNOWN_DUPLICATES_UNKNOWN", candidate_refs, "blocked", 0.0, reasons, blocking, [],
            forbidden, audit_id,
        )

    desc_a = str(row_a["description"])
    desc_b = str(row_b["description"])
    exact = desc_a == desc_b
    normalized = _normalize_name(desc_a) == _normalize_name(desc_b) and _normalize_name(desc_a) != ""
    overlap = round(_token_overlap_ratio(desc_a, desc_b), 2)
    confidence = 1.0 if (exact or normalized) else overlap
    if exact:
        reasons.append("Unknown descriptions match exactly")
    elif normalized:
        reasons.append("Normalized unknown descriptions match")
    elif overlap >= MIN_WATCH_OVERLAP:
        reasons.append("Unknown descriptions remain similar")

    if link_source == GOVERNANCE_LINK_SOURCE:
        reasons.append("Duplicate link is governance-derived")
    elif link_source:
        reasons.append(f"Duplicate link is operator-forced ({link_source})")

    status_a = str(row_a["status"])
    status_b = str(row_b["status"])
    research_a = row_a["research_result_id"]
    research_b = row_b["research_result_id"]
    statuses_conflict = status_a != status_b
    one_resolved_one_open = (
        {status_a, status_b} & RESOLVED_UNKNOWN_STATUSES
        and {status_a, status_b} & OPEN_UNKNOWN_STATUSES
    )
    research_differs = (
        research_a is not None
        and research_b is not None
        and str(research_a) != str(research_b)
    )

    if _link_already_influenced(sqlite, proposal_id):
        reasons.append("Link has already influenced prior decisions")
        blocking.append("Link already influenced; hold further influence pending review")
        return _item(
            "UNKNOWN_DUPLICATES_UNKNOWN", candidate_refs, "watch", confidence, reasons, blocking,
            [INFLUENCE_BRAIN_HEALTH], forbidden, audit_id,
        )

    if one_resolved_one_open:
        blocking.append("One unknown is resolved while the other is still open; research state unresolved")
        return _item(
            "UNKNOWN_DUPLICATES_UNKNOWN", candidate_refs, "watch", confidence, reasons, blocking,
            [INFLUENCE_BRAIN_HEALTH], forbidden, audit_id,
        )

    if statuses_conflict:
        blocking.append(f"Unknown statuses conflict ({status_a} vs {status_b})")
        return _item(
            "UNKNOWN_DUPLICATES_UNKNOWN", candidate_refs, "watch", confidence, reasons, blocking,
            [INFLUENCE_BRAIN_HEALTH], forbidden, audit_id,
        )

    if research_differs:
        blocking.append("Linked unknowns resolved to different research results")
        return _item(
            "UNKNOWN_DUPLICATES_UNKNOWN", candidate_refs, "watch", confidence, reasons, blocking,
            [INFLUENCE_BRAIN_HEALTH], forbidden, audit_id,
        )

    if confidence < MEDIUM_SIMILARITY:
        blocking.append("Description similarity is below the influence threshold")
        label = "watch" if confidence >= MIN_WATCH_OVERLAP else "not_ready"
        allowed = [INFLUENCE_BRAIN_HEALTH] if label == "watch" else []
        return _item(
            "UNKNOWN_DUPLICATES_UNKNOWN", candidate_refs, label, confidence, reasons, blocking,
            allowed, forbidden, audit_id,
        )

    return _item(
        "UNKNOWN_DUPLICATES_UNKNOWN", candidate_refs, "ready_for_health_influence", confidence,
        reasons, blocking, [INFLUENCE_BRAIN_HEALTH, INFLUENCE_UNKNOWN_HANDLING], forbidden, audit_id,
    )


def _tombstone_risk_readiness(
    sqlite: sqlite3.Connection,
    *,
    skill_id: str,
    tombstone_id: str,
    audit_id: str | None,
) -> dict[str, Any] | None:
    skill = _load_skill(sqlite, skill_id)
    tomb = _load_tombstone(sqlite, tombstone_id)
    # Only active skills carry resurrection risk; a tombstone on an archived skill
    # is normal lifecycle, not a readiness concern.
    if skill is not None and str(skill["status"]) not in ACTIVE_SKILL_STATUSES:
        return None

    candidate_refs = [
        {
            "type": "skill",
            "id": skill_id,
            "label": str(skill["name"]) if skill is not None else None,
        },
        {
            "type": "skill_tombstone",
            "id": tombstone_id,
            "label": str(tomb["old_skill_name"]) if tomb is not None else None,
        },
    ]
    reasons: list[str] = ["Governed tombstone resurrection-risk link exists"]
    blocking: list[str] = []
    forbidden = list(FORBIDDEN_CURRENT_INFLUENCES)

    if skill is None or tomb is None:
        blocking.append("Tombstone-risk link references a missing skill or tombstone")
        return _item(
            "SKILL_HAS_TOMBSTONE", candidate_refs, "blocked", 0.0, reasons, blocking, [],
            forbidden, audit_id,
        )

    skill_name = str(skill["name"])
    tomb_name = str(tomb["old_skill_name"])
    tomb_purpose = str(tomb["old_skill_purpose"])
    removal_reason = str(tomb["removal_reason"])
    name_exact = skill_name == tomb_name
    name_norm = _normalize_name(skill_name) == _normalize_name(tomb_name) and _normalize_name(skill_name) != ""
    purpose_overlap = round(_token_overlap_ratio(str(skill["purpose"]), tomb_purpose), 2)
    name_overlap = round(_token_overlap_ratio(skill_name, tomb_name), 2)
    confidence = 1.0 if (name_exact or name_norm) else round(max(purpose_overlap, name_overlap), 2)

    reasons.append(f"Active skill status: {skill['status']}")
    reasons.append(f"Tombstone reason: {removal_reason}")
    if name_exact:
        reasons.append("Active skill name matches archived tombstone")
    elif name_norm:
        reasons.append("Normalized active skill name matches tombstone")
    elif confidence >= MIN_WATCH_OVERLAP:
        reasons.append("Active skill resembles archived tombstone")

    helped = int(skill["success_count"]) > 0 or int(skill["usage_count"]) > 0
    if helped:
        reasons.append("Candidate skill has already helped tasks")

    pinned = bool(skill["pinned"])
    mastered = str(skill["status"]) == "mastered"

    if confidence < MIN_WATCH_OVERLAP:
        blocking.append("Tombstone similarity is below the watch threshold")
        return _item(
            "SKILL_HAS_TOMBSTONE", candidate_refs, "not_ready", confidence, reasons, blocking, [],
            forbidden, audit_id,
        )

    # Resurrection risk never green-lights automatic archive of a live skill.
    blocking.append(
        "Active skill resembles a deliberately archived skill; future governance archive/quarantine review recommended"
    )
    if pinned or mastered or helped:
        blocking.append("Pinned/mastered/proven skill blocks automatic archive influence")
    return _item(
        "SKILL_HAS_TOMBSTONE", candidate_refs, "watch", confidence, reasons, blocking,
        [INFLUENCE_BRAIN_HEALTH], forbidden, audit_id,
    )


def _item(
    link_type: str,
    candidate_refs: list[dict[str, Any]],
    label: str,
    confidence: float,
    reasons: list[str],
    blocking: list[str],
    allowed: list[str],
    forbidden: list[str],
    audit_id: str | None,
) -> dict[str, Any]:
    candidate_ids = [str(ref["id"]) for ref in candidate_refs]
    return {
        "readiness_id": _readiness_id(link_type, candidate_ids, audit_id),
        "link_type": link_type,
        "candidate_refs": candidate_refs,
        "readiness_label": label,
        "confidence": round(float(confidence), 2),
        "reasons": reasons,
        "blocking_reasons": blocking,
        "allowed_future_influences": allowed,
        "forbidden_current_influences": forbidden,
    }


def _cell(value: Any) -> str | None:
    return None if value is None else str(value)


def _overall_status(items: list[dict[str, Any]]) -> str:
    if not items:
        return "healthy"
    labels = {str(item["readiness_label"]) for item in items}
    if "blocked" in labels:
        return "blocked"
    if labels & {"not_ready", "watch"}:
        return "watch"
    if labels <= {"ready_for_health_influence", "ready_for_proposal_influence"}:
        return "ready"
    return "healthy"


def build_dedupe_link_influence_readiness(
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection,
    agent_id: str,
) -> dict[str, Any]:
    """Evaluate existing dedupe evidence links for future-influence readiness."""
    del agent_id  # reserved for future agent-scoped filters

    missing_signals: list[str] = ["embedding_similarity"]
    items: list[dict[str, Any]] = []

    if _kuzu_query_rows(kuzu_conn, "RETURN 1") is None:
        missing_signals.append("dedupe_links_scan")
        return {
            "overall_status": "healthy",
            "items": [],
            "missing_signals": sorted(set(missing_signals)),
            "bounds": {"max_items": MAX_READINESS_ITEMS},
        }

    skill_links = _kuzu_query_rows(
        kuzu_conn,
        f"""
        MATCH (a:Skill)-[r:SKILL_DUPLICATES_SKILL]->(b:Skill)
        RETURN a.id, b.id, r.proposal_id, r.link_source
        LIMIT {MAX_READINESS_ITEMS}
        """,
    ) or []
    for row in skill_links:
        proposal_id = _cell(row[2])
        items.append(
            _skill_duplicate_readiness(
                sqlite,
                id_a=str(row[0]),
                id_b=str(row[1]),
                link_source=_cell(row[3]),
                proposal_id=proposal_id,
                audit_id=_latest_link_audit_id(sqlite, proposal_id),
            )
        )

    unknown_links = _kuzu_query_rows(
        kuzu_conn,
        f"""
        MATCH (a:Unknown)-[r:UNKNOWN_DUPLICATES_UNKNOWN]->(b:Unknown)
        RETURN a.id, b.id, r.proposal_id, r.link_source
        LIMIT {MAX_READINESS_ITEMS}
        """,
    ) or []
    for row in unknown_links:
        proposal_id = _cell(row[2])
        items.append(
            _unknown_duplicate_readiness(
                sqlite,
                id_a=str(row[0]),
                id_b=str(row[1]),
                link_source=_cell(row[3]),
                proposal_id=proposal_id,
                audit_id=_latest_link_audit_id(sqlite, proposal_id),
            )
        )

    tombstone_links = _kuzu_query_rows(
        kuzu_conn,
        f"""
        MATCH (s:Skill)-[r:SKILL_HAS_TOMBSTONE]->(t:SkillTombstone)
        RETURN s.id, t.id
        LIMIT {MAX_READINESS_ITEMS}
        """,
    ) or []
    for row in tombstone_links:
        item = _tombstone_risk_readiness(
            sqlite,
            skill_id=str(row[0]),
            tombstone_id=str(row[1]),
            audit_id=None,
        )
        if item is not None:
            items.append(item)

    # Deterministic order + bounded output; readiness_id groups link pairs.
    seen: set[str] = set()
    unique: list[dict[str, Any]] = []
    for item in sorted(
        items,
        key=lambda i: (str(i["link_type"]), str(i["readiness_id"])),
    ):
        if item["readiness_id"] in seen:
            continue
        seen.add(item["readiness_id"])
        unique.append(item)
    unique = unique[:MAX_READINESS_ITEMS]

    return {
        "overall_status": _overall_status(unique),
        "items": unique,
        "missing_signals": sorted(set(missing_signals)),
        "bounds": {"max_items": MAX_READINESS_ITEMS},
    }
