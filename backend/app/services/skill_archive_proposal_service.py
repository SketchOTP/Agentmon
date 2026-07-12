"""Proposal-only skill archive recommendations from duplicate evidence (D-080).

Derives future Librarian review proposals from governed dedupe links and readiness.
Never archives, quarantines, tombstones, or mutates skills.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from typing import Any

import kuzu

from app.schemas.moves import MoveSkillUsage
from app.services.move_lifecycle_proposal_service import compute_move_lifecycle_proposal
from app.services.move_readiness_service import compute_move_readiness
from app.services.skill_usage_service import aggregate_usage_for_skills

MAX_PROPOSALS = 20
WEAKER_SCORE_MARGIN = 5.0
DISTINCT_USAGE_MIN_COUNT = 3
DISTINCT_USAGE_MIN_HELPED = 2

HARMFUL_STATUSES = frozenset({"rejected", "archived", "quarantined", "harmful"})
PROTECTED_DOMAINS = frozenset({"system", "core", "safety"})

RECOMMENDED_ARCHIVE = (
    "Future Librarian review may archive the weaker duplicate skill while retaining "
    "the stronger skill."
)
RECOMMENDED_REVIEW_PAIR = (
    "Review duplicate skill pair through governed Librarian lifecycle review; "
    "no archive execution in this layer."
)
RECOMMENDED_KEEP_BOTH = (
    "Both duplicate skills show distinct valuable usage; retain both pending "
    "governed Librarian review."
)
RECOMMENDED_TOMBSTONE_REVIEW = (
    "Recommended governance review of tombstone resurrection risk; "
    "no archive or lifecycle mutation in this layer."
)
RECOMMENDED_BLOCKED_PINNED = (
    "Pinned, mastered, or protected skill blocks archive proposal influence; "
    "future governance review only."
)
RECOMMENDED_BLOCKED_CONFIDENCE = (
    "Duplicate evidence is not mature enough for archive proposal influence; "
    "readiness review only."
)

ProposalDict = dict[str, Any]


def _proposal_id(
    proposal_type: str,
    candidate_skill_id: str,
    retain_skill_id: str,
    dedupe_readiness_id: str,
) -> str:
    payload = {
        "proposal_type": proposal_type,
        "candidate_skill_id": candidate_skill_id,
        "retain_skill_id": retain_skill_id,
        "dedupe_readiness_id": dedupe_readiness_id,
    }
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()[:16]
    return f"sap_{digest}"


def _skill_ref(skill_id: str, name: str) -> dict[str, str]:
    return {"id": skill_id, "name": name}


def _load_skill(sqlite: sqlite3.Connection, skill_id: str) -> sqlite3.Row | None:
    return sqlite.execute("SELECT * FROM skills WHERE id = ?", (skill_id,)).fetchone()


def _is_protected_skill(row: sqlite3.Row) -> tuple[bool, list[str]]:
    blockers: list[str] = []
    if bool(row["pinned"]):
        blockers.append("Skill is pinned")
    if str(row["status"]) == "mastered":
        blockers.append("Skill is mastered")
    domain = str(row["domain"]).strip().lower()
    if domain in PROTECTED_DOMAINS:
        blockers.append(f"Skill domain '{domain}' is protected")
    return bool(blockers), blockers


def _usage_for_skill(
    sqlite: sqlite3.Connection,
    skill_id: str,
    *,
    usage_rollups: dict[str, dict[str, Any]],
) -> MoveSkillUsage:
    rollup = usage_rollups.get(skill_id) or {}
    return MoveSkillUsage(
        usage_count=int(rollup.get("usage_count") or 0),
        helped_count=int(rollup.get("helped_count") or 0),
        hurt_count=int(rollup.get("hurt_count") or 0),
        irrelevant_count=int(rollup.get("irrelevant_count") or 0),
        last_used_at=rollup.get("last_used_at"),
        last_task_id=rollup.get("last_task_id"),
    )


def _value_score(row: sqlite3.Row, usage: MoveSkillUsage) -> float:
    status = str(row["status"])
    score = 0.0
    if status == "mastered":
        score += 100.0
    elif status in ("active", "probation"):
        score += 25.0
    elif status == "candidate":
        score += 10.0
    if bool(row["pinned"]):
        score += 200.0
    if status in HARMFUL_STATUSES:
        score -= 80.0

    usage_count = max(int(row["usage_count"]), usage.usage_count)
    helped = max(int(row["success_count"]), usage.helped_count)
    hurt = max(int(row["failure_count"]), usage.hurt_count)
    irrelevant = usage.irrelevant_count

    score += helped * 4.0
    score += usage_count * 1.5
    score += float(row["success_rate"] or 0) * 20.0
    score -= hurt * 5.0
    score -= irrelevant * 2.0

    readiness = compute_move_readiness(usage)
    if readiness.label == "dormant":
        score -= 30.0
    elif readiness.label == "harmful":
        score -= 50.0
    elif readiness.label == "reliable":
        score += 15.0
    elif readiness.label == "needs_review":
        score -= 10.0

    lifecycle = compute_move_lifecycle_proposal(usage)
    if lifecycle.label == "candidate_for_archive":
        score -= 20.0
    elif lifecycle.label == "candidate_for_quarantine":
        score -= 40.0

    return round(score, 2)


def _usage_comparison(
    row_a: sqlite3.Row,
    row_b: sqlite3.Row,
    usage_a: MoveSkillUsage,
    usage_b: MoveSkillUsage,
    *,
    score_a: float,
    score_b: float,
) -> dict[str, Any]:
    return {
        "skill_a": {
            "id": str(row_a["id"]),
            "usage_count": usage_a.usage_count,
            "helped_count": usage_a.helped_count,
            "hurt_count": usage_a.hurt_count,
            "irrelevant_count": usage_a.irrelevant_count,
            "value_score": score_a,
        },
        "skill_b": {
            "id": str(row_b["id"]),
            "usage_count": usage_b.usage_count,
            "helped_count": usage_b.helped_count,
            "hurt_count": usage_b.hurt_count,
            "irrelevant_count": usage_b.irrelevant_count,
            "value_score": score_b,
        },
    }


def _lifecycle_signals(row: sqlite3.Row, usage: MoveSkillUsage) -> dict[str, str]:
    readiness = compute_move_readiness(usage)
    lifecycle = compute_move_lifecycle_proposal(usage)
    return {
        "status": str(row["status"]),
        "pinned": str(bool(row["pinned"])),
        "readiness_label": readiness.label,
        "readiness_reason": readiness.reason,
        "lifecycle_proposal": lifecycle.label,
        "lifecycle_reason": lifecycle.reason,
    }


def _pick_weaker_pair(
    row_a: sqlite3.Row,
    row_b: sqlite3.Row,
    usage_a: MoveSkillUsage,
    usage_b: MoveSkillUsage,
) -> tuple[sqlite3.Row | None, sqlite3.Row | None, list[str]]:
    score_a = _value_score(row_a, usage_a)
    score_b = _value_score(row_b, usage_b)
    reasons: list[str] = []

    if abs(score_a - score_b) < WEAKER_SCORE_MARGIN:
        return None, None, ["No clear weaker skill by usage and lifecycle signals"]

    if score_a < score_b:
        weaker, retain = row_a, row_b
        reasons.append(f"Candidate value score {score_a} is lower than retain score {score_b}")
    else:
        weaker, retain = row_b, row_a
        reasons.append(f"Candidate value score {score_b} is lower than retain score {score_a}")

    if str(weaker["status"]) in HARMFUL_STATUSES:
        reasons.append(f"Candidate skill status is {weaker['status']}")
    if usage_a.hurt_count > usage_b.hurt_count and weaker["id"] == row_a["id"]:
        reasons.append("Candidate has higher hurt usage")
    if usage_b.hurt_count > usage_a.hurt_count and weaker["id"] == row_b["id"]:
        reasons.append("Candidate has higher hurt usage")
    if compute_move_readiness(usage_a if weaker["id"] == row_a["id"] else usage_b).label == "dormant":
        reasons.append("Candidate shows dormant readiness")
    return weaker, retain, reasons


def _distinct_usage_both_valuable(usage_a: MoveSkillUsage, usage_b: MoveSkillUsage) -> bool:
    return (
        usage_a.usage_count >= DISTINCT_USAGE_MIN_COUNT
        and usage_b.usage_count >= DISTINCT_USAGE_MIN_COUNT
        and usage_a.helped_count >= DISTINCT_USAGE_MIN_HELPED
        and usage_b.helped_count >= DISTINCT_USAGE_MIN_HELPED
    )


def _make_proposal(
    *,
    proposal_type: str,
    severity: str,
    candidate: dict[str, str],
    retain: dict[str, str],
    reasons: list[str],
    blocking_reasons: list[str],
    evidence: dict[str, Any],
    recommended_action: str,
) -> ProposalDict:
    readiness_id = str(evidence["dedupe_readiness_id"])
    return {
        "proposal_id": _proposal_id(
            proposal_type,
            candidate["id"],
            retain["id"],
            readiness_id,
        ),
        "proposal_type": proposal_type,
        "status": "proposed",
        "severity": severity,
        "candidate_skill": candidate,
        "retain_skill": retain,
        "reasons": reasons,
        "blocking_reasons": blocking_reasons,
        "evidence": evidence,
        "recommended_action": recommended_action,
        "execution_supported": proposal_type == "archive_duplicate_skill_candidate",
    }


def _evidence_from_readiness(item: dict[str, Any], **extra: Any) -> dict[str, Any]:
    return {
        "dedupe_readiness_id": item["readiness_id"],
        "dedupe_link_type": item["link_type"],
        "similarity_reasons": list(item.get("reasons") or []),
        "usage_comparison": extra.get("usage_comparison") or {},
        "lifecycle_signals": extra.get("lifecycle_signals") or {},
    }


def _proposal_from_skill_duplicate(
    sqlite: sqlite3.Connection,
    item: dict[str, Any],
    *,
    usage_rollups: dict[str, dict[str, Any]],
) -> ProposalDict | None:
    refs = item.get("candidate_refs") or []
    if len(refs) < 2:
        return None
    id_a = str(refs[0]["id"])
    id_b = str(refs[1]["id"])
    row_a = _load_skill(sqlite, id_a)
    row_b = _load_skill(sqlite, id_b)
    if row_a is None or row_b is None:
        return None

    usage_a = _usage_for_skill(sqlite, id_a, usage_rollups=usage_rollups)
    usage_b = _usage_for_skill(sqlite, id_b, usage_rollups=usage_rollups)
    score_a = _value_score(row_a, usage_a)
    score_b = _value_score(row_b, usage_b)
    usage_cmp = _usage_comparison(row_a, row_b, usage_a, usage_b, score_a=score_a, score_b=score_b)
    lifecycle = {
        str(row_a["id"]): _lifecycle_signals(row_a, usage_a),
        str(row_b["id"]): _lifecycle_signals(row_b, usage_b),
    }
    evidence = _evidence_from_readiness(
        item,
        usage_comparison=usage_cmp,
        lifecycle_signals=lifecycle,
    )

    protected_a, blockers_a = _is_protected_skill(row_a)
    protected_b, blockers_b = _is_protected_skill(row_b)
    if protected_a or protected_b:
        candidate_row = row_b if protected_a else row_a
        retain_row = row_a if protected_a else row_b
        return _make_proposal(
            proposal_type="blocked_due_to_pinned_or_mastered_skill",
            severity="blocked",
            candidate=_skill_ref(str(candidate_row["id"]), str(candidate_row["name"])),
            retain=_skill_ref(str(retain_row["id"]), str(retain_row["name"])),
            reasons=["Governed duplicate evidence link exists"],
            blocking_reasons=blockers_a + blockers_b,
            evidence=evidence,
            recommended_action=RECOMMENDED_BLOCKED_PINNED,
        )

    label = str(item["readiness_label"])
    base_reasons = ["Governed duplicate evidence link exists", "Readiness evaluated for archive proposals"]

    if label not in {"ready_for_proposal_influence"}:
        if label in {"not_ready"} or float(item.get("confidence") or 0) < 0.5:
            return _make_proposal(
                proposal_type="blocked_due_to_low_confidence_evidence",
                severity="blocked",
                candidate=_skill_ref(id_a, str(row_a["name"])),
                retain=_skill_ref(id_b, str(row_b["name"])),
                reasons=base_reasons,
                blocking_reasons=list(item.get("blocking_reasons") or ["Readiness below archive influence threshold"]),
                evidence=evidence,
                recommended_action=RECOMMENDED_BLOCKED_CONFIDENCE,
            )
        return _make_proposal(
            proposal_type="review_duplicate_skill_pair",
            severity="medium",
            candidate=_skill_ref(id_a, str(row_a["name"])),
            retain=_skill_ref(id_b, str(row_b["name"])),
            reasons=base_reasons + [f"Readiness label is {label}; archive influence not permitted"],
            blocking_reasons=list(item.get("blocking_reasons") or []),
            evidence=evidence,
            recommended_action=RECOMMENDED_REVIEW_PAIR,
        )

    base_reasons.append("Readiness allows proposal influence")
    weaker, retain, weaker_reasons = _pick_weaker_pair(row_a, row_b, usage_a, usage_b)
    if weaker is None or retain is None:
        return _make_proposal(
            proposal_type="review_duplicate_skill_pair",
            severity="medium",
            candidate=_skill_ref(id_a, str(row_a["name"])),
            retain=_skill_ref(id_b, str(row_b["name"])),
            reasons=base_reasons + weaker_reasons,
            blocking_reasons=[],
            evidence=evidence,
            recommended_action=RECOMMENDED_REVIEW_PAIR,
        )

    if _distinct_usage_both_valuable(usage_a, usage_b) and abs(score_a - score_b) < WEAKER_SCORE_MARGIN * 2:
        return _make_proposal(
            proposal_type="keep_both_due_to_distinct_usage",
            severity="low",
            candidate=_skill_ref(str(weaker["id"]), str(weaker["name"])),
            retain=_skill_ref(str(retain["id"]), str(retain["name"])),
            reasons=base_reasons + ["Both skills show distinct valuable usage"],
            blocking_reasons=[],
            evidence=evidence,
            recommended_action=RECOMMENDED_KEEP_BOTH,
        )

    return _make_proposal(
        proposal_type="archive_duplicate_skill_candidate",
        severity="high",
        candidate=_skill_ref(str(weaker["id"]), str(weaker["name"])),
        retain=_skill_ref(str(retain["id"]), str(retain["name"])),
        reasons=base_reasons + weaker_reasons,
        blocking_reasons=[],
        evidence=evidence,
        recommended_action=RECOMMENDED_ARCHIVE,
    )


def _proposal_from_tombstone_risk(
    sqlite: sqlite3.Connection,
    item: dict[str, Any],
    *,
    usage_rollups: dict[str, dict[str, Any]],
) -> ProposalDict | None:
    refs = item.get("candidate_refs") or []
    skill_ref = next((ref for ref in refs if ref.get("type") == "skill"), None)
    tomb_ref = next((ref for ref in refs if ref.get("type") == "skill_tombstone"), None)
    if not skill_ref or not tomb_ref:
        return None

    skill_id = str(skill_ref["id"])
    row = _load_skill(sqlite, skill_id)
    if row is None:
        return None

    usage = _usage_for_skill(sqlite, skill_id, usage_rollups=usage_rollups)
    evidence = _evidence_from_readiness(
        item,
        lifecycle_signals={skill_id: _lifecycle_signals(row, usage)},
    )
    protected, blockers = _is_protected_skill(row)
    if protected:
        return _make_proposal(
            proposal_type="blocked_due_to_pinned_or_mastered_skill",
            severity="blocked",
            candidate=_skill_ref(skill_id, str(row["name"])),
            retain=_skill_ref(str(tomb_ref["id"]), str(tomb_ref.get("label") or tomb_ref["id"])),
            reasons=["Governed tombstone resurrection-risk link exists"],
            blocking_reasons=blockers,
            evidence=evidence,
            recommended_action=RECOMMENDED_BLOCKED_PINNED,
        )

    return _make_proposal(
        proposal_type="review_tombstone_resurrection_candidate",
        severity="high" if float(item.get("confidence") or 0) >= 0.9 else "medium",
        candidate=_skill_ref(skill_id, str(row["name"])),
        retain=_skill_ref(str(tomb_ref["id"]), str(tomb_ref.get("label") or tomb_ref["id"])),
        reasons=["Governed tombstone resurrection-risk link exists", "Active skill resembles archived tombstone"],
        blocking_reasons=list(item.get("blocking_reasons") or []),
        evidence=evidence,
        recommended_action=RECOMMENDED_TOMBSTONE_REVIEW,
    )


def _dedupe_proposals(proposals: list[ProposalDict]) -> list[ProposalDict]:
    seen: set[str] = set()
    unique: list[ProposalDict] = []
    for proposal in sorted(proposals, key=lambda p: str(p["proposal_id"])):
        pid = str(proposal["proposal_id"])
        if pid in seen:
            continue
        seen.add(pid)
        unique.append(proposal)
    return unique


def _overall_status(proposals: list[ProposalDict]) -> str:
    if not proposals:
        return "healthy"
    severities = {str(p["severity"]) for p in proposals}
    if "blocked" in severities:
        return "watch"
    if "high" in severities:
        return "watch"
    return "healthy"


def build_skill_archive_proposals(
    sqlite: sqlite3.Connection,
    kuzu_conn: kuzu.Connection,
    agent_id: str,
) -> dict[str, Any]:
    """Derive bounded skill archive proposals from duplicate evidence — read-only."""
    from app.services.dedupe_link_influence_service import load_readiness_for_influence

    readiness = load_readiness_for_influence(sqlite, kuzu_conn, agent_id)
    items: list[dict[str, Any]] = list(readiness.get("items") or [])
    missing_signals = list(readiness.get("missing_signals") or [])

    skill_ids: list[str] = []
    for item in items:
        for ref in item.get("candidate_refs") or []:
            if ref.get("type") == "skill":
                skill_ids.append(str(ref["id"]))
    usage_rollups = aggregate_usage_for_skills(sqlite, sorted(set(skill_ids)))

    proposals: list[ProposalDict] = []
    for item in items:
        link_type = str(item.get("link_type") or "")
        if link_type == "SKILL_DUPLICATES_SKILL":
            proposal = _proposal_from_skill_duplicate(sqlite, item, usage_rollups=usage_rollups)
            if proposal is not None:
                proposals.append(proposal)
        elif link_type == "SKILL_HAS_TOMBSTONE":
            proposal = _proposal_from_tombstone_risk(sqlite, item, usage_rollups=usage_rollups)
            if proposal is not None:
                proposals.append(proposal)

    ranked = _dedupe_proposals(proposals)[:MAX_PROPOSALS]
    return {
        "overall_status": _overall_status(ranked),
        "proposals": ranked,
        "missing_signals": sorted(set(missing_signals)),
        "bounds": {"max_proposals": MAX_PROPOSALS},
        "inspection_note": (
            "Read-only Skill Archive Proposals. Future Librarian review only; "
            "no archive, quarantine, tombstone, or lifecycle mutation triggered."
        ),
    }
